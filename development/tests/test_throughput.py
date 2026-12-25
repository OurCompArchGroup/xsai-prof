"""Counter windows and sustained rates in the result summary."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from xsai_prof.analysis.operator import throughput


class ThroughputTests(unittest.TestCase):
    def dumps(self, stamps):
        return ''.join(f'[PERF ][time= {stamp}] SimTop{path}: {name}, {count}\n'
                       for stamp, count in stamps for path, name in throughput.COUNTERS.values())

    def test_accumulate_only_timed_frames(self):
        window = {'begin': 24, 'end': 50, 'mqma_128x64x128': 1}
        counts = throughput.window_counts(self.dumps([(24, 90), (44, 5), (50, 2)]), window)
        self.assertEqual(counts['rvv_int'], 7)
        self.assertEqual(counts['rvv_write'], 14)
        self.assertEqual(counts['cute_compute'], 1)
        with self.assertRaisesRegex(RuntimeError, 'window'):
            throughput.window_counts(self.dumps([(24, 90), (50, 2)]), window)

    def test_highest_pipeline_within_each_group(self):
        window = {'begin': 100, 'end': 200}
        base = {'name': 'read', 'group': 'memory', 'unit': 'requests', 'count': 80, 'cycles': 40}
        reference = {'id': 'fixture', 'pipelines': {'read': base, 'write': {**base, 'name': 'write'},
                                                    'add': {**base, 'name': 'add', 'group': 'compute'}}}
        result = throughput.summarize(reference, window, {'read': 40, 'write': 60, 'add': 10})
        self.assertEqual(result['memory'], 30)
        self.assertEqual(result['compute'], 5)
