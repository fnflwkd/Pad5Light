"""Deterministic offline contract tests; no controller, driver, GUI or sleeping."""
from dataclasses import replace
import threading
import unittest

from haptic_session import (
    Admission, Binding, Capabilities, Effect, EffectKind, HapticSession,
    InputState, MixPolicy, Motors, Origin, OutputState, Phase, Request,
    Source, Support, Triggers,
)


class FakeClock:
    def __init__(self, now=10.):
        self.now = now

    def __call__(self):
        return self.now


class RecordingSink:
    """Records attempted calls, including writes whose outcome is uncertain."""
    def __init__(self):
        self.calls = []
        self.failures = {}
        self.on_call = None

    def _call(self, kind, binding, value=None):
        self.calls.append((kind, binding, value))
        if self.on_call:
            self.on_call(kind, binding, value)
        if self.failures.get(kind, 0):
            self.failures[kind] -= 1
            raise OSError('injected ' + kind + ' failure')

    def body(self, binding, value):
        self._call('body', binding, value)

    def triggers(self, binding, value):
        self._call('triggers', binding, value)

    def release_triggers(self, binding):
        self._call('release', binding)


BINDING = Binding('mock-game:pid+birth', 'mock-logical:1', 'mock-physical:A', 1, 0)
CAPABILITIES = Capabilities('mock only; not Flydigi support',
                            Support.SUPPORTED, Support.SUPPORTED,
                            Support.SUPPORTED, Support.SUPPORTED)
EFFECTS = Triggers(Effect(EffectKind.RESISTANCE, .6), Effect(EffectKind.RECOIL, .4))


class HapticSessionTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.sink = RecordingSink()
        self.session = HapticSession(self.sink, policy=MixPolicy.SUM_CLAMP, clock=self.clock)
        self.session.start(BINDING, CAPABILITIES)
        self.handles = {s: self.session.open_source(s, Origin.MOCK) for s in Source}

    def request(self, source, value, sequence=1, at=None, expires_at=None):
        if at is None:
            at = self.clock.now
        if source is Source.AUDIO and expires_at is None:
            expires_at = at + .1
        return Request(self.handles[source], sequence, at, value, expires_at)

    def submit(self, source, value, **kwargs):
        request = self.request(source, value, **kwargs)
        self.assertEqual(self.session.submit(request), Admission.ACCEPTED)
        return request

    def make_live(self):
        self.submit(Source.GAME, Motors(.5, .3))
        self.submit(Source.TRIGGER, EFFECTS)
        self.session.tick()
        self.assertEqual([c[0] for c in self.sink.calls], ['body', 'triggers'])

    def test_start_and_input_submission_do_not_call_sink_until_tick(self):
        self.assertEqual(self.sink.calls, [])
        self.submit(Source.GAME, Motors(.2, .3))
        self.assertEqual(self.sink.calls, [])
        self.assertEqual(self.session.tick().body, Motors(.2, .3))
        self.assertEqual(self.sink.calls, [('body', BINDING, Motors(.2, .3))])

    def test_zero_no_input_expiry_end_and_disable_are_distinct(self):
        frame = self.session.tick()
        self.assertEqual(frame.audio.state, InputState.NO_INPUT)
        self.assertEqual(frame.body, Motors())
        self.submit(Source.AUDIO, Motors())
        self.assertEqual(self.session.tick().audio.state, InputState.ACTIVE)
        self.clock.now = 10.1
        self.assertEqual(self.session.tick().audio.state, InputState.EXPIRED)
        self.session.end_source(self.handles[Source.AUDIO])
        self.assertEqual(self.session.source_view(Source.AUDIO).state, InputState.ENDED)
        self.session.end_source(self.handles[Source.GAME], disabled=True)
        self.assertEqual(self.session.source_view(Source.GAME).state, InputState.DISABLED)
        self.assertEqual(self.session.tick().body, Motors())

    def test_audio_expires_without_expiring_held_game_or_trigger(self):
        self.submit(Source.AUDIO, Motors(.3, .1))
        self.submit(Source.GAME, Motors(.2, .4))
        self.submit(Source.TRIGGER, EFFECTS)
        first = self.session.tick()
        self.assertAlmostEqual(first.body.low, .5)
        self.clock.now = 1000.
        later = self.session.tick()
        self.assertEqual(later.body, Motors(.2, .4))
        self.assertEqual(later.audio.state, InputState.EXPIRED)
        self.assertEqual(later.game.state, InputState.ACTIVE)
        self.assertEqual(later.trigger.state, InputState.ACTIVE)
        self.assertEqual(later.triggers, EFFECTS)
        self.assertEqual([c[0] for c in self.sink.calls], ['body', 'triggers', 'body'])

    def test_audio_expiry_uses_capture_time_not_late_arrival(self):
        self.clock.now = 10.09
        self.submit(Source.AUDIO, Motors(.5, .2), at=10., expires_at=10.1)
        self.assertEqual(self.session.tick().body, Motors(.5, .2))
        self.clock.now = 10.1
        self.assertEqual(self.session.tick().body, Motors())

    def test_game_and_trigger_optional_deadlines_are_independent(self):
        self.submit(Source.GAME, Motors(.5, .2), expires_at=12.)
        self.submit(Source.TRIGGER, EFFECTS, expires_at=11.)
        self.session.tick()
        self.clock.now = 11.
        frame = self.session.tick()
        self.assertEqual(frame.body, Motors(.5, .2))
        self.assertEqual(frame.trigger.state, InputState.EXPIRED)
        self.assertEqual(self.sink.calls[-1][0], 'release')
        self.clock.now = 12.
        self.assertEqual(self.session.tick().game.state, InputState.EXPIRED)
        self.assertEqual(self.sink.calls[-1], ('body', BINDING, Motors()))

    def test_explicit_zero_and_trigger_release_are_separate_commands(self):
        self.make_live()
        self.submit(Source.GAME, Motors(), sequence=2)
        frame = self.session.tick()
        self.assertEqual(frame.game.state, InputState.ACTIVE)
        self.assertEqual(frame.triggers, EFFECTS)
        self.assertEqual(self.sink.calls[-1], ('body', BINDING, Motors()))
        self.submit(Source.TRIGGER, Triggers(), sequence=2)
        self.session.tick()
        self.assertEqual(self.sink.calls[-1], ('release', BINDING, None))
        self.assertEqual(self.session.source_view(Source.TRIGGER).state, InputState.ACTIVE)

    def test_sum_clamp_reports_saturation_and_can_hide_a_weaker_change(self):
        self.submit(Source.AUDIO, Motors(.8, .2))
        self.submit(Source.GAME, Motors(.4, .3))
        frame = self.session.tick()
        self.assertEqual(frame.body, Motors(1., .5))
        self.assertAlmostEqual(frame.unclipped[0], 1.2)
        self.assertEqual(frame.saturated, (True, False))
        self.submit(Source.GAME, Motors(.5, .3), sequence=2)
        next_frame = self.session.tick()
        self.assertEqual(next_frame.body, frame.body)
        self.assertGreater(next_frame.unclipped[0], frame.unclipped[0])
        self.assertEqual(len(self.sink.calls), 1)

    def test_max_policy_masks_weaker_source_without_saturation(self):
        session = HapticSession(self.sink, policy=MixPolicy.MAX, clock=self.clock)
        session.start(BINDING, CAPABILITIES)
        audio = session.open_source(Source.AUDIO, Origin.MOCK)
        game = session.open_source(Source.GAME, Origin.MOCK)
        session.submit(Request(audio, 1, 10., Motors(.8, .2), 10.1))
        session.submit(Request(game, 1, 10., Motors(.3, .6)))
        first = session.tick()
        session.submit(Request(game, 2, 10., Motors(.4, .6)))
        second = session.tick()
        self.assertEqual(first.body, Motors(.8, .6))
        self.assertEqual(second.body, first.body)
        self.assertEqual(second.unclipped, (.8, .6))
        self.assertEqual(second.saturated, (False, False))

    def test_independent_gains_and_end_transition_are_not_smoothed(self):
        self.submit(Source.AUDIO, Motors(.8, .4))
        self.submit(Source.GAME, Motors(.4, .2))
        self.session.set_gain(Source.AUDIO, .5)
        self.session.set_gain(Source.GAME, .25)
        first = self.session.tick()
        self.assertAlmostEqual(first.body.low, .5)
        self.assertAlmostEqual(first.body.high, .25)
        self.session.end_source(self.handles[Source.AUDIO])
        second = self.session.tick()
        self.assertEqual(second.body, Motors(.1, .05))
        self.assertAlmostEqual(first.body.low - second.body.low, .4)
        self.assertEqual(second.game.state, InputState.ACTIVE)

    def test_disabling_and_reopening_source_does_not_restore_previous_value(self):
        old = self.submit(Source.GAME, Motors(.5, .2))
        self.session.tick()
        self.session.end_source(self.handles[Source.GAME], disabled=True)
        self.assertEqual(self.session.submit(replace(old, sequence=2)), Admission.OLD_SOURCE)
        reopened = self.session.open_source(Source.GAME, Origin.MOCK)
        self.assertNotEqual(reopened.generation, old.handle.generation)
        frame = self.session.tick()
        self.assertEqual(frame.game.state, InputState.NO_INPUT)
        self.assertEqual(frame.body, Motors())
        self.assertEqual(self.session.submit(replace(old, sequence=3)), Admission.OLD_SOURCE)
        self.assertEqual(self.session.submit(Request(reopened, 1, 10., Motors(.1, .2))), Admission.ACCEPTED)

    def test_source_restart_does_not_reset_other_sources(self):
        self.make_live()
        previous_trigger = self.session.source_view(Source.TRIGGER)
        self.session.open_source(Source.GAME, Origin.MOCK)
        frame = self.session.tick()
        self.assertEqual(frame.body, Motors())
        self.assertEqual(frame.trigger, previous_trigger)
        self.assertEqual(frame.triggers, EFFECTS)
        self.assertEqual(self.sink.calls[-1][0], 'body')

    def test_sequence_and_event_time_reversal_are_both_rejected(self):
        current = self.submit(Source.GAME, Motors(.2, .3), sequence=3)
        for sequence, at in ((3, 10.), (2, 10.), (4, 9.9)):
            with self.subTest(sequence=sequence, at=at):
                self.assertEqual(self.session.submit(replace(current, sequence=sequence, at=at)), Admission.REVERSED)
        self.assertEqual(self.session.source_view(Source.GAME).request, current)
        self.assertEqual(self.session.submit(replace(current, sequence=4)), Admission.ACCEPTED)

    def test_future_request_is_rejected_without_consuming_sequence(self):
        request = self.request(Source.GAME, Motors(.2, .3), at=11.)
        self.assertEqual(self.session.submit(request), Admission.FUTURE)
        self.assertEqual(self.session.source_view(Source.GAME).state, InputState.NO_INPUT)
        self.clock.now = 11.
        self.assertEqual(self.session.submit(request), Admission.ACCEPTED)

    def test_expired_newer_request_removes_old_value_and_advances_order(self):
        self.submit(Source.AUDIO, Motors(.6, .4), sequence=1, expires_at=11.)
        stale = self.request(Source.AUDIO, Motors(.8, .8), sequence=2, expires_at=10.1)
        self.clock.now = 10.2
        self.assertEqual(self.session.submit(stale), Admission.EXPIRED)
        self.assertEqual(self.session.tick().body, Motors())
        self.assertEqual(self.session.submit(replace(stale, sequence=1, expires_at=11.)), Admission.REVERSED)

    def test_equal_audio_times_do_not_extend_existing_expiry(self):
        self.submit(Source.AUDIO, Motors(.2, .4), sequence=1, at=10., expires_at=10.1)
        self.clock.now = 10.09
        self.submit(Source.AUDIO, Motors(.3, .5), sequence=2, at=10., expires_at=10.1)
        self.clock.now = 10.1
        self.assertEqual(self.session.tick().audio.state, InputState.EXPIRED)

    def test_stop_invalidates_late_requests_and_restart_uses_new_session(self):
        request = self.submit(Source.GAME, Motors(.5, .2))
        self.session.tick()
        self.assertTrue(self.session.stop())
        self.assertEqual(self.session.submit(replace(request, sequence=2)), Admission.INACTIVE)
        calls = list(self.sink.calls)
        self.assertTrue(self.session.stop())
        self.assertEqual(self.sink.calls, calls)
        self.session.start(BINDING, CAPABILITIES)
        new_handle = self.session.open_source(Source.GAME, Origin.MOCK)
        self.assertNotEqual(new_handle.session, request.handle.session)
        self.assertEqual(self.session.submit(replace(request, sequence=3)), Admission.WRONG_SESSION)
        self.assertEqual(self.session.tick().body, Motors())

    def test_handle_from_different_coordinator_cannot_enter_same_binding(self):
        old = self.request(Source.GAME, Motors(.9, .9))
        other = HapticSession(RecordingSink(), policy=MixPolicy.MAX, clock=self.clock)
        other.start(BINDING, CAPABILITIES)
        other.open_source(Source.GAME, Origin.MOCK)
        self.assertEqual(other.submit(old), Admission.WRONG_SESSION)

    def test_wrong_target_logical_device_connection_or_slot_is_rejected(self):
        request = self.request(Source.GAME, Motors(.8, .3))
        changes = ({'target_game': 'mock-other-game'}, {'logical_controller': 'mock-other-logical'},
                   {'physical_device': 'mock-physical:B'}, {'connection_generation': 2}, {'slot': 1})
        for change in changes:
            with self.subTest(change=change):
                handle = replace(request.handle, binding=replace(BINDING, **change))
                self.assertEqual(self.session.submit(replace(request, handle=handle)), Admission.WRONG_SESSION)
        self.assertEqual(self.session.tick().body, Motors())

    def test_disconnect_records_absence_without_zero_or_release_to_reused_slot(self):
        self.make_live()
        old = self.request(Source.GAME, Motors(.8, .8), sequence=2)
        calls = list(self.sink.calls)
        self.assertTrue(self.session.disconnect(BINDING))
        self.assertEqual(self.session.phase, Phase.DISCONNECTED)
        self.assertEqual(self.session.body_state, OutputState.ABSENT)
        self.assertEqual(self.session.trigger_state, OutputState.ABSENT)
        self.assertTrue(self.session.retry_cleanup())
        self.assertTrue(self.session.stop())
        self.assertEqual(self.sink.calls, calls)
        self.assertEqual(self.session.submit(old), Admission.INACTIVE)
        with self.assertRaises(ValueError):
            self.session.start(BINDING, CAPABILITIES)
        new_binding = replace(BINDING, physical_device='mock-physical:B')
        self.session.start(new_binding, CAPABILITIES)
        self.session.open_source(Source.GAME, Origin.MOCK)
        self.assertEqual(self.session.submit(old), Admission.WRONG_SESSION)
        self.assertFalse(self.session.disconnect(BINDING))
        self.session.tick()
        self.assertEqual(self.sink.calls[-1], ('body', new_binding, Motors()))

    def test_reconnect_and_slot_move_need_new_connection_generation(self):
        self.session.stop()
        with self.assertRaises(ValueError):
            self.session.start(replace(BINDING, slot=1), CAPABILITIES)
        self.session.start(replace(BINDING, connection_generation=2, slot=1), CAPABILITIES)
        self.session.disconnect(self.session.binding)
        self.session.start(replace(BINDING, connection_generation=3, slot=1), CAPABILITIES)
        self.assertEqual(self.session.phase, Phase.RUNNING)

    def test_unknown_and_unsupported_trigger_support_are_distinct(self):
        for support, expected in ((Support.UNKNOWN, Admission.UNKNOWN_CAPABILITY),
                                  (Support.UNSUPPORTED, Admission.UNSUPPORTED)):
            with self.subTest(support=support):
                self.session.stop()
                self.session.start(BINDING, replace(CAPABILITIES, recoil=support))
                handle = self.session.open_source(Source.TRIGGER, Origin.MOCK)
                result = self.session.submit(Request(handle, 1, 10., EFFECTS))
                self.assertEqual(result, expected)
                self.assertEqual(self.session.tick().trigger.state, InputState.NO_INPUT)
                self.assertFalse(any(c[0] == 'triggers' for c in self.sink.calls))

    def test_release_support_required_before_accepting_any_effect(self):
        self.session.stop()
        self.session.start(BINDING, replace(CAPABILITIES, release=Support.UNKNOWN))
        handle = self.session.open_source(Source.TRIGGER, Origin.USER_PRESET)
        self.assertEqual(self.session.submit(Request(handle, 1, 10., EFFECTS)), Admission.UNKNOWN_CAPABILITY)
        self.session.tick()
        self.assertEqual(self.session.trigger_state, OutputState.UNOWNED)

    def test_rejected_effect_keeps_last_accepted_effect_until_explicit_release(self):
        self.session.stop()
        self.session.start(BINDING, replace(CAPABILITIES, recoil=Support.UNSUPPORTED))
        handle = self.session.open_source(Source.TRIGGER, Origin.MOCK)
        resistance = Triggers(Effect(EffectKind.RESISTANCE, .3))
        self.assertEqual(self.session.submit(Request(handle, 1, 10., resistance)), Admission.ACCEPTED)
        self.assertEqual(self.session.submit(Request(handle, 2, 10., EFFECTS)), Admission.UNSUPPORTED)
        self.assertEqual(self.session.tick().triggers, resistance)
        self.assertEqual(self.session.submit(Request(handle, 2, 10., Triggers())), Admission.ACCEPTED)
        self.session.tick()
        self.assertEqual(self.sink.calls[-1][0], 'release')

    def test_output_frame_and_output_origin_cannot_be_used_as_input(self):
        frame = self.session.tick()
        self.assertEqual(frame.origin, Origin.COORDINATOR_OUTPUT)
        with self.assertRaises(ValueError):
            self.session.submit(frame)
        for source in Source:
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.session.open_source(source, Origin.COORDINATOR_OUTPUT)
        with self.assertRaises(ValueError):
            self.session.open_source(Source.GAME, Origin.AUDIO_PIPELINE)
        with self.assertRaises(ValueError):
            Request(self.handles[Source.GAME], 1, 10., frame)

    def test_body_failure_after_possible_write_is_cleaned_even_without_success(self):
        request = self.submit(Source.GAME, Motors(.8, .3))
        self.sink.failures['body'] = 1
        with self.assertRaisesRegex(OSError, 'injected body failure'):
            self.session.tick()
        self.assertEqual(self.sink.calls, [('body', BINDING, Motors(.8, .3)),
                                         ('body', BINDING, Motors())])
        self.assertEqual(self.session.body_state, OutputState.CLEARED)
        self.assertEqual(self.session.phase, Phase.STOPPED)
        self.assertEqual(self.session.submit(replace(request, sequence=2)), Admission.INACTIVE)
        self.assertTrue(self.session.errors)

    def test_failed_trigger_write_cleans_body_and_trigger_independently(self):
        self.submit(Source.GAME, Motors(.5, .3))
        self.submit(Source.TRIGGER, EFFECTS)
        self.sink.failures['triggers'] = 1
        with self.assertRaises(OSError):
            self.session.tick()
        self.assertEqual([c[0] for c in self.sink.calls], ['body', 'triggers', 'body', 'release'])
        self.assertEqual(self.sink.calls[-2][2], Motors())
        self.assertEqual(self.session.body_state, OutputState.CLEARED)
        self.assertEqual(self.session.trigger_state, OutputState.CLEARED)

    def test_failed_body_cleanup_preserves_owner_and_retry_only_pending_resource(self):
        self.make_live()
        self.sink.failures['body'] = 1
        self.assertFalse(self.session.stop())
        self.assertEqual(self.session.phase, Phase.STOPPING)
        self.assertEqual(self.session.body_state, OutputState.UNKNOWN)
        self.assertEqual(self.session.trigger_state, OutputState.CLEARED)
        with self.assertRaises(RuntimeError):
            self.session.start(replace(BINDING, slot=1, connection_generation=2), CAPABILITIES)
        previous = len(self.sink.calls)
        self.assertTrue(self.session.retry_cleanup())
        self.assertEqual(self.sink.calls[previous:], [('body', BINDING, Motors())])
        self.assertEqual(self.session.phase, Phase.STOPPED)

    def test_pending_cleanup_public_state_cannot_be_retargeted_or_erased(self):
        self.make_live()
        self.sink.failures['body'] = 1
        self.assertFalse(self.session.stop())
        original_errors = self.session.errors
        self.assertIsInstance(original_errors, tuple)
        self.assertTrue(original_errors)
        replacements = {
            'binding': replace(BINDING, physical_device='mock-other', slot=1),
            'phase': Phase.STOPPED,
            'body_state': OutputState.CLEARED,
            'trigger_state': OutputState.UNOWNED,
            'capabilities': replace(CAPABILITIES, release=Support.UNSUPPORTED),
            'policy': MixPolicy.MAX,
            'errors': (),
        }
        for name, value in replacements.items():
            with self.subTest(field=name), self.assertRaises(AttributeError):
                setattr(self.session, name, value)
        with self.assertRaises(AttributeError):
            self.session.binding.slot = 1
        with self.assertRaises(AttributeError):
            self.session.errors.clear()
        detached_errors = self.session.errors + ('external observation',)
        self.assertEqual(self.session.errors, original_errors)
        self.assertNotEqual(self.session.errors, detached_errors)
        self.assertEqual(self.session.binding, BINDING)
        self.assertEqual(self.session.phase, Phase.STOPPING)
        self.assertEqual(self.session.body_state, OutputState.UNKNOWN)
        self.assertEqual(self.session.trigger_state, OutputState.CLEARED)
        self.assertEqual(self.session.capabilities, CAPABILITIES)
        self.assertEqual(self.session.policy, MixPolicy.SUM_CLAMP)
        previous = len(self.sink.calls)
        self.assertTrue(self.session.retry_cleanup())
        self.assertEqual(self.sink.calls[previous:], [('body', BINDING, Motors())])
        self.assertEqual(self.session.errors, original_errors)

    def test_failed_trigger_release_does_not_claim_body_zero_released_it(self):
        self.make_live()
        self.sink.failures['release'] = 2
        self.assertFalse(self.session.stop())
        self.assertEqual(self.session.body_state, OutputState.CLEARED)
        self.assertEqual(self.session.trigger_state, OutputState.UNKNOWN)
        self.assertFalse(self.session.retry_cleanup())
        self.assertEqual(self.session.phase, Phase.STOPPING)
        previous = len(self.sink.calls)
        self.assertTrue(self.session.retry_cleanup())
        self.assertEqual(self.sink.calls[previous:], [('release', BINDING, None)])
        self.assertEqual(self.session.trigger_state, OutputState.CLEARED)

    def test_disconnect_during_failed_cleanup_drops_writes_not_uncertainty(self):
        self.make_live()
        self.sink.failures['release'] = 2
        self.assertFalse(self.session.stop())
        previous = list(self.sink.calls)
        self.assertTrue(self.session.disconnect(BINDING))
        self.assertEqual(self.session.trigger_state, OutputState.ABSENT)
        self.assertTrue(self.session.retry_cleanup())
        self.assertEqual(self.sink.calls, previous)

    def test_cleanup_invalidates_handles_before_sink_and_refuses_reentrant_start(self):
        self.make_live()
        observations = []

        def on_call(kind, binding, value):
            observations.append((self.session.phase, kind))
            with self.assertRaises(RuntimeError):
                self.session.start(BINDING, CAPABILITIES)
            with self.assertRaises(RuntimeError):
                self.session.submit(self.request(Source.GAME, Motors(1., 1.), sequence=2))

        self.sink.on_call = on_call
        self.assertTrue(self.session.stop())
        self.assertEqual(observations, [(Phase.STOPPING, 'body'), (Phase.STOPPING, 'release')])
        self.assertEqual(self.session.source_view(Source.GAME).state, InputState.ENDED)

    def test_clock_regression_or_nonfinite_clock_stops_live_outputs(self):
        for invalid in (9., float('nan'), float('inf')):
            with self.subTest(invalid=invalid):
                self.setUp()
                self.make_live()
                self.clock.now = invalid
                with self.assertRaises(ValueError):
                    self.session.tick()
                self.assertEqual(self.session.phase, Phase.STOPPED)
                self.assertEqual(self.sink.calls[-2:], [('body', BINDING, Motors()), ('release', BINDING, None)])

    def test_other_thread_is_rejected_without_dispatch_or_mutation(self):
        errors = []

        def other_thread():
            try:
                self.session.tick()
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=other_thread)
        thread.start()
        thread.join(timeout=1.)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], RuntimeError)
        self.assertEqual(self.sink.calls, [])

    def test_invalid_numeric_and_payload_contracts_are_rejected(self):
        for bad in (-.01, 1.01, float('nan'), float('inf'), True, '0.5'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Motors(bad, .5)
            with self.subTest(gain=bad), self.assertRaises(ValueError):
                self.session.set_gain(Source.GAME, bad)
        for sequence in (0, -1, True, 1.5):
            with self.subTest(sequence=sequence), self.assertRaises(ValueError):
                Request(self.handles[Source.GAME], sequence, 10., Motors())
        for at in (-1., float('nan'), float('inf'), True):
            with self.subTest(at=at), self.assertRaises(ValueError):
                Request(self.handles[Source.GAME], 1, at, Motors())
        with self.assertRaises(ValueError):
            Request(self.handles[Source.AUDIO], 1, 10., Motors())
        with self.assertRaises(ValueError):
            Request(self.handles[Source.AUDIO], 1, 10., Motors(), 10.)
        with self.assertRaises(ValueError):
            Request(self.handles[Source.TRIGGER], 1, 10., Motors())
        with self.assertRaises(ValueError):
            Request(self.handles[Source.GAME], 1, 10., EFFECTS)
        with self.assertRaises(ValueError):
            Effect(EffectKind.RELEASE, .1)
        with self.assertRaises(ValueError):
            self.session.set_gain(Source.TRIGGER, .5)

    def test_binding_and_capabilities_do_not_infer_real_support(self):
        for change in ({'target_game': ''}, {'physical_device': ' '}, {'slot': True},
                       {'slot': 4}, {'connection_generation': 0}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(BINDING, **change)
        self.session.stop()
        for body_support in (Support.UNKNOWN, Support.UNSUPPORTED):
            with self.subTest(body_support=body_support), self.assertRaises(ValueError):
                self.session.start(BINDING, replace(CAPABILITIES, body=body_support))
        self.assertEqual(self.session.phase, Phase.STOPPED)
        self.assertEqual(self.sink.calls, [])


if __name__ == '__main__':
    unittest.main()
