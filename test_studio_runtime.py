"""Native runtime numerical/state checks; no audio endpoint or pad is opened."""
import ctypes
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from studio_analysis import StudioAnalysis, StudioGate, _coefficient
from studio_gain import studio_gain
from studio_runtime import StudioRuntime, StudioWaveform, _WaveformConfig, runtime_library_path

ROOT = Path(__file__).resolve().parent


class RuntimeDiscoveryTests(unittest.TestCase):
    def test_source_uses_fresh_build_before_copied_native_dll(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            copied = root / 'native/studio_runtime.dll'
            built = root / 'build/native/studio_runtime.dll'
            for path in (copied, built):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'path test only')
            with patch('studio_runtime.__file__', str(root / 'studio_runtime.py')), \
                    patch('studio_runtime.sys.frozen', False, create=True):
                self.assertEqual(runtime_library_path(), built)
                built.unlink()
                self.assertEqual(runtime_library_path(), copied)

    def test_frozen_never_falls_back_to_development_dll(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundled = root / 'native/studio_runtime.dll'
            built = root / 'build/native/studio_runtime.dll'
            for path in (bundled, built):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'path test only')
            with patch('studio_runtime.__file__', str(root / 'studio_runtime.py')), \
                    patch('studio_runtime.sys.frozen', True, create=True):
                self.assertEqual(runtime_library_path(), bundled)
                bundled.unlink()
                with self.assertRaisesRegex(FileNotFoundError, 'Bundled Studio runtime'):
                    runtime_library_path()


class StudioRuntimeTests(unittest.TestCase):
    def test_full_trace_matches_independent_python_with_setting_transitions(self):
        rng = np.random.default_rng(70013)
        runtime, analysis, gate = StudioRuntime(), StudioAnalysis(), StudioGate()
        cases = []
        for cutoff in (20, 60, 167, 197, 281, 298, 318, 371, 400):
            for slope in (6, 12, 24):
                for xover in (0, 30, 167, 197, 200):
                    cases.append(dict(cutoff=cutoff, slope=slope,
                                      smooth=(cutoff + xover) % 101,
                                      xover=xover, low_gain=cutoff % 101,
                                      high_gain=xover % 101, gate=cutoff % 101))
        cases.extend([dict(enabled=False, xover=100, gate=80),
                      dict(xover=0, gate=0), dict(xover=100, gate=70),
                      dict(enabled=False), dict(slope=6, smooth=100, gate=100)])
        for index, settings in enumerate(cases):
            pcm = rng.uniform(-1, 1, (97, 2)).astype(np.float32)
            if index % 7 == 0:
                pcm[30:] = 0
            actual = runtime.process(pcm, **settings)
            analysis_settings = {key: value for key, value in settings.items() if key != 'gate'}
            expected = analysis.process(pcm, **analysis_settings)
            expected_gate = gate.process(expected[:, 26:28], settings.get('gate', 0),
                                         enabled=settings.get('enabled', True))
            with self.subTest(settings=settings):
                np.testing.assert_array_equal(actual.analysis.view(np.uint32), expected.view(np.uint32))
                np.testing.assert_array_equal(actual.gate_trace.view(np.uint32), expected_gate.view(np.uint32))

    def test_chunks_empty_input_reset_and_strides(self):
        pcm = np.random.default_rng(123).uniform(-1, 1, (2400, 2)).astype(np.float32)
        settings = dict(cutoff=197, slope=24, smooth=100, xover=167, gate=21)
        runtime = StudioRuntime()
        expected = runtime.process(pcm, **settings).trace
        runtime.reset()
        chunks = [runtime.process(pcm[i:j], **settings).trace for i, j in
                  ((0, 1), (1, 1), (1, 73), (73, 480), (480, 1111), (1111, 2400))]
        np.testing.assert_array_equal(np.concatenate(chunks).view(np.uint32), expected.view(np.uint32))
        runtime.reset()
        noncontiguous = pcm[::-1]
        actual = runtime.process(noncontiguous, **settings).trace
        expected = StudioRuntime().process(noncontiguous.copy(), **settings).trace
        np.testing.assert_array_equal(actual, expected)

    def test_invalid_input_does_not_change_state(self):
        runtime = StudioRuntime()
        pcm = np.ones((10, 2), dtype=np.float32)
        runtime.process(pcm, xover=80, gate=10)
        before = runtime._state.copy()
        for invalid in (dict(cutoff=True), dict(enabled=1), dict(gate=101), dict(slope=18)):
            with self.assertRaises(ValueError):
                runtime.process(pcm, **invalid)
            np.testing.assert_array_equal(runtime._state, before)
        for invalid in (pcm.astype(np.float64), pcm * np.inf, pcm * 2, pcm[:, 0]):
            with self.assertRaises(ValueError):
                runtime.process(invalid)
            np.testing.assert_array_equal(runtime._state, before)


class StudioWaveformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / 'build/native/studio_waveform_reference.dll'
        if not path.is_file():
            raise RuntimeError('Build test reference: python scripts/build_studio_runtime.py --with-reference')
        cls.reference_dll = ctypes.CDLL(str(path))
        cls.reference = cls.reference_dll.waveform_reference
        pointer = ctypes.POINTER(ctypes.c_float)
        cls.reference.argtypes = [pointer, ctypes.POINTER(_WaveformConfig), pointer,
                                 pointer, ctypes.c_size_t, pointer]
        cls.reference.restype = None

    def test_original_host_excerpt_all_modes_and_state_transitions(self):
        rng = np.random.default_rng(771)
        runtime, state = StudioWaveform(), np.zeros(7, dtype=np.float32)
        pointer = ctypes.POINTER(ctypes.c_float)
        for index in range(108):
            env = rng.uniform(0, 2, (613, 2)).astype(np.float32)
            native = rng.uniform(-1, 1, (613, 2)).astype(np.float32) if index % 4 else None
            mode, aa = (index // 3) % 3, index % 3 + 1
            intensity, h = (index * 37) % 201, 1 + (index % 5) / 4
            level, filtered, cutoff = (index * 11) % 101, bool(index % 2), 197
            actual = runtime.process(env, intensity, h, mode, native_pcm=native,
                                     native_level=level, native_filter=filtered,
                                     cutoff=cutoff, aa_mode=aa)
            config = _WaveformConfig(studio_gain(intensity, h, mode), np.float32(h),
                                     np.float32(level) / np.float32(100),
                                     _coefficient(cutoff), mode, filtered, aa)
            expected = np.empty_like(env)
            self.reference(state.ctypes.data_as(pointer), ctypes.byref(config),
                           env.ctypes.data_as(pointer),
                           native.ctypes.data_as(pointer) if native is not None else None,
                           len(env), expected.ctypes.data_as(pointer))
            with self.subTest(index=index, mode=mode, aa=aa):
                np.testing.assert_array_equal(actual.view(np.uint32), expected.view(np.uint32))
                np.testing.assert_array_equal(runtime._state.view(np.uint32), state.view(np.uint32))

    def test_mix_is_not_replace_and_off_native_semantics(self):
        env = np.full((4800, 2), .4, dtype=np.float32)
        replace = StudioWaveform().process(env, mode=2)
        mixed = StudioWaveform().process(env, mode=1)
        expected = replace / (np.float32(1) + np.abs(replace))
        np.testing.assert_array_equal(mixed, expected)
        native = np.full_like(env, .8)
        runtime = StudioWaveform()
        output = runtime.process(env, haptics_gain=2, mode=0, native_pcm=native)
        np.testing.assert_array_equal(output, np.ones_like(env))
        np.testing.assert_array_equal(runtime._state, np.zeros(7, np.float32))

    def test_chunks_reset_strides_and_invalid_state(self):
        env = np.random.default_rng(123).uniform(0, 1, (1401, 2)).astype(np.float32)
        settings = dict(mode=1, native_level=60, native_filter=False, aa_mode=3)
        runtime = StudioWaveform()
        expected = runtime.process(env, native_pcm=env, **settings)
        runtime.reset()
        chunks = [runtime.process(env[i:j], native_pcm=env[i:j], **settings)
                  for i, j in ((0, 1), (1, 1), (1, 101), (101, 480), (480, 1401))]
        np.testing.assert_array_equal(np.concatenate(chunks).view(np.uint32), expected.view(np.uint32))
        before = runtime._state.copy()
        for invalid in (dict(mode=True), dict(native_level=-1), dict(native_filter=1),
                        dict(aa_mode=0), dict(cutoff=401), dict(native_pcm=env.astype(float))):
            with self.assertRaises(ValueError):
                runtime.process(env, **invalid)
            np.testing.assert_array_equal(runtime._state, before)
        runtime.reset()
        actual = runtime.process(env[::-1], native_pcm=env[::-1], **settings)
        expected = StudioWaveform().process(env[::-1].copy(), native_pcm=env[::-1].copy(), **settings)
        np.testing.assert_array_equal(actual, expected)


if __name__ == '__main__':
    unittest.main()
