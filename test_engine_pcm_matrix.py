"""xinputlight: real Engine routing against preserved PC fixtures, no devices."""
from collections import deque
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np
import audio
from core import Controls
from input_resampler import StreamingStereoResampler


def fixture(name, filename):
    path = Path(__file__).parent / 'tests/fixtures' / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class EnginePCMMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference_mix = fixture('matrix_mix', 'channel_mix_preoptimization.py')
        cls.reference_core = fixture('matrix_core', 'core_before_exact.py')
        cls.reference_audio = fixture('matrix_audio', 'audio_before_exact.py')
        cls.reference_audio.Processor = cls.reference_core.Processor

    def check_case(self, rate, channels, bypass, limiter):
        controls = Controls(bypass=bypass, center=True, rear=True, lfe=True,
                            limiter=limiter, strength=.73)
        # Continuous, channel-distinct input, isolated surround content, clipping,
        # and silence exercise state across 16 capture packets (not fresh per block).
        t = np.arange(480 * 16) / rate
        x = np.column_stack([
            np.rint(9000 * np.sin(2*np.pi*(73 + c*137)*t + c*.31))
            for c in range(channels)
        ]).astype('<i2')
        x[480:960, :2] = 0
        x[2400:2880] = 30000
        x[3840:4320] = -30000
        x[-480:] = 0
        packets = [part.tobytes() for part in np.split(x, 16)]

        # Stable upstream fixtures provide the mixer/filter oracle. The live
        # resampler intentionally fixes non-48k packet drift; 48k stays exact.
        mixer = self.reference_mix.ChannelMixer()
        processor = self.reference_audio.OutputProcessor()
        ns = audio.original_namespace()
        resampler = StreamingStereoResampler()
        before_filter, expected = [], []
        for packet in packets:
            mixed = mixer.process(packet, channels, rate, True, True, limiter, True)
            stereo = np.frombuffer(mixed, '<i2').reshape(-1, channels)[:, :2].copy().tobytes()
            resampled = resampler(stereo, rate, 48000)
            if rate == 48000:
                self.assertEqual(resampled, ns['resample_stereo'](stereo, rate, 48000))
            four = ns['map_stereo_to_4ch'](resampled, 'duplicate')
            before_filter.append(four)
            expected.append(processor.process(four, controls))

        pending = deque(packets)
        writes, opens, streams = [], [], []
        case = self
        rows = [
            dict(index=1, name='matrix input', hostApi=0, isLoopbackDevice=True,
                 defaultSampleRate=rate, maxInputChannels=channels, maxOutputChannels=0,
                 channel_mask={2: 3, 6: 0x3f, 8: 0x63f}[channels]),
            dict(index=2, name='matrix output', hostApi=0, isLoopbackDevice=False,
                 defaultSampleRate=48000, maxInputChannels=0, maxOutputChannels=4),
        ]

        class Stream:
            def __init__(self, is_input):
                self.is_input = is_input
                self.closed = False
            def get_read_available(self):
                return 480
            def read(self, n, **kwargs):
                case.assertTrue(self.is_input)
                case.assertEqual(n, 480)
                if not pending:
                    raise KeyboardInterrupt()  # Finite offline stream, no reconnect.
                return pending.popleft()
            def write(self, data, **kwargs):
                case.assertFalse(self.is_input)
                writes.append(data)
            def get_input_latency(self):
                return 0
            def get_output_latency(self):
                return 0
            def stop_stream(self):
                pass
            def close(self):
                self.closed = True

        class PA:
            def get_host_api_info_by_type(self, kind):
                return {'index': 0}
            def get_device_info_generator(self):
                return iter(rows)
            def get_device_info_by_index(self, index):
                return next(row for row in rows if row['index'] == index)
            def open(self, **kwargs):
                opens.append(kwargs)
                stream = Stream(bool(kwargs.get('input')))
                streams.append(stream)
                return stream
            def terminate(self):
                pass

        guard = Mock(connection='confirmed', error=None)
        guard.before_output.return_value = rows[1]
        guard.allow_output.return_value = True
        engine = audio.Engine('matrix input', 'matrix output', controls)
        with patch('audio.RuntimeGuard', return_value=guard), \
             patch('audio.bridge_conflict'), \
             patch('audio.devices', return_value=rows), \
             patch('audio.attach_endpoint_ids', side_effect=lambda value: value), \
             patch('audio.pa.PyAudio', PA), \
             patch.object(engine.output_processor, 'process',
                          wraps=engine.output_processor.process) as process:
            # Keep Engine._run, AST run, channel handling, resampling, mapping,
            # and current OutputProcessor/Processor real. Only hardware is fake.
            engine._run()

        self.assertEqual(engine.errors, 0, engine.status)
        self.assertEqual(engine.blocks, 16)
        self.assertFalse(pending)
        self.assertEqual(len(opens), 2)
        self.assertEqual((opens[0]['rate'], opens[0]['channels']), (rate, channels))
        self.assertEqual((opens[1]['rate'], opens[1]['channels']), (48000, 4))
        self.assertTrue(all(o['frames_per_buffer'] == 480 and o['format'] == audio.pa.paInt16
                            for o in opens))
        self.assertTrue(all(s.closed for s in streams))
        guard.before_input.assert_called_once_with(rows[0], channels, rate)
        guard.close.assert_called_once()
        self.assertEqual(process.call_count, 16)
        for i, (call, actual, reference) in enumerate(zip(process.call_args_list, writes, expected)):
            with self.subTest(packet=i):
                self.assertEqual(call.args, (before_filter[i], controls))
                self.assertEqual(actual, reference)
                pcm = np.frombuffer(actual, '<i2').reshape(-1, 4)
                np.testing.assert_array_equal(pcm[:, :2], pcm[:, 2:])
        self.assertEqual(len(writes), len(expected))
        self.assertTrue(any(any(packet) for packet in writes))
        if bypass:
            self.assertEqual(writes, before_filter)
            self.assertIsNone(engine.output_processor.processor)
        else:
            self.assertNotEqual(writes, before_filter)


def matrix_test(rate, channels, bypass, limiter):
    def test(self):
        self.check_case(rate, channels, bypass, limiter)
    return test


# Separate unittest cases make each of the 36 combinations visible in reports.
for _rate in (44100, 48000, 96000):
    for _channels in (2, 6, 8):
        for _bypass in (True, False):
            for _limiter in ('hard', 'soft'):
                _name = f'test_{_rate}_{_channels}ch_{"bypass" if _bypass else "filtered"}_{_limiter}'
                setattr(EnginePCMMatrixTests, _name,
                        matrix_test(_rate, _channels, _bypass, _limiter))


if __name__ == '__main__':
    unittest.main(verbosity=2)
