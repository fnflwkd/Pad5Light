"""Offline pipeline contracts and motor mapping; never opens a real device."""
from dataclasses import replace
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from audio import OutputProcessor
from core import Controls
from xinput_pipeline import (HapticsPipeline, MotorAdapter, MotorSettings,
                             StudioSettings, validate_controls)


class SettingsTests(unittest.TestCase):
    def test_invalid_studio_snapshots(self):
        cases = dict(mode=(True, -1, 3), cutoff=(True, 19, 401, 80.),
                     slope=(True, 8), smooth=(True, -1, 101),
                     xover=(True, 29, 201), low_gain=(True, -1, 101),
                     high_gain=(True, -1, 101), gate=(True, -1, 101),
                     intensity=(True, -1, 201, 100.),
                     haptics_gain=(True, float('nan'), float('inf'), .99, 2.01),
                     native_level=(True, -1, 101, 0.), native_filter=(0, 1),
                     aa_mode=(True, 0, 4, 2.))
        for name, values in cases.items():
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    StudioSettings(**{name: value})

    def test_invalid_motor_snapshots_and_interval_relationship(self):
        limits = dict(master=(0, 1), low_gain=(0, 2), high_gain=(0, 2), curve=(.25, 4),
                      energy_ms=(5, 100), update_ms=(5, 50), stale_ms=(50, 1000))
        for name, (low, high) in limits.items():
            for value in (True, '1', None, float('nan'), float('inf'), low - .01, high + .01):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    MotorSettings(**{name: value})
        with self.assertRaisesRegex(ValueError, 'two output intervals'):
            MotorSettings(update_ms=50, stale_ms=99)
        MotorSettings(update_ms=50, stale_ms=100)

    def test_invalid_pc_controls_and_snapshot_types(self):
        cases = [Controls(mode='pure'), Controls(mode='unknown'), Controls(limiter='none')]
        cases += [replace(Controls(), **{name: 1}) for name in
                  ('bypass', 'background', 'transient', 'rear', 'center', 'lfe')]
        cases += [Controls(strength=value) for value in
                  (True, float('nan'), float('inf'), -.01, 1.01, '0.5')]
        for value in [None, {}, *cases]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_controls(value)
        with patch('xinput_pipeline.StudioRuntime') as native:
            for values in ({'studio': {}}, {'motors': {}}, {'controls': Controls(mode='pure')}):
                with self.subTest(values=values), self.assertRaises(ValueError):
                    HapticsPipeline(**values)
            native.assert_not_called()


class MotorTests(unittest.TestCase):
    def test_constant_energy_has_expected_time_constant_and_independent_scaling(self):
        settings = MotorSettings(master=.8, low_gain=1., high_gain=.25, energy_ms=20.)
        actual = MotorAdapter(settings).process(np.full((480, 2), .5, np.float32))
        expected = .5 * math.sqrt(1 - math.exp(-480 / 960)) * .8
        self.assertAlmostEqual(actual[0], expected, places=13)
        self.assertAlmostEqual(actual[1], expected * .25, places=13)

    def test_stereo_swap_and_antiphase_do_not_select_or_cancel_a_motor(self):
        waveform = np.zeros((480, 2), np.float32)
        waveform[:, 0] = np.sin(np.arange(480) * .07)
        left = MotorAdapter().process(waveform)
        right = MotorAdapter().process(waveform[:, ::-1])
        self.assertEqual(left, right)
        same = np.repeat(waveform[:, :1], 2, axis=1)
        opposed = same.copy()
        opposed[:, 1] *= -1
        self.assertEqual(MotorAdapter().process(same), MotorAdapter().process(opposed))
        self.assertGreater(left[0], 0)
        self.assertGreater(left[1], 0)

    def test_signed_carrier_is_energy_not_the_last_sample(self):
        # Three complete 90 Hz cycles, ending at exact zero, still have energy.
        tone = np.sin(np.arange(1601) * (2 * np.pi * 90 / 48000)).astype(np.float32)
        tone[-1] = 0
        waveform = np.repeat(tone[:, None], 2, axis=1)
        low, high = MotorAdapter().process(waveform)
        self.assertGreater(low, .4)
        self.assertGreater(high, .2)
        self.assertEqual((low, high), MotorAdapter().process(-waveform))

    def test_block_partition_preserves_state_and_motor_continuity(self):
        data = np.random.default_rng(861).uniform(-1, 1, (1907, 2)).astype(np.float32)
        whole, split = MotorAdapter(), MotorAdapter()
        expected = whole.process(data)
        boundaries = (0, 1, 48, 287, 288, 768, 1907)
        for start, end in zip(boundaries[:-1], boundaries[1:]):
            actual = split.process(data[start:end])
        np.testing.assert_array_equal(split.memory, whole.memory)
        self.assertEqual(actual, expected)
        decayed = [split.process(np.zeros((480, 2), np.float32))[0] for _ in range(25)]
        self.assertGreater(decayed[0], 0)
        self.assertTrue(all(a > b for a, b in zip(decayed[:-1], decayed[1:])))
        self.assertLess(decayed[-1], .002)

    def test_zero_and_saturation_remain_bounded(self):
        self.assertEqual(MotorAdapter().process(np.zeros((480, 2), np.float32)), (0., 0.))
        settings = MotorSettings(master=1., low_gain=2., high_gain=2., curve=.25)
        self.assertEqual(MotorAdapter(settings).process(np.full((480, 2), 8., np.float32)), (1., 1.))
        self.assertEqual(MotorAdapter(MotorSettings(master=0)).process(
            np.ones((480, 2), np.float32)), (0., 0.))

    def test_invalid_waveform_rejection_does_not_change_state(self):
        adapter = MotorAdapter()
        adapter.process(np.ones((480, 2), np.float32))
        state = adapter.memory.copy()
        for waveform in (None, [[1, 2]], np.zeros((0, 2), np.float32),
                         np.zeros((2, 1), np.float32), np.zeros((2, 2), np.float64),
                         np.zeros((2, 2), np.int16), np.zeros(2, np.float32),
                         np.full((2, 2), np.nan, np.float32), np.full((2, 2), np.inf, np.float32)):
            with self.subTest(waveform=waveform), self.assertRaises(ValueError):
                adapter.process(waveform)
            np.testing.assert_array_equal(adapter.memory, state)


class PipelineWiringTests(unittest.TestCase):
    def setUp(self):
        self.analysis = patch('xinput_pipeline.StudioRuntime').start().return_value
        self.waveform = patch('xinput_pipeline.StudioWaveform').start().return_value
        self.analysis.process.side_effect = lambda x, *a, **kw: SimpleNamespace(gated_envelope=np.abs(x))
        self.waveform.process.side_effect = lambda x, *a, **kw: np.zeros_like(x)
        self.addCleanup(patch.stopall)

    def test_pc_boundary_matches_existing_adapter_quantization(self):
        rng = np.random.default_rng(865)
        controls_to_check = (Controls(), Controls(bypass=True), Controls(background=False),
                             Controls(strength=1, transient=False))
        for controls in controls_to_check:
            reference = OutputProcessor()
            pipeline = HapticsPipeline(controls)
            for frames in (1, 239, 240, 241, 480, 522, 960):
                with self.subTest(controls=controls, frames=frames):
                    pcm = rng.integers(-32768, 32768, (frames, 2), dtype=np.int16)
                    saved = pcm.copy()
                    _, peak = pipeline.process(pcm)
                    expected = np.frombuffer(reference.process(np.tile(pcm, (1, 2)).tobytes(), controls),
                                             '<i2').reshape(-1, 4)[:, :2].astype(np.float32) / np.float32(32768)
                    actual = self.analysis.process.call_args.args[0]
                    np.testing.assert_array_equal(actual, expected)
                    np.testing.assert_array_equal(pcm, saved)
                    self.assertEqual(peak, float(np.max(np.abs(expected))))
                    # DS5Light duplicates post-filter audio into native ch2/3;
                    # this is not an input containing the game's XInput rumble.
                    np.testing.assert_array_equal(self.waveform.process.call_args.kwargs['native_pcm'], expected)

    def test_bypass_preserves_studio_processing_and_setting_boundaries(self):
        studio = StudioSettings(mode=1, cutoff=120, slope=12, smooth=77, xover=60,
                                low_gain=88, high_gain=33, gate=9, intensity=180,
                                haptics_gain=1.7, native_level=0, native_filter=False, aa_mode=3)
        pipeline = HapticsPipeline(Controls(bypass=True), studio)
        self.assertIsNone(pipeline.processor)
        pcm = np.full((480, 2), 12345, np.int16)
        pipeline.process(pcm)
        call = self.analysis.process.call_args
        self.assertEqual(call.args[1:], (120, 12, 77, True))
        self.assertEqual(call.kwargs, dict(xover=60, low_gain=88, high_gain=33, gate=9))
        call = self.waveform.process.call_args
        self.assertEqual(call.args[1:], (180, 1.7, 1))
        self.assertEqual({k: v for k, v in call.kwargs.items() if k != 'native_pcm'},
                         dict(native_level=0, native_filter=False, cutoff=120, aa_mode=3))

    def test_invalid_pcm_is_rejected_before_any_processing(self):
        pipeline = HapticsPipeline(Controls(bypass=True))
        for pcm in (None, [], np.zeros((0, 2), np.int16), np.zeros((4, 1), np.int16),
                    np.zeros((4, 4), np.int16), np.zeros(4, np.int16),
                    np.zeros((4, 2), np.float32), np.zeros((4, 2), np.uint16)):
            with self.subTest(pcm=pcm), self.assertRaises(ValueError):
                pipeline.process(pcm)
        self.analysis.process.assert_not_called()
        self.waveform.process.assert_not_called()
        np.testing.assert_array_equal(pipeline.motors.memory, [0])


ROOT = Path(__file__).resolve().parent
HAS_NATIVE = any((ROOT / subpath).is_file() for subpath in
                 ('native/studio_runtime.dll', 'build/native/studio_runtime.dll'))


@unittest.skipUnless(HAS_NATIVE, 'Build Studio runtime DLL for offline native integration tests')
class NativePipelineTests(unittest.TestCase):
    @staticmethod
    def pcm():
        t = np.arange(2400, dtype=np.float64) / 48000
        return np.rint(np.stack((.7 * np.sin(2 * np.pi * 60 * t),
                                .4 * np.sin(2 * np.pi * 85 * t)), axis=1) * 32767).astype(np.int16)

    def test_native_pipeline_partition_and_stereo_symmetry(self):
        pcm = self.pcm()
        whole = HapticsPipeline(Controls(bypass=True))
        split = HapticsPipeline(Controls(bypass=True))
        swapped = HapticsPipeline(Controls(bypass=True))
        expected, _ = whole.process(pcm)
        for chunk in np.split(pcm, 5):
            actual, _ = split.process(chunk)
        self.assertEqual(actual, expected)
        self.assertEqual(swapped.process(pcm[:, ::-1])[0], expected)
        self.assertGreater(expected[0], 0)
        self.assertGreater(expected[1], 0)
        self.assertTrue(all(0 <= value <= 1 for value in expected))

    def test_native_mix_zero_is_distinct_from_replace_and_intensity_zero(self):
        pcm = self.pcm()
        mix = HapticsPipeline(Controls(bypass=True), StudioSettings(mode=1, native_level=0))
        replace_pipeline = HapticsPipeline(Controls(bypass=True), StudioSettings(mode=2))
        muted = HapticsPipeline(Controls(bypass=True), StudioSettings(mode=1, intensity=0, native_level=0))
        mix_values, _ = mix.process(pcm)
        replace_values, _ = replace_pipeline.process(pcm)
        self.assertTrue(all(0 < a < b for a, b in zip(mix_values, replace_values)))
        self.assertEqual(muted.process(pcm)[0], (0., 0.))


if __name__ == '__main__':
    unittest.main()
