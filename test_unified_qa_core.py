"""Adversarial core QA: no real capture, HID, XInput DLL, or device output."""
from types import SimpleNamespace
import threading
import time
import unittest
from unittest.mock import Mock, patch

from unified_backends import DS5Backend
from xinput_engine import XInputEngine
from xinput_output import RumbleOutput, XInputError
from xinput_capture import CapturePacket


def eventually(predicate):
    until = time.monotonic() + 2
    while time.monotonic() < until:
        if predicate():
            return
        time.sleep(.002)
    raise AssertionError('fake worker did not reach expected state')


class UncertainBackend:
    """A transfer error gives no successful zero-delivery acknowledgement."""
    failing = False

    def __init__(self):
        self.calls = []

    def is_connected(self, slot):return True

    def set_state(self, slot, low, high):
        self.calls.append((slot, low, high))
        if low or high:
            self.failing = True
            raise XInputError(5, 'ambiguous write', slot)
        if self.failing:
            raise XInputError(5, 'zero unconfirmed', slot)


class CoreQATests(unittest.TestCase):
    def test_xinput_thread_start_failure_rolls_back_and_can_close(self):
        capture = Mock()
        engine = XInputEngine(capture_factory=capture)
        with patch.object(threading.Thread, 'start', side_effect=RuntimeError('thread unavailable')):
            with self.assertRaisesRegex(RuntimeError, 'thread unavailable'):
                engine.start(object(), object(), object(), SimpleNamespace(update_ms=5, stale_ms=50), 0)
        capture.assert_not_called()
        self.assertFalse(engine.snapshot().running)
        self.assertIn('thread unavailable', engine.snapshot().error)
        self.assertTrue(engine.close())
        self.assertTrue(engine.close())

    def test_ds5_readiness_tracks_current_streams_not_open_history(self):
        rows = [dict(index=1, name='input', hostApi=0, isLoopbackDevice=True,
                     maxInputChannels=2, maxOutputChannels=0, defaultSampleRate=48000),
                dict(index=2, name='output', hostApi=0, isLoopbackDevice=False,
                     maxInputChannels=0, maxOutputChannels=4, defaultSampleRate=48000)]
        observations = []
        class RawStream:
            def get_input_latency(self):return 0
            def get_output_latency(self):return 0
            def stop_stream(self):pass
            def close(self):pass
        class Host:
            def get_host_api_info_by_type(self, kind):return {'index': 0}
            def get_device_info_generator(self):return iter(rows)
            def get_device_info_by_index(self, index):return rows[index - 1]
            def open(self, **kwargs):return RawStream()
            def terminate(self):pass
        backend = DS5Backend({'input_name': 'input', 'output_name': 'output'})
        backend.engine.thread = SimpleNamespace(is_alive=lambda: True)
        def namespace(module):
            def run(args):
                host = module.PyAudio()
                def open_input():return host.open(input=True, input_device_index=1, channels=2, rate=48000)
                def open_output():return host.open(output=True, output_device_index=2, channels=4, rate=48000)
                input_stream, output_stream = open_input(), open_output()
                observations.append(('both', backend.snapshot().ready))
                input_stream.close()
                observations.append(('output_only', backend.snapshot().ready))
                output_stream.close()
                observations.append(('neither', backend.snapshot().ready))
                replacement = open_input()
                observations.append(('reconnected_input_only', backend.snapshot().ready))
                output_stream = open_output()
                observations.append(('reconnected_pair', backend.snapshot().ready))
                replacement.close(); output_stream.close(); host.terminate()
                return 0
            return dict(run=run, map_stereo_to_4ch=lambda data, mode: data,
                        find_default_loopback=lambda host: 1)
        guard = Mock(connection='confirmed', error=None, monitor=None)
        guard.before_output.return_value = rows[1]
        with patch('audio.RuntimeGuard', return_value=guard), patch('audio.bridge_conflict'), \
             patch('audio.devices', return_value=rows), patch('audio.attach_endpoint_ids', side_effect=lambda data: data), \
             patch('audio.pa.PyAudio', Host), patch('audio.original_namespace', namespace):
            backend.engine._worker()
        self.assertEqual(backend.engine.errors, 0)
        self.assertEqual(observations, [('both', True), ('output_only', False), ('neither', False),
                                        ('reconnected_input_only', False), ('reconnected_pair', True)])

    def test_failed_first_nonzero_and_failed_zero_keep_cleanup_unconfirmed(self):
        backend = UncertainBackend()
        output = RumbleOutput(backend, update_interval=.005, stale_timeout=.1)
        try:
            output.arm(0)
            output.submit(.5, .25)
            eventually(lambda: not output.snapshot().armed)
            output.close()
            self.assertFalse(XInputEngine._output_cleanup_confirmed(output.snapshot()))
            attempts = len(backend.calls)
            output.stop('explicit retry')
            self.assertGreater(len(backend.calls), attempts)
            self.assertFalse(XInputEngine._output_cleanup_confirmed(output.snapshot()))
            backend.failing = False
            output.stop('explicit successful retry')
            self.assertTrue(XInputEngine._output_cleanup_confirmed(output.snapshot()))
        finally:
            backend.failing = False
            output.stop()
            output.close()

    def test_real_output_failure_stays_owned_by_engine_until_zero_retry(self):
        class Capture:
            sent = False
            def open(self):pass
            def read(self):
                if self.sent:return None
                self.sent = True
                return CapturePacket(bytes(16), time.perf_counter(), 48000, 2)
            def close(self):pass
        backend = UncertainBackend()
        output = RumbleOutput(backend, update_interval=.005, stale_timeout=1.)
        pipeline = SimpleNamespace(process=lambda pcm: ((.5, .25), .5))
        engine = XInputEngine(capture_factory=lambda config: Capture(),
                              pipeline_factory=lambda *args: pipeline,
                              output_factory=lambda **kwargs: output)
        try:
            engine.start(object(), object(), object(), SimpleNamespace(update_ms=5, stale_ms=1000), 0)
            eventually(lambda: not engine.busy)
            self.assertIs(engine._pending_output, output)
            self.assertFalse(engine.close())
            self.assertIs(engine._pending_output, output)
            self.assertTrue(output.snapshot().zero_pending)
            backend.failing = False
            self.assertTrue(engine.close())
            self.assertIsNone(engine._pending_output)
            self.assertFalse(output.snapshot().zero_pending)
        finally:
            backend.failing = False
            engine.close()
            output.close()


if __name__ == '__main__':
    unittest.main()
