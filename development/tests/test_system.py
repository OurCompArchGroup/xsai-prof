"""System event semantics and command compatibility."""
import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from xsai_prof.analysis.system.reader import from_analysis
from xsai_prof.cli import main


class SystemTests(unittest.TestCase):
    def test_clocks_recursion_and_partial_calls(self):
        self.assertEqual(from_analysis({})['lanes'], [])
        calls = [dict(callee='f', begin=1, end=8, begin_sn=20),
                 dict(callee='f', begin=2, end=3, parent=0, depth=1, begin_sn=21),
                 dict(callee='f', begin=8, end=10, begin_sn=31),
                 dict(callee='f', begin=12, begin_sn=41),
                 dict(callee='f', begin=1, end=2, clock_domain='other', begin_sn=1)]
        data = from_analysis(dict(instruction_navigation=dict(calls=calls),
            ranges=dict(events=[dict(kind='stage', begin_commit=2, end_commit=5)])))
        first, other = data['lanes']
        self.assertEqual((first['counts'], first['union'], first['incomplete']), ({'f': 4}, 10, 1))
        stats, = first['functions']
        self.assertEqual((stats['minimum'], stats['maximum'], stats['union'], stats['incomplete']), (2, 8, 10, 1))
        self.assertEqual(other['union'], 2)
        self.assertEqual(data['events'][1]['parent_id'], 'call:20')
        self.assertIsNone(data['events'][3]['duration'])
        self.assertEqual(data['events'][-1]['duration'], 3)

    def test_lane_identity_and_invalid_intervals(self):
        base = dict(callee='f', begin=1, end=8, hart=1, run_id='r', thread=3, capture_id='c')
        calls = [base, dict(base, hart=0), dict(base, run_id='other'), dict(base, thread=4)]
        result = from_analysis({'instruction_navigation': {'calls': calls}})
        self.assertEqual([lane['union'] for lane in result['lanes']], [8]*4)
        for invalid in (dict(base, end=0), dict(base, parent=2), dict(base, parent=0, hart=2)):
            with self.assertRaises(ValueError):
                from_analysis({'instruction_navigation': {'calls': [base, invalid]}})

    def test_open_call_text_preserves_zero_and_marks_unknown_totals(self):
        call = dict(callee='partial', hart=0, thread=0, begin=0)
        data = from_analysis(dict(instruction_navigation=dict(calls=[call])))
        with patch('xsai_prof.cli.system.read', return_value=data), contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(main(['sys', 'view', 'partial.xsai-rep']), 0)
        text = stream.getvalue()
        self.assertIn('hart 0 thread 0', text)
        self.assertIn('span — union —', text)
        self.assertIn('partial [0, —)', text)

    def test_nested_pipeline(self):
        from xsai_prof.analysis.system.reader import read
        from xsai_prof.storage.native_report import document
        rep = Path(__file__).resolve().parents[2]/'examples/vector-add-relu/vector-add-relu.xsai-rep'
        report = read(rep)
        self.assertEqual([e['depth'] for e in report['events']], [0, 1, 1]*2)
        self.assertEqual(report['lanes'][0]['counts'], {'pipeline': 2, 'vector_add': 2, 'relu': 2})
        self.assertEqual(report['lanes'][0]['union'], 885)
        groups = document(rep, 'sampling')
        self.assertTrue(all(g['period'] == 32 for g in groups))
        self.assertEqual(sum(len(g['series']) for g in groups if g['source'].startswith('HPM')), 462)

    def test_examples(self):
        for workload, bounds, union in [('vector-add', [(38434, 38853), (38852, 39024)], 590),
                                        ('gemm', [(49896, 52914), (52947, 55965)], 6036)]:
            rep = Path(__file__).resolve().parents[2]/'examples'/workload/(workload+'.xsai-rep')
            with contextlib.redirect_stdout(io.StringIO()) as stream:
                self.assertEqual(main(['sys', 'view', str(rep), '--format', 'json']), 0)
            result = json.loads(stream.getvalue())
            self.assertEqual([(e['begin'], e['end_exclusive']) for e in result['events']], bounds)
            self.assertEqual(result['lanes'][0]['union'], union)
            self.assertTrue(result['lanes'][0]['run_id'])
