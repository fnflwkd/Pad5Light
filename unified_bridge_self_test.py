"""Explicit --self-test Bridge path; never a product backend or live transport."""
from dataclasses import asdict
import threading
import time
from unittest.mock import patch


def synthetic_bridge_self_test():
    """Exercise the packaged real engine/DLL with injected offline-only I/O.

    The parent self-test runner must isolate APPDATA/LOCALAPPDATA before import.
    This is connection/lifecycle evidence, not another independent DSP oracle.
    """
    from bridge_capture_engine import BridgeCaptureEngine
    from bridge_output import BridgeOutputAdapter
    from bridge_pipeline import BridgePipeline
    from core import Controls
    from scripts.bridge_simulation import ManualClock, SimulatedBridgeTransport, SyntheticCapture, capture_device
    from studio_pipeline import StudioSettings
    from unified_bridge_backend import BridgeBackend, BRIDGE_UNAVAILABLE_REASON
    from unified_session import SessionLease
    from xinput_capture import CaptureConfig, CapturePacket

    def require(condition, detail):
        if not condition:
            raise AssertionError(detail)

    def wait(predicate):
        deadline = time.perf_counter() + 8
        while time.perf_counter() < deadline:
            if predicate():
                return
            time.sleep(.002)
        raise AssertionError('Bridge synthetic worker timed out')

    result = dict(passed=False, actual_capture=False, actual_transport=False,
                  physical_controller_validation=False)
    clock = ManualClock()
    transport = SimulatedBridgeTransport()
    captures, engines, pipelines, submitted_times = [], [], [], []
    thread_ids = set()
    captured_at = clock() - .1
    settings = dict(capture=CaptureConfig(expected_device=capture_device()), controls=Controls(),
                    studio=StudioSettings(), input_timeout=.25, max_packet_frames=4800, poll_interval=.002)
    def capture_factory(config):
        capture = SyntheticCapture(config, packet_factory=lambda i: CapturePacket(
            b'\x10\x00\x20\x00' * 480, captured_at, 48000, 2) if i == 0 else None)
        for name in ('open', 'read', 'close'):
            capture.hooks[name] = lambda: thread_ids.add(threading.get_ident())
        captures.append(capture)
        return capture
    class Pipeline:
        def __init__(self, controls, studio):
            self.actual = BridgePipeline(controls, studio)
            self.calls = 0
            pipelines.append(self)
        def process(self, pcm, *, sample_rate):
            thread_ids.add(threading.get_ident())
            self.calls += 1
            return self.actual.process(pcm, sample_rate=sample_rate)
    class Output(BridgeOutputAdapter):
        def submit(self, token, block, *, captured_at=None):
            submitted_times.append(captured_at)
            return super().submit(token, block, captured_at=captured_at)
    def engine_factory(**kwargs):
        thread_ids.add(threading.get_ident())
        engine = BridgeCaptureEngine(transport, capture_factory=capture_factory,
                                     pipeline_factory=Pipeline, output_factory=Output, clock=clock, **kwargs)
        engines.append(engine)
        return engine

    backend = BridgeBackend(settings, engine_factory=engine_factory)
    blocked = BridgeBackend({})
    cancelled_backend = None
    cleanup_backend = None
    cancel_release = threading.Event()
    try:
        require(not engines and not transport.counts, 'Construction unexpectedly performed I/O')
        require(backend.start(SessionLease(1)), 'Synthetic start rejected')
        wait(lambda: backend.snapshot().ready or backend.snapshot().finished)
        require(backend.snapshot().ready, asdict(backend.snapshot()))
        wait(lambda: captures[0].read_count >= 4)
        require(submitted_times == [captured_at], 'Original QPC capture timestamp changed')
        require(pipelines[0].calls == 1 and transport.write_count == 1, 'DSP repeated or duplicate output')
        require(engines[0].snapshot().queued_packets == 0, 'Unexpected Bridge PCM queue')
        token = engines[0]._owner.token
        result.update(original_qpc_preserved=True, single_dsp_pass=True, no_input_steps=True,
                      frames=transport.total_frames, bytes=transport.total_bytes,
                      payload_sha256=transport.payload_sha256)
        clock.advance(.16)
        wait(lambda: backend.snapshot().finished)
        require('expired' in backend.snapshot().error, 'No-input steps did not expire original capture')
        require(backend.close(), 'Synthetic cleanup failed')
        reads = captures[0].read_count
        require(engines[0].step(token) is None and captures[0].read_count == reads,
                'Late previous-session token read capture')
        require(not backend.start(SessionLease(2)), 'Retired backend restarted')
        require(transport.owner is None and captures[0].closed and not transport.pending,
                'Synthetic output/capture ownership leaked')
        require(threading.get_ident() not in thread_ids, 'Capture/DSP/cleanup ran on caller/UI thread')
        # A coordinator can invalidate the lease while capture.read is already
        # in flight. Do not call backend.request_stop/close until the late packet
        # returned: the lease itself must synchronously stop engine boundaries.
        cancel_entered = threading.Event()
        def late_packet(index):
            cancel_entered.set()
            if not cancel_release.wait(5):
                raise RuntimeError('Synthetic cancellation gate timed out')
            return CapturePacket(b'\x10\x00\x20\x00' * 480, clock(), 48000, 2)
        def cancel_capture_factory(config):
            return SyntheticCapture(config, packet_factory=late_packet)
        def cancel_engine_factory(**kwargs):
            return BridgeCaptureEngine(transport, capture_factory=cancel_capture_factory,
                                       pipeline_factory=Pipeline, clock=clock, **kwargs)
        cancelled_backend = BridgeBackend(settings, engine_factory=cancel_engine_factory)
        cancelled_lease = SessionLease(2)
        writes_before = transport.write_count
        require(cancelled_backend.start(cancelled_lease), 'Synthetic cancellation start rejected')
        require(cancel_entered.wait(5), 'Synthetic cancellation read was not entered')
        cancelled_lease.invalidate()
        cancel_release.set()
        wait(lambda: cancelled_backend.snapshot().finished)
        require(transport.write_count == writes_before and pipelines[-1].calls == 0,
                'Late capture after lease invalidation reached DSP/output')
        require(cancelled_backend.close() and transport.owner is None, 'Cancelled synthetic owner leaked')
        result['lease_only_late_capture_rejected'] = True
        # A failed cleanup worker launch must retain the transport debt while
        # still allowing the user's next explicit cleanup retry to recover.
        def cleanup_engine_factory(**kwargs):
            return BridgeCaptureEngine(transport, clock=clock, pipeline_factory=Pipeline,
                capture_factory=lambda config:SyntheticCapture(config, packet_factory=lambda _i:None), **kwargs)
        cleanup_backend = BridgeBackend(settings, engine_factory=cleanup_engine_factory)
        require(cleanup_backend.start(SessionLease(4)), 'Synthetic cleanup start rejected')
        wait(lambda: cleanup_backend.snapshot().ready or cleanup_backend.snapshot().finished)
        require(cleanup_backend.snapshot().ready, 'Synthetic cleanup owner not ready')
        transport.failures['discard'] = OSError('Synthetic missing flush ACK')
        require(not cleanup_backend.close(), 'Missing flush ACK incorrectly released owner')
        retained_owner = transport.owner
        require(retained_owner is not None, 'Missing flush ACK lost transport owner')
        transport.failures.pop('discard')
        original_start = threading.Thread.start
        def fail_retry_start(thread):
            if thread.name == 'bridge-cleanup':
                raise RuntimeError('Synthetic cleanup thread unavailable')
            return original_start(thread)
        with patch('unified_bridge_backend.threading.Thread.start', fail_retry_start):
            require(not cleanup_backend.close(), 'Failed cleanup thread incorrectly succeeded')
        require(transport.owner is retained_owner and cleanup_backend.engine.snapshot().cleanup_pending,
                'Failed cleanup worker launch lost prior ownership')
        require(cleanup_backend.close() and transport.owner is None,
                'Cleanup worker launch failure prevented the next explicit retry')
        result['cleanup_worker_start_failure_retained_and_retried'] = True
        require(blocked.start(SessionLease(3)), 'Default fail-closed check was not scheduled')
        wait(lambda: blocked.snapshot().finished)
        require(blocked.snapshot().error == BRIDGE_UNAVAILABLE_REASON and blocked.engine is None,
                'Product default did not block unsupported transport')
        require(blocked.close(), 'Default fail-closed cleanup failed')
        result.update(passed=True, no_input_expiry=True, old_token_rejected=True,
                      cleanup_confirmed=True, off_caller_thread=True, unconfigured_product_blocked=True)
        return result
    finally:
        cancel_release.set()
        transport.failures.pop('discard', None)
        if cleanup_backend is not None:
            cleanup_backend.close()
            cleanup_backend.close()
        if cancelled_backend is not None:
            cancelled_backend.close()
        backend.close()
        blocked.close()
