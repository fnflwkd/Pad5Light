"""Coordinator tests: fake capture/DSP/backends, including real output safety."""
from collections import deque
from dataclasses import replace
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from xinput_capture import CapturePacket
from xinput_engine import XInputEngine
from xinput_output import RumbleOutput, XInputError, ERROR_DEVICE_NOT_CONNECTED


def eventually(condition):
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(.002)
    raise AssertionError('engine did not reach expected state')


def packet(**changes):
    original = CapturePacket(np.array([[32767, -32768], [0, 1024]], dtype='<i2').tobytes(),
                             time.perf_counter(), 48000, 2)
    return replace(original, **changes)


class FakeCapture:
    def __init__(self, events):
        self.events = events
        self.reads = deque()
        self.open_hook = lambda: None
        self.close_hook = lambda: None

    def open(self):
        self.events.append('capture.open')
        self.open_hook()

    def read(self):
        if not self.reads:
            return None
        item = self.reads.popleft()
        if isinstance(item, Exception):
            raise item
        return item() if callable(item) else item

    def close(self):
        self.events.append('capture.close')
        self.close_hook()


class FakePipeline:
    def __init__(self):
        self.received = []
        self.failure = None
        self.process_hook = lambda: None

    def process(self, pcm):
        self.received.append(pcm.copy())
        self.process_hook()
        if self.failure:
            raise self.failure
        return (.25, .75), .9


class FakeOutput:
    def __init__(self, events):
        self.events = events
        self.armed = False
        self.reason = 'stopped'
        self.error = None
        self.submissions = []
        self.last_input = None
        self.stale_timeout = .05
        self.close_error = None
        self.close_failure = None
        self.arm_hook = lambda: None
        self.closed = False
        self.low_frequency = 0
        self.high_frequency = 0
        self.zero_failure = False

    def arm(self, slot):
        self.events.append(('output.arm', slot))
        self.arm_hook()
        self.armed = True
        self.error = None
        self.closed = False
        self.low_frequency = self.high_frequency = 0
        self.last_input = None

    def submit(self, low, high, *, captured_at=None):
        if not self.armed:
            return False
        if time.perf_counter() - captured_at >= self.stale_timeout:
            self.stop('stale input')
            return False
        self.submissions.append((low, high, captured_at))
        self.low_frequency = round(low * 65535)
        self.high_frequency = round(high * 65535)
        self.last_input = captured_at
        return True

    def snapshot(self):
        if self.armed and self.last_input is not None and time.perf_counter() - self.last_input >= self.stale_timeout:
            self.stop('stale input')
        return SimpleNamespace(armed=self.armed, reason=self.reason, error=self.error,
                               low_frequency=self.low_frequency, high_frequency=self.high_frequency,
                               closed=self.closed)

    def stop(self, reason='stopped'):
        self.events.append(('output.stop', reason))
        self.armed = False
        self.reason = reason
        if self.zero_failure:
            self.error = 'zero command failed'
        else:
            self.low_frequency = self.high_frequency = 0

    def close(self):
        self.stop('closed')
        self.events.append('output.close')
        self.error = self.close_error or self.error
        if self.close_failure:
            raise self.close_failure
        self.closed = True


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.capture = FakeCapture(self.events)
        self.pipeline = FakePipeline()
        self.output = FakeOutput(self.events)
        self.factory_counts = {'capture': 0, 'pipeline': 0, 'output': 0}
        self.pipeline_hook = lambda: None
        self.output_hook = lambda: None

        def capture_factory(config):
            self.factory_counts['capture'] += 1
            return self.capture

        def pipeline_factory(*args):
            self.factory_counts['pipeline'] += 1
            self.pipeline_hook()
            return self.pipeline

        def output_factory(**kwargs):
            self.factory_counts['output'] += 1
            self.output.stale_timeout = kwargs['stale_timeout']
            self.output_hook()
            return self.output

        self.engine = XInputEngine(capture_factory=capture_factory,
                                  pipeline_factory=pipeline_factory,
                                  output_factory=output_factory)
        self.addCleanup(self.engine.close)
        self.motors = SimpleNamespace(update_ms=5, stale_ms=50)

    def start(self):
        self.engine.start(object(), object(), object(), self.motors, 2)

    def wait_done(self):
        eventually(lambda: not self.engine.busy)
        self.assertFalse(self.engine.snapshot().running)

    def assert_output_closed_first(self):
        self.assertLess(self.events.index('output.close'), self.events.index('capture.close'))
        self.assertFalse(self.output.armed)

    def test_packet_format_values_and_qpc_timestamp_reach_output(self):
        self.motors.stale_ms = 5000
        self.capture.reads.append(packet)
        # Capture, engine freshness and output share QPC seconds. The unrelated
        # monotonic epoch used by this test's timeout loop is deliberately real.
        with patch('xinput_engine.time.perf_counter', return_value=1_000_000.):
            self.start()
            eventually(lambda: self.engine.snapshot().packets == 1)
            state = self.engine.snapshot()
            self.assertEqual((state.low, state.high, state.peak), (.25, .75, .9))
            self.assertEqual(self.output.submissions[0][:2], (.25, .75))
            self.assertEqual(self.output.submissions[0][2], 1_000_000.)
            np.testing.assert_array_equal(self.pipeline.received[0], [[32767, -32768], [0, 1024]])
            self.assertEqual(self.pipeline.received[0].dtype, np.dtype('int16'))
            self.engine.stop()
            self.wait_done()
        self.assertEqual(self.engine.snapshot().error, '')
        self.assert_output_closed_first()

    def test_stalled_capture_after_packet_stops_and_does_not_restart(self):
        self.capture.reads.append(packet)
        self.start()
        self.wait_done()
        self.assertEqual(self.engine.snapshot().packets, 1)
        self.assertIn('stale input', self.engine.snapshot().error)
        self.assert_output_closed_first()
        counts = dict(self.factory_counts)
        time.sleep(.020)
        self.assertEqual(self.factory_counts, counts)
        self.assertEqual(sum(isinstance(event, tuple) and event[0] == 'output.arm' for event in self.events), 1)

    def test_invalid_age_stops_before_dsp_and_cleanup(self):
        for age in (.5, -.5, float('nan')):
            with self.subTest(age=age):
                self.capture.reads.append(lambda age=age: packet(captured_at=time.perf_counter() - age))
                self.start()
                self.wait_done()
                self.assertIn('오래되어', self.engine.snapshot().error)
                self.assertEqual(self.pipeline.received, [])
                self.assertEqual(self.output.submissions, [])
                self.assert_output_closed_first()

    def test_real_output_rejects_bad_timestamps_and_engine_finishes_with_zero(self):
        class Backend:
            def __init__(self):
                self.calls = []
                self.nonzero = threading.Event()

            def is_connected(self, slot):
                return True

            def set_state(self, slot, low, high):
                self.calls.append((slot, low, high))
                if low or high:
                    self.nonzero.set()

        for kind, stamp in (('stale', 99.), ('future', 100.021), ('reversed', 100.009)):
            with self.subTest(kind=kind):
                backend = Backend()
                qpc = 100.020
                self.output = RumbleOutput(backend, clock=lambda: qpc, update_interval=.005,
                                           stale_timeout=1.)
                self.motors.stale_ms = 1000
                with patch('xinput_engine.time.perf_counter', return_value=qpc):
                    try:
                        self.capture.reads.append(packet(captured_at=100.010))
                        self.start()
                        self.assertTrue(backend.nonzero.wait(1.), 'fresh input was not sent')
                        self.capture.reads.append(packet(captured_at=stamp))
                        self.wait_done()
                        self.assertEqual(self.engine.snapshot().packets, 1)
                        self.assertTrue(self.engine.snapshot().error)
                        self.assertFalse(self.output.snapshot().armed)
                        self.assertTrue(self.output.snapshot().closed)
                        self.assertEqual(backend.calls[-1], (2, 0, 0))
                        count = len(backend.calls)
                        self.assertFalse(self.output.submit(1., 1., captured_at=qpc))
                        self.assertEqual(len(backend.calls), count)
                        self.assertFalse(self.output._thread.is_alive())
                        self.assertIsNone(self.engine._pending_output)
                    finally:
                        self.engine.close()
                        self.output.close()

    def test_qpc_packet_reaches_default_real_output_and_stop_blocks_late_dsp(self):
        calls, outputs = [], []
        processing, release = threading.Event(), threading.Event()

        class Backend:
            def is_connected(self, slot):
                return True

            def set_state(self, slot, low, high):
                calls.append((slot, low, high))

        def create_output(**kwargs):
            output = RumbleOutput(Backend(), **kwargs)  # Real default QPC clock.
            outputs.append(output)
            return output

        engine = XInputEngine(capture_factory=lambda _: self.capture,
                              pipeline_factory=lambda *args: self.pipeline,
                              output_factory=create_output)
        motors = SimpleNamespace(update_ms=5, stale_ms=1000)
        self.capture.reads.append(packet)
        try:
            engine.start(None, None, None, motors, 0)
            eventually(lambda: any(low or high for _, low, high in calls))

            def slow_process():
                processing.set()
                if not release.wait(1.):
                    raise RuntimeError('test DSP release timed out')

            self.pipeline.process_hook = slow_process
            self.capture.reads.append(packet)
            self.assertTrue(processing.wait(1.))
            engine.stop()
            self.assertEqual(calls[-1], (0, 0, 0))
            stopped_at = len(calls)
            release.set()
            eventually(lambda: not engine.busy)
            self.assertEqual(engine.snapshot().error, '')
            self.assertTrue(all(low == high == 0 for _, low, high in calls[stopped_at:]))
            self.assertTrue(outputs[0].snapshot().closed)
        finally:
            release.set()
            engine.close()

    def test_invalid_pcm_format_stops_before_dsp(self):
        for changes in ({'sample_rate': 44100}, {'channels': 1}, {'pcm': b'\0'}, {'pcm': b''}):
            with self.subTest(changes=changes):
                self.capture.reads.append(lambda changes=changes: packet(**changes))
                self.start()
                self.wait_done()
                self.assertIn('PCM', self.engine.snapshot().error)
                self.assertEqual(self.pipeline.received, [])
                self.assertEqual(self.output.submissions, [])

    def test_cancel_during_capture_read_skips_late_packet_dsp(self):
        for cancel_kind in ('stop', 'lease'):
            with self.subTest(cancel_kind=cancel_kind):
                entered, release, cancellation = threading.Event(), threading.Event(), threading.Event()
                def delayed_read():
                    entered.set()
                    if not release.wait(2):
                        raise RuntimeError('test read release timed out')
                    return packet()
                self.capture.reads.append(delayed_read)
                try:
                    self.engine.start(None, None, None, self.motors, 2, cancellation=cancellation)
                    self.assertTrue(entered.wait(2))
                    if cancel_kind == 'stop':
                        self.engine.stop()
                    else:
                        cancellation.set()
                    release.set()
                    self.wait_done()
                    self.assertEqual(self.pipeline.received, [])
                    self.assertEqual(self.output.submissions, [])
                    self.assertEqual(self.engine.snapshot().error, '')
                finally:
                    release.set()
                    self.engine.close()

    def test_capture_error_stops_before_capture_cleanup(self):
        self.capture.reads.extend([packet, OSError('capture lost')])
        self.capture.close_hook = lambda: self.assertFalse(self.output.armed)
        self.start()
        self.wait_done()
        self.assertIn('capture lost', self.engine.snapshot().error)
        self.assertEqual(self.engine.snapshot().packets, 1)
        self.assert_output_closed_first()

    def test_pipeline_error_stops_before_capture_cleanup(self):
        self.capture.reads.append(packet)
        self.pipeline.failure = ValueError('DSP failed')
        self.start()
        self.wait_done()
        self.assertIn('DSP failed', self.engine.snapshot().error)
        self.assertEqual(self.output.submissions, [])
        self.assert_output_closed_first()

    def test_processing_overrun_rejected_by_output_timestamp(self):
        self.capture.reads.append(packet)
        self.pipeline.process_hook = lambda: time.sleep(.065)
        self.start()
        self.wait_done()
        self.assertIn('stale input', self.engine.snapshot().error)
        self.assertEqual(self.output.submissions, [])
        self.assertEqual(self.engine.snapshot().packets, 0)
        self.assert_output_closed_first()

    def test_stop_during_each_startup_stage_never_arms(self):
        for stage in ('pipeline', 'capture', 'output'):
            with self.subTest(stage=stage):
                entered, release = threading.Event(), threading.Event()

                def wait():
                    entered.set()
                    if not release.wait(1.):
                        raise RuntimeError('test release timeout')

                self.pipeline_hook = wait if stage == 'pipeline' else lambda: None
                self.capture.open_hook = wait if stage == 'capture' else lambda: None
                self.output_hook = wait if stage == 'output' else lambda: None
                self.start()
                try:
                    self.assertTrue(entered.wait(1.))
                    self.engine.stop()
                finally:
                    release.set()
                self.wait_done()
                self.assertFalse(any(isinstance(event, tuple) and event[0] == 'output.arm' for event in self.events))
                self.assertEqual(self.engine.snapshot().error, '')

    def test_stop_during_arm_prevents_any_submission(self):
        entered, release = threading.Event(), threading.Event()

        def arm_hook():
            entered.set()
            release.wait(1.)

        self.output.arm_hook = arm_hook
        self.capture.reads.append(packet)
        self.start()
        self.assertTrue(entered.wait(1.))
        stopper = threading.Thread(target=self.engine.stop)
        stopper.start()
        try:
            self.assertTrue(self.engine._cancel.wait(1.))
        finally:
            release.set()
            stopper.join(1.)
        self.wait_done()
        self.assertFalse(stopper.is_alive())
        self.assertEqual(self.output.submissions, [])
        self.assert_output_closed_first()

    def test_shutdown_error_status_is_not_hidden_by_normal_stop(self):
        self.output.close_error = 'zero command failed'
        self.start()
        eventually(lambda: self.output.armed)
        self.engine.stop()
        self.wait_done()
        self.assertIn('zero command failed', self.engine.snapshot().error)
        self.assertEqual(self.engine.snapshot().message, '오류로 정지됨')
        self.assert_output_closed_first()

    def test_cleanup_exceptions_do_not_skip_capture_cleanup(self):
        self.capture.reads.append(OSError('read failed'))
        self.output.close_failure = OSError('output close failed')

        def failed_capture_close():
            raise OSError('capture close failed')

        self.capture.close_hook = failed_capture_close
        self.start()
        self.wait_done()
        error = self.engine.snapshot().error
        for message in ('read failed', 'output close failed', 'capture close failed'):
            self.assertIn(message, error)
        self.assert_output_closed_first()

    def test_start_rejected_while_session_active(self):
        self.start()
        eventually(lambda: self.output.armed)
        with self.assertRaises(RuntimeError):
            self.start()
        self.assertEqual(self.factory_counts, {'pipeline': 1, 'capture': 1, 'output': 1})
        self.assertTrue(self.engine.close())

    def test_start_rejected_while_close_is_between_cancel_and_join(self):
        entered, release = threading.Event(), threading.Event()
        stop = self.engine.stop

        def paused_stop():
            stop()
            entered.set()
            release.wait(1.)

        self.engine.stop = paused_stop
        closer = threading.Thread(target=self.engine.close)
        closer.start()
        try:
            self.assertTrue(entered.wait(1.))
            with self.assertRaisesRegex(RuntimeError, '종료'):
                self.start()
            self.assertEqual(self.factory_counts['output'], 0)
        finally:
            stop()
            release.set()
            closer.join(1.)
            self.engine.stop = stop
        self.assertFalse(closer.is_alive())

    def test_confirmed_disconnect_allows_close_without_fabricating_zero(self):
        class Backend:
            connected = True

            def is_connected(self, slot):
                return self.connected

            def set_state(self, slot, low, high):
                if not self.connected:
                    raise XInputError(ERROR_DEVICE_NOT_CONNECTED, 'fake SetState', slot)

        backend = Backend()
        self.output = RumbleOutput(backend, update_interval=.005, stale_timeout=1.)
        self.motors.stale_ms = 1000
        self.capture.reads.append(packet)
        self.start()
        eventually(lambda: self.output.snapshot().low_frequency > 0)
        backend.connected = False
        self.wait_done()
        state = self.output.snapshot()
        self.assertTrue(state.closed)
        self.assertTrue(state.endpoint_absent)
        self.assertGreater(state.low_frequency, 0)
        self.assertIsNone(self.engine._pending_output)
        self.assertIn('1167', self.engine.snapshot().error)
        self.assertTrue(self.engine.close(timeout=0))

    def test_failed_capture_cleanup_retained_and_retried_before_new_capture(self):
        self.capture.reads.append(OSError('read failed'))

        def failed_close():
            raise OSError('helper still alive')

        self.capture.close_hook = failed_close
        self.start()
        self.wait_done()
        self.assertIs(self.engine._pending_capture, self.capture)
        self.assertEqual(self.factory_counts['capture'], 1)
        self.start()
        self.wait_done()
        self.assertIn('이전 캡처 정리', self.engine.snapshot().error)
        self.assertIs(self.engine._pending_capture, self.capture)
        self.assertEqual(self.factory_counts['capture'], 1)
        self.assertEqual(self.factory_counts['output'], 1)
        self.capture.close_hook = lambda: None
        self.start()
        eventually(lambda: self.factory_counts['capture'] == 2)
        self.assertIsNone(self.engine._pending_capture)
        self.engine.stop()
        self.wait_done()
        self.assertEqual(self.engine.snapshot().error, '')

    def test_failed_zero_owner_retained_and_new_start_blocked_until_retry(self):
        self.capture.reads.append(packet)
        self.start()
        eventually(lambda: len(self.output.submissions) == 1)
        self.output.zero_failure = True
        self.engine.stop()
        self.wait_done()
        self.assertIs(self.engine._pending_output, self.output)
        self.assertTrue(self.output.closed)
        self.assertGreater(self.output.low_frequency, 0)
        self.assertFalse(self.engine.close(timeout=0))
        self.start()
        self.wait_done()
        self.assertIn('이전 출력 정리', self.engine.snapshot().error)
        self.assertEqual(self.factory_counts['capture'], 1)
        self.assertEqual(self.factory_counts['output'], 1)
        self.output.zero_failure = False
        self.assertTrue(self.engine.close(timeout=0))
        self.assertIsNone(self.engine._pending_output)
        self.assertEqual((self.output.low_frequency, self.output.high_frequency), (0, 0))
        # The old error remains diagnostic text, but successful zero is enough.
        self.assertEqual(self.output.error, 'zero command failed')

    def test_close_exception_keeps_owner_even_if_strengths_are_zero(self):
        self.output.close_failure = OSError('close not confirmed')
        self.capture.reads.append(OSError('capture failed'))
        self.start()
        self.wait_done()
        self.assertIs(self.engine._pending_output, self.output)
        self.assertEqual((self.output.low_frequency, self.output.high_frequency), (0, 0))
        self.assertFalse(self.engine.close(timeout=0))
        self.output.close_failure = None
        self.assertTrue(self.engine.close(timeout=0))
        self.assertIsNone(self.engine._pending_output)

    def test_prior_error_text_with_successful_zero_does_not_block_new_start(self):
        self.output.close_error = 'previous output error'
        self.capture.reads.append(OSError('capture failed'))
        self.start()
        self.wait_done()
        self.assertIsNone(self.engine._pending_output)
        self.assertTrue(self.engine.close(timeout=0))
        self.output.close_error = None
        self.start()
        eventually(lambda: self.output.armed)
        self.assertEqual(self.factory_counts['output'], 2)
        self.assertTrue(self.engine.close())

    def test_close_retries_both_owners_output_first_and_reports_unresolved(self):
        self.capture.reads.append(packet)

        def failed_capture_close():
            raise OSError('capture still alive')

        self.capture.close_hook = failed_capture_close
        self.start()
        eventually(lambda: len(self.output.submissions) == 1)
        self.output.zero_failure = True
        self.engine.stop()
        self.wait_done()
        mark = len(self.events)
        self.assertFalse(self.engine.close(timeout=0))
        retry_events = self.events[mark:]
        self.assertLess(retry_events.index('output.close'), retry_events.index('capture.close'))
        self.assertIs(self.engine._pending_output, self.output)
        self.assertIs(self.engine._pending_capture, self.capture)
        self.assertIn('이전 출력 정리', self.engine.snapshot().error)
        self.assertIn('이전 캡처 정리', self.engine.snapshot().error)
        self.output.zero_failure = False
        self.capture.close_hook = lambda: None
        self.assertTrue(self.engine.close(timeout=0))
        self.assertIsNone(self.engine._pending_capture)
        self.assertIsNone(self.engine._pending_output)


if __name__ == '__main__':
    unittest.main()
