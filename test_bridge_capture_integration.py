"""Actual CaptureSession -> Bridge engine integration over fake capture I/O.

The existing channel mixer, shared streaming resampler and capture protections execute.
Only device enumeration/stream I/O/process identity are injected. No real
PyAudio endpoint, helper process, Studio device or controller is opened.
Run through the isolated Bridge QA runner before importing project modules.
"""
from collections import deque
from contextlib import ExitStack, contextmanager
import hashlib
import threading
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from input_resampler import StreamingStereoResampler
from bridge_capture_engine import BridgeCaptureEngine
from bridge_pipeline import BridgePipeline
from channel_mix import ChannelMixer
from core import Controls
from process_audio import ProcessCaptureStream
from scripts.bridge_simulation import ManualClock, SimulatedBridgeTransport, capture_device
from studio_pipeline import StudioSettings
from xinput_capture import CaptureConfig, CaptureSession


class PacketStream:
    """Finite synthetic stream for the real capture owner's 480-frame reads."""
    def __init__(self, raw, channels, *, timestamps=None):
        self.raw = deque(raw)
        self.channels = channels
        self.timestamps = deque(timestamps or [10.] * len(self.raw))
        self.read_count = self.close_count = 0
        self.available_override = None
        self.close_error = None

    @property
    def pending_time(self):
        return self.timestamps[0] if self.timestamps else 0.

    def get_read_available(self):
        return self.available_override if self.available_override is not None else len(self.raw) * 480

    def read(self, frames, exception_on_overflow=False):
        if frames != 480 or exception_on_overflow is not False:
            raise AssertionError('Capture packet contract changed')
        self.read_count += 1
        if self.timestamps:
            self.timestamps.popleft()
        return self.raw.popleft()

    def close(self):
        self.close_count += 1
        if self.close_error is not None:
            raise self.close_error


class ObservedCapture(CaptureSession):
    def __init__(self, config):
        super().__init__(config)
        self.packets = deque(maxlen=8)

    def read(self):
        result = super().read()
        if result is not None:
            self.packets.append(result)
        return result


class BridgeCaptureIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.clock = ManualClock()
        self.transport = SimulatedBridgeTransport(diagnostic_limit=8)
        self.captures = []
        self.identity = ('simulated-game.exe', 555)

    def engine(self, *, timeout=.2):
        def factory(config):
            capture = ObservedCapture(config)
            self.captures.append(capture)
            return capture
        engine = BridgeCaptureEngine(self.transport, input_timeout=timeout,
                                     max_packet_frames=1024, capture_factory=factory,
                                     clock=self.clock)
        self.addCleanup(engine.close)
        return engine

    @contextmanager
    def device_io(self, row, stream):
        client = MagicMock()
        client.get_host_api_info_by_type.return_value = {'index': 7}
        client.get_device_info_generator.side_effect = lambda: iter([dict(row)])
        client.get_default_wasapi_loopback.return_value = row
        client.open.return_value = stream
        with ExitStack() as stack:
            factory = stack.enter_context(patch('xinput_capture.pa.PyAudio', return_value=client))
            stack.enter_context(patch('xinput_capture.attach_endpoint_ids', side_effect=lambda rows: rows))
            stack.enter_context(patch('xinput_capture.time.perf_counter', self.clock))
            stack.enter_context(patch('audio.RuntimeGuard', side_effect=AssertionError('Studio device accessed')))
            yield client, factory

    @contextmanager
    def process_io(self, stream, *, supported=True, identity=None):
        with ExitStack() as stack:
            stack.enter_context(patch('xinput_capture.process_capture_supported', return_value=supported))
            identity_fn = identity if identity is not None else lambda pid: self.identity
            stack.enter_context(patch('xinput_capture.process_identity', side_effect=identity_fn))
            helper = stack.enter_context(patch('xinput_capture.ProcessCaptureStream', return_value=stream))
            device = stack.enter_context(patch('xinput_capture.pa.PyAudio', side_effect=AssertionError('Device fallback')))
            stack.enter_context(patch('xinput_capture.time.perf_counter', self.clock))
            stack.enter_context(patch('xinput_capture.time.monotonic', self.clock))
            yield helper, device

    @staticmethod
    def source_packets(channels, rate, count=3):
        random = np.random.default_rng(501 + channels + rate)
        return [random.integers(-32768, 32768, (480, channels), dtype=np.int16).tobytes()
                for _ in range(count)]

    @staticmethod
    def expected_pcm(raw, config, channels, rate, mixer, resampler=None):
        mixed = mixer.process(raw, channels, rate, config.rear, config.lfe,
                              config.limiter, center=config.center)
        samples = np.frombuffer(mixed, '<i2').reshape(-1, channels)
        stereo = samples[:, :2] if channels > 1 else np.repeat(samples, 2, axis=1)
        return (resampler or StreamingStereoResampler())(stereo.tobytes(), rate, 48000)

    def start(self, engine, config, controls=Controls(), studio=StudioSettings()):
        request = engine.prepare(config, controls, studio)
        self.assertIsNotNone(request)
        token = engine.start(request)
        self.assertIsNotNone(token, engine.snapshot())
        return token

    def test_actual_capture_mix_resampler_and_bridge_bytes_matrix(self):
        controls = Controls(rear=True, lfe=True, center=True, limiter='soft')
        studio = StudioSettings(native_level=35, cutoff=167, xover=197)
        for channels in (1, 2, 6, 8):
            for rate in (44100, 48000, 96000):
                with self.subTest(channels=channels, rate=rate):
                    self.transport = SimulatedBridgeTransport(diagnostic_limit=8)
                    row = capture_device(channels, rate)
                    config = CaptureConfig(device_index=4, expected_device=row,
                                           rear=True, lfe=True, center=True, limiter='soft')
                    raw = self.source_packets(channels, rate)
                    stream = PacketStream(raw, channels)
                    reference, mixer = BridgePipeline(controls, studio), ChannelMixer()
                    resampler, previous_timestamp = StreamingStereoResampler(), None
                    engine = self.engine()
                    expected_hash = hashlib.sha256()
                    with self.device_io(row, stream) as (client, factory):
                        request = engine.prepare(config, controls, studio)
                        factory.assert_not_called()
                        token = engine.start(request)
                        self.assertIsNotNone(token, engine.snapshot())
                        for index, source in enumerate(raw):
                            available = (len(raw) - index) * 480
                            timestamp = self.clock() - available / rate
                            expected_pcm = self.expected_pcm(source, config, channels, rate, mixer, resampler)
                            source_timestamp = timestamp
                            if resampler.used_previous_frame and previous_timestamp is not None:
                                timestamp = min(timestamp, previous_timestamp)
                            previous_timestamp = source_timestamp
                            expected = reference.process(np.frombuffer(expected_pcm, '<i2').reshape(-1, 2))
                            block = engine.step(token)
                            self.assertEqual(block, expected)
                            packet = self.captures[-1].packets[-1]
                            self.assertEqual(packet.pcm, expected_pcm)
                            self.assertEqual((packet.source_channels, packet.source_rate,
                                              packet.channels, packet.sample_rate),
                                             (channels, rate, 2, 48000))
                            self.assertAlmostEqual(packet.captured_at, timestamp)
                            expected_hash.update(expected.data)
                            self.clock.advance(480 / rate)
                        self.assertEqual(self.transport.payload_sha256, expected_hash.hexdigest())
                        self.assertEqual(self.transport.write_count, 3)
                        self.assertEqual(engine.snapshot().packets, 3)
                        self.assertTrue(engine.close())
                        self.assertEqual(stream.close_count, 1)
                        client.terminate.assert_called_once()
                        self.assertEqual(client.open.call_args.kwargs['frames_per_buffer'], 480)
                        self.assertNotIn('output', client.open.call_args.kwargs)

    def test_process_capture_routing_timestamp_and_no_device_fallback(self):
        for channels in (2, 6, 8):
            with self.subTest(channels=channels):
                self.transport = SimulatedBridgeTransport()
                raw = self.source_packets(channels, 48000)
                times = [self.clock() - .03, self.clock() - .03, self.clock() - .01]
                stream = PacketStream(raw, channels, timestamps=times)
                config = CaptureConfig(mode='process', process_pid=123, process_channels=channels,
                                       expected_process=self.identity, rear=True, lfe=True, center=True)
                controls = Controls(rear=True, lfe=True, center=True)
                reference, mixer = BridgePipeline(controls), ChannelMixer()
                engine = self.engine()
                with self.process_io(stream) as (helper, device):
                    token = self.start(engine, config, controls)
                    for index, source in enumerate(raw):
                        expected = self.expected_pcm(source, config, channels, 48000, mixer)
                        self.assertEqual(engine.step(token), reference.process(
                            np.frombuffer(expected, '<i2').reshape(-1, 2)))
                        self.assertEqual(self.captures[-1].packets[-1].captured_at, times[index])
                        self.clock.advance(.005)
                    self.assertTrue(engine.close())
                    helper.assert_called_once_with(123, channels)
                    device.assert_not_called()

    def test_real_helper_fifo_fragments_keep_original_timestamp_to_expiry(self):
        # Run the actual helper's queue/fragment reader without creating a child.
        stream = ProcessCaptureStream.__new__(ProcessCaptureStream)
        stream.channels, stream.error = 2, None
        stream.child = MagicMock()
        stream.child.poll.return_value = None
        stream.lock = threading.Lock()
        original_time = self.clock() - .01
        stream.queue = deque([(original_time, bytes(960 * 4))])
        stream.pending, stream.pending_time, stream.stale = bytearray(), 0., 0
        stream.close = MagicMock()
        config = CaptureConfig(mode='process', process_pid=123, process_channels=2,
                               expected_process=self.identity)
        engine = self.engine(timeout=.05)
        with self.process_io(stream):
            token = self.start(engine, config)
            self.assertIsNotNone(engine.step(token))
            self.clock.advance(.005)
            self.assertIsNotNone(engine.step(token))
            first, second = list(self.captures[-1].packets)
            self.assertEqual(first.captured_at, original_time)
            self.assertEqual(second.captured_at, original_time)
            self.assertEqual(len(stream.pending), 0)
            self.clock.advance(.04)
            self.assertIsNone(engine.step(token))
            self.assertFalse(engine.snapshot().running)
            self.assertEqual(self.transport.write_count, 2)
            self.assertFalse(self.transport.open)
            stream.close.assert_called_once()

    def test_queued_old_device_pcm_is_rejected_without_dsp_or_write(self):
        row = capture_device()
        stream = PacketStream([bytes(480 * 4)], 2)
        stream.available_override = 48000
        engine = self.engine()
        with self.device_io(row, stream):
            token = self.start(engine, CaptureConfig(expected_device=row))
            self.assertIsNone(engine.step(token))
            self.assertEqual(self.transport.write_count, 0)
            self.assertFalse(engine.snapshot().running)
            self.assertFalse(self.transport.open)

    def test_none_is_waiting_but_incomplete_pcm_is_terminal_capture_error(self):
        row = capture_device()
        stream = PacketStream([bytes(7)], 2)
        stream.available_override = 0
        engine = self.engine()
        with self.device_io(row, stream):
            token = self.start(engine, CaptureConfig(expected_device=row))
            self.assertIsNone(engine.step(token))
            self.assertTrue(engine.snapshot().running)
            self.assertEqual(engine.snapshot().audio, 'waiting')
            self.assertEqual(stream.read_count, 0)
            stream.available_override = 480
            self.assertIsNone(engine.step(token))
            self.assertFalse(engine.snapshot().running)
            self.assertEqual(engine.snapshot().audio, 'error')
            self.assertIn('incomplete PCM', engine.snapshot().error)
            self.assertEqual(self.transport.write_count, 0)
            self.assertFalse(self.transport.open)

    def test_actual_capture_rejects_endpoint_and_71_layout_changes(self):
        cases = [(capture_device(), capture_device(endpoint_id='changed-endpoint'))]
        cases += [(capture_device(8, **change), capture_device(8, **change))
                  for change in ({'mix_channels': 6}, {'channel_mask': 0xFF})]
        for expected, actual in cases:
            with self.subTest(expected=expected, actual=actual):
                self.transport = SimulatedBridgeTransport()
                stream = PacketStream([bytes(480 * actual['maxInputChannels'] * 2)], actual['maxInputChannels'])
                engine = self.engine()
                with self.device_io(actual, stream) as (client, _):
                    request = engine.prepare(CaptureConfig(expected_device=expected), Controls(), StudioSettings())
                    self.assertIsNone(engine.start(request))
                    self.assertFalse(engine.snapshot().running)
                    client.open.assert_not_called()
                    client.terminate.assert_called_once()
                    self.assertEqual(self.transport.write_count, 0)

    def test_missing_selected_device_does_not_use_default_loopback(self):
        row = capture_device()
        stream = PacketStream([bytes(480 * 4)], 2)
        engine = self.engine()
        with self.device_io(row, stream) as (client, _):
            request = engine.prepare(CaptureConfig(device_index=9, expected_device=row))
            self.assertIsNotNone(request)
            self.assertIsNone(engine.start(request))
            self.assertIn('absent or ambiguous', engine.snapshot().error)
            client.open.assert_not_called()
            client.terminate.assert_called_once()
            self.assertEqual(self.transport.write_count, 0)

    def test_known_bridge_feedback_endpoint_rejected_before_capture_open(self):
        row = capture_device(endpoint_id=self.transport.observation.binding.endpoint_id)
        stream = PacketStream([bytes(480 * 4)], 2)
        engine = self.engine()
        with self.device_io(row, stream) as (_, factory):
            self.assertIsNone(engine.prepare(CaptureConfig(expected_device=row)))
            self.assertIn('own capture source', engine.snapshot().error)
            factory.assert_not_called()
            self.assertEqual(self.transport.write_count, 0)
            self.assertEqual(self.transport.counts['open'], 0)

    def test_pid_changes_after_helper_start_close_helper_without_output(self):
        stream = PacketStream([bytes(480 * 6 * 2)], 6)
        identities = iter([self.identity, ('replacement-game.exe', 999)])
        config = CaptureConfig(mode='process', process_pid=123, expected_process=self.identity)
        engine = self.engine()
        with self.process_io(stream, identity=lambda pid: next(identities)) as (helper, device):
            request = engine.prepare(config)
            self.assertIsNone(engine.start(request))
            self.assertIn('identity changed', engine.snapshot().error)
            self.assertEqual(stream.close_count, 1)
            self.assertEqual(stream.read_count, 0)
            self.assertEqual(self.transport.counts['open'], 0)
            helper.assert_called_once_with(123, 6)
            device.assert_not_called()

    def test_process_os_identity_startup_and_periodic_failures_never_fallback(self):
        config = CaptureConfig(mode='process', process_pid=123, expected_process=self.identity)
        stream = PacketStream([bytes(480 * 6 * 2)], 6)
        for supported, identity in ((False, self.identity), (True, ('replacement-game', 999))):
            with self.subTest(supported=supported, identity=identity):
                self.transport = SimulatedBridgeTransport()
                engine = self.engine()
                with self.process_io(stream, supported=supported, identity=lambda pid: identity) as (helper, device):
                    request = engine.prepare(config, Controls(), StudioSettings())
                    self.assertIsNone(engine.start(request))
                    helper.assert_not_called()
                    device.assert_not_called()
                    self.assertEqual(self.transport.write_count, 0)
        self.transport = SimulatedBridgeTransport()
        engine = self.engine()
        with self.process_io(stream) as (_, device):
            token = self.start(engine, config)
            self.identity = None
            self.clock.advance(.01)
            self.captures[-1]._next_identity_check = 0
            self.assertIsNone(engine.step(token))
            self.assertIn('identity changed', engine.snapshot().error)
            self.assertEqual(stream.read_count, 0)
            self.assertFalse(self.transport.open)
            device.assert_not_called()

    def test_failed_real_capture_close_owner_is_retained_and_retried(self):
        row = capture_device()
        stream = PacketStream([bytes(480 * 4)], 2)
        engine = self.engine()
        with self.device_io(row, stream) as (client, _):
            token = self.start(engine, CaptureConfig(expected_device=row))
            self.assertIsNotNone(engine.step(token))
            stream.close_error = OSError('synthetic close busy')
            self.assertFalse(engine.close())
            self.assertTrue(engine.snapshot().capture_cleanup_pending)
            client.terminate.assert_not_called()
            self.assertFalse(self.transport.open)
            stream.close_error = None
            self.assertTrue(engine.close())
            self.assertFalse(engine.snapshot().cleanup_pending)
            client.terminate.assert_called_once()


if __name__ == '__main__':
    unittest.main()
