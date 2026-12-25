"""Rising-edge sampling and the independent waveform integral agree at subcycle changes."""
import unittest
from xsai_prof.collector.rtl.wave import Capture


class WaveSamples(unittest.TestCase):
    def setUp(self):
        self.raw = {'timer': [(14,30),(16,31),(18,32),(20,33)],
                    'clock': [(14,1),(15,0),(16,1),(17,0),(18,1),(19,0),(20,1)]}

    def test_transitions_and_short_window(self):
        self.raw['event'] = [(14,2),(15,7),(16,4),(19,0)]
        capture = Capture(self.raw)
        self.assertEqual(capture.samples('event'), [2,4,4,0])
        self.assertEqual(capture.total('event',30,33), 10)
        self.assertEqual(capture.total('event',33,34), 0)

    def test_missing_edge(self):
        self.raw['timer'].pop(1)
        with self.assertRaisesRegex(RuntimeError, 'Missing CPU rising edges'):
            Capture(self.raw)
