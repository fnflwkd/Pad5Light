"""Direct product processing/packing checks; no capture or output device."""
from dataclasses import replace
import struct
import threading
import unittest
from unittest.mock import patch

import numpy as np

from bridge_pipeline import BridgePcmBlock, BridgePipeline, pack_bridge_pcm
from core import Controls
from studio_pipeline import StudioPipeline, StudioSettings, WaveformBlock
from xinput_pipeline import HapticsPipeline


class PackingTests(unittest.TestCase):
    def test_exact_little_endian_channel_order_sign_and_ties(self):
        waveform = np.array([[1.5, -1.5], [.5, -.5], [0, -0.],
                             [.5 / 32768, 1.5 / 32768],
                             [2.5 / 32768, -.5 / 32768],
                             [-1.5 / 32768, -2.5 / 32768]], np.float32)
        saved = waveform.copy()
        actual = pack_bridge_pcm(waveform)
        expected_rear = [(32767, -32768), (16384, -16384), (0, 0),
                         (0, 2), (2, 0), (-2, -2)]
        self.assertEqual(actual, b''.join(struct.pack('<hhhh', 0, 0, *r) for r in expected_rear))
        self.assertEqual(len(actual), 8 * len(waveform))
        np.testing.assert_array_equal(waveform, saved)

    def test_float32_extremes_and_clipping(self):
        largest = np.finfo(np.float32).max
        values = np.array([[largest, -largest], [1., -1.],
                           [32767 / 32768, -32767 / 32768]], np.float32)
        actual = np.frombuffer(pack_bridge_pcm(values), '<i2').reshape(-1, 4)
        np.testing.assert_array_equal(actual[:, :2], 0)
        np.testing.assert_array_equal(actual[:, 2:], [[32767, -32768],
                                                       [32767, -32768], [32767, -32767]])

    def test_left_right_antiphase_and_noncontiguous(self):
        values = np.array([[.25, 0], [0, -.25], [.25, -.25]], np.float32)
        original = np.frombuffer(pack_bridge_pcm(values), '<i2').reshape(-1, 4)
        swapped = np.frombuffer(pack_bridge_pcm(values[:, ::-1]), '<i2').reshape(-1, 4)
        np.testing.assert_array_equal(original[:, 2:], [[8192, 0], [0, -8192], [8192, -8192]])
        np.testing.assert_array_equal(swapped[:, 2:], original[:, 2:][:, ::-1])

    def test_packing_has_no_state_or_partition_dependence(self):
        values = np.random.default_rng(210).uniform(-2, 2, (997, 2)).astype(np.float32)
        expected = pack_bridge_pcm(values)
        for cuts in ([1, 48, 241, 989], [240, 480, 720, 960]):
            self.assertEqual(expected, b''.join(pack_bridge_pcm(p) for p in np.split(values, cuts)))
        self.assertEqual(expected, pack_bridge_pcm(values))

    def test_invalid_waveforms_and_nonfinite_rejected(self):
        for data in (None, [], np.zeros((0, 2), np.float32), np.zeros((2, 1), np.float32),
                     np.zeros((2, 4), np.float32), np.zeros(2, np.float32),
                     np.zeros((2, 2), np.float64), np.zeros((2, 2), np.int16),
                     np.full((2, 2), np.nan, np.float32), np.full((2, 2), np.inf, np.float32)):
            with self.subTest(data=data), self.assertRaises(ValueError):
                pack_bridge_pcm(data)

    def test_packet_contract_rejects_wrong_metadata_or_speaker_pcm(self):
        packet = BridgePcmBlock(b'\0' * 8, 1)
        for kw in ({'frames': 0}, {'frames': True}, {'frames': 2}, {'rate': 3000},
                   {'rate': 48000.}, {'channels': 2}, {'sample_format': '>i2'},
                   {'data': bytearray(8)}, {'data': b'\0' * 7}, {'peak': float('nan')},
                   {'peak': -1}, {'peak': 1.01}, {'peak': True},
                   {'data': struct.pack('<hhhh', 1, 0, 0, 0)}):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                replace(packet, **kw)


class SharedPipelineTests(unittest.TestCase):
    @staticmethod
    def pcm(frames=997):
        return np.random.default_rng(212).integers(-32768, 32768, (frames, 2), dtype=np.int16)

    @staticmethod
    def state(pipeline):
        result = [pipeline.analysis._state.copy(), pipeline.waveform._state.copy()]
        if pipeline.processor is not None:
            result += [a.copy() for a in pipeline.processor.zi]
            result += [getattr(pipeline.processor, name).copy()
                       for name in ('bg', 'mean', 'dev', 'previous', 'gain')]
        return result

    def assertStateEqual(self, a, b):
        self.assertEqual(len(a), len(b))
        for left, right in zip(a, b):
            np.testing.assert_array_equal(left, right)

    def test_bridge_and_xinput_use_same_processing_class_and_real_objects(self):
        bridge, xinput = BridgePipeline(), HapticsPipeline()
        self.assertIs(type(bridge.processing), StudioPipeline)
        self.assertIs(type(xinput.processing), StudioPipeline)
        self.assertIs(xinput.processor, xinput.processing.processor)
        self.assertIs(xinput.analysis, xinput.processing.analysis)
        self.assertIs(xinput.waveform, xinput.processing.waveform)
        for name in ('processor', 'analysis', 'waveform'):
            self.assertIsNot(getattr(bridge.processing, name), getattr(xinput.processing, name))

    def test_same_packets_have_exact_shared_observations_and_packed_output(self):
        for controls in (Controls(), Controls(bypass=True), Controls(background=False),
                         Controls(strength=1, transient=False)):
            shared, bridge = StudioPipeline(controls), BridgePipeline(controls)
            for n in (1, 239, 240, 241, 480, 777, 960):
                pcm = self.pcm(n)
                saved = pcm.copy()
                expected = shared.process(pcm)
                packet = bridge.process(pcm)
                self.assertIsInstance(expected, WaveformBlock)
                self.assertEqual(packet.data, pack_bridge_pcm(expected.waveform))
                self.assertEqual((packet.frames, packet.rate, packet.channels, packet.sample_format),
                                 (n, 48000, 4, '<i2'))
                self.assertEqual(packet.peak, expected.peak)
                np.testing.assert_array_equal(pcm, saved)
                self.assertStateEqual(self.state(shared), self.state(bridge.processing))

    def test_pcm_and_rate_rejection_preserves_all_state(self):
        pipeline = BridgePipeline()
        pipeline.process(self.pcm())
        state = self.state(pipeline.processing)
        invalid = (None, [], np.zeros((0, 2), np.int16), np.zeros((3, 1), np.int16),
                   np.zeros((3, 4), np.int16), np.zeros(3, np.int16),
                   np.zeros((3, 2), np.float32), np.zeros((3, 2), np.uint16),
                   np.zeros((3, 2), dtype='>i2'))
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                pipeline.process(value)
            self.assertStateEqual(self.state(pipeline.processing), state)
        for rate in (True, 3000, 44100, 48000., '48000', None):
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                pipeline.process(self.pcm(), sample_rate=rate)
            self.assertStateEqual(self.state(pipeline.processing), state)

    def test_changed_invalid_snapshots_rejected_before_state_changes(self):
        pipeline = HapticsPipeline()
        pipeline.process(self.pcm())
        state, motor = self.state(pipeline.processing), pipeline.motors.memory.copy()
        controls, studio = pipeline.controls, pipeline.studio
        for name, value in (('controls', Controls(mode='pure')), ('controls', None),
                            ('studio', {}), ('studio', None)):
            setattr(pipeline, name, value)
            with self.assertRaises(ValueError):
                pipeline.process(self.pcm())
            pipeline.controls, pipeline.studio = controls, studio
            self.assertStateEqual(self.state(pipeline.processing), state)
            np.testing.assert_array_equal(pipeline.motors.memory, motor)
        broken = replace(studio)
        object.__setattr__(broken, 'aa_mode', 4)
        pipeline.studio = broken
        with self.assertRaises(ValueError):
            pipeline.process(self.pcm())
        self.assertStateEqual(self.state(pipeline.processing), state)

    def test_invalid_constructor_settings_do_not_create_runtime(self):
        with patch('studio_pipeline.StudioRuntime') as runtime:
            for kw in ({'controls': None}, {'controls': Controls(mode='pure')}, {'studio': {}}):
                with self.assertRaises(ValueError):
                    BridgePipeline(**kw)
            runtime.assert_not_called()

    def test_settings_replacement_mid_block_cannot_mix_stage_configs(self):
        import studio_pipeline
        pipeline, reference = StudioPipeline(), StudioPipeline()
        suppress = studio_pipeline.suppress_stereo_pcm

        def replace_during_suppression(*args, **kwargs):
            pipeline.controls = None
            pipeline.studio = None
            return suppress(*args, **kwargs)

        pcm = self.pcm()
        expected = reference.process(pcm)
        with patch('studio_pipeline.suppress_stereo_pcm', replace_during_suppression):
            actual = pipeline.process(pcm)
        np.testing.assert_array_equal(actual.waveform, expected.waveform)
        self.assertStateEqual(self.state(pipeline), self.state(reference))
        before = self.state(pipeline)
        with self.assertRaises(ValueError):
            pipeline.process(pcm)
        self.assertStateEqual(self.state(pipeline), before)

    def test_new_session_recreates_pc_analysis_waveform_and_motor_states(self):
        pcm = self.pcm()
        old_bridge, new_bridge = BridgePipeline(), BridgePipeline()
        first = old_bridge.process(pcm)
        old_bridge.process(pcm)
        self.assertEqual(new_bridge.process(pcm), first)
        self.assertIsNot(old_bridge.processing.processor, new_bridge.processing.processor)
        old_xinput = HapticsPipeline()
        expected = old_xinput.process(pcm)
        old_xinput.process(pcm)
        fresh_xinput = HapticsPipeline()
        np.testing.assert_array_equal(fresh_xinput.motors.memory, [0])
        self.assertEqual(fresh_xinput.process(pcm), expected)

    def test_bypass_partition_preserves_waveform_and_all_studio_state(self):
        pcm = self.pcm(1907)
        whole, split = StudioPipeline(Controls(bypass=True)), StudioPipeline(Controls(bypass=True))
        expected = whole.process(pcm)
        actual = [split.process(part) for part in np.split(pcm, [1, 48, 287, 288, 768])]
        np.testing.assert_array_equal(np.concatenate([b.waveform for b in actual]), expected.waveform)
        np.testing.assert_array_equal(np.concatenate([b.analysis.trace for b in actual]), expected.analysis.trace)
        self.assertStateEqual(self.state(split), self.state(whole))

    def test_silence_is_processed_pcm_and_can_contain_tail(self):
        pipeline = BridgePipeline(Controls(bypass=True))
        zero = np.zeros((480, 2), np.int16)
        self.assertEqual(pipeline.process(zero).data, b'\0' * 480 * 8)
        pipeline.process(np.full((4800, 2), 20000, np.int16))
        tail = pipeline.process(zero)
        self.assertEqual(tail.peak, 0.)
        self.assertNotEqual(tail.data, b'\0' * 480 * 8)
        with self.assertRaises(ValueError):
            pipeline.process(None)

    def test_processing_and_motor_memory_are_serialized_together(self):
        pipeline = HapticsPipeline(Controls(bypass=True))
        first_motor, release, second_attempt, second_analysis = [threading.Event() for _ in range(4)]
        calls = []
        errors = []
        analysis = pipeline.analysis.process
        motor = pipeline.motors.process

        def observe_analysis(*args, **kwargs):
            calls.append('analysis')
            if len(calls) > 1:
                second_analysis.set()
            return analysis(*args, **kwargs)

        def block_motor(waveform):
            if not first_motor.is_set():
                first_motor.set()
                if not release.wait(5):
                    raise RuntimeError('test release timeout')
            return motor(waveform)

        def process(second=False):
            try:
                if second:
                    second_attempt.set()
                pipeline.process(self.pcm(48))
            except Exception as exc:
                errors.append(exc)

        pipeline.analysis.process, pipeline.motors.process = observe_analysis, block_motor
        one, two = threading.Thread(target=process), threading.Thread(target=process, args=(True,))
        one.start()
        try:
            self.assertTrue(first_motor.wait(5))
            two.start()
            self.assertTrue(second_attempt.wait(5))
            self.assertFalse(second_analysis.wait(.05))
        finally:
            release.set()
            one.join(5)
            if two.ident is not None:
                two.join(5)
        self.assertFalse(one.is_alive() or two.is_alive())
        self.assertFalse(errors)
        self.assertTrue(second_analysis.is_set())


if __name__ == '__main__':
    unittest.main()
