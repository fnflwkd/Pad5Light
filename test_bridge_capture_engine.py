"""Bridge full-flow ownership tests; all capture/transport/clock I/O is fake."""
from dataclasses import replace
import os
import threading
import unittest
from unittest.mock import patch

import numpy as np

from bridge_capture_engine import BridgeCaptureEngine
from bridge_output import BridgeDeviceAbsent, BridgeOutputAdapter
from bridge_pipeline import BridgePipeline
from core import Controls
from scripts.bridge_simulation import (ManualClock, SimulatedBridgeTransport,
                                      SyntheticCapture, capture_device)
from studio_pipeline import StudioSettings
from xinput_capture import CaptureConfig, CapturePacket


class ObservedPipeline:
    def __init__(self, controls, studio):
        self.actual = BridgePipeline(controls, studio)
        self.calls = 0
        self.hook = lambda: None

    def process(self, pcm, *, sample_rate):
        self.calls += 1
        self.hook()
        return self.actual.process(pcm, sample_rate=sample_rate)


class BridgeCaptureEngineTests(unittest.TestCase):
    def setUp(self):
        self.clock = ManualClock()
        self.transport = SimulatedBridgeTransport()
        self.config = CaptureConfig(expected_device=capture_device())
        self.captures, self.pipelines = [], []
        self.capture_hook = lambda capture: None
        self.pipeline_hook = lambda pipeline: None
        self.packet_factory = lambda index: self.packet()
        def capture_factory(config):
            capture = SyntheticCapture(config, packet_factory=lambda i: self.packet_factory(i))
            self.captures.append(capture)
            self.capture_hook(capture)
            return capture
        def pipeline_factory(controls, studio):
            pipeline = ObservedPipeline(controls, studio)
            self.pipelines.append(pipeline)
            self.pipeline_hook(pipeline)
            return pipeline
        self.engine = BridgeCaptureEngine(self.transport, input_timeout=.2, max_packet_frames=1024,
                                          capture_factory=capture_factory, pipeline_factory=pipeline_factory,
                                          clock=self.clock)

    def packet(self, *, captured_at=None, frames=480, value=1000, **changes):
        pcm = np.full((frames, 2), value, np.int16).tobytes()
        return replace(CapturePacket(pcm, self.clock() if captured_at is None else captured_at, 48000, 2), **changes)

    def start(self, *, temporary_settings=False):
        request = self.engine.prepare(self.config)
        self.assertIsNotNone(request)
        token = self.engine.start(request, temporary_settings=temporary_settings)
        self.assertIsNotNone(token)
        return token

    def assert_closed(self):
        status = self.engine.snapshot()
        self.assertFalse(status.running)
        self.assertFalse(status.cleanup_pending)
        self.assertFalse(status.capture_cleanup_pending)
        self.assertFalse(status.adapter_cleanup_pending)
        self.assertIsNone(status.owner_generation)
        self.assertIsNone(self.transport.owner)
        self.assertFalse(self.transport.open)
        self.assertFalse(self.transport.pending)
        if self.captures:
            self.assertTrue(self.captures[-1].closed)

    def test_construction_and_prepare_only_snapshot_and_inspect(self):
        self.assertEqual(self.transport.counts, {})
        self.assertEqual(self.captures, [])
        self.assertEqual(self.pipelines, [])
        request = self.engine.prepare(self.config)
        self.assertIsNotNone(request)
        self.assertEqual(self.transport.counts, {'observe': 1})
        self.assertEqual(self.captures, [])
        self.assertEqual(self.pipelines, [])
        self.assertIs(self.engine.output._clock, self.clock)
        self.assertEqual(self.transport.write_count, 0)
        self.engine.close()

    def test_unsupported_default_never_constructs_capture(self):
        with patch('bridge_capture_engine.CaptureSession', side_effect=AssertionError('capture called')):
            engine = BridgeCaptureEngine(input_timeout=.2, max_packet_frames=1024,
                                         capture_factory=lambda config: self.fail('capture constructed'))
            self.assertIsNone(engine.prepare(self.config))
            self.assertEqual(engine.snapshot().reason, 'unsupported')
            self.assertIsNone(engine.start(None))
            self.assertTrue(engine.close())

    def test_invalid_configuration_rejected_before_transport(self):
        for config, controls in [(CaptureConfig(), Controls()),
                                 (replace(self.config, rear=True), Controls()),
                                 (CaptureConfig(mode='process', process_pid=os.getpid(), expected_process=('self', 1)), Controls()),
                                 (CaptureConfig(mode='process', process_pid=123), Controls())]:
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    self.engine.prepare(config, controls)
        self.assertEqual(self.transport.counts, {})

    def test_settings_snapshot_is_private_and_original_dictionary_changes_do_not_retarget(self):
        request = self.engine.prepare(self.config)
        self.assertFalse(hasattr(request, 'config'))
        self.config.expected_device['endpoint_id'] = 'changed-by-caller'
        token = self.engine.start(request)
        self.assertIsNotNone(token)
        self.assertEqual(self.captures[-1].config.expected_device['endpoint_id'], 'capture-endpoint')
        self.engine.close()

    def test_feedback_and_open_identity_changes_fail_without_output(self):
        feedback = replace(self.config, expected_device=capture_device(endpoint_id=self.transport.observation.binding.endpoint_id))
        self.assertIsNone(self.engine.prepare(feedback))
        self.assertEqual(self.captures, [])
        request = self.engine.prepare(self.config)
        self.capture_hook = lambda capture: capture.device.update(endpoint_id='different-after-open')
        self.assertIsNone(self.engine.start(request))
        self.assertEqual(self.transport.counts['open'], 0)
        self.assert_closed()

    def test_old_copied_and_late_start_requests_cannot_consume_new_proof(self):
        old = self.engine.prepare(self.config)
        self.engine.request_stop()
        new = self.engine.prepare(self.config)
        self.assertIsNone(self.engine.start(old))
        self.assertIsNone(self.engine.start(replace(new)))
        token = self.engine.start(new)
        self.assertIsNotNone(token)
        self.assertIsNone(self.engine.start(new))
        self.engine.close()

    def test_old_run_token_cannot_read_or_end_new_session(self):
        old = self.start()
        self.engine.close()
        new = self.start()
        for invalid in (old, replace(new)):
            self.assertIsNone(self.engine.step(invalid))
            self.assertFalse(self.engine.end_source(invalid))
        self.assertEqual(self.captures[-1].read_count, 0)
        self.assertIsNotNone(self.engine.step(new))
        self.engine.close()

    def test_new_session_recreates_full_pipeline_and_replays_exactly(self):
        first = self.start()
        first_data = self.engine.step(first).data
        self.assertIsNotNone(self.engine.step(first))
        self.engine.close()
        second = self.start()
        self.assertEqual(self.engine.step(second).data, first_data)
        self.assertIsNot(self.pipelines[0].actual, self.pipelines[1].actual)
        self.assertIsNot(self.pipelines[0].actual.processing.analysis, self.pipelines[1].actual.processing.analysis)
        self.engine.close()

    def test_one_step_reads_exactly_one_packet_and_retains_no_queue(self):
        token = self.start()
        for index in range(12):
            self.clock.advance(.01)
            self.assertIsNotNone(self.engine.step(token))
            self.assertEqual(self.captures[-1].read_count, index + 1)
            self.assertEqual(self.engine.snapshot().queued_packets, 0)
        self.assertEqual(self.engine.snapshot().packets, 12)
        self.assertEqual(self.engine.snapshot().frames, 12 * 480)
        self.assertLessEqual(len(self.transport.recent_writes), 8)
        self.engine.close()

    def test_none_silence_and_explicit_end_are_distinct(self):
        token = self.start()
        self.packet_factory = lambda i: None
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().audio, 'waiting')
        self.assertEqual(self.pipelines[-1].calls, 0)
        self.packet_factory = lambda i: self.packet(value=0)
        block = self.engine.step(token)
        self.assertIsNotNone(block)
        self.assertEqual(self.engine.snapshot().audio, 'active')
        self.assertEqual(block.data, bytes(480 * 8))
        self.assertTrue(self.engine.end_source(token))
        self.assertEqual(self.engine.snapshot().audio, 'ended')
        self.assertEqual(self.engine.snapshot().reason, 'source_ended')
        self.assert_closed()

    def test_none_still_expires_original_capture_time(self):
        token = self.start()
        original = self.clock() - .15
        self.packet_factory = lambda i: self.packet(captured_at=original)
        self.assertIsNotNone(self.engine.step(token))
        self.clock.advance(.06)
        self.packet_factory = lambda i: None
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().reason, 'stale_input')
        self.assertEqual(self.captures[-1].read_count, 1)
        self.assert_closed()

    def test_invalid_packets_never_advance_dsp(self):
        base = self.packet()
        bad = [object(), replace(base, pcm=b''), replace(base, pcm=b'abc'),
               replace(base, pcm=bytearray(base.pcm)), self.packet(frames=1025),
               replace(base, sample_rate=44100), replace(base, sample_rate=True),
               replace(base, channels=4), replace(base, source_rate=0),
               replace(base, source_rate=44100), replace(base, source_channels=6),
               replace(base, source_channels=True), replace(base, captured_at=float('nan')),
               replace(base, captured_at=float('inf')), replace(base, captured_at=True),
               replace(base, captured_at=-1), replace(base, captured_at=self.clock() + .001)]
        for packet in bad:
            with self.subTest(packet=type(packet)):
                token = self.start()
                self.packet_factory = lambda i, packet=packet: packet
                self.assertIsNone(self.engine.step(token))
                self.assertEqual(self.engine.snapshot().reason, 'invalid_capture')
                self.assertEqual(self.pipelines[-1].calls, 0)
                self.assert_closed()

    def test_stale_before_dsp_and_after_slow_dsp_never_transmits(self):
        token = self.start()
        self.packet_factory = lambda i: self.packet(captured_at=self.clock() - .3)
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.pipelines[-1].calls, 0)
        self.assertEqual(self.engine.snapshot().reason, 'stale_input')
        self.assert_closed()
        self.packet_factory = lambda i: self.packet()
        token = self.start()
        self.pipelines[-1].hook = lambda: self.clock.advance(.25)
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.pipelines[-1].calls, 1)
        self.assertEqual(self.transport.write_count, 0)
        self.assertEqual(self.engine.snapshot().reason, 'stale_input')
        self.assert_closed()

    def test_equal_fragment_times_do_not_renew_expiry_and_regression_rejects(self):
        token = self.start()
        captured = self.clock() - .05
        self.packet_factory = lambda i: self.packet(captured_at=captured)
        self.assertIsNotNone(self.engine.step(token))
        self.clock.advance(.05)
        self.assertIsNotNone(self.engine.step(token))
        self.packet_factory = lambda i: self.packet(captured_at=captured - .001)
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.pipelines[-1].calls, 2)
        self.assertEqual(self.engine.snapshot().reason, 'invalid_capture')
        self.assert_closed()

    def test_expiry_during_adapter_inspection_prevents_write(self):
        token = self.start()
        def install_delay():
            self.transport.hooks['observe'] = lambda: self.clock.advance(.25)
        self.pipelines[-1].hook = install_delay
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.transport.write_count, 0)
        self.assertEqual(self.engine.snapshot().reason, 'stale_input')
        self.assert_closed()

    def test_expiry_during_admitted_write_discards_tail_and_does_not_renew(self):
        token = self.start()
        self.transport.hooks['write'] = lambda: self.clock.advance(.25)
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.transport.write_count, 1)
        self.assertEqual(self.engine.snapshot().packets, 0)
        self.assertEqual(self.engine.snapshot().reason, 'stale_input')
        self.assert_closed()

    def test_eof_only_from_capture_means_end(self):
        token = self.start()
        self.captures[-1].failures['read'] = EOFError('source ended')
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().reason, 'source_ended')
        self.assert_closed()
        token = self.start()
        self.pipelines[-1].hook = lambda: (_ for _ in ()).throw(EOFError('DSP error'))
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().reason, 'processing_error')
        self.assert_closed()
        token = self.start()
        self.transport.failures['write'] = EOFError('transport error')
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().reason, 'error')
        self.assert_closed()

    def test_capture_errors_do_not_fallback(self):
        token = self.start()
        self.captures[-1].failures['read'] = OSError('capture lost')
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().reason, 'capture_error')
        self.assertEqual(len(self.captures), 1)
        self.assertEqual(self.transport.write_count, 0)
        self.assert_closed()

    def test_cancel_at_factories_open_read_dsp_and_write(self):
        for stage in ('pipeline_factory', 'capture_factory', 'open', 'read', 'dsp', 'write'):
            with self.subTest(stage=stage):
                before = self.transport.write_count
                if stage == 'pipeline_factory':
                    self.pipeline_hook = lambda p: self.engine.request_stop()
                if stage == 'capture_factory':
                    self.capture_hook = lambda c: self.engine.request_stop()
                if stage == 'open':
                    self.capture_hook = lambda c: c.hooks.update(open=self.engine.request_stop)
                request = self.engine.prepare(self.config)
                token = self.engine.start(request)
                if stage in ('pipeline_factory', 'capture_factory', 'open'):
                    self.assertIsNone(token)
                else:
                    self.assertIsNotNone(token)
                    if stage == 'read':
                        self.captures[-1].hooks['read'] = self.engine.request_stop
                    elif stage == 'dsp':
                        self.pipelines[-1].hook = self.engine.request_stop
                    else:
                        self.transport.hooks['write'] = self.engine.request_stop
                    self.assertIsNone(self.engine.step(token))
                self.assertEqual(self.transport.write_count - before, int(stage == 'write'))
                self.assertEqual(self.engine.snapshot().audio, 'stopped')
                self.assert_closed()
                self.capture_hook = lambda c: None
                self.pipeline_hook = lambda p: None
                self.transport.hooks.clear()

    def test_cancel_during_prepare_cannot_publish_late_request(self):
        self.transport.hooks['observe'] = self.engine.request_stop
        self.assertIsNone(self.engine.prepare(self.config))
        self.assertIsNone(self.engine.start(None))
        self.assertEqual(self.captures, [])

    def test_prepare_cancel_while_settings_snapshot_is_blocked(self):
        entered, release = threading.Event(), threading.Event()
        original = self.engine._settings
        def blocked(*args):
            entered.set()
            if not release.wait(3):
                raise RuntimeError('test timeout')
            return original(*args)
        result = []
        with patch.object(self.engine, '_settings', side_effect=blocked):
            worker = threading.Thread(target=lambda: result.append(self.engine.prepare(self.config)))
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                self.engine.request_stop()
            finally:
                release.set()
                worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, [None])
        self.assertEqual(self.captures, [])

    def test_blocked_read_cancellation_waits_for_return_then_cleans(self):
        token = self.start()
        entered, release = threading.Event(), threading.Event()
        def blocked():
            entered.set()
            if not release.wait(3):
                raise RuntimeError('test timeout')
        self.captures[-1].hooks['read'] = blocked
        results = []
        reader = threading.Thread(target=lambda: results.append(self.engine.step(token)))
        reader.start()
        self.assertTrue(entered.wait(3))
        self.engine.request_stop()
        self.assertTrue(self.engine.snapshot().cleanup_pending)
        close_results = []
        closer = threading.Thread(target=lambda: close_results.append(self.engine.close()))
        closer.start()
        try:
            self.assertFalse(self.engine.snapshot().running)
        finally:
            release.set()
            reader.join(3)
            closer.join(3)
        self.assertFalse(reader.is_alive())
        self.assertFalse(closer.is_alive())
        self.assertEqual(results, [None])
        self.assertEqual(close_results, [True])
        self.assertEqual(self.transport.write_count, 0)
        self.assert_closed()

    def test_output_and_capture_cleanup_failures_retain_exact_owners_for_retry(self):
        token = self.start()
        capture = self.captures[-1]
        capture.failures['close'] = OSError('capture close failed')
        self.transport.acks['discard'] = False
        self.assertFalse(self.engine.close())
        status = self.engine.snapshot()
        self.assertTrue(status.capture_cleanup_pending)
        self.assertTrue(status.adapter_cleanup_pending)
        self.assertEqual(status.owner_generation, token.generation)
        self.assertIsNone(self.engine.prepare(self.config))
        self.assertEqual(len(self.captures), 1)
        self.transport.acks.clear()
        self.assertFalse(self.engine.close())
        self.assertFalse(self.engine.snapshot().adapter_cleanup_pending)
        self.assertTrue(self.engine.snapshot().capture_cleanup_pending)
        capture.failures.clear()
        self.assertTrue(self.engine.close())
        self.assert_closed()
        self.start()
        self.assertEqual(len(self.captures), 2)
        self.engine.close()

    def test_partial_start_failures_clean_constructed_owners(self):
        self.capture_hook = lambda c: c.failures.update(open=OSError('partial open'))
        request = self.engine.prepare(self.config)
        self.assertIsNone(self.engine.start(request))
        self.assertEqual(self.transport.counts['open'], 0)
        self.assert_closed()
        self.capture_hook = lambda c: None
        self.transport.failures['open'] = OSError('partial output open')
        request = self.engine.prepare(self.config)
        self.assertIsNone(self.engine.start(request))
        self.assert_closed()

    def test_reentrant_close_cancels_without_closing_under_active_dsp(self):
        token = self.start()
        results = []
        self.pipelines[-1].hook = lambda: results.append(self.engine.close())
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(results, [False])
        self.assertEqual(self.transport.write_count, 0)
        self.assert_closed()

    def test_stop_after_successful_submit_or_no_input_poll_cannot_publish_active_status(self):
        token = self.start()
        original_submit = self.engine.output.submit
        def submit_then_stop(*args, **kwargs):
            result = original_submit(*args, **kwargs)
            self.engine.request_stop()
            return result
        with patch.object(self.engine.output, 'submit', side_effect=submit_then_stop):
            self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().audio, 'stopped')
        self.assertEqual(self.engine.snapshot().packets, 0)
        self.assert_closed()
        token = self.start()
        self.packet_factory = lambda i: None
        original_poll = self.engine.output.poll
        polls = []
        def poll_then_stop(*args):
            result = original_poll(*args)
            polls.append(result)
            if len(polls) == 2:
                self.engine.request_stop()
            return result
        with patch.object(self.engine.output, 'poll', side_effect=poll_then_stop):
            self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().audio, 'stopped')
        self.assertEqual(self.engine.snapshot().reason, 'stopped')
        self.assert_closed()

    def test_output_change_requires_fresh_prepare_and_no_fallback(self):
        token = self.start()
        self.transport.observation = replace(self.transport.observation,
            binding=replace(self.transport.observation.binding, generation=2, endpoint_id='replacement'))
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().reason, 'revalidation_required')
        self.assert_closed()
        self.assertIsNone(self.engine.start(None))
        self.start()
        self.engine.close()

    def test_transport_absence_retains_distinct_reason(self):
        token = self.start()
        self.transport.failures['observe'] = BridgeDeviceAbsent('gone')
        self.assertIsNone(self.engine.step(token))
        self.assertEqual(self.engine.snapshot().reason, 'device_absent')
        self.assert_closed()

    def test_temporary_settings_restore_failure_retains_output_owner_after_capture_closes(self):
        token = self.start(temporary_settings=True)
        self.transport.acks['restore'] = False
        self.assertFalse(self.engine.close())
        status = self.engine.snapshot()
        self.assertTrue(status.adapter_cleanup_pending)
        self.assertFalse(status.capture_cleanup_pending)
        self.assertEqual(status.owner_generation, token.generation)
        self.transport.acks.clear()
        self.assertTrue(self.engine.close())
        self.assert_closed()

    def test_invalid_temporary_settings_rejected_before_factories(self):
        request = self.engine.prepare(self.config)
        with self.assertRaises(ValueError):
            self.engine.start(request, temporary_settings=1)
        self.assertEqual(self.captures, [])
        self.assertEqual(self.pipelines, [])
        self.assertEqual(self.transport.counts['open'], 0)
        self.assertIsNotNone(self.engine.start(request))
        self.engine.close()

    def test_constructor_policy_bounds_are_explicit(self):
        for kwargs in ({'input_timeout': 0, 'max_packet_frames': 1},
                       {'input_timeout': True, 'max_packet_frames': 1},
                       {'input_timeout': .2, 'max_packet_frames': 0},
                       {'input_timeout': .2, 'max_packet_frames': True}):
            with self.assertRaises(ValueError):
                BridgeCaptureEngine(**kwargs)


if __name__ == '__main__':
    unittest.main()
