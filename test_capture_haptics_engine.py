"""Deterministic lifecycle checks: fake capture/sink, no device I/O or sleeps."""
from collections import deque
from dataclasses import replace
import threading
import unittest

import numpy as np

from audio_haptics_adapter import AudioHapticsAdapter
from capture_haptics_engine import AudioState, CaptureHapticsEngine
from core import Controls
from haptic_session import (Admission, Binding, Capabilities, Effect, EffectKind,
                            InputState, MixPolicy, Motors, Origin, OutputState,
                            Phase, Request, Source, Support, Triggers)
from scripts.replay_haptics import FakeClock, RecordingSink
from xinput_capture import CapturePacket
from xinput_pipeline import HapticsPipeline, MotorSettings, StudioSettings


BINDING = Binding('mock-game-lifetime', 'mock-logical-1', 'mock-physical-1', 1, 0)
CAPABILITIES = Capabilities('fake sink only', *(Support.SUPPORTED for _ in range(4)))
GAME = Motors(.2, .3)
EFFECTS = Triggers(Effect(EffectKind.RESISTANCE, .4), Effect(EffectKind.RECOIL, .2))


def packet(at=10., value=12000, frames=480):
    pcm = np.full((frames, 2), value, dtype=np.int16)
    return CapturePacket(pcm.tobytes(), at, 48000, 2)


class EventSink(RecordingSink):
    def __init__(self, clock, events):
        super().__init__(clock)
        self.events = events
        self.on_call = None

    def _record(self, operation, binding, value=None):
        self.events.append(('sink', operation, value))
        if self.on_call:
            self.on_call(operation, binding, value)
        super()._record(operation, binding, value)


class FakeCapture:
    def __init__(self, events, items=()):
        self.events = events
        self.items = deque(items)
        self.on_open = self.on_read = self.on_close = None
        self.open_error = None
        self.close_failures = 0
        self.open_calls = self.read_calls = self.close_calls = 0
        self.closed = True

    def open(self):
        self.open_calls += 1
        self.closed = False
        self.events.append(('capture', 'open'))
        if self.on_open:
            self.on_open()
        if self.open_error:
            raise self.open_error

    def read(self):
        self.read_calls += 1
        self.events.append(('capture', 'read begin'))
        try:
            if self.on_read:
                self.on_read()
            value = self.items.popleft() if self.items else None
            if isinstance(value, BaseException):
                raise value
            return value
        finally:
            self.events.append(('capture', 'read end'))

    def close(self):
        self.close_calls += 1
        self.closed = True  # Same hazard as CaptureSession: not proof of cleanup.
        self.events.append(('capture', 'close'))
        if self.on_close:
            self.on_close()
        if self.close_failures:
            self.close_failures -= 1
            raise OSError('injected capture close failure')


class ProbePipeline:
    """Instrument processing entry only; it does not imitate the real DSP."""
    def __init__(self, controls, studio, motors):
        self.calls = 0
        self.on_process = None

    def process(self, pcm):
        self.calls += 1
        if self.on_process:
            self.on_process()
        return ((.4, .2) if np.any(pcm) else (0., 0.)), .5


class CaptureLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.clock.now = 10.
        self.events = []
        self.sink = EventSink(self.clock, self.events)
        self.pipelines = []
        self.engine = CaptureHapticsEngine(self.sink, policy=MixPolicy.SUM_CLAMP,
                                            clock=self.clock, adapter_factory=self.adapter_factory)
        self.engine.start(BINDING, CAPABILITIES)

    def adapter_factory(self, session, **settings):
        def pipeline_factory(*args):
            result = ProbePipeline(*args)
            self.pipelines.append(result)
            return result
        return AudioHapticsAdapter(session, pipeline_factory=pipeline_factory, **settings)

    def held_sources(self):
        game = self.engine.open_source(Source.GAME, Origin.MOCK)
        trigger = self.engine.open_source(Source.TRIGGER, Origin.MOCK)
        game_request = Request(game, 1, self.clock(), GAME)
        self.assertEqual(self.engine.submit(game_request), Admission.ACCEPTED)
        self.assertEqual(self.engine.submit(Request(trigger, 1, self.clock(), EFFECTS)), Admission.ACCEPTED)
        return game_request

    def start_capture(self, *items, **settings):
        capture = FakeCapture(self.events, items)
        self.assertTrue(self.engine.start_audio(lambda: capture, **settings))
        return capture

    def assert_held(self, frame):
        self.assertEqual(frame.body, GAME)
        self.assertEqual(frame.triggers, EFFECTS)
        self.assertEqual(frame.game.state, InputState.ACTIVE)
        self.assertEqual(frame.trigger.state, InputState.ACTIVE)
        self.assertEqual(self.engine.snapshot().phase, Phase.RUNNING)

    def test_none_before_first_packet_is_waiting_not_eof(self):
        self.held_sources()
        capture = self.start_capture(None, None)
        self.clock.now = 100.
        self.assert_held(self.engine.step())
        self.assert_held(self.engine.step())
        self.assertEqual(self.engine.snapshot().audio, AudioState.WAITING)
        self.assertEqual(capture.close_calls, 0)
        self.assertEqual(self.pipelines[0].calls, 0)

    def test_none_expires_audio_only_and_fresh_packet_can_continue(self):
        self.held_sources()
        capture = self.start_capture(packet(), None, packet(10.2), motors=MotorSettings(stale_ms=100.))
        first = self.engine.step()
        self.assertAlmostEqual(first.body.low, .6)
        self.clock.now = 10.1
        stale = self.engine.step()
        self.assert_held(stale)
        self.assertEqual(stale.audio.state, InputState.EXPIRED)
        self.assertEqual(self.engine.snapshot().audio, AudioState.STALLED)
        self.assertEqual(capture.close_calls, 0)
        self.clock.now = 10.2
        fresh = self.engine.step()
        self.assertEqual(fresh.audio.state, InputState.ACTIVE)
        self.assertEqual(self.engine.snapshot().packets, 2)
        self.assertEqual(self.pipelines[0].calls, 2)

    def test_silent_pcm_is_active_zero_not_starvation(self):
        self.held_sources()
        capture = self.start_capture(packet(value=0))
        frame = self.engine.step()
        self.assert_held(frame)
        self.assertEqual(frame.audio.state, InputState.ACTIVE)
        self.assertEqual(frame.audio.request.value, Motors())
        self.assertEqual(self.engine.snapshot().audio, AudioState.ACTIVE)
        self.assertEqual(self.engine.snapshot().packets, 1)
        self.assertEqual(capture.close_calls, 0)

    def test_capture_error_removes_audio_before_capture_cleanup(self):
        self.held_sources()
        capture = self.start_capture(packet(), OSError('read failed'))
        self.engine.step()
        self.events.clear()
        frame = self.engine.step()
        self.assert_held(frame)
        self.assertEqual(self.engine.snapshot().audio, AudioState.ERROR)
        self.assertEqual(frame.audio.state, InputState.ENDED)
        self.assertEqual(self.events[-2:], [('sink', 'body', GAME), ('capture', 'close')])
        self.assertEqual(capture.close_calls, 1)
        self.assertTrue(any('read failed' in e for e in self.engine.snapshot().errors))

    def test_fake_read_eof_is_normal_end_and_does_not_stop_other_sources(self):
        self.held_sources()
        capture = self.start_capture(packet(), EOFError('fake finite replay complete'))
        self.engine.step()
        frame = self.engine.step()
        self.assert_held(frame)
        self.assertEqual(self.engine.snapshot().audio, AudioState.ENDED)
        self.assertEqual(self.engine.snapshot().errors, ())
        self.assertEqual(capture.close_calls, 1)

    def test_dsp_eof_error_is_processing_error_not_normal_capture_end(self):
        self.held_sources()
        capture = self.start_capture(packet())

        def fail():
            raise EOFError('DSP failure, not capture EOF')

        self.pipelines[0].on_process = fail
        self.assert_held(self.engine.step())
        self.assertEqual(self.engine.snapshot().audio, AudioState.ERROR)
        self.assertTrue(any('DSP failure' in e for e in self.engine.snapshot().errors))
        self.assertEqual(capture.close_calls, 1)

    def test_dsp_error_ends_only_audio(self):
        self.held_sources()
        capture = self.start_capture(packet())

        def fail():
            raise ValueError('injected processing error')

        self.pipelines[0].on_process = fail
        self.assert_held(self.engine.step())
        self.assertEqual(self.engine.snapshot().audio, AudioState.ERROR)
        self.assertEqual(capture.close_calls, 1)
        self.assertFalse(self.engine.snapshot().capture_cleanup_pending)

    def test_malformed_packet_is_rejected_before_dsp(self):
        self.held_sources()
        for malformed in (replace(packet(), channels=1), replace(packet(), sample_rate=96000),
                          replace(packet(), pcm=b'\0'), replace(packet(), pcm=b''),
                          replace(packet(), pcm=bytearray(4))):
            with self.subTest(packet=malformed):
                capture = self.start_capture(malformed)
                self.assert_held(self.engine.step())
                self.assertEqual(self.pipelines[-1].calls, 0)
                self.assertEqual(self.engine.snapshot().audio, AudioState.ERROR)
                self.assertEqual(capture.close_calls, 1)

    def test_stale_future_and_reversed_packets_do_not_enter_dsp(self):
        capture = self.start_capture(packet(9.), packet(11.), packet(), packet(9.99))
        for expected in (Admission.EXPIRED, Admission.FUTURE):
            self.engine.step()
            self.assertEqual(self.engine.snapshot().last_admission, expected)
            self.assertEqual(self.pipelines[0].calls, 0)
        self.engine.step()
        self.engine.step()
        self.assertEqual(self.engine.snapshot().last_admission, Admission.REVERSED)
        self.assertEqual(self.engine.snapshot().packets, 1)
        self.assertEqual(self.pipelines[0].calls, 1)
        self.assertEqual(capture.close_calls, 0)

    def test_explicit_end_audio_keeps_game_and_trigger(self):
        self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        self.events.clear()
        self.assert_held(self.engine.end_audio())
        self.assertEqual(self.events, [('sink', 'body', GAME), ('capture', 'close')])
        self.assertEqual(self.engine.snapshot().audio, AudioState.ENDED)
        self.assertEqual(capture.close_calls, 1)

    def test_global_stop_clears_body_and_triggers_before_capture_close(self):
        old_request = self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        self.events.clear()
        self.assertTrue(self.engine.stop())
        self.assertEqual(self.events, [('sink', 'body', Motors()),
                                      ('sink', 'release_triggers', None), ('capture', 'close')])
        self.assertEqual(self.engine.snapshot().phase, Phase.STOPPED)
        self.assertEqual(self.engine.snapshot().audio, AudioState.STOPPED)
        before = list(self.events)
        self.assertIsNone(self.engine.step())
        self.assertEqual(self.engine.submit(replace(old_request, sequence=2)), Admission.INACTIVE)
        self.assertEqual(self.events, before)
        self.assertEqual(capture.read_calls, 1)

    def test_capture_close_failure_retains_owner_despite_closed_flag_until_explicit_retry(self):
        self.held_sources()
        capture = self.start_capture(packet(), OSError('read failure'))
        capture.close_failures = 1
        self.engine.step()
        self.assert_held(self.engine.step())
        self.assertTrue(capture.closed)
        self.assertTrue(self.engine.snapshot().capture_cleanup_pending)
        self.assertEqual(capture.close_calls, 1)
        with self.assertRaises(RuntimeError):
            self.start_capture(packet())
        with self.assertRaises(RuntimeError):
            self.engine.start(BINDING, CAPABILITIES)
        self.assert_held(self.engine.step())
        self.assertEqual(capture.close_calls, 1, 'ordinary ticks must not silently retry close')
        self.assertTrue(self.engine.retry_cleanup())
        self.assertEqual(capture.close_calls, 2)
        self.assertFalse(self.engine.snapshot().capture_cleanup_pending)
        fresh = self.start_capture(packet())
        self.assertIsNot(fresh, capture)

    def test_output_cleanup_failure_blocks_new_session_and_audio_until_retry(self):
        self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        self.sink.fail = {'body', 'release_triggers'}
        self.assertFalse(self.engine.stop())
        state = self.engine.snapshot()
        self.assertEqual(state.phase, Phase.STOPPING)
        self.assertEqual(state.body, OutputState.UNKNOWN)
        self.assertEqual(state.triggers, OutputState.UNKNOWN)
        self.assertEqual(capture.close_calls, 1)
        for action in (lambda: self.engine.start(BINDING, CAPABILITIES),
                       lambda: self.start_capture(packet())):
            with self.assertRaises(RuntimeError):
                action()
        self.sink.fail = {'release_triggers'}
        self.assertFalse(self.engine.retry_cleanup())
        self.assertEqual(self.engine.snapshot().body, OutputState.CLEARED)
        before = len(self.sink.calls)
        self.sink.fail.clear()
        self.assertTrue(self.engine.retry_cleanup())
        self.assertEqual([c['operation'] for c in self.sink.calls[before:]], ['release_triggers'])
        self.engine.start(BINDING, CAPABILITIES)

    def test_capture_and_output_cleanup_obligations_both_must_clear(self):
        self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        capture.close_failures = 2
        self.sink.fail = {'release_triggers'}
        self.assertFalse(self.engine.stop())
        self.sink.fail.clear()
        self.assertFalse(self.engine.retry_cleanup())
        self.assertEqual(self.engine.snapshot().phase, Phase.STOPPED)
        self.assertTrue(self.engine.snapshot().capture_cleanup_pending)
        with self.assertRaises(RuntimeError):
            self.engine.start(BINDING, CAPABILITIES)
        self.assertTrue(self.engine.retry_cleanup())
        self.engine.start(BINDING, CAPABILITIES)

    def test_sink_failure_during_tick_globally_invalidates_and_closes_capture(self):
        request = self.held_sources()
        capture = self.start_capture(packet())
        self.sink.fail = {'body'}
        self.assertIsNone(self.engine.step())
        self.assertEqual(self.engine.snapshot().phase, Phase.STOPPING)
        self.assertEqual(self.engine.snapshot().audio, AudioState.STOPPED)
        self.assertEqual(capture.close_calls, 1)
        self.assertEqual(self.engine.submit(replace(request, sequence=2)), Admission.INACTIVE)
        self.sink.fail.clear()
        self.assertTrue(self.engine.retry_cleanup())

    def test_caught_sink_reentry_cannot_partially_retire_active_audio(self):
        self.held_sources()
        capture = self.start_capture(packet())
        rejected = []

        def on_call(operation, binding, value):
            for action in (self.engine.stop, self.engine.end_audio):
                with self.assertRaises(RuntimeError):
                    action()
                rejected.append((operation, action.__name__))

        self.sink.on_call = on_call
        frame = self.engine.step()
        self.assertEqual(frame.audio.state, InputState.ACTIVE)
        self.assertEqual(frame.triggers, EFFECTS)
        self.assertAlmostEqual(frame.body.low, .6)
        self.assertEqual(self.engine.snapshot().audio, AudioState.ACTIVE)
        self.assertEqual(self.engine.snapshot().phase, Phase.RUNNING)
        self.assertFalse(self.engine.snapshot().capture_cleanup_pending)
        self.assertEqual(capture.close_calls, 0)
        self.assertEqual(len(rejected), 4)  # body and triggers each reject two calls
        self.sink.on_call = None
        self.events.clear()
        self.assertTrue(self.engine.stop())
        self.assertEqual(self.events, [('sink', 'body', Motors()),
                                      ('sink', 'release_triggers', None), ('capture', 'close')])

    def test_sink_interrupt_during_audio_end_globally_stops_and_propagates(self):
        self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        interruption = KeyboardInterrupt('interrupt while applying audio removal')

        def interrupt_once(operation, binding, value):
            if operation == 'body' and value == GAME:
                self.sink.on_call = None
                raise interruption

        self.sink.on_call = interrupt_once
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.engine.end_audio()
        self.assertIs(caught.exception, interruption)
        state = self.engine.snapshot()
        self.assertEqual(state.phase, Phase.STOPPED)
        self.assertEqual(state.audio, AudioState.STOPPED)
        self.assertEqual(state.body, OutputState.CLEARED)
        self.assertEqual(state.triggers, OutputState.CLEARED)
        self.assertEqual(capture.close_calls, 1)
        self.assertEqual(self.events[-3:], [('sink', 'body', Motors()),
                                          ('sink', 'release_triggers', None), ('capture', 'close')])

    def test_sink_interrupt_in_start_error_render_stops_existing_game_and_trigger(self):
        game_request = self.held_sources()
        self.engine.step()  # Both output resources are owned before start fails.
        updated = Motors(.3, .4)
        self.engine.submit(replace(game_request, sequence=2, value=updated))
        capture = FakeCapture(self.events)
        capture.open_error = OSError('capture open failure')
        interruption = KeyboardInterrupt('interrupt in start error handler')

        def interrupt_once(operation, binding, value):
            if operation == 'body' and value == updated:
                self.sink.on_call = None
                raise interruption

        self.sink.on_call = interrupt_once
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.engine.start_audio(lambda: capture)
        self.assertIs(caught.exception, interruption)
        state = self.engine.snapshot()
        self.assertEqual(state.phase, Phase.STOPPED)
        self.assertEqual(state.body, OutputState.CLEARED)
        self.assertEqual(state.triggers, OutputState.CLEARED)
        self.assertEqual(capture.close_calls, 1)
        self.assertEqual(self.events[-3:], [('sink', 'body', Motors()),
                                          ('sink', 'release_triggers', None), ('capture', 'close')])

    def test_adapter_cleanup_failure_cannot_prevent_output_stop_and_retains_owner(self):
        failed = [True]
        adapters = []

        def factory(session, **settings):
            adapter = self.adapter_factory(session, **settings)
            original_close = adapter.close

            def close():
                self.events.append(('adapter', 'close'))
                if failed[0]:
                    raise OSError('injected adapter close failure')
                return original_close()

            adapter.close = close
            adapters.append(adapter)
            return adapter

        self.engine = CaptureHapticsEngine(self.sink, policy=MixPolicy.SUM_CLAMP,
                                            clock=self.clock, adapter_factory=factory)
        self.engine.start(BINDING, CAPABILITIES)
        self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        self.events.clear()
        with self.assertRaisesRegex(OSError, 'adapter close failure'):
            self.engine.stop()
        self.assertEqual(self.events, [('sink', 'body', Motors()),
                                      ('sink', 'release_triggers', None),
                                      ('adapter', 'close'), ('capture', 'close')])
        state = self.engine.snapshot()
        self.assertEqual(state.phase, Phase.STOPPED)
        self.assertEqual(state.body, OutputState.CLEARED)
        self.assertEqual(state.triggers, OutputState.CLEARED)
        self.assertTrue(state.adapter_cleanup_pending)
        self.assertFalse(state.capture_cleanup_pending)
        self.assertTrue(any('adapter close failure' in error for error in state.errors))
        with self.assertRaises(RuntimeError):
            self.engine.start(BINDING, CAPABILITIES)
        with self.assertRaises(RuntimeError):
            self.start_capture(packet())
        failed[0] = False
        before = len(self.events)
        self.assertTrue(self.engine.retry_cleanup())
        self.assertEqual(self.events[before:], [('adapter', 'close')])
        self.assertEqual(len(adapters), 1)
        self.assertFalse(self.engine.snapshot().adapter_cleanup_pending)
        self.assertEqual(capture.close_calls, 1)
        self.engine.start(BINDING, CAPABILITIES)

    def test_snapshot_exposes_body_and_trigger_cleanup_failure_details(self):
        self.held_sources()
        self.start_capture(packet())
        self.engine.step()
        self.sink.fail = {'body', 'release_triggers'}
        self.assertFalse(self.engine.stop())
        errors = self.engine.snapshot().errors
        self.assertTrue(any('body_state cleanup' in e and 'body failure' in e for e in errors))
        self.assertTrue(any('trigger_state cleanup' in e and 'release_triggers failure' in e for e in errors))
        self.sink.fail.clear()
        self.assertTrue(self.engine.retry_cleanup())

    def test_capture_close_interrupt_on_audio_end_stops_outputs_and_retains_capture(self):
        self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        interruption = KeyboardInterrupt('interrupt capture close')

        def interrupt_once():
            capture.on_close = None
            raise interruption

        capture.on_close = interrupt_once
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.engine.end_audio()
        self.assertIs(caught.exception, interruption)
        state = self.engine.snapshot()
        self.assertEqual(state.phase, Phase.STOPPED)
        self.assertEqual(state.body, OutputState.CLEARED)
        self.assertEqual(state.triggers, OutputState.CLEARED)
        self.assertTrue(state.capture_cleanup_pending)
        self.assertEqual(capture.close_calls, 1)
        with self.assertRaises(RuntimeError):
            self.engine.start(BINDING, CAPABILITIES)
        self.assertIsNone(self.engine.step())
        self.assertEqual(capture.close_calls, 1)
        self.assertTrue(self.engine.retry_cleanup())
        self.assertEqual(capture.close_calls, 2)
        self.assertFalse(self.engine.snapshot().capture_cleanup_pending)

    def test_capture_close_interrupt_during_retry_stops_held_outputs(self):
        self.held_sources()
        capture = self.start_capture(packet(), OSError('read failed'))
        capture.close_failures = 1
        self.engine.step()
        self.assert_held(self.engine.step())
        interruption = KeyboardInterrupt('interrupt cleanup retry')

        def interrupt_once():
            capture.on_close = None
            raise interruption

        capture.on_close = interrupt_once
        with self.assertRaises(KeyboardInterrupt) as caught:
            self.engine.retry_cleanup()
        self.assertIs(caught.exception, interruption)
        state = self.engine.snapshot()
        self.assertEqual(state.phase, Phase.STOPPED)
        self.assertEqual(state.body, OutputState.CLEARED)
        self.assertEqual(state.triggers, OutputState.CLEARED)
        self.assertTrue(state.capture_cleanup_pending)
        self.assertEqual(capture.close_calls, 2)
        self.assertTrue(self.engine.retry_cleanup())
        self.assertEqual(capture.close_calls, 3)
        self.assertFalse(self.engine.snapshot().capture_cleanup_pending)

    def test_capture_open_failure_isolated_and_failed_owner_preserved(self):
        self.held_sources()
        capture = FakeCapture(self.events)
        capture.open_error = OSError('open failed after partial acquisition')
        capture.close_failures = 1
        self.assertFalse(self.engine.start_audio(lambda: capture))
        self.assertEqual(capture.open_calls, 1)
        self.assertEqual(capture.close_calls, 1)
        self.assertEqual(self.engine.snapshot().audio, AudioState.ERROR)
        self.assertTrue(self.engine.snapshot().capture_cleanup_pending)
        self.assert_held(self.engine.step())
        self.assertEqual(capture.close_calls, 1)
        self.assertTrue(self.engine.retry_cleanup())

    def test_capture_factory_failure_ends_new_audio_without_touching_other_sources(self):
        self.held_sources()

        def fail():
            raise OSError('factory failed')

        self.assertFalse(self.engine.start_audio(fail))
        self.assertEqual(self.engine.snapshot().audio, AudioState.ERROR)
        self.assertFalse(self.engine.snapshot().capture_cleanup_pending)
        self.assert_held(self.engine.step())
        self.start_capture(packet())

    def test_stop_during_open_defers_close_and_blocks_restart(self):
        self.held_sources()
        self.engine.step()
        capture = FakeCapture(self.events, [packet()])

        def on_open():
            self.assertFalse(self.engine.stop())
            self.assertEqual(capture.close_calls, 0)
            with self.assertRaises(RuntimeError):
                self.engine.start(BINDING, CAPABILITIES)
            with self.assertRaises(RuntimeError):
                self.start_capture(packet())

        capture.on_open = on_open
        self.assertFalse(self.engine.start_audio(lambda: capture))
        self.assertEqual(capture.close_calls, 1)
        self.assertEqual(capture.read_calls, 0)
        self.assertEqual(self.engine.snapshot().phase, Phase.STOPPED)

    def test_stop_during_read_drops_late_packet_before_dsp_and_closes_after_return(self):
        self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        capture.items.append(packet())

        def on_read():
            self.assertFalse(self.engine.stop())
            self.assertEqual(capture.close_calls, 0)
            with self.assertRaises(RuntimeError):
                self.engine.start(BINDING, CAPABILITIES)

        capture.on_read = on_read
        self.events.clear()
        self.assertIsNone(self.engine.step())
        self.assertEqual(self.pipelines[0].calls, 1)
        self.assertEqual(self.events[-2:], [('capture', 'read end'), ('capture', 'close')])
        self.assertEqual(self.engine.snapshot().packets, 1)
        self.assertEqual(self.engine.snapshot().phase, Phase.STOPPED)

    def test_end_during_read_drops_late_packet_while_game_and_trigger_continue(self):
        self.held_sources()
        capture = self.start_capture(packet())

        def on_read():
            self.assert_held(self.engine.end_audio())
            self.assertEqual(capture.close_calls, 0)

        capture.on_read = on_read
        self.assert_held(self.engine.step())
        self.assertEqual(self.pipelines[0].calls, 0)
        self.assertEqual(capture.close_calls, 1)
        self.assertEqual(self.engine.snapshot().audio, AudioState.ENDED)

    def test_stop_during_processing_rejects_late_result(self):
        self.held_sources()
        capture = self.start_capture(packet())
        self.engine.step()
        capture.items.append(packet())
        self.pipelines[0].on_process = self.engine.stop
        before = len(self.sink.calls)
        self.assertIsNone(self.engine.step())
        self.assertEqual(self.engine.snapshot().phase, Phase.STOPPED)
        self.assertEqual(self.engine.snapshot().packets, 1)
        self.assertEqual([c['operation'] for c in self.sink.calls[before:]], ['body', 'release_triggers'])
        self.assertEqual(capture.close_calls, 1)

    def test_late_read_error_after_stop_cannot_change_stop_into_audio_error(self):
        capture = self.start_capture(OSError('late read error'))
        capture.on_read = self.engine.stop
        self.assertIsNone(self.engine.step())
        self.assertEqual(self.engine.snapshot().audio, AudioState.STOPPED)
        self.assertEqual(self.engine.snapshot().phase, Phase.STOPPED)
        self.assertEqual(capture.close_calls, 1)

    def test_close_callback_cannot_restart_or_start_another_capture(self):
        capture = self.start_capture(packet())
        self.engine.step()

        def on_close():
            with self.assertRaises(RuntimeError):
                self.engine.start(BINDING, CAPABILITIES)
            with self.assertRaises(RuntimeError):
                self.start_capture(packet())
            with self.assertRaises(RuntimeError):
                self.engine.step()

        capture.on_close = on_close
        self.assertTrue(self.engine.stop())

    def test_restart_resets_audio_generation_and_rejects_old_external_handles(self):
        old_request = self.held_sources()
        old_capture = self.start_capture(packet())
        self.engine.step()
        self.assertTrue(self.engine.stop())
        self.engine.start(BINDING, CAPABILITIES)
        self.assertEqual(self.engine.submit(replace(old_request, sequence=2)), Admission.WRONG_SESSION)
        fresh = self.start_capture(packet(value=0))
        frame = self.engine.step()
        self.assertEqual(frame.body, Motors())
        self.assertEqual(frame.game.state, InputState.NO_INPUT)
        self.assertEqual(self.engine.snapshot().packets, 1)
        self.assertEqual(old_capture.read_calls, 1)
        self.assertEqual(fresh.read_calls, 1)
        self.assertEqual(len(self.pipelines), 2)

    def test_snapshot_is_immutable_and_audio_source_cannot_be_injected_externally(self):
        with self.assertRaises(ValueError):
            self.engine.open_source(Source.AUDIO, Origin.AUDIO_PIPELINE)
        snapshot = self.engine.snapshot()
        with self.assertRaises(AttributeError):
            snapshot.phase = Phase.STOPPED
        self.assertIsInstance(snapshot.errors, tuple)

    def test_other_thread_cannot_step_or_stop_or_restart(self):
        capture = self.start_capture(packet())
        errors = []

        def worker():
            for action in (self.engine.step, self.engine.stop,
                           lambda: self.engine.start(BINDING, CAPABILITIES)):
                try:
                    action()
                except Exception as exc:
                    errors.append(exc)

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join(timeout=1.)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(errors), 3)
        self.assertTrue(all(isinstance(e, RuntimeError) for e in errors))
        self.assertEqual(capture.read_calls, 0)
        self.assertEqual(capture.close_calls, 0)

    def test_real_pipeline_capture_bytes_match_direct_output_then_starvation_isolated(self):
        clock = FakeClock()
        clock.now = 10.
        sink = RecordingSink(clock)
        engine = CaptureHapticsEngine(sink, policy=MixPolicy.MAX, clock=clock)
        engine.start(BINDING, CAPABILITIES)
        controls = Controls(bypass=False)
        studio = StudioSettings(mode=2, gate=0)
        motors = MotorSettings(stale_ms=100.)
        source = packet(value=25000, frames=960)
        capture = FakeCapture([], [source, None])
        self.assertTrue(engine.start_audio(lambda: capture, controls=controls, studio=studio, motors=motors))
        direct = HapticsPipeline(controls, studio, motors)
        values, _ = direct.process(np.frombuffer(source.pcm, '<i2').reshape(-1, 2))
        first = engine.step()
        self.assertEqual(first.body, Motors(*values))
        self.assertEqual(first.audio.request.at, source.captured_at)
        self.assertEqual(first.audio.request.expires_at, 10.1)
        game = engine.open_source(Source.GAME, Origin.MOCK)
        trigger = engine.open_source(Source.TRIGGER, Origin.MOCK)
        engine.submit(Request(game, 1, clock(), GAME))
        engine.submit(Request(trigger, 1, clock(), EFFECTS))
        clock.now = 10.1
        after = engine.step()
        self.assertEqual(after.body, GAME)
        self.assertEqual(after.triggers, EFFECTS)
        self.assertEqual(engine.snapshot().audio, AudioState.STALLED)
        self.assertTrue(engine.stop())


if __name__ == '__main__':
    unittest.main()
