"""Retention is based on observed retirement, including sibling micro-ops."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from xsai_prof.storage.trace import compact


class RetentionTests(unittest.TestCase):
    def test_repeated_pc_flush_and_partial_window(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'staged.db'
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE LifeTimeCommitTrace(ID INTEGER PRIMARY KEY, SN, UopIdx, AtCommit, PC);
                    CREATE TABLE LoadLifeTimeCommitTrace(ID INTEGER REFERENCES LifeTimeCommitTrace);
                    CREATE TABLE unrelated(value);
                    CREATE INDEX trace_sn ON LifeTimeCommitTrace(SN);
                    CREATE TRIGGER audit AFTER DELETE ON LifeTimeCommitTrace BEGIN
                        INSERT INTO unrelated VALUES(old.ID);
                    END;
                    INSERT INTO LifeTimeCommitTrace VALUES
                        (1,10,0,0,256),(2,11,0,99,256),(3,11,1,0,256),
                        (4,12,0,100,256),(5,13,0,0,260);
                    INSERT INTO LoadLifeTimeCommitTrace VALUES (1),(3),(4);
                """)
            result = compact(path, 'source')
            self.assertEqual(result['tables']['LifeTimeCommitTrace']['rows'], 3)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT ID FROM LifeTimeCommitTrace ORDER BY ID').fetchall(),
                                 [(2,), (3,), (4,)])
                self.assertEqual(db.execute('SELECT * FROM LoadLifeTimeCommitTrace').fetchall(), [(3,), (4,)])
                self.assertFalse(db.execute('SELECT * FROM unrelated').fetchall())
                self.assertEqual(db.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('audit','trace_sn')").fetchone(), (2,))

    def test_scoped_observer_retains_original_accounting(self):
        from xsai_prof.storage import native_report as report
        from xsai_prof.analysis.operator.roi import collector

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'scope.db'
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE XSAICollector(mode,seen,kept,seen_rows,kept_rows,opens,closes,active,last,schema);
                    INSERT INTO XSAICollector VALUES('invocation',5,2,5,2,1,1,0,60,'xsai-prof.observer/v1');
                    CREATE TABLE LifeTimeCommitTrace(ID INTEGER PRIMARY KEY,SN,AtCommit);
                    INSERT INTO LifeTimeCommitTrace VALUES(1,10,0),(2,11,55);
                """)
            result = compact(path, 'source')
            with closing(sqlite3.connect(path)) as db:
                db.executescript(report.SCHEMA)
                db.execute(f'PRAGMA application_id={report.APPLICATION_ID}')
                db.execute(f'PRAGMA user_version={report.VERSION}')
                report.save_document(db, 'trace_retention', result)
                self.assertEqual(collector(db)['kept_rows'], 2)
                db.execute('UPDATE LifeTimeCommitTrace SET SN=12')
                with self.assertRaisesRegex(RuntimeError, 'accounting'):
                    collector(db)

    def test_empty_window(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'empty.db'
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE LifeTimeCommitTrace(ID INTEGER PRIMARY KEY,SN,AtCommit)')
            self.assertEqual(compact(path, 'source')['tables']['LifeTimeCommitTrace']['rows'], 0)
