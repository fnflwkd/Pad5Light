"""Independent rational-time oracle and actual Studio wrapper wiring."""
from fractions import Fraction
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from input_resampler import StreamingStereoResampler


def scalar_reference(pcm, source_rate, target_rate=48000):
    """One continuous signal evaluated with exact rational interpolation."""
    result = []
    for sample in range(((len(pcm) - 1) * target_rate) // source_rate + 1):
        index, remainder = divmod(sample * source_rate, target_rate)
        left, right = pcm[index], pcm[min(index + 1, len(pcm) - 1)]
        result.append([round(Fraction(int(a) * (target_rate - remainder) + int(b) * remainder,
                                      target_rate)) for a, b in zip(left, right)])
    return np.asarray(result, dtype='<i2').tobytes()


class StreamingResamplerTests(unittest.TestCase):
    def test_complete_signal_and_arbitrary_fragments_match_independent_rational_oracle(self):
        pcm = np.random.default_rng(651).integers(-32768, 32768, (997, 2), dtype=np.int16)
        for rate in (32000, 44100, 48000, 96000, 192000):
            with self.subTest(rate=rate):
                reference = scalar_reference(pcm, rate)
                whole, split = StreamingStereoResampler(), StreamingStereoResampler()
                self.assertEqual(whole(pcm.tobytes(), rate), reference)
                output = [];position = 0
                for size in (1, 17, 239, 480, 3, 257):
                    output.append(split(pcm[position:position + size].tobytes(), rate))
                    position += size
                self.assertEqual(b''.join(output), reference)
                self.assertEqual(split.input_frames, 997)
                self.assertEqual(split.output_frames, whole.output_frames)

    def test_44100_1000_packets_have_bounded_subframe_phase_not_accumulated_rounding(self):
        resampler = StreamingStereoResampler()
        counts = [len(resampler(bytes(480 * 4), 44100)) // 4 for _ in range(1000)]
        self.assertEqual(set(counts), {522, 523})
        self.assertEqual(sum(counts), ((480000 - 1) * 48000) // 44100 + 1)
        self.assertLess(abs(sum(counts) - 480000 * 48000 / 44100), 48000 / 44100)
        self.assertGreater(sum(counts), 522 * 1000)

    def test_boundary_frame_is_interpolated_once_without_packet_endpoint_stretch(self):
        pcm = np.column_stack((np.arange(12) * 1000, -np.arange(12) * 1000)).astype('<i2')
        resampler = StreamingStereoResampler()
        first = resampler(pcm[:4].tobytes(), 32000)
        second = resampler(pcm[4:8].tobytes(), 32000)
        self.assertTrue(resampler.used_previous_frame)
        third = resampler(pcm[8:].tobytes(), 32000)
        self.assertEqual(first + second + third, scalar_reference(pcm, 32000))

    def test_48khz_is_exact_identity_without_boundary_delay(self):
        pcm = np.array([[-32768, 32767], [-1, 1], [0, 0]], dtype='<i2').tobytes()
        resampler = StreamingStereoResampler()
        for _ in range(4):
            self.assertIs(resampler(pcm, 48000), pcm)
            self.assertFalse(resampler.used_previous_frame)
        self.assertEqual((resampler.input_frames, resampler.output_frames), (12, 12))

    def test_reset_drops_prior_tail_and_phase_even_at_same_rate(self):
        used = StreamingStereoResampler();used(bytes([0xff, 0x7f] * 4), 44100)
        used.reset()
        silent = bytes(480 * 4)
        self.assertEqual(used(silent, 44100), StreamingStereoResampler()(silent, 44100))
        self.assertFalse(used.used_previous_frame)
        self.assertEqual(used.input_frames, 480)

    def test_format_change_requires_reset_and_invalid_input_does_not_advance_state(self):
        resampler = StreamingStereoResampler();resampler(bytes(4), 44100)
        state = (resampler.input_frames, resampler.output_frames)
        for data, source, target in ((b'bad', 44100, 48000), (b'\0' * 4, True, 48000),
                                     (bytes(4), 0, 48000), (bytes(4), 96000, 48000),
                                     (bytes(4), 44100, 96000)):
            with self.subTest(source=source, target=target), self.assertRaises(ValueError):
                resampler(data, source, target)
            self.assertEqual((resampler.input_frames, resampler.output_frames), state)
        resampler.reset()
        self.assertEqual(resampler(bytes(480 * 4), 96000), bytes(240 * 4))

    def test_empty_or_insufficient_fragment_is_not_extrapolated_and_is_retained(self):
        pcm = np.array([[10, -10], [20, -20], [30, -30]], dtype='<i2')
        resampler = StreamingStereoResampler()
        first = resampler(pcm[:1].tobytes(), 96000)
        self.assertEqual(resampler(b'', 96000), b'')
        self.assertEqual(resampler(pcm[1:2].tobytes(), 96000), b'')
        last = resampler(pcm[2:].tobytes(), 96000)
        self.assertEqual(first + last, scalar_reference(pcm, 96000))

    def test_studio_actual_namespace_uses_owned_resampler_and_resets_on_capture_reopen(self):
        import audio
        from core import Controls
        row = dict(index=1, name='fake input', hostApi=0, isLoopbackDevice=True,
                   defaultSampleRate=44100, maxInputChannels=2, maxOutputChannels=0)
        client = Mock()
        client.get_host_api_info_by_type.return_value = {'index':0}
        client.get_device_info_generator.side_effect = lambda:iter([row])
        client.get_device_info_by_index.return_value = row
        client.open.side_effect = lambda **kw:Mock(get_input_latency=lambda:0.)
        guard = Mock(connection='confirmed', error=None)
        engine = audio.Engine(controls=Controls(bypass=True))
        observations = []
        data = np.arange(960, dtype='<i2').tobytes()

        def namespace(module):
            ns = dict(map_stereo_to_4ch=lambda data, mode:data, find_default_loopback=lambda host:1)
            def run(args):
                host = module.PyAudio()
                source = host.open(input=True, input_device_index=1, channels=2, rate=44100)
                active = ns['resample_stereo']
                observations.append(active is engine._input_resampler)
                first = active(data, 44100, 48000)
                active(data, 44100, 48000)
                source.close()
                source = host.open(input=True, input_device_index=1, channels=2, rate=44100)
                observations.extend([active.input_frames, active(data, 44100, 48000) == first])
                source.close();host.terminate()
                return 0
            ns['run'] = run
            return ns

        with patch('audio.RuntimeGuard', return_value=guard), patch('audio.bridge_conflict'), \
                patch('audio.devices', return_value=[]), patch('audio.pa.PyAudio', return_value=client), \
                patch('audio.attach_endpoint_ids', side_effect=lambda rows:rows), \
                patch('audio.original_namespace', side_effect=namespace):
            engine._run()
        self.assertEqual(engine.errors, 0, engine.status)
        self.assertEqual(observations, [True, 0, True])


if __name__ == '__main__':
    unittest.main()
