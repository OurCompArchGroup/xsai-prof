"""Check bank aggregation, window boundaries and empty request populations."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from xsai_prof.analysis.operator.workload_hardware import hardware_window, instances


class HardwareWindowTests(unittest.TestCase):
    def rows(self):
        for stamp in (24, 44, 50):
            for path, names in instances():
                for name in names:
                    count = 7 if stamp == 24 else 0
                    if stamp > 24 and 'slices_2.' in path and name == 'a_req_hit':
                        count = 3
                    if stamp == 50 and 'slices_0.' in path and name == 'a_req_miss':
                        count = 1
                    if stamp == 50 and name in ('FEX4_fire_cnt', 'VFEX4_fire_cnt', 'vidiv_instr_cnt'):
                        count = 2
                    yield f'[PERF ][time= {stamp}] {path}: {name}, {count}\n'

    def decode(self, rows):
        return hardware_window(''.join(rows), {'begin': 24, 'end': 50}, {'pipelines': {}}, {})

    def test_weighted_bank_rate_and_empty_population(self):
        data = self.decode(self.rows())
        l2 = data['caches'][3]
        self.assertEqual((l2['accesses'], l2['hits'], l2['misses']), (7, 6, 1))
        self.assertAlmostEqual(l2['hit_percent'], 600 / 7)
        self.assertIsNone(data['caches'][0]['hit_percent'])

    def test_shared_ports_and_divide_without_add_or_gemm(self):
        data = self.decode(self.rows())
        groups = {g['name']: g for g in data['issue_groups']}
        self.assertEqual(len({p['name'] for p in data['issue_ports']}), 23)
        for name in ('Scalar floating point', 'RVV arithmetic and control'):
            self.assertEqual(groups[name]['accepted'], 2)
            self.assertAlmostEqual(groups[name]['slot_percent'], 200 / (26 * 5))
        self.assertEqual(data['rvv_operations']['Integer divide'], 2)
        self.assertEqual(data['rvv_operations']['Integer ALU'], 0)

    def test_missing_instance_and_duplicate_frames_are_rejected(self):
        rows = list(self.rows())
        for invalid in (rows[:-1], rows + rows[-1:]):
            with self.assertRaises(RuntimeError):
                self.decode(invalid)
