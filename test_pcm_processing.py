"""xinputlight regression tests for the device-independent PCM boundary."""
import subprocess
import sys
import unittest
import numpy as np
from core import Controls, Processor
from pcm_processing import suppress_stereo_pcm
from test_exact_optimization import module
from pathlib import Path


class StereoPCMTests(unittest.TestCase):
    def test_stateful_pcm_matches_preserved_adapter(self):
        root = Path(__file__).parent / 'tests/fixtures'
        oldcore = module('pcm_reference_core', root / 'core_before_exact.py')
        oldaudio = module('pcm_reference_audio', root / 'audio_before_exact.py')
        oldaudio.Processor = oldcore.Processor
        reference, processor = oldaudio.OutputProcessor(), Processor()
        rng = np.random.default_rng(3011)
        for i in range(120):
            n = (0, 1, 239, 240, 241, 480, 1024)[i % 7]
            pcm = rng.integers(-32768, 32768, (n, 2), dtype=np.int16)
            x = pcm.astype(np.float32) / 32768
            saved = x.copy()
            controls = Controls(strength=(i % 11)/10, background=i % 5 != 0,
                                transient=i % 3 != 0)
            y = suppress_stereo_pcm(x, controls, processor)
            self.assertEqual(y.shape, x.shape)
            self.assertEqual(y.dtype, np.float32)
            self.assertFalse(np.shares_memory(x, y))
            np.testing.assert_array_equal(x, saved)
            actual = np.tile(np.clip(np.rint(y*32768), -32768, 32767).astype('<i2'), (1, 2))
            expected = reference.process(np.tile(pcm, (1, 2)).tobytes(), controls)
            self.assertEqual(actual.tobytes(), expected, f'packet {i}')

    def test_contract_rejects_wrong_shape_type_and_policy(self):
        p = Processor()
        for x in (np.zeros((10, 4), np.float32), np.zeros(10, np.float32),
                  np.zeros((10, 2), np.int16), np.zeros((10, 2), np.float64)):
            with self.assertRaises(ValueError):
                suppress_stereo_pcm(x, Controls(), p)
        for c in (Controls(bypass=True), Controls(mode='pure'), Controls(mode='unknown')):
            with self.assertRaises(ValueError):
                suppress_stereo_pcm(np.zeros((10, 2), np.float32), c, p)
        with self.assertRaises(ValueError):
            suppress_stereo_pcm(np.full((10, 2), np.nan, np.float32), Controls(), p)

    def test_runs_without_transport_modules_and_keeps_lazy_scipy(self):
        code = '''
import sys
from pcm_processing import suppress_stereo_pcm
from core import Controls, Processor
import numpy as np
assert 'scipy' not in sys.modules
x = np.full((480, 2), .2, np.float32)
y = suppress_stereo_pcm(x, Controls(), Processor())
assert y.shape == x.shape and np.isfinite(y).all() and np.any(y)
assert not {'audio', 'pyaudiowpatch', 'hid', 'runtime_guard', 'studio_slots'} & sys.modules.keys()
'''
        subprocess.run([sys.executable, '-c', code], check=True, timeout=30,
                       cwd=Path(__file__).parent)


if __name__ == '__main__':
    unittest.main()
