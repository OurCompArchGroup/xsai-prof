"""Portable SQLite profile reports and standalone browser exports."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile
import zlib

from xsai_prof import reports as p
from xsai_prof.analysis.operator.analyze import add_performance_identity, analyze
from xsai_prof.analysis import catalog
from xsai_prof.ui.workbench import html_view, system_view

APPLICATION_ID = 0x58534149  # XSAI
VERSION = 1
SCHEMA = """
CREATE TABLE prof_document(name TEXT PRIMARY KEY, sha256 TEXT NOT NULL, json_zlib BLOB NOT NULL);
CREATE TABLE prof_run(id INTEGER PRIMARY KEY, mode TEXT NOT NULL, manifest_sha256 TEXT NOT NULL);
CREATE TABLE prof_artifact(run_id INTEGER, name TEXT, sha256 TEXT NOT NULL, storage TEXT NOT NULL,
                           PRIMARY KEY(run_id, name));
CREATE TABLE prof_chunk(sha256 TEXT, sequence INTEGER, data BLOB NOT NULL, PRIMARY KEY(sha256, sequence));
CREATE TABLE prof_hpm(run_id INTEGER, counter INTEGER, selector TEXT, total INTEGER, events_per_call REAL);
CREATE TABLE prof_perf(run_id INTEGER, op TEXT, unit TEXT, cycles_per_call REAL, instructions_per_call REAL);
"""


def is_native(path):
    return Path(path).suffix.lower() == '.xsai-rep' and not Path(path).is_dir()


def read_document(db, name):
    p.require(db.execute('PRAGMA application_id').fetchone()[0] == APPLICATION_ID and
              db.execute('PRAGMA user_version').fetchone()[0] == VERSION, 'Unsupported XSAI report format')
    row = db.execute('SELECT sha256, json_zlib FROM prof_document WHERE name=?', (name,)).fetchone()
    p.require(row is not None, 'Missing native report section: ' + name)
    try:
        data = zlib.decompress(row[1])
    except zlib.error as exc:
        raise ValueError('Damaged native report section: ' + name) from exc
    p.require(hashlib.sha256(data).hexdigest() == row[0], 'Native report section changed: ' + name)
    return json.loads(data)


def document(path, name):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        result = read_document(db, name)
        # Normalize legacy HPM labels after verifying the original document.
        if name in ('analysis', 'sampling'):
            groups = result if name == 'sampling' else (result.get('timeline') or {}).get('sampling', [])
            legacy_prefix = 'HPM \u00b7 '
            for group in groups or []:
                source = group.get('source') or ''
                if source.startswith(legacy_prefix):
                    group['source'] = 'HPM / ' + source.removeprefix(legacy_prefix)
        if name == 'analysis':
            from xsai_prof.analysis.operator.navigation import inline_sites, instruction_navigation, source_files
            if 'result_context' not in result or 'instruction_navigation' not in result:
                result['result_context'] = {**archived_context(db), **result.get('result_context', {})}
            if 'instruction_navigation' not in result:
                result['instruction_navigation'] = instruction_navigation(result)
            if 'source_files' not in result and result.get('source_pcs'):
                archive = db.execute("SELECT sha256 FROM prof_artifact JOIN prof_run ON prof_run.id=run_id "
                                     "WHERE mode='trace' AND name='@source_archive'").fetchone()
                if archive:
                    with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as stream:
                        read_chunks(db, archive[0], stream.write)
                        stream.seek(0)
                        result['source_files'] = source_files(result['source_pcs'], stream)
            symbolizer = shutil.which('addr2line')
            if 'inline_sites' not in result and result.get('source_pcs') and symbolizer:
                elf = db.execute("SELECT sha256 FROM prof_artifact JOIN prof_run ON prof_run.id=run_id "
                                 "WHERE mode='trace' AND name='profile.elf'").fetchone()
                if elf:
                    with tempfile.NamedTemporaryFile() as stream:
                        read_chunks(db, elf[0], stream.write)
                        stream.flush()
                        result['inline_sites'] = inline_sites(result['source_pcs'], stream.name, symbolizer,
                                                              result.get('source_files', {}))
            from xsai_prof.analysis.operator.throughput import add_instruction_links
            archived_workload_hardware(db, result)
            add_instruction_links(result)
            from xsai_prof.analysis.system.reader import from_analysis
            result["system"] = from_analysis(result)
        return result


def read_chunks(db, digest, consume):
    checksum = hashlib.sha256()
    for (blob,) in db.execute('SELECT data FROM prof_chunk WHERE sha256=? ORDER BY sequence', (digest,)):
        chunk = zlib.decompress(blob)
        checksum.update(chunk)
        consume(chunk)
    p.require(checksum.hexdigest() == digest, 'Damaged native report artifact')


def archived_workload_hardware(db, result):
    """Recover hardware counters for the same representative perf run selected at packing."""
    from xsai_prof.analysis.operator.throughput import calibration
    from xsai_prof.analysis.operator.workload_hardware import hardware_window

    measurements = [row for row in result.get('performance', {}).get('measurements', [])
                    if row.get('throughput') and 'issue_groups' not in row['throughput'].get('hardware', {})]
    if not measurements:
        return
    manifests = []
    for run_id, digest in db.execute("SELECT id, manifest_sha256 FROM prof_run WHERE mode='perf' ORDER BY id"):
        payload = bytearray()
        read_chunks(db, digest, payload.extend)
        manifests.append((run_id, json.loads(payload)))
    for row in measurements:
        candidates = [(run_id, manifest, item) for run_id, manifest in manifests
                      for item in manifest.get('measurements', [])
                      if (item['op'], item['unit']) == (row['op'], row['unit'])]
        if not candidates:
            continue
        run_id, manifest, item = min(candidates, key=lambda x: abs(x[2]['cycles_per_run'] - row['median_cycles']))
        ref = calibration(manifest.get('rtl', {}))
        t = row['throughput']
        recorded = item.get('throughput') or {}
        base = {**t, 'pipelines': [{k: v for k, v in stream.items() if k != 'related_pcs'}
                                  for stream in t.get('pipelines', [])]}
        if not ref or t.get('calibration') != ref['id'] or recorded != base:
            continue
        name = 'throughput-counters.log'
        entry = manifest.get('artifacts', {}).get(name)
        if entry:
            stored = db.execute('SELECT sha256 FROM prof_artifact WHERE run_id=? AND name=?',
                                (run_id, name)).fetchone()
            p.require(stored == (entry['sha256'],), 'Counter log differs from perf manifest')
            payload = bytearray()
            read_chunks(db, stored[0], payload.extend)
            t['hardware'] = hardware_window(payload.decode(errors='replace'), t['window'], ref)


def archived_context(db):
    from xsai_prof.analysis.operator.result_context import common_context, run_context

    def read_asset(digest, limit):
        prefix = bytearray()
        read_chunks(db, digest, lambda chunk: prefix.extend(chunk[:max(0, limit - len(prefix))]))
        return bytes(prefix)

    contexts = []
    for run_id, manifest_sha in db.execute("SELECT id, manifest_sha256 FROM prof_run WHERE mode='perf'"):
        manifest = json.loads(read_asset(manifest_sha, 8 * 1024 * 1024))
        files = manifest.get('artifacts', {})
        config = {}
        for name, entry in files.items():
            if name.startswith('rtl-config.') and entry['sha256'] == manifest.get('rtl', {}).get('config_sha256'):
                config = json.loads(read_asset(entry['sha256'], 32 * 1024 * 1024))
                break
        log = read_asset(files['perf.log']['sha256'], 16384) if 'perf.log' in files else b''
        contexts.append(run_context(manifest, config, log))
    return common_context(contexts)


def save_document(db, name, value):
    data = json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
    db.execute('INSERT INTO prof_document VALUES (?,?,?)',
               (name, hashlib.sha256(data).hexdigest(), zlib.compress(data, 1)))


def save_file(db, run_id, name, path, sha, seen, trace_path):
    storage = 'sqlite-tables' if path == trace_path else 'zlib-chunks'
    db.execute('INSERT INTO prof_artifact VALUES (?,?,?,?)', (run_id, name, sha, storage))
    if storage == 'sqlite-tables' or sha in seen:
        return
    checksum = hashlib.sha256()
    with path.open('rb') as stream:
        for seq, chunk in enumerate(iter(lambda: stream.read(1024 * 1024), b'')):
            checksum.update(chunk)
            db.execute('INSERT INTO prof_chunk VALUES (?,?,?)', (sha, seq, zlib.compress(chunk, 1)))
    p.require(checksum.hexdigest() == sha, 'Input changed during packing: ' + str(path))
    seen.add(sha)


def create(report_path, output, kda, trace_policy=None):
    report, directory = p.verify_saved_report(report_path, kda)
    output = Path(output).resolve()
    p.require(not output.exists(), 'Report destination exists: ' + str(output))
    p.require(not output.is_relative_to(directory) and not output.is_relative_to(p.ROOT / 'dependencies')
              and not any((parent / 'manifest.json').exists() for parent in output.parents),
              'Native report must be outside saved reports and raw runs')
    output.parent.mkdir(parents=True, exist_ok=True)
    source_id = p.digest(directory / 'report.json')
    trace = next((item for item in report['inputs'] if item['mode'] == 'trace'), None)
    p.require(trace_policy is None or (trace and trace_policy in ('full', 'committed')),
              'Trace policy requires a trace input and full or committed')
    retention = None
    trace_path = Path(trace['run']) / 'chiseldb.db' if trace else None
    with tempfile.TemporaryDirectory(prefix='.xsai-rep-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'report'
        if trace_path:
            # Completed traces are immutable, single-file simulator outputs.
            p.require(not any(Path(str(trace_path) + suffix).exists() for suffix in ('-wal', '-journal')),
                      'Finish and checkpoint the trace database before exporting')
            shutil.copyfile(trace_path, staged)
            manifest = p.read_json(trace_path.parent / 'manifest.json')
            p.require(p.digest(staged) == manifest['artifacts']['chiseldb.db']['sha256'],
                      'Trace database changed during packing')
            from .trace import compact
            raw_sha = manifest['artifacts']['chiseldb.db']['sha256']
            retention = (compact(staged, raw_sha) if trace_policy == 'committed' else
                         {'policy': 'full', 'applied_at': 'none', 'source_sha256': raw_sha})
        with closing(sqlite3.connect(staged)) as db, db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA journal_mode=DELETE')
            db.executescript(SCHEMA)
            db.execute(f'PRAGMA application_id={APPLICATION_ID}')
            db.execute(f'PRAGMA user_version={VERSION}')
            seen = set()
            for run_id, item in enumerate(report['inputs'], 1):
                run = Path(item['run'])
                manifest = p.read_json(run / 'manifest.json')
                db.execute('INSERT INTO prof_run VALUES (?,?,?)', (run_id, item['mode'], item['manifest_sha256']))
                save_file(db, run_id, 'manifest.json', run / 'manifest.json', item['manifest_sha256'], seen, trace_path)
                for name, entry in manifest['artifacts'].items():
                    path = run / name
                    p.require(path.resolve().is_relative_to(run) and not path.is_symlink(), 'Invalid run artifact')
                    save_file(db, run_id, name, path, entry['sha256'], seen, trace_path)
                for key in ('source_receipt', 'source_archive'):
                    if key in item:
                        save_file(db, run_id, '@' + key, Path(item[key]), item[key + '_sha256'], seen, trace_path)
                if item['mode'] == 'perf':
                    db.executemany('INSERT INTO prof_perf VALUES (?,?,?,?,?)', [
                        (run_id, row['op'], row['unit'], row['cycles_per_run'], row.get('instret_per_run'))
                        for row in manifest['measurements']])
                if item['mode'] == 'hpm':
                    for row in report['sections']['hpm']['counters']:
                        # SQLite integers are signed. Keep large unsigned counters exact.
                        total = row['total']
                        db.execute('INSERT INTO prof_hpm VALUES (?,?,?,?,?)',
                                   (run_id, row['counter'], row['config'],
                                    total if total < 2**63 else hex(total), row['per_run']))
                if run_id == 1:
                    save_document(db, 'reference_manifest', manifest)
            analysis = analyze(report, kda, directory=directory)
            add_performance_identity(analysis, report, kda)
            if retention:
                save_document(db, 'trace_retention', retention)
                if retention['policy'] == 'committed':
                    db.execute("UPDATE prof_artifact SET storage='derived-sqlite-tables' WHERE name='chiseldb.db'")
            save_document(db, 'analysis', analysis)
            save_document(db, 'sampling', analysis['timeline'].get('sampling', []))
            save_document(db, 'profile', report)
            for key in ('metrics', 'sections'):
                save_document(db, key, catalog.catalog(key, report))
            save_document(db, 'source_report_sha256', source_id)
        p.verify_saved_report(report_path, kda)
        p.require(source_id == p.digest(directory / 'report.json'), 'Report changed during packing')
        os.link(staged, output)
    return {'status': 'exported', 'report': str(output), 'sha256': p.digest(output), 'trace_retention': retention}


def write_html(report, output=None, *, context=None, system=False):
    default = report.stem + ('-system.html' if system else '.html')
    destination = Path(output or report.with_name(default)).resolve()
    zipped = destination.suffix.lower() == '.zip'
    p.require(zipped or destination.suffix.lower() == '.html', 'Choose an .html or .zip output')
    p.require(not output or not destination.exists(), 'Output exists: ' + str(destination))
    p.require(not destination.is_relative_to(p.ROOT / 'dependencies') and not any(
        (parent / 'manifest.json').exists() or (parent / 'checksums.json').exists() for parent in destination.parents),
        'Choose an output outside raw runs, saved reports and dependencies')
    destination.parent.mkdir(parents=True, exist_ok=True)
    analysis = document(report, 'analysis')
    if context is not None:
        from xsai_prof.context import attach_context
        attach_context(analysis, report, context)
    with tempfile.TemporaryDirectory(prefix='.xsai-html-', dir=destination.parent) as tmp:
        staged = Path(tmp) / 'output'
        companion = None
        if zipped:
            operator_name = destination.stem + '.html'
            system_name = destination.stem + '-system.html'
            with zipfile.ZipFile(staged, 'w', compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
                archive.writestr(operator_name, html_view(analysis, system=system_name))
                archive.writestr(system_name, system_view(analysis, operator_name))
        elif system:
            companion = destination.with_name((destination.stem if output else report.stem) + '-operator.html')
            operator = Path(tmp) / 'operator'
            operator.write_text(html_view(analysis, system=destination.name), encoding='utf-8')
            staged.write_text(system_view(analysis, companion.name), encoding='utf-8')
        else:
            staged.write_text(html_view(analysis), encoding='utf-8')
        # Publish the linked Operator page first. A collision must leave existing files intact.
        def publish(source, target):
            try:
                os.link(source, target)
                return True
            except FileExistsError:
                p.require(not output and target.is_file() and p.digest(source) == p.digest(target),
                          'Output exists with different contents; choose another path with -o')
                return False

        created = companion and publish(operator, companion)
        try:
            publish(staged, destination)
        except BaseException:
            if created and companion.exists() and companion.samefile(operator):
                companion.unlink()
            raise
    return destination
