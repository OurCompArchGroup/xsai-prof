"""Navigation reconstructed from archived source and ordered retirements."""
import hashlib
import io
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from xsai_prof.analysis.operator.navigation import instruction_navigation, source_files


def capture(rows):
    events = [{'domain': 'cpu', 'kind': 'residence', 'function': name, 'pc': hex(pc),
               'sn': i, 'end': 2 * i, 'name': asm} for i, (name, pc, asm) in enumerate(rows)]
    return {'collector': {'mode': 'full'}, 'timeline': {'events': events,
            'cpu_selection': {'instructions_in_roi': len(events), 'truncated': False}}}


class NavigationTests(unittest.TestCase):
    def test_nested_returns_and_repeated_invocation(self):
        rows = [('main', 0x10, 'jal ra, 0x30'), ('outer', 0x30, 'call inner'),
                ('inner', 0x40, 'ret'), ('outer', 0x34, 'ret'), ('main', 0x14, 'jalr t0'),
                ('outer', 0x30, 'ret'), ('main', 0x18, 'nop')]
        data = capture(rows)
        data['timeline']['events'].reverse()
        calls = instruction_navigation(data)['calls']
        self.assertEqual([(c['parent'], c['begin_sn'], c['end_sn']) for c in calls],
                         [(None, 1, 3), (0, 2, 2), (None, 5, 5)])

    def test_call_ending_on_entry_cycle_and_unreturned_outer(self):
        rows = [('main', 0x10, 'call outer'), ('outer', 0x30, 'call inner'),
                ('inner', 0x40, 'ret'), ('outer', 0x34, 'nop')]
        calls = instruction_navigation(capture(rows))['calls']
        self.assertEqual(calls[1]['begin'], calls[1]['end'])
        self.assertEqual(calls[1]['parent'], 0)
        self.assertNotIn('end', calls[0])

    def test_vector_and_scalar_producers(self):
        insns = ['li x10, 1', 'vsetvli a1, a0, e32, m1, ta, ma', 'vle32.v v8, (a0)',
                 'vadd.vv v9, v8, v8', 'vse32.v v9, (a0)', 'unknown a0', 'mv t0, a0',
                 'vsetvli a1, a2, e8, m1, ta, ma', 'vle32.v v8, (a0)', 'vadd.vv v1, v8, v8']
        data = capture([('f', i*4, asm) for i, asm in enumerate(insns)])
        edges = instruction_navigation(data)['register_edges']
        self.assertEqual({(e['producer'], e['consumer'], e['register']) for e in edges},
                         {('0x0','0x4','a0'), ('0x0','0x8','a0'), ('0x8','0xc','v8'),
                          ('0xc','0x10','v9'), ('0x0','0x10','a0')})
        self.assertTrue(all(e['count'] == 1 for e in edges))

    def test_incomplete_and_mixed_hart_inputs(self):
        data = capture([('f', 4, 'li a0, 1'), ('f', 8, 'mv a1, a0')])
        data['timeline']['events'][1]['hart'] = 1
        self.assertEqual(instruction_navigation(data), {})
        data['timeline']['events'][1]['hart'] = 0
        data['timeline']['cpu_selection']['truncated'] = True
        self.assertEqual(instruction_navigation(data), {})
        data['timeline']['cpu_selection']['truncated'] = False
        data['collector']['mode'] = 'sampled'
        self.assertEqual(instruction_navigation(data), {})

    def test_source_checksum_and_full_file(self):
        buf = io.BytesIO()
        body = b'one\ntwo\nthree\n'
        with zipfile.ZipFile(buf, 'w') as archive:
            archive.writestr('a.c', body)
        ref = {'file': 'a.c', 'sha256': hashlib.sha256(body).hexdigest()}
        self.assertEqual(source_files([{'archived_source': ref}], buf), {'a.c': ['one', 'two', 'three']})
        ref['sha256'] = '0'*64
        with self.assertRaisesRegex(ValueError, 'differs'):
            source_files([{'archived_source': ref}], buf)
