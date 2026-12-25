"""Reduce a private SQLite staging copy, retaining all uops of retired SNs."""
from contextlib import closing
import hashlib
import json
import sqlite3


def table_digest(db, name):
    digest = hashlib.sha256()
    count = 0
    for row in db.execute(f'SELECT * FROM {name} ORDER BY ID'):
        digest.update(json.dumps(row, separators=(',', ':')).encode() + b'\n')
        count += 1
    return {'rows': count, 'sha256': digest.hexdigest()}


def compact(path, source_sha256):
    """The caller verifies the input hash and publishes only on success."""
    with closing(sqlite3.connect(path)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'LifeTimeCommitTrace' not in tables:
            raise ValueError('Committed export requires a lifetime trace')
        targets = ['LifeTimeCommitTrace']
        if 'LoadLifeTimeCommitTrace' in tables:
            targets.append('LoadLifeTimeCommitTrace')
        before = {name: db.execute(f'SELECT count(*) FROM {name}').fetchone()[0] for name in targets}
        # Restore definitions before sealing. Triggers must not rewrite other tables.
        triggers = list(db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"))
        with db:
            db.execute('BEGIN')
            for name, _ in triggers:
                db.execute('DROP TRIGGER "' + name.replace('"', '""') + '"')
            db.execute('CREATE TEMP TABLE retired(sn INTEGER PRIMARY KEY)')
            db.execute('INSERT INTO retired SELECT DISTINCT SN FROM LifeTimeCommitTrace WHERE AtCommit>0')
            if len(targets) > 1:
                db.execute('DELETE FROM LoadLifeTimeCommitTrace WHERE ID IN '
                           '(SELECT ID FROM LifeTimeCommitTrace WHERE SN NOT IN retired)')
            db.execute('DELETE FROM LifeTimeCommitTrace WHERE SN NOT IN retired')
            for _, sql in triggers:
                db.execute(sql)
        db.execute('VACUUM')
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Invalid derived lifetime database')
        return {'policy': 'committed', 'applied_at': 'export', 'source_sha256': source_sha256,
                'source_rows': before, 'rule': 'All rows with a recorded AtCommit > 0 for the same SN',
                'tables': {name: table_digest(db, name) for name in targets}}


def has_rolling_samples(database):
    """Check for an actual recorded ROB sample, including on older DBs."""
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ipc_rolling_0'")
        return bool(exists.fetchone() and db.execute('SELECT 1 FROM ipc_rolling_0 LIMIT 1').fetchone())
