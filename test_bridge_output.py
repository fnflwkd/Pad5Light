"""Offline ownership tests: fake transport, capture and clock; no device I/O."""
from dataclasses import replace
import threading
import unittest

import numpy as np

from bridge_output import (
    REQUIRED_SIMULATED_CAPABILITIES, BridgeBinding,
    BridgeDeviceAbsent, BridgeObservation, BridgeOutputAdapter, BridgeSessionToken,
    OfflineBridgeTransport, TemporarySettingsSnapshot,
)
from bridge_pipeline import BridgePcmBlock, BridgePipeline, pack_bridge_pcm


class Clock:
    def __init__(self):
        self.now = 10.

    def __call__(self):
        return self.now


class Transport(OfflineBridgeTransport):
    def __init__(self):
        self.observation = BridgeObservation(
            BridgeBinding('0123456789abcdef', 'physical-controller', 'render-endpoint',
                          'usb-container', 1), 3, 100, True,
            REQUIRED_SIMULATED_CAPABILITIES)
        self.calls = []
        self.writes = []
        self.failures = {}
        self.hooks = {}
        self.acks = {}
        self.owner = None
        self.open = False
        self.pending = False
        self.settings = b'original complete state'
        self.owned_revision = None

    def event(self, name):
        self.calls.append(name)
        if name in self.hooks:
            self.hooks[name]()
        if name in self.failures:
            raise self.failures[name]
        return self.acks.get(name, True)

    def observe(self):
        self.event('observe')
        return self.observation

    def acquire(self, token, expected):
        if self.owner is not None or expected != self.observation:
            raise RuntimeError('fake atomic acquire rejected')
        self.owner = token
        self.event('acquire')

    def snapshot_settings(self, token):
        self.event('snapshot')
        return TemporarySettingsSnapshot(self.observation.binding,
                                         self.observation.settings_revision, self.settings)

    def apply_temporary(self, token, saved):
        self.settings = b'neutral complete state'
        self.observation = replace(self.observation, neutral=True,
                                   settings_revision=self.observation.settings_revision + 1)
        self.owned_revision = self.observation.settings_revision
        self.event('apply')
        return self.observation

    def open_output(self, token, expected):
        self.open = self.pending = True
        self.event('open')

    def write(self, token, block):
        if token is not self.owner or not self.open:
            raise RuntimeError('wrong fake owner')
        self.writes.append((token, block))
        self.pending = True
        self.event('write')
        return self.acks.get('frames', block.frames)

    def stop_output(self, token):
        return self.event('stop')

    def discard_buffers(self, token):
        result = self.event('discard')
        if result is True:
            self.pending = False
        return result

    def close_output(self, token):
        result = self.event('close')
        if result is True:
            self.open = False
        return result

    def restore_settings(self, token, saved, expected):
        result = self.event('restore')
        if (self.observation.binding != saved.binding or token is not self.owner
                or self.observation.settings_revision != self.owned_revision):
            return False
        if result is True:
            self.settings = saved.payload
            self.observation = replace(self.observation, settings_revision=self.observation.settings_revision + 1)
        return result

    def release(self, token):
        result = self.event('release')
        if result is True:
            self.owner = None
        return result


class Capture:
    def __init__(self):
        self.calls = []
        self.open_hook = lambda: None
        self.close_result = True
        self.fail_open = False

    def open(self, token):
        self.calls.append(('open', token))
        self.open_hook()
        if self.fail_open:
            raise RuntimeError('capture partial open failed')

    def close(self, token):
        self.calls.append(('close', token))
        return self.close_result


class BridgeOutputTests(unittest.TestCase):
    def setUp(self):
        self.transport = Transport()
        self.capture = Capture()
        self.clock = Clock()
        self.adapter = BridgeOutputAdapter(self.transport, capture=self.capture,
                                           input_timeout=.2, clock=self.clock)
        self.block = BridgePcmBlock(pack_bridge_pcm(np.array([[.25, -.5]], np.float32)), 1)

    def start(self, temporary=False):
        validation = self.adapter.revalidate()
        self.assertTrue(validation)
        token = self.adapter.start(validation, temporary_settings=temporary)
        self.assertIsNotNone(token)
        return token

    def assert_closed(self):
        self.assertFalse(self.adapter.snapshot().ready)
        self.assertFalse(self.adapter.snapshot().cleanup_pending)
        self.assertIsNone(self.adapter.snapshot().owner_generation)
        self.assertIsNone(self.transport.owner)
        self.assertFalse(self.transport.open)
        self.assertFalse(self.transport.pending)

    def test_construction_and_saved_settings_do_not_open_or_output(self):
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(self.capture.calls, [])
        validation = self.adapter.revalidate()
        self.assertTrue(validation)
        self.assertEqual(self.transport.calls, ['observe'])
        self.assertEqual(self.transport.settings, b'original complete state')
        self.assertEqual(self.transport.writes, [])
        self.adapter.close()
        self.assertEqual(self.transport.calls, ['observe'])

    def test_default_and_live_transport_fail_closed(self):
        class LooksLive:
            simulation_only = True
            def observe(self):
                raise AssertionError('Live discovery must never run')
        for backend in (None, LooksLive()):
            adapter = BridgeOutputAdapter(backend, input_timeout=.2)
            self.assertFalse(adapter.revalidate())
            self.assertEqual(adapter.snapshot().reason, 'unsupported')
            self.assertIsNone(adapter.start())

    def test_incomplete_simulation_contract_is_unsupported_before_observation(self):
        class Incomplete(OfflineBridgeTransport):
            def observe(self):
                raise AssertionError('must validate methods first')
        adapter = BridgeOutputAdapter(Incomplete(), input_timeout=.2)
        self.assertFalse(adapter.revalidate())
        self.assertEqual(adapter.snapshot().reason, 'unsupported')
        self.assertTrue(adapter.close())

    def test_missing_cleanup_method_after_start_retains_owner(self):
        token = self.start()
        self.transport.release = None
        self.assertFalse(self.adapter.close())
        self.assertEqual(self.adapter.snapshot().owner_generation, token.generation)
        self.assertTrue(self.adapter.snapshot().cleanup_errors)
        del self.transport.release
        self.assertTrue(self.adapter.close())

    def test_old_validation_cannot_consume_new_revalidation(self):
        old_validation = self.adapter.revalidate()
        self.adapter.request_stop()
        new_validation = self.adapter.revalidate()
        self.assertTrue(new_validation)
        self.assertIsNone(self.adapter.start(old_validation))
        self.assertIsNone(self.adapter.start(replace(new_validation)))
        self.assertIsNone(self.adapter.start())
        token = self.adapter.start(new_validation)
        self.assertIsNotNone(token)
        self.adapter.close()

    def test_absence_general_error_and_unsupported_are_distinct(self):
        for error, reason in [(BridgeDeviceAbsent('gone'), 'device_absent'),
                              (OSError('control busy'), 'error')]:
            with self.subTest(reason=reason):
                self.transport.failures['observe'] = error
                self.assertFalse(self.adapter.revalidate())
                self.assertEqual(self.adapter.snapshot().reason, reason)
                self.assertEqual(self.transport.calls[-1], 'observe')
        self.transport.failures.clear()
        self.transport.observation = replace(self.transport.observation, capabilities=frozenset())
        self.assertFalse(self.adapter.revalidate())
        self.assertEqual(self.adapter.snapshot().reason, 'unsupported')

    def test_unknown_profiles_and_formats_rejected_without_acquire(self):
        original = self.transport.observation
        changes = [dict(source_commit='unknown'), dict(protocol=(1, 25)), dict(protocol=(True, 24)),
                   dict(protocol=(1., 24.)), dict(schema=3),
                   dict(board_profile='Waveshare'), dict(physical_controller='Edge'),
                   dict(persona='Xbox'), dict(persona='DS4'), dict(persona='Edge'),
                   dict(rate=3000), dict(channels=2), dict(sample_format='<f4'),
                   dict(board_id='0000'), dict(endpoint_id=''), dict(generation=0),
                   dict(generation=True)]
        for change in changes:
            with self.subTest(change=change):
                self.transport.observation = replace(original, binding=replace(original.binding, **change))
                self.assertFalse(self.adapter.revalidate())
                self.assertEqual(self.adapter.snapshot().reason, 'unsupported')
        self.assertNotIn('acquire', self.transport.calls)

    def test_start_requires_fresh_explicit_revalidation(self):
        self.assertIsNone(self.adapter.start())
        token = self.start()
        self.assertTrue(self.adapter.close())
        self.assertIsNone(self.adapter.start())
        self.assertFalse(self.adapter.submit(token, self.block))
        self.assert_closed()

    def test_product_pipeline_bytes_pass_without_extra_gain_resampling_or_limit(self):
        token = self.start()
        pcm = np.array([[32767, -32768], [16384, -16384]] * 240, dtype=np.int16)
        block = BridgePipeline().process(pcm)
        self.assertTrue(self.adapter.submit(token, block))
        self.assertIs(self.transport.writes[0][1], block)
        self.assertEqual(len(block.data), 8 * len(pcm))
        self.assertEqual(block.rate, 48000)
        self.assertEqual(np.frombuffer(block.data, '<i2').reshape(-1, 4)[:, :2].tolist(), [[0, 0]] * len(pcm))
        self.assertTrue(self.adapter.close())
        self.assert_closed()

    def test_invalid_packet_rejected_before_io_and_state_change(self):
        token = self.start()
        before = self.transport.calls[:]
        for value in (None, b'\0' * 8, object()):
            with self.assertRaises(ValueError):
                self.adapter.submit(token, value)
        mutated = replace(self.block)
        object.__setattr__(mutated, 'rate', 3000)
        with self.assertRaises(ValueError):
            self.adapter.submit(token, mutated)
        mutated = replace(self.block)
        object.__setattr__(mutated, 'data', b'\1\0' + mutated.data[2:])
        with self.assertRaises(ValueError):
            self.adapter.submit(token, mutated)
        self.assertEqual(self.transport.calls, before)
        self.assertTrue(self.adapter.snapshot().ready)
        self.adapter.close()

    def test_silence_is_input_and_absence_expires_without_zero_heartbeat(self):
        token = self.start()
        silent = BridgePcmBlock(bytes(8), 1)
        self.clock.now += .15
        self.assertTrue(self.adapter.submit(token, silent))
        self.clock.now += .15
        self.assertTrue(self.adapter.poll(token))
        self.clock.now += .1
        self.assertFalse(self.adapter.poll(token))
        self.assertEqual(self.adapter.snapshot().reason, 'stale_input')
        self.assertEqual(len(self.transport.writes), 1)
        self.assert_closed()

    def test_stale_submit_cannot_revive_session(self):
        token = self.start()
        self.clock.now += .3
        self.assertFalse(self.adapter.submit(token, self.block))
        self.assertEqual(self.adapter.snapshot().reason, 'stale_input')
        self.assertEqual(self.transport.writes, [])
        self.assert_closed()

    def test_capture_timestamp_is_preserved_through_repeated_fragments(self):
        token = self.start()
        captured = self.clock.now - .15
        self.assertTrue(self.adapter.submit(token, self.block, captured_at=captured))
        self.clock.now += .02
        self.assertTrue(self.adapter.submit(token, self.block, captured_at=captured))
        self.clock.now += .04
        self.assertFalse(self.adapter.poll(token))
        self.assertEqual(self.adapter.snapshot().reason, 'stale_input')
        self.assertEqual(len(self.transport.writes), 2)
        self.assert_closed()

    def test_future_or_regressing_capture_timestamp_never_writes_and_keeps_reason(self):
        token = self.start()
        self.assertFalse(self.adapter.submit(token, self.block, captured_at=self.clock.now + .001))
        self.assertEqual(self.adapter.snapshot().reason, 'invalid_input')
        self.assertEqual(self.transport.writes, [])
        self.assert_closed()
        token = self.start()
        self.assertTrue(self.adapter.submit(token, self.block, captured_at=self.clock.now - .05))
        self.assertFalse(self.adapter.submit(token, self.block, captured_at=self.clock.now - .06))
        self.assertEqual(self.adapter.snapshot().reason, 'invalid_input')
        self.assertEqual(len(self.transport.writes), 1)
        self.assert_closed()

    def test_invalid_timestamp_rejected_before_io_without_poisoning_current_state(self):
        token = self.start()
        before = self.transport.calls[:]
        for timestamp in (True, -1, float('nan'), float('inf'), '10'):
            with self.assertRaises(ValueError):
                self.adapter.submit(token, self.block, captured_at=timestamp)
        self.assertEqual(self.transport.calls, before)
        self.assertTrue(self.adapter.submit(token, self.block, captured_at=self.clock.now))
        self.adapter.close()

    def test_original_capture_expiry_during_write_cleans_admitted_tail(self):
        token = self.start()
        captured = self.clock.now - .15
        self.transport.hooks['write'] = lambda: setattr(self.clock, 'now', self.clock.now + .06)
        self.assertFalse(self.adapter.submit(token, self.block, captured_at=captured))
        self.assertEqual(self.adapter.snapshot().reason, 'stale_input')
        self.assertEqual(len(self.transport.writes), 1)
        self.assert_closed()

    def test_old_and_forged_tokens_cannot_submit_or_fail_new_capture(self):
        old = self.start()
        self.adapter.close()
        new = self.start()
        self.assertNotEqual(old.generation, new.generation)
        forged = BridgeSessionToken(new.generation, new.binding)
        for token in (old, forged):
            self.assertFalse(self.adapter.submit(token, self.block))
            self.assertFalse(self.adapter.capture_failed(token, 'late error'))
            self.assertFalse(self.adapter.poll(token))
        self.assertTrue(self.adapter.submit(new, self.block))
        self.adapter.close()

    def test_changes_invalidate_and_require_revalidation_then_new_start(self):
        for change in ('endpoint', 'generation', 'controller', 'revision', 'uptime'):
            with self.subTest(change=change):
                token = self.start()
                obs = self.transport.observation
                if change == 'endpoint':
                    obs = replace(obs, binding=replace(obs.binding, endpoint_id=obs.binding.endpoint_id + 'x'))
                elif change == 'generation':
                    obs = replace(obs, binding=replace(obs.binding, generation=obs.binding.generation + 1))
                elif change == 'controller':
                    obs = replace(obs, binding=replace(obs.binding, controller_id=obs.binding.controller_id + 'x'))
                elif change == 'revision':
                    obs = replace(obs, settings_revision=obs.settings_revision + 1)
                else:
                    obs = replace(obs, uptime=obs.uptime - 1)
                self.transport.observation = obs
                self.assertFalse(self.adapter.poll(token))
                self.assertEqual(self.adapter.snapshot().reason, 'revalidation_required')
                self.assertIsNone(self.adapter.start())
                self.assertFalse(self.adapter.submit(token, self.block))
                self.assert_closed()

    def test_uptime_progress_is_not_a_reconnection(self):
        token = self.start()
        self.transport.observation = replace(self.transport.observation, uptime=101)
        self.assertTrue(self.adapter.poll(token))
        self.transport.observation = replace(self.transport.observation, uptime=100)
        self.assertFalse(self.adapter.poll(token))
        self.assertEqual(self.adapter.snapshot().reason, 'revalidation_required')

    def test_binding_change_between_validation_and_start_never_opens(self):
        validation = self.adapter.revalidate()
        self.assertTrue(validation)
        self.transport.observation = replace(self.transport.observation,
                                             binding=replace(self.transport.observation.binding, endpoint_id='new'))
        self.assertIsNone(self.adapter.start(validation))
        self.assertEqual(self.adapter.snapshot().reason, 'revalidation_required')
        self.assertNotIn('acquire', self.transport.calls)

    def test_device_disappears_while_running(self):
        token = self.start()
        self.transport.failures['observe'] = BridgeDeviceAbsent('disconnected')
        self.assertFalse(self.adapter.submit(token, self.block))
        self.assertEqual(self.adapter.snapshot().reason, 'device_absent')
        self.assert_closed()

    def test_capture_failure_stops_and_discards_without_fallback(self):
        token = self.start()
        self.assertTrue(self.adapter.capture_failed(token, 'capture lost'))
        self.assertEqual(self.adapter.snapshot().reason, 'capture_error')
        self.assertIn('capture lost', self.adapter.snapshot().error)
        self.assert_closed()

    def test_capture_failure_callback_during_initialization_cannot_become_ready(self):
        callbacks = []
        def report_failure():
            token = self.capture.calls[-1][1]
            callbacks.append(self.adapter.capture_failed(token, 'startup capture failed'))
        self.capture.open_hook = report_failure
        validation = self.adapter.revalidate()
        self.assertIsNone(self.adapter.start(validation))
        self.assertEqual(callbacks, [True])
        self.assertEqual(self.adapter.snapshot().reason, 'capture_error')
        self.assertEqual(self.transport.writes, [])
        self.assert_closed()

    def test_close_waits_for_accepted_write_then_discards_without_late_reactivation(self):
        token = self.start()
        entered, resume = threading.Event(), threading.Event()
        def blocked_write():
            entered.set()
            if not resume.wait(3):
                raise RuntimeError('test timeout')
        self.transport.hooks['write'] = blocked_write
        results = []
        writer = threading.Thread(target=lambda: results.append(self.adapter.submit(token, self.block)))
        writer.start()
        self.assertTrue(entered.wait(3))
        self.adapter.request_stop()
        self.assertTrue(self.adapter.snapshot().cleanup_pending)
        self.assertEqual(self.adapter.snapshot().owner_generation, token.generation)
        close_results = []
        closer = threading.Thread(target=lambda: close_results.append(self.adapter.close()))
        closer.start()
        try:
            self.assertFalse(self.adapter.snapshot().ready)
        finally:
            resume.set()
            writer.join(3)
            closer.join(3)
        self.assertFalse(writer.is_alive())
        self.assertFalse(closer.is_alive())
        self.assertEqual(results, [False])
        self.assertEqual(close_results, [True])
        self.assertFalse(self.adapter.submit(token, self.block))
        self.assertEqual(len(self.transport.writes), 1)
        self.assert_closed()

    def test_partial_open_failures_clean_even_when_start_never_returns_token(self):
        for stage in ('acquire', 'open', 'capture'):
            with self.subTest(stage=stage):
                if stage == 'capture':
                    self.capture.fail_open = True
                else:
                    self.transport.failures[stage] = OSError('partial init')
                validation = self.adapter.revalidate()
                self.assertTrue(validation)
                self.assertIsNone(self.adapter.start(validation))
                self.assertEqual(self.adapter.snapshot().reason, 'error')
                self.assert_closed()
                self.transport.failures.clear()
                self.capture.fail_open = False

    def test_cancel_at_each_initialization_stage_never_writes(self):
        for stage in ('observe', 'acquire', 'snapshot', 'apply', 'open', 'capture'):
            with self.subTest(stage=stage):
                validation = self.adapter.revalidate()
                self.assertTrue(validation)
                if stage == 'capture':
                    self.capture.open_hook = self.adapter.request_stop
                else:
                    self.transport.hooks[stage] = self.adapter.request_stop
                self.assertIsNone(self.adapter.start(validation, temporary_settings=stage in ('snapshot', 'apply')))
                self.assertEqual(self.transport.writes, [])
                self.assert_closed()
                self.transport.hooks.clear()
                self.capture.open_hook = lambda: None

    def test_cancel_during_blocked_initialization_is_immediate_and_late_completion_cleans(self):
        entered, resume = threading.Event(), threading.Event()
        def block():
            entered.set()
            if not resume.wait(3):
                raise RuntimeError('test timeout')
        self.transport.hooks['open'] = block
        validation = self.adapter.revalidate()
        self.assertTrue(validation)
        result = []
        worker = threading.Thread(target=lambda: result.append(self.adapter.start(validation)))
        worker.start()
        try:
            self.assertTrue(entered.wait(3))
            self.adapter.request_stop()
            self.assertFalse(self.adapter.snapshot().ready)
        finally:
            resume.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, [None])
        self.assertEqual(self.transport.writes, [])
        self.assert_closed()

    def test_write_error_or_short_acceptance_discards_partially_sent_buffers(self):
        for failure in ('exception', 'short', 'unknown'):
            with self.subTest(failure=failure):
                token = self.start()
                if failure == 'exception':
                    self.transport.failures['write'] = OSError('partial transfer')
                else:
                    self.transport.acks['frames'] = 0 if failure == 'short' else None
                self.assertFalse(self.adapter.submit(token, self.block))
                self.assertEqual(self.adapter.snapshot().reason, 'error')
                self.assert_closed()
                self.transport.failures.clear()
                self.transport.acks.clear()

    def test_every_unconfirmed_cleanup_retains_owner_and_can_be_retried(self):
        for stage in ('capture', 'stop', 'discard', 'close', 'restore', 'release'):
            with self.subTest(stage=stage):
                token = self.start(temporary=stage == 'restore')
                if stage == 'capture':
                    self.capture.close_result = False
                else:
                    self.transport.acks[stage] = False
                self.assertFalse(self.adapter.close())
                status = self.adapter.snapshot()
                self.assertEqual(status.phase, 'cleanup_failed')
                self.assertTrue(status.cleanup_pending)
                self.assertEqual(status.owner_generation, token.generation)
                self.assertTrue(status.cleanup_errors)
                self.assertIs(self.transport.owner, token)
                self.assertFalse(self.adapter.submit(token, self.block))
                self.assertFalse(self.adapter.revalidate())
                self.assertIsNone(self.adapter.start())
                self.capture.close_result = True
                self.transport.acks.clear()
                self.assertTrue(self.adapter.close())
                self.assert_closed()

    def test_cleanup_exceptions_are_recorded_and_successful_steps_not_repeated(self):
        self.start()
        self.transport.failures['discard'] = OSError('firmware tail unknown')
        self.assertFalse(self.adapter.close())
        self.assertEqual(self.transport.calls.count('stop'), 1)
        self.assertNotIn('close', self.transport.calls)
        self.assertNotIn('release', self.transport.calls)
        self.assertIn('firmware tail unknown', self.adapter.snapshot().cleanup_errors[0])
        self.transport.failures.clear()
        self.assertTrue(self.adapter.close())
        self.assertEqual(self.transport.calls.count('stop'), 1)
        self.assertEqual(self.transport.calls.count('discard'), 2)

    def test_temporary_settings_are_explicit_owned_and_restored(self):
        self.transport.observation = replace(self.transport.observation, neutral=False)
        validation = self.adapter.revalidate()
        self.assertTrue(validation)
        self.assertIsNone(self.adapter.start(validation))
        self.assertEqual(self.adapter.snapshot().reason, 'unsupported')
        self.assertNotIn('apply', self.transport.calls)
        token = self.start(temporary=True)
        self.assertEqual(self.transport.settings, b'neutral complete state')
        self.assertTrue(self.adapter.submit(token, self.block))
        self.assertTrue(self.adapter.close())
        self.assertEqual(self.transport.settings, b'original complete state')
        self.assertLess(self.transport.calls.index('discard'), self.transport.calls.index('restore'))
        self.assert_closed()

    def test_partial_temporary_mutation_remains_owned_and_restored(self):
        self.transport.failures['apply'] = OSError('ACK lost after mutation')
        validation = self.adapter.revalidate()
        self.assertTrue(validation)
        self.assertIsNone(self.adapter.start(validation, temporary_settings=True))
        self.assertEqual(self.transport.settings, b'original complete state')
        self.assertIn('restore', self.transport.calls)
        self.assertNotIn('open', self.transport.calls)
        self.assert_closed()

    def test_temporary_confirmation_allows_normal_uptime_advance(self):
        original_apply = self.transport.apply_temporary
        def apply_then_tick(token, saved):
            changed = original_apply(token, saved)
            self.transport.observation = replace(changed, uptime=changed.uptime + 1)
            return changed
        self.transport.apply_temporary = apply_then_tick
        token = self.start(temporary=True)
        self.assertTrue(self.adapter.submit(token, self.block))
        self.assertTrue(self.adapter.close())
        self.assert_closed()

    def test_incomplete_temporary_confirmation_does_not_open_output(self):
        original_apply = self.transport.apply_temporary
        for invalid_uptime in (False, 'invalid', None):
            with self.subTest(invalid_uptime=invalid_uptime):
                def apply_then_bad_reply(token, saved):
                    changed = original_apply(token, saved)
                    return replace(changed, uptime=invalid_uptime) if invalid_uptime is not None else None
                self.transport.apply_temporary = apply_then_bad_reply
                validation = self.adapter.revalidate()
                self.assertIsNone(self.adapter.start(validation, temporary_settings=True))
                self.assertEqual(self.adapter.snapshot().reason, 'unsupported')
                self.assertNotIn('open', self.transport.calls)
                self.assert_closed()

    def test_lost_settings_ownership_does_not_overwrite_another_writer(self):
        token = self.start(temporary=True)
        self.transport.settings = b'another owner settings'
        self.transport.observation = replace(self.transport.observation, settings_revision=99)
        self.assertFalse(self.adapter.poll(token))
        self.assertEqual(self.transport.settings, b'another owner settings')
        self.assertTrue(self.adapter.snapshot().cleanup_pending)
        self.assertEqual(self.adapter.snapshot().owner_generation, token.generation)
        self.assertNotIn('release', self.transport.calls)
        self.assertFalse(self.adapter.revalidate())
        # The unresolved debt is intentionally preserved, not force-released.

    def test_old_connection_settings_never_restore_onto_replacement(self):
        token = self.start(temporary=True)
        self.transport.observation = replace(self.transport.observation,
                                             binding=replace(self.transport.observation.binding, generation=2))
        self.assertFalse(self.adapter.poll(token))
        self.assertTrue(self.adapter.snapshot().cleanup_pending)
        self.assertEqual(self.transport.settings, b'neutral complete state')
        self.assertNotIn('release', self.transport.calls)

    def test_clock_faults_stop_and_cleanup(self):
        for now in (9., float('nan'), float('inf')):
            with self.subTest(now=now):
                self.clock.now = 10.
                token = self.start()
                self.clock.now = now
                self.assertFalse(self.adapter.poll(token))
                self.assertEqual(self.adapter.snapshot().reason, 'error')
                self.assert_closed()

    def test_timeout_configuration_is_explicit_and_validated(self):
        for timeout in (0, -1, True, float('inf'), float('nan'), '0.2'):
            with self.assertRaises(ValueError):
                BridgeOutputAdapter(input_timeout=timeout)


if __name__ == '__main__':
    unittest.main()
