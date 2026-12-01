"""Adversarial worker recovery at the unified ownership boundary; no device I/O."""
from dataclasses import replace
import threading
import time
import unittest
from unittest.mock import patch

from bridge_capture_engine import BridgeCaptureStatus
from unified_bridge_backend import BridgeBackend
from unified_session import SessionLease, UnifiedSession
from unified_backends import DS5Backend, XInputBackend


def wait_for(predicate):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.002)
    raise AssertionError('Worker did not reach expected state')


class RetainedEngine:
    """Models an owned capture/transport whose first cleanup ACK is missing."""
    def __init__(self, **_kwargs):
        self.state = BridgeCaptureStatus()
        self.closed_on = []
        self.fail_close = True

    def prepare(self, *_args):return object()
    def start(self, _request, **_kwargs):
        self.state = replace(self.state, running=True, phase='running', cleanup_pending=True)
        return object()
    def step(self, _token):
        # Running ownership itself is not a failed-cleanup state.
        self.state = replace(self.state, cleanup_pending=False)
    def request_stop(self):self.state = replace(self.state, running=False)
    def snapshot(self):return self.state
    def close(self):
        self.closed_on.append(threading.get_ident())
        self.state = replace(self.state, running=False,
                             phase='cleanup_failed' if self.fail_close else 'stopped',
                             cleanup_pending=self.fail_close,
                             error='missing flush ACK' if self.fail_close else '')
        return not self.fail_close


class CleanupWorkerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.engine = RetainedEngine()
        self.backend = BridgeBackend(
            dict(capture=None, controls=None, studio=None, input_timeout=.25,
                 max_packet_frames=4800, poll_interval=.002),
            engine_factory=lambda **_kwargs:self.engine, close_timeout=.2)
        self.session = None

    def tearDown(self):
        self.engine.fail_close = False
        if self.session:
            self.session.close()
            self.session.close()
        else:
            self.backend.close()
            self.backend.close()

    def test_retry_thread_start_failure_keeps_debt_and_allows_later_retry(self):
        self.backend.start(SessionLease(1))
        wait_for(lambda:self.backend.snapshot().ready)
        self.assertFalse(self.backend.close())
        original = self.backend.engine
        self.engine.fail_close = False
        with patch('unified_bridge_backend.threading.Thread.start', side_effect=RuntimeError('thread capacity')):
            self.assertFalse(self.backend.close())
        self.assertIs(self.backend.engine, original)
        self.assertIn('thread capacity', self.backend.snapshot().error)
        self.assertIn('missing flush ACK', self.backend.snapshot().error)
        self.assertTrue(self.backend.close())
        self.assertNotIn(threading.get_ident(), self.engine.closed_on)
        self.assertFalse(self.engine.snapshot().cleanup_pending)

    def test_coordinator_retries_same_owner_after_cleanup_worker_cannot_start(self):
        self.session = UnifiedSession({'ds5bridgelight':lambda _settings:self.backend}, selected='ds5bridgelight')
        self.session.start({})
        wait_for(lambda:self.session.snapshot().active == 'ds5bridgelight')
        self.session.stop()
        wait_for(lambda:self.session.snapshot().phase == 'cleanup_failed')
        self.engine.fail_close = False
        original_start = threading.Thread.start
        def start(thread):
            if thread.name == 'bridge-cleanup':
                raise RuntimeError('retry worker unavailable')
            return original_start(thread)
        with patch('unified_bridge_backend.threading.Thread.start', start):
            self.session.stop()
            wait_for(lambda:self.session.snapshot().phase == 'cleanup_failed')
        self.assertIs(self.session._owner, self.backend)
        self.assertEqual(self.session.snapshot().owner_mode, 'ds5bridgelight')
        self.assertFalse(self.session.start({}))
        self.session.stop()
        wait_for(lambda:self.session.snapshot().owner_mode is None)
        self.assertEqual(self.session.snapshot().phase, 'error')
        self.assertFalse(self.engine.snapshot().cleanup_pending)


class ExistingBackendFailureReportingTests(unittest.TestCase):
    def test_studio_same_attempt_resource_release_does_not_erase_failed_close(self):
        from audio import Engine
        engine=Engine();engine._run=lambda:None
        class Stream:
            def stop_stream(self):pass
            def close(self):raise OSError('Synthetic initial close failed')
        stream=Stream()
        class Host:
            def terminate(self):
                # Mirrors the existing host's second cleanup during the same
                # cleanup_resources call, after a stream failure was recorded.
                engine._owned_streams.remove(stream)
                engine._owned_pa.remove(self)
        engine._owned_streams.append(stream);engine._owned_pa.append(Host())
        backend=DS5Backend({},engine_factory=lambda **_kwargs:engine)
        try:
            backend.start(SessionLease(1));wait_for(engine.finished.is_set)
            self.assertFalse(engine.cleanup_pending)
            self.assertIn('initial close failed',engine.cleanup_error)
            self.assertFalse(backend.close())
            self.assertIn('initial close failed',backend.snapshot().error)
            self.assertTrue(backend.close())
        finally:backend.close()

    def test_bridge_only_waits_for_input_when_step_produces_no_packet(self):
        class Engine(RetainedEngine):
            steps=0
            def step(self,_token):
                self.steps+=1
                self.state=replace(self.state,cleanup_pending=False)
                return object() if self.steps<4 else None
        engine=Engine();engine.fail_close=False
        backend=BridgeBackend(dict(capture=None,controls=None,studio=None,input_timeout=.25,
            max_packet_frames=4800,poll_interval=.002),engine_factory=lambda **_kwargs:engine)
        waits=[]
        def idle_wait(_timeout):
            waits.append(engine.steps)
            backend.request_stop()
            return True
        backend._cancelled.wait=idle_wait
        try:
            self.assertTrue(backend.start(SessionLease(1)))
            wait_for(lambda:backend.snapshot().finished)
            self.assertEqual(waits,[4])
            self.assertTrue(backend.close())
        finally:backend.close()

    def test_studio_worker_cleanup_failure_is_reported_before_same_owner_retry(self):
        from audio import Engine
        engine=Engine()
        engine._run=lambda:None
        class Stream:
            calls=0
            def stop_stream(self):pass
            def close(self):
                self.calls+=1
                if self.calls==1:raise OSError('Synthetic Studio close failed once')
                engine._owned_streams.remove(self)
        stream=Stream();engine._owned_streams.append(stream)
        backend=DS5Backend({},engine_factory=lambda **_kwargs:engine)
        try:
            backend.start(SessionLease(1))
            wait_for(engine.finished.is_set)
            self.assertEqual(stream.calls,1)
            self.assertFalse(backend.close())
            self.assertEqual(stream.calls,1)
            self.assertTrue(engine.cleanup_pending)
            self.assertTrue(backend.close())
            self.assertEqual(stream.calls,2)
            self.assertFalse(engine.cleanup_pending)
        finally:backend.close()

    def test_xinput_worker_cleanup_failure_is_reported_before_same_owner_retry(self):
        from xinput_engine import XInputEngine
        class Capture:
            calls=0
            def open(self):raise OSError('Synthetic capture initialization failed')
            def close(self):
                self.calls+=1
                if self.calls==1:raise OSError('Synthetic capture close failed once')
        capture=Capture()
        engine=XInputEngine(capture_factory=lambda _cfg:capture,pipeline_factory=lambda *_args:object())
        settings=dict(capture=None,controls=None,studio=None,motors=None,slot=0)
        backend=XInputBackend(settings,engine_factory=lambda:engine)
        try:
            backend.start(SessionLease(1))
            wait_for(lambda:not engine.busy)
            self.assertEqual(capture.calls,1)
            self.assertFalse(backend.close())
            self.assertEqual(capture.calls,1)
            self.assertIs(engine._pending_capture,capture)
            self.assertTrue(backend.close())
            self.assertEqual(capture.calls,2)
            self.assertIsNone(engine._pending_capture)
        finally:backend.close()


if __name__ == '__main__':unittest.main()
