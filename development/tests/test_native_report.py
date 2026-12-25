"""Single-file profiles remain usable after the original runs are removed."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from xsai_prof import adapter, native_report, reports
from xsai_prof.cli import main
from xsai_prof.cli.demo import demo


class NativeReportTests(unittest.TestCase):
    def cli(self, *args, success=True):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(list(map(str, args)))
        if success:
            self.assertEqual(code, 0, stderr.getvalue())
            return json.loads(stdout.getvalue())
        self.assertEqual(code, 1)
        return json.loads(stderr.getvalue())['error']

    def test_offline_views_html_zip_and_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'original'
            demo(source, adapter)
            expected = self.cli('view', source/'candidate', '--format', 'json')['rows']
            files = []
            for name in ('baseline', 'candidate'):
                target = root / (name + '.xsai-rep')
                self.cli('export', source/name, '-o', target)
                files.append(target)
            with sqlite3.connect(files[1]) as db:
                log, = db.execute("""SELECT data FROM prof_chunk JOIN prof_artifact USING(sha256)
                    JOIN prof_run ON run_id=prof_run.id WHERE mode='hpm' AND name='perf.log'""").fetchone()
                self.assertEqual(zlib.decompress(log), (source/'evidence/candidate-hpm/perf.log').read_bytes())
                self.assertEqual(db.execute('SELECT total, events_per_call FROM prof_hpm').fetchone(), (80, 10.0))
            shutil.rmtree(source)
            self.assertEqual(self.cli('view', files[1], '--format', 'json')['rows'], expected)
            self.assertTrue(self.cli('query', 'metrics', '--report', files[1], '--format', 'json')['items'])
            compare = self.cli('view', files[1], '--baseline', files[0], '--page', 'comparison',
                               '--metrics', 'cycles_per_call', '--format', 'json')
            self.assertEqual(compare['rows'][0]['delta'], -20)
            html = Path(self.cli('open', files[1], '--no-browser')['html'])
            self.cli('open', files[1], '--no-browser')
            archive = root / 'download.zip'
            self.cli('export', files[1], '-o', archive)
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(z.namelist(), ['download.html', 'download-system.html'])
                operator = z.read('download.html').decode()
                self.assertIn('href="./download-system.html"', operator)
                self.assertIn(b'href="./download.html"', z.read('download-system.html'))
                self.assertEqual(operator.replace('<a class="peer" href="./download-system.html">Open System ↗</a>', ''),
                                 html.read_text())
            target = root / 'calls #1.html'
            peer = root / 'calls #1-operator.html'
            peer.write_text('reserved')
            self.assertIn('exists', self.cli('sys', 'view', files[1], '-o', target, success=False))
            self.assertFalse(target.exists())
            self.assertEqual(peer.read_text(), 'reserved')
            peer.unlink()
            self.cli('sys', 'view', files[1], '-o', target, '--format', 'json')
            self.assertIn('href="./calls%20%231-operator.html"', target.read_text())
            self.assertIn('href="./calls%20%231.html"', peer.read_text())
            self.assertIn('exists', self.cli('open', files[1], '-o', html, success=False))
            with sqlite3.connect(files[1]) as db:
                db.execute("UPDATE prof_document SET json_zlib=x'00' WHERE name='profile'")
            self.assertIn('Damaged', self.cli('view', files[1], success=False))

    def test_interrupted_export_and_absent_trace(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo(root/'demo', adapter)
            source = root/'demo/baseline'
            output = root/'result.xsai-rep'
            before = reports.digest(source/'report.json')
            with patch('xsai_prof.storage.native_report.save_document', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self.cli('export', source, '-o', output)
            self.assertFalse(output.exists())
            self.assertFalse(list(root.glob('.xsai-rep-*')))
            self.assertEqual(reports.digest(source/'report.json'), before)
            self.cli('export', source, '--trace-policy', 'committed', '-o', output, success=False)
            self.cli('export', source, '-o', output)
            self.assertEqual(self.cli('sys', 'view', output, '--format', 'json')['events'], [])

    def test_full_width_hpm_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'demo'
            demo(source, adapter)
            run = source / 'evidence/baseline-hpm'
            log = run / 'perf.log'
            total = 2**64 - 1
            log.write_text(log.read_text().replace('total=80', f'total={total}'))
            manifest = reports.read_json(run / 'manifest.json')
            manifest['artifacts']['perf.log']['sha256'] = reports.digest(log)
            reports.dump(run / 'manifest.json', manifest)
            spec = reports.normalize_spec(reports.read_json(source/'baseline-spec.json'), source)
            reports.publish(root/'profile', lambda out: reports.build_report(spec, {}, out, adapter))
            self.cli('export', root/'profile', '-o', root/'full.xsai-rep')
            with sqlite3.connect(root/'full.xsai-rep') as db:
                saved, = db.execute('SELECT total FROM prof_hpm').fetchone()
            self.assertEqual(int(saved, 16), total)

    def test_plain_database_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'plain.xsai-rep'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE trace(ts INTEGER)')
            with self.assertRaisesRegex(RuntimeError, 'Unsupported'):
                native_report.document(path, 'profile')
