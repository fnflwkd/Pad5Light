"""Bridge worker/session tests with explicit offline transport and synthetic PCM."""
from dataclasses import replace
import threading
import time
import unittest
from unittest.mock import patch

from bridge_capture_engine import BridgeCaptureEngine
from bridge_output import BridgeDeviceAbsent, BridgeOutputAdapter
from bridge_pipeline import BridgePipeline
from core import Controls
from scripts.bridge_simulation import ManualClock, SimulatedBridgeTransport, SyntheticCapture, capture_device
from studio_pipeline import StudioSettings
from unified_bridge_backend import BridgeBackend, BRIDGE_UNAVAILABLE_REASON
from unified_session import SessionLease, UnifiedSession
from xinput_capture import CaptureConfig, CapturePacket


class BridgeBackendTests(unittest.TestCase):
    def setUp(self):
        self.clock = ManualClock()
        self.transport = SimulatedBridgeTransport()
        self.settings = dict(capture=CaptureConfig(expected_device=capture_device()),
                             controls=Controls(), studio=StudioSettings(), input_timeout=.25,
                             max_packet_frames=4800, poll_interval=.002)
        self.backends, self.captures, self.engines, self.pipeline_calls = [], [], [], []
        self.threads, self.timestamps, self.gates = [], [], []
        self.capture_hook = lambda capture: None
        self.prepare_hook = lambda: None
        self.pipeline_hook = lambda: None
        self.packet_factory = lambda i: None

    def tearDown(self):
        for event in self.gates:
            event.set()
        self.transport.failures.clear()
        self.transport.acks.clear()
        for capture in self.captures:
            capture.failures.clear()
        for backend in self.backends:
            backend.close()
            backend.close()

    def wait(self, predicate, seconds=5):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.002)
        self.fail('Timed out: ' + repr([b.snapshot() for b in self.backends]))

    def factory(self, **kwargs):
        test = self
        test.threads.append(('construct', threading.get_ident()))
        def capture(config):
            result = SyntheticCapture(config, packet_factory=lambda i: test.packet_factory(i))
            test.captures.append(result)
            test.capture_hook(result)
            return result
        class Pipeline:
            def __init__(self, controls, studio):
                self.actual = BridgePipeline(controls, studio)
            def process(self, pcm, *, sample_rate):
                test.pipeline_calls.append(threading.get_ident())
                test.pipeline_hook()
                return self.actual.process(pcm, sample_rate=sample_rate)
        class Output(BridgeOutputAdapter):
            def submit(self, token, block, *, captured_at=None):
                test.timestamps.append(captured_at)
                return super().submit(token, block, captured_at=captured_at)
        class Engine(BridgeCaptureEngine):
            def prepare(self, *args, **kwargs):
                test.threads.append(('prepare', threading.get_ident()))
                test.prepare_hook()
                return super().prepare(*args, **kwargs)
            def start(self, *args, **kwargs):
                test.threads.append(('start', threading.get_ident()))
                return super().start(*args, **kwargs)
            def step(self, *args, **kwargs):
                test.threads.append(('step', threading.get_ident()))
                return super().step(*args, **kwargs)
            def close(self):
                test.threads.append(('close', threading.get_ident()))
                return super().close()
        engine = Engine(self.transport, capture_factory=capture, pipeline_factory=Pipeline,
                        output_factory=Output, clock=self.clock, **kwargs)
        self.engines.append(engine)
        return engine

    def backend(self, **kwargs):
        value = BridgeBackend(self.settings, engine_factory=self.factory, close_timeout=.1, **kwargs)
        self.backends.append(value)
        return value

    def start(self, backend=None):
        backend = backend or self.backend()
        lease = SessionLease(len(self.backends))
        self.assertTrue(backend.start(lease))
        self.wait(lambda: backend.snapshot().ready or backend.snapshot().finished)
        return backend, lease

    def gate(self):
        entered, release = threading.Event(), threading.Event()
        self.gates.append(release)
        def block():
            entered.set()
            release.wait(5)
        return entered, release, block

    def test_default_is_blocked_without_constructing_engine_or_capture(self):
        backend = BridgeBackend({})
        self.backends.append(backend)
        with patch('bridge_capture_engine.BridgeCaptureEngine', side_effect=AssertionError('production simulation')):
            self.start(backend)
        state = backend.snapshot()
        self.assertFalse(state.ready)
        self.assertTrue(state.finished)
        self.assertEqual(state.error, BRIDGE_UNAVAILABLE_REASON)
        self.assertIsNone(backend.engine)
        self.assertTrue(backend.close())

    def test_construction_and_settings_restore_do_no_io(self):
        backend = self.backend()
        self.assertEqual(self.threads, [])
        self.assertEqual(self.transport.counts, {})
        self.assertFalse(backend.snapshot().ready)
        self.assertTrue(backend.close())

    def test_worker_ticks_without_input_and_all_operations_are_off_caller_thread(self):
        caller = threading.get_ident()
        backend, _ = self.start()
        self.wait(lambda: self.captures[-1].read_count >= 4)
        self.assertTrue(backend.snapshot().ready)
        self.assertEqual(self.pipeline_calls, [])
        self.clock.advance(.3)
        self.wait(lambda: backend.snapshot().finished)
        self.assertIn('expired', backend.snapshot().error)
        self.assertTrue(backend.close())
        self.assertEqual({name for name, tid in self.threads}, {'construct', 'prepare', 'start', 'step', 'close'})
        self.assertTrue(all(tid != caller for _, tid in self.threads))
        self.assertTrue(self.captures[-1].closed)
        self.assertIsNone(self.transport.owner)

    def test_original_qpc_and_single_pipeline_execution_are_preserved(self):
        timestamp = self.clock() - .1
        packet = CapturePacket(b'\x10\x00\x20\x00' * 480, timestamp, 48000, 2)
        self.packet_factory = lambda i: packet if i == 0 else None
        backend, _ = self.start()
        self.wait(lambda: self.transport.write_count == 1)
        self.assertEqual(self.timestamps, [timestamp])
        self.assertEqual(len(self.pipeline_calls), 1)
        self.assertNotEqual(self.pipeline_calls[0], threading.get_ident())
        self.assertEqual(self.engines[-1].snapshot().packets, 1)
        self.assertEqual(self.engines[-1].snapshot().queued_packets, 0)
        self.clock.advance(.16)
        self.wait(lambda: backend.snapshot().finished)
        self.assertIn('expired', backend.snapshot().error)
        self.assertEqual(self.transport.write_count, 1)

    def test_stop_before_start_and_same_backend_restart_never_reactivate(self):
        backend = self.backend()
        backend.request_stop()
        self.assertFalse(backend.start(SessionLease(1)))
        self.assertEqual(self.engines, [])
        second, lease = self.start()
        self.assertFalse(second.start(lease))
        self.assertTrue(second.close())
        self.assertFalse(second.start(SessionLease(2)))
        self.assertEqual(len(self.engines), 1)

    def test_cancelled_lease_prevents_start_and_hides_ready_immediately(self):
        backend = self.backend()
        lease = SessionLease(1)
        lease.invalidate()
        self.assertFalse(backend.start(lease))
        second, lease = self.start()
        lease.invalidate()
        self.assertFalse(second.snapshot().ready)
        self.wait(lambda: second.snapshot().finished)
        self.assertTrue(second.close())

    def test_stop_during_prepare_does_not_start_capture(self):
        entered, release, block = self.gate()
        self.prepare_hook = block
        backend = self.backend()
        lease = SessionLease(1)
        backend.start(lease)
        self.assertTrue(entered.wait(2))
        lease.invalidate()
        self.assertFalse(backend.close())
        release.set()
        self.wait(lambda: backend.snapshot().finished)
        self.assertTrue(backend.close())
        self.assertEqual(self.captures, [])
        self.assertEqual(self.transport.counts['open'], 0)

    def test_stop_during_capture_open_retains_worker_until_return(self):
        entered, release, block = self.gate()
        self.capture_hook = lambda capture: capture.hooks.update(open=block)
        backend = self.backend()
        backend.start(SessionLease(1))
        self.assertTrue(entered.wait(3))
        thread = backend._thread
        self.assertFalse(backend.close())
        self.assertIs(backend._thread, thread)
        self.assertFalse(backend.close())
        self.assertIs(backend._thread, thread)
        release.set()
        self.wait(lambda: backend.snapshot().finished)
        self.assertTrue(backend.close())
        self.assertTrue(self.captures[-1].closed)
        self.assertEqual(self.transport.counts['open'], 0)

    def test_late_capture_packet_after_cancel_cannot_run_dsp_or_write(self):
        entered, release, block = self.gate()
        def packet(index):
            block()
            return CapturePacket(b'\x10\x00\x20\x00' * 480, self.clock(), 48000, 2)
        self.packet_factory = packet
        backend = self.backend()
        backend.start(SessionLease(1))
        self.assertTrue(entered.wait(3))
        backend.request_stop()
        release.set()
        self.wait(lambda: backend.snapshot().finished)
        self.assertTrue(backend.close())
        self.assertEqual(self.pipeline_calls, [])
        self.assertEqual(self.transport.write_count, 0)

    def test_lease_only_cancel_during_read_blocks_returned_packet_before_coordinator_close(self):
        entered, release, block = self.gate()
        def packet(index):
            block()
            return CapturePacket(b'\x10\x00\x20\x00' * 480, self.clock(), 48000, 2)
        self.packet_factory = packet
        backend = self.backend()
        lease = SessionLease(1)
        backend.start(lease)
        self.assertTrue(entered.wait(3))
        lease.invalidate()
        release.set()
        self.wait(lambda: backend.snapshot().finished)
        # No explicit backend.request_stop/close before these checks: the lease
        # itself must invalidate the engine's in-flight boundaries synchronously.
        self.assertEqual(self.pipeline_calls, [])
        self.assertEqual(self.transport.write_count, 0)
        self.assertTrue(self.captures[-1].closed)
        self.assertIsNone(self.transport.owner)
        self.assertTrue(backend.close())

    def test_lease_only_cancel_during_dsp_blocks_late_output_before_coordinator_close(self):
        entered, release, block = self.gate()
        self.pipeline_hook = block
        self.packet_factory = lambda i: CapturePacket(b'\x10\x00\x20\x00' * 480, self.clock(), 48000, 2)
        backend = self.backend()
        lease = SessionLease(1)
        backend.start(lease)
        self.assertTrue(entered.wait(3))
        lease.invalidate()
        release.set()
        self.wait(lambda: backend.snapshot().finished)
        self.assertEqual(len(self.pipeline_calls), 1)  # Work accepted before stop.
        self.assertEqual(self.transport.write_count, 0)
        self.assertTrue(self.captures[-1].closed)
        self.assertIsNone(self.transport.owner)
        self.assertTrue(backend.close())

    def test_lease_only_cancel_during_prepare_prevents_late_start(self):
        entered, release, block = self.gate()
        self.prepare_hook = block
        backend = self.backend()
        lease = SessionLease(1)
        backend.start(lease)
        self.assertTrue(entered.wait(2))
        lease.invalidate()
        release.set()
        self.wait(lambda: backend.snapshot().finished)
        self.assertEqual(self.captures, [])
        self.assertEqual(self.transport.counts['open'], 0)
        self.assertEqual(lease.cancellation_errors, ())
        self.assertTrue(backend.close())

    def test_confirmed_cleanup_unregisters_bridge_latch(self):
        backend, lease = self.start()
        self.assertEqual(len(lease._cancel_callbacks), 1)
        self.assertTrue(backend.close())
        self.assertEqual(len(lease._cancel_callbacks), 0)

    def test_cleanup_failure_is_reported_once_before_explicit_worker_retry(self):
        backend, _ = self.start()
        self.transport.failures['discard'] = OSError('flush ACK missing')
        self.assertFalse(backend.close())
        engine = backend.engine
        self.assertTrue(engine.snapshot().cleanup_pending)
        self.assertIsNotNone(self.transport.owner)
        self.assertIn('flush ACK missing', backend.snapshot().error)
        self.transport.failures.clear()
        self.assertTrue(backend.close())
        self.assertIs(backend.engine, engine)
        self.assertFalse(engine.snapshot().cleanup_pending)
        self.assertIsNone(self.transport.owner)
        self.assertTrue(all(tid != threading.get_ident() for name, tid in self.threads if name == 'close'))

    def test_fault_cleanup_failure_is_not_hidden_by_automatic_retry(self):
        self.capture_hook = lambda capture: capture.failures.update(read=OSError('capture failed'), close=OSError('helper alive'))
        backend, _ = self.start()
        self.wait(lambda: backend.snapshot().finished)
        attempts = self.captures[-1].counts['close']
        self.assertEqual(attempts, 1)
        self.captures[-1].failures.clear()
        self.assertFalse(backend.close())
        self.assertEqual(self.captures[-1].counts['close'], attempts)
        self.assertTrue(backend.close())
        self.assertEqual(self.captures[-1].counts['close'], attempts + 1)

    def test_capture_start_failure_cleans_partial_owner_without_fallback(self):
        self.capture_hook = lambda capture: capture.failures.update(open=OSError('capture unavailable'))
        backend, _ = self.start()
        self.wait(lambda: backend.snapshot().finished)
        self.assertIn('capture unavailable', backend.snapshot().error)
        self.assertEqual(len(self.captures), 1)
        self.assertTrue(self.captures[0].closed)
        self.assertEqual(self.transport.counts['open'], 0)

    def test_absent_output_is_reported_before_capture_construction(self):
        self.transport.failures['observe'] = BridgeDeviceAbsent('bound Bridge absent')
        backend, _ = self.start()
        self.assertIn('bound Bridge absent', backend.snapshot().error)
        self.assertEqual(self.captures, [])
        self.assertEqual(self.transport.counts['acquire'], 0)

    def test_reconnect_and_mode_change_terminate_without_automatic_resume(self):
        for change in ({'generation': 2}, {'persona': 'XInput'}, {'endpoint_id': 'replacement'}):
            with self.subTest(change=change):
                self.transport = SimulatedBridgeTransport()
                backend, _ = self.start()
                binding = replace(self.transport.observation.binding, **change)
                self.transport.observation = replace(self.transport.observation, binding=binding)
                self.wait(lambda: backend.snapshot().finished)
                self.assertFalse(backend.snapshot().ready)
                self.assertTrue(backend.snapshot().error)
                self.assertTrue(backend.close())
                self.assertEqual(self.transport.counts['open'], 1)
                self.assertFalse(backend.start(SessionLease(20)))

    def test_feedback_is_rejected_before_capture_or_pipeline(self):
        self.settings['capture'] = CaptureConfig(expected_device=capture_device(
            endpoint_id=self.transport.observation.binding.endpoint_id))
        backend, _ = self.start()
        self.assertIn('own capture source', backend.snapshot().error)
        self.assertEqual(self.captures, [])
        self.assertEqual(self.pipeline_calls, [])
        self.assertEqual(self.transport.counts['open'], 0)

    def test_settings_dictionary_is_copied_before_worker_reads_it(self):
        backend = self.backend()
        self.settings['capture'].expected_device['endpoint_id'] = 'mutated'
        self.settings['input_timeout'] = .001
        self.start(backend)
        self.assertEqual(self.captures[-1].device['endpoint_id'], 'capture-endpoint')
        self.assertEqual(self.engines[-1].input_timeout, .25)

    def test_temporary_simulated_settings_restore_failure_keeps_owner(self):
        self.transport = SimulatedBridgeTransport(neutral=False)
        original = self.transport.settings
        self.settings['temporary_settings'] = True
        backend, _ = self.start()
        self.assertNotEqual(self.transport.settings, original)
        self.transport.acks['restore'] = False
        self.assertFalse(backend.close())
        self.assertIsNotNone(self.transport.owner)
        self.transport.acks.clear()
        self.assertTrue(backend.close())
        self.assertEqual(self.transport.settings, original)
        self.assertIsNone(self.transport.owner)

    def test_unified_stop_during_bridge_initialization_retains_single_owner(self):
        entered, release, block = self.gate()
        self.capture_hook = lambda capture: capture.hooks.update(open=block)
        backend = self.backend()
        session = UnifiedSession(factories={'ds5light': lambda settings: backend})
        self.assertTrue(session.start(self.settings))
        self.assertTrue(entered.wait(3))
        session.stop()
        self.wait(lambda: session.snapshot().cleanup_pending)
        self.assertEqual(session.snapshot().phase, 'cleanup_failed')
        self.assertFalse(session.start(self.settings))
        self.assertIs(session._owner, backend)
        release.set()
        self.wait(lambda: backend.snapshot().finished)
        self.assertTrue(session.close())
        self.assertIsNone(session._owner)


class SessionLeaseCancellationTests(unittest.TestCase):
    def test_late_registration_and_repeated_invalidation_latch_once(self):
        lease = SessionLease(1)
        calls = []
        lease.register_cancel_callback(lambda: calls.append('early'))
        lease.invalidate()
        lease.invalidate()
        lease.register_cancel_callback(lambda: calls.append('late'))
        lease.invalidate()
        self.assertEqual(calls, ['early', 'late'])

    def test_unregister_and_callback_failure_do_not_skip_other_latches(self):
        lease = SessionLease(1)
        calls = []
        token = lease.register_cancel_callback(lambda: calls.append('removed'))
        lease.unregister_cancel_callback(token)
        def fail():
            raise ValueError('broken latch')
        lease.register_cancel_callback(fail)
        lease.register_cancel_callback(lambda: calls.append('kept'))
        lease.invalidate()
        self.assertEqual(calls, ['kept'])
        self.assertEqual(lease.cancellation_errors, ('ValueError: broken latch',))

    def test_invalidation_does_not_wait_for_dispatch_or_hold_callback_registry_lock(self):
        lease = SessionLease(1)
        entered, release = threading.Event(), threading.Event()
        def dispatch():
            entered.set()
            release.wait(3)
        thread = threading.Thread(target=lambda: lease.dispatch(dispatch))
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            calls = []
            # Nested registration exercises callback execution outside registry lock.
            lease.register_cancel_callback(lambda: lease.register_cancel_callback(lambda: calls.append('nested')))
            lease.invalidate()
            self.assertEqual(calls, ['nested'])
            self.assertTrue(thread.is_alive())
        finally:
            release.set()
            thread.join(3)

    def test_concurrent_register_and_invalidate_do_not_lose_or_duplicate_latch(self):
        for _ in range(30):
            lease = SessionLease(1)
            barrier = threading.Barrier(2)
            calls = []
            thread = threading.Thread(target=lambda: (barrier.wait(), lease.register_cancel_callback(lambda: calls.append(1))))
            thread.start()
            barrier.wait()
            lease.invalidate()
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertEqual(calls, [1])


if __name__ == '__main__':
    unittest.main()
