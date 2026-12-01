"""Mocked capture integration; no audio endpoints or controllers are opened."""
from collections import deque
import threading
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from audio import original_namespace
from channel_mix import ChannelMixer
from process_audio import ProcessCaptureStream
from input_resampler import StreamingStereoResampler
from xinput_capture import CaptureConfig, CaptureSession, list_loopback_devices
from xinput_output import RumbleOutput


def device(channels=2, rate=48000, **changes):
    result = dict(index=4, name='Speakers [Loopback]', maxInputChannels=channels,
                  defaultSampleRate=rate, hostApi=7, isLoopbackDevice=True,
                  endpoint_id='endpoint-a', channel_mask=0x63f if channels == 8 else 3,
                  mix_channels=channels, is_default=True)
    result.update(changes)
    return result


class CaptureTests(unittest.TestCase):
    def test_windows_19045_can_attempt_shared_helper_without_version_rejection(self):
        from xinput_capture import process_capture_supported
        with patch('xinput_capture.sys.platform', 'win32'), patch('xinput_capture.sys.getwindowsversion') as version:
            version.return_value.build = 19045
            self.assertTrue(process_capture_supported())
        with patch('xinput_capture.sys.platform', 'linux'):
            self.assertFalse(process_capture_supported())

    def setUp(self):
        self.client = MagicMock()
        self.stream = self.client.open.return_value
        self.stream.get_read_available.return_value = 480
        self.stream.read.return_value = bytes(480 * 4)
        self.factory = patch('xinput_capture.pa.PyAudio', return_value=self.client).start()
        self.rows = patch('xinput_capture._loopback_rows', return_value=[device()]).start()
        self.addCleanup(patch.stopall)

    def test_silence_is_nonblocking_and_no_output_or_studio_guard(self):
        with patch('audio.RuntimeGuard', side_effect=AssertionError('Studio accessed')):
            with CaptureSession() as capture:
                self.stream.get_read_available.return_value = 0
                self.assertIsNone(capture.read())
                self.stream.read.assert_not_called()
                self.assertEqual(capture.status, 'capturing')
        self.assertTrue(capture.closed)
        self.assertTrue(self.client.open.call_args.kwargs['input'])
        self.assertNotIn('output', self.client.open.call_args.kwargs)
        self.stream.close.assert_called_once()
        self.client.terminate.assert_called_once()

    def test_pcm_preserves_channel_route_and_uses_streaming_resampler(self):
        legacy_resample = original_namespace()['resample_stereo']
        for channels in (1, 2, 6, 8):
            for rate in (44100, 48000, 96000):
                with self.subTest(channels=channels, rate=rate):
                    row = device(channels, rate)
                    self.rows.return_value = [row]
                    raw = np.random.default_rng(channels + rate).integers(
                        -32000, 32000, (480, channels), dtype=np.int16).tobytes()
                    self.stream.read.return_value = raw
                    config = CaptureConfig(rear=True, lfe=True, center=True, limiter='soft')
                    with CaptureSession(config) as capture:
                        packet = capture.read()
                    mixed = ChannelMixer().process(raw, channels, rate, True, True, 'soft', center=True)
                    samples = np.frombuffer(mixed, '<i2').reshape(-1, channels)
                    stereo = samples[:, :2] if channels > 1 else np.repeat(samples, 2, axis=1)
                    self.assertEqual(packet.pcm, StreamingStereoResampler()(stereo.tobytes(), rate, 48000))
                    if rate == 48000:
                        self.assertEqual(packet.pcm, legacy_resample(stereo.tobytes(), rate, 48000))
                    self.assertEqual((packet.sample_rate, packet.channels), (48000, 2))
                    self.assertEqual((packet.source_rate, packet.source_channels), (rate, channels))

    def test_device_timestamp_accounts_for_queued_old_audio(self):
        self.stream.get_read_available.return_value = 4800
        with CaptureSession() as capture, patch('xinput_capture.time.perf_counter', return_value=100):
            self.assertAlmostEqual(capture.read().captured_at, 99.9)

    def test_44100_boundary_preserves_earlier_original_qpc_without_renewing_it(self):
        self.rows.return_value = [device(rate=44100)]
        qpc = [100.]
        capture = CaptureSession()
        with capture, patch('xinput_capture.time.perf_counter', side_effect=lambda:qpc[0]):
            first = capture.read()
            qpc[0] = 100.02
            second = capture.read()
            qpc[0] = 100.04
            third = capture.read()
            self.assertAlmostEqual(first.captured_at, 100. - 480 / 44100)
            self.assertEqual(second.captured_at, first.captured_at)
            self.assertAlmostEqual(third.captured_at, 100.02 - 480 / 44100)
            self.assertGreater(third.captured_at, first.captured_at)
        # Opening a new stream must drop both sample phase and its old QPC.
        with capture, patch('xinput_capture.time.perf_counter', return_value=101.):
            fresh = capture.read()
            self.assertEqual(fresh.pcm, first.pcm)
            self.assertAlmostEqual(fresh.captured_at, 101. - 480 / 44100)

    def test_selected_endpoint_change_rejected_and_client_cleaned(self):
        for changes in ({'endpoint_id': 'replacement'}, {'defaultSampleRate': 44100},
                        {'name': 'different'}, {'maxInputChannels': 6}, {'channel_mask': 63}):
            with self.subTest(changes=changes):
                self.client.reset_mock()
                with self.assertRaisesRegex(RuntimeError, 'endpoint or format changed'):
                    CaptureSession(CaptureConfig(expected_device=device(**changes))).open()
                self.client.open.assert_not_called()
                self.client.terminate.assert_called_once()

    def test_unverified_71_is_rejected(self):
        for changes in ({'endpoint_id': None}, {'mix_channels': 6}, {'channel_mask': 0xFF}):
            with self.subTest(changes=changes):
                self.rows.return_value = [device(8, **changes)]
                with self.assertRaisesRegex(RuntimeError, '7.1 layout'):
                    CaptureSession().open()
        self.client.open.assert_not_called()

    def test_missing_selection_never_changes_to_another_device(self):
        with self.assertRaisesRegex(RuntimeError, 'absent or ambiguous'):
            CaptureSession(CaptureConfig(device_index=9)).open()
        self.rows.return_value = [device(is_default=False)]
        with self.assertRaisesRegex(RuntimeError, 'absent or ambiguous'):
            CaptureSession().open()
        self.client.open.assert_not_called()

    def test_process_old_windows_fails_before_any_capture(self):
        with patch('xinput_capture.process_capture_supported', return_value=False), \
                patch('xinput_capture.ProcessCaptureStream') as factory:
            with self.assertRaisesRegex(RuntimeError, 'requires Windows'):
                CaptureSession(CaptureConfig(mode='process', process_pid=123)).open()
        factory.assert_not_called()
        self.factory.assert_not_called()

    def test_process_reuses_helper_and_timestamp_without_device_capture(self):
        stream = MagicMock(pending_time=55.0)
        stream.get_read_available.return_value = 480
        stream.read.return_value = bytes(480 * 6 * 2)
        identity = ('game.exe', 555)
        with patch('xinput_capture.process_capture_supported', return_value=True), \
                patch('xinput_capture.process_identity', return_value=identity), \
                patch('xinput_capture.ProcessCaptureStream', return_value=stream) as factory, \
                patch('xinput_capture.time.monotonic', return_value=200), \
                patch('xinput_capture.time.perf_counter', return_value=100):
            with CaptureSession(CaptureConfig(mode='process', process_pid=123,
                                             expected_process=identity)) as capture:
                packet = capture.read()
                self.assertEqual(packet.captured_at, 55)
                self.assertEqual(packet.pcm, bytes(480 * 4))
        factory.assert_called_once_with(123, 6)
        self.factory.assert_not_called()
        stream.close.assert_called_once()

    def test_process_startup_error_never_falls_back(self):
        with patch('xinput_capture.process_capture_supported', return_value=True), \
                patch('xinput_capture.process_identity', return_value=('game', 1)), \
                patch('xinput_capture.ProcessCaptureStream', side_effect=RuntimeError('helper failed')):
            with self.assertRaisesRegex(RuntimeError, 'helper failed'):
                CaptureSession(CaptureConfig(mode='process', process_pid=1)).open()
        self.factory.assert_not_called()

    def test_process_fragments_keep_helper_qpc_timestamp_across_clock_ticks(self):
        stream = MagicMock(pending_time=55.0)
        stream.get_read_available.return_value = 960
        stream.read.return_value = bytes(480 * 6 * 2)
        with patch('xinput_capture.process_capture_supported', return_value=True), \
                patch('xinput_capture.process_identity', return_value=('game', 1)), \
                patch('xinput_capture.ProcessCaptureStream', return_value=stream), \
                patch('xinput_capture.time.monotonic', return_value=200) as monotonic, \
                patch('xinput_capture.time.perf_counter', return_value=100) as counter:
            with CaptureSession(CaptureConfig(mode='process', process_pid=123)) as capture:
                first = capture.read()
                monotonic.return_value = 200.01
                counter.return_value = 100.0101
                second = capture.read()
        self.assertEqual(first.captured_at, 55)
        self.assertEqual(second.captured_at, first.captured_at)

    def test_helper_queue_fragments_remain_fresh_without_renewing_timestamp(self):
        # Use the real helper transport's FIFO/fragment handling, without
        # spawning a process. The output class is real; only its backend is fake.
        stream = ProcessCaptureStream.__new__(ProcessCaptureStream)
        stream.channels, stream.error = 2, None
        stream.child = MagicMock()
        stream.child.poll.return_value = None
        stream.lock = threading.Lock()
        stream.queue = deque([(100., bytes(960 * 4))])
        stream.pending, stream.pending_time, stream.stale = bytearray(), 0., 0
        stream.close = MagicMock()
        qpc = [100.001]
        backend = MagicMock()
        output = RumbleOutput(backend, clock=lambda: qpc[0], stale_timeout=.15)
        self.addCleanup(output.close)
        output.arm(0)
        with patch('xinput_capture.process_capture_supported', return_value=True), \
                patch('xinput_capture.process_identity', return_value=('game', 1)), \
                patch('xinput_capture.ProcessCaptureStream', return_value=stream), \
                patch('xinput_capture.time.monotonic', return_value=200.), \
                patch('xinput_capture.time.perf_counter', side_effect=lambda: qpc[0]):
            with CaptureSession(CaptureConfig(mode='process', process_pid=123, process_channels=2)) as capture:
                first = capture.read()
                self.assertEqual(first.captured_at, 100.)
                self.assertTrue(output.submit(.5, .25, captured_at=first.captured_at))
                qpc[0] = 100.006  # Still the same coarse monotonic tick.
                second = capture.read()
                self.assertEqual(second.captured_at, first.captured_at)
                self.assertEqual(len(stream.pending), 0)
                self.assertTrue(output.submit(.5, .25, captured_at=second.captured_at))
                stream.queue.append((100.010, bytes(480 * 4)))
                qpc[0] = 100.011
                third = capture.read()
                self.assertEqual(third.captured_at, 100.010)
                self.assertTrue(output.submit(.5, .25, captured_at=third.captured_at))
        qpc[0] = 100.161
        self.assertFalse(output.submit(.5, .25, captured_at=third.captured_at))
        self.assertFalse(output.snapshot().armed)
        self.assertEqual(output.snapshot().reason, 'stale input')
        self.assertEqual(backend.set_state.call_args.args, (0, 0, 0))

    def test_96khz_queue_fragments_keep_order_within_one_coarse_tick(self):
        self.rows.return_value = [device(rate=96000)]
        self.stream.get_read_available.side_effect = (960, 480, 960)
        qpc = [100.]
        output = RumbleOutput(MagicMock(), clock=lambda: qpc[0])
        self.addCleanup(output.close)
        output.arm(0)
        packets = []
        with CaptureSession() as capture, \
                patch('xinput_capture.time.monotonic', return_value=200.), \
                patch('xinput_capture.time.perf_counter', side_effect=lambda: qpc[0]):
            for now in (100., 100.001, 100.010):
                qpc[0] = now
                packet = capture.read()
                packets.append(packet)
                self.assertEqual(len(packet.pcm), 240 * 4)
                self.assertEqual((packet.source_rate, packet.sample_rate), (96000, 48000))
                self.assertTrue(output.submit(.5, .25, captured_at=packet.captured_at))
        times = [packet.captured_at for packet in packets]
        for actual, expected in zip(times, (99.990, 99.996, 100.)):
            self.assertAlmostEqual(actual, expected)
        self.assertEqual(times, sorted(times))

    def test_process_identity_race_after_helper_start_closes_helper(self):
        with patch('xinput_capture.process_capture_supported', return_value=True), \
                patch('xinput_capture.process_identity', side_effect=[('game', 1), ('game', 2)]), \
                patch('xinput_capture.ProcessCaptureStream') as factory:
            with self.assertRaisesRegex(RuntimeError, 'identity changed'):
                CaptureSession(CaptureConfig(mode='process', process_pid=1)).open()
        factory.return_value.close.assert_called_once()
        self.factory.assert_not_called()

    def test_process_identity_periodic_check_precedes_read(self):
        with patch('xinput_capture.process_capture_supported', return_value=True), \
                patch('xinput_capture.process_identity', side_effect=[('game', 1), ('game', 1), None]), \
                patch('xinput_capture.ProcessCaptureStream') as factory:
            with CaptureSession(CaptureConfig(mode='process', process_pid=1)) as capture:
                capture._next_identity_check = 0
                with self.assertRaisesRegex(RuntimeError, 'identity changed'):
                    capture.read()
        factory.return_value.get_read_available.assert_not_called()

    def test_invalid_pcm_sets_error_and_cannot_resume(self):
        self.stream.read.return_value = bytes(10)
        with CaptureSession() as capture:
            with self.assertRaisesRegex(RuntimeError, 'incomplete PCM'):
                capture.read()
            self.assertEqual(capture.status, 'error')
            with self.assertRaisesRegex(RuntimeError, 'stop and start again'):
                capture.read()
        self.assertTrue(capture.closed)

    def test_failed_cleanup_retains_owner_for_retry(self):
        self.stream.close.side_effect = [OSError('busy'), None]
        capture = CaptureSession().open()
        with self.assertRaisesRegex(OSError, 'busy'):
            capture.close()
        self.client.terminate.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, 'not open'):
            capture.read()
        with self.assertRaisesRegex(RuntimeError, 'already open'):
            capture.open()
        capture.close()
        self.assertTrue(capture.closed)
        self.client.terminate.assert_called_once()

    def test_enumeration_always_releases_client(self):
        self.assertEqual(list_loopback_devices(), [device()])
        self.client.terminate.assert_called_once()
        self.rows.side_effect = RuntimeError('enumeration failed')
        with self.assertRaisesRegex(RuntimeError, 'enumeration failed'):
            list_loopback_devices()
        self.assertEqual(self.client.terminate.call_count, 2)

    def test_enumeration_failed_terminate_retains_owner_for_barrier(self):
        import audio
        self.client.terminate.side_effect = [OSError('inventory busy'), None]
        with patch.object(audio, '_PENDING', set()):
            with self.assertRaisesRegex(OSError, 'inventory busy'):
                list_loopback_devices()
            self.assertTrue(audio.pending_cleanup())
            self.assertEqual(audio.recover_pending(), 1)
            self.assertFalse(audio.pending_cleanup())
        self.assertEqual(self.client.terminate.call_count, 2)

    def test_startup_failed_cleanup_is_reported_before_retry(self):
        self.client.open.side_effect = OSError('open failed')
        self.client.terminate.side_effect = [OSError('terminate failed'), None]
        capture = CaptureSession()
        with self.assertRaisesRegex(OSError, 'open failed'):
            capture.open()
        self.assertEqual(self.client.terminate.call_count, 1)
        with self.assertRaisesRegex(RuntimeError, 'startup cleanup incomplete.*terminate failed'):
            capture.close()
        self.assertIs(capture._client, self.client)
        self.assertEqual(self.client.terminate.call_count, 1)
        capture.close()
        self.assertIsNone(capture._client)
        self.assertEqual(self.client.terminate.call_count, 2)

    def test_bad_configs_are_rejected_without_hardware(self):
        for changes in ({'mode': 'auto'}, {'device_index': True}, {'process_channels': True},
                        {'mode': 'process'}, {'process_pid': 1}, {'rear': 1},
                        {'limiter': 'auto'}, {'mode': 'process', 'process_pid': -1},
                        {'mode': 'process', 'process_pid': 1, 'device_index': 3}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                CaptureConfig(**changes)
        self.factory.assert_not_called()


if __name__ == '__main__':
    unittest.main()
