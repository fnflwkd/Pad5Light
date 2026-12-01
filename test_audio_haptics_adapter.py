"""Offline wiring and lifecycle tests; real DSP, synthetic PCM, fake outputs.

Two real pipeline instances prove wiring equivalence, not independent DSP
correctness. The separate verify_xinput_chain runner supplies that evidence.
"""
from dataclasses import replace
import threading
import unittest

import numpy as np

from audio_haptics_adapter import AudioHapticsAdapter
from core import Controls
from haptic_session import (Admission, Binding, Capabilities, Effect, EffectKind,
                            HapticSession, InputState, MixPolicy, Motors, Origin,
                            Phase, Request, Source, Support, Triggers)
from scripts.replay_haptics import FakeClock, RecordingSink
from xinput_pipeline import HapticsPipeline, MotorSettings, StudioSettings


BINDING = Binding('synthetic-game', 'mock-logical-1', 'mock-physical-1', 1, 0)
CAPABILITIES = Capabilities('fake sink only', *(Support.SUPPORTED for _ in range(4)))
TRIGGERS = Triggers(Effect(EffectKind.RESISTANCE, .4), Effect(EffectKind.RECOIL, .2))
PCM = np.full((480, 2), 12000, dtype=np.int16)


class ProbePipeline:
    """No DSP imitation: exposes whether a stateful processor was entered."""
    def __init__(self, controls, studio, motors):
        self.settings = controls, studio, motors
        self.calls = []
        self.on_process = None
        self.result = ((.4, .2), .5)

    def process(self, pcm):
        self.calls.append(pcm)
        if self.on_process is not None:
            self.on_process()
        return self.result


class AudioAdapterTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.clock.now = 10.
        self.sink = RecordingSink(self.clock)
        self.session = HapticSession(self.sink, policy=MixPolicy.SUM_CLAMP, clock=self.clock)
        self.session.start(BINDING, CAPABILITIES)
        self.pipelines = []

    def factory(self, controls, studio, motors):
        pipeline = ProbePipeline(controls, studio, motors)
        self.pipelines.append(pipeline)
        return pipeline

    def adapter(self, **kwargs):
        return AudioHapticsAdapter(self.session, pipeline_factory=self.factory, **kwargs)

    def held_sources(self):
        game = self.session.open_source(Source.GAME, Origin.MOCK)
        trigger = self.session.open_source(Source.TRIGGER, Origin.MOCK)
        self.assertEqual(self.session.submit(Request(game, 1, self.clock(), Motors(.2, .3))), Admission.ACCEPTED)
        self.assertEqual(self.session.submit(Request(trigger, 1, self.clock(), TRIGGERS)), Admission.ACCEPTED)
        return game, trigger

    def process(self, adapter, *, sequence=1, captured_at=10., **kwargs):
        return adapter.process(PCM, sequence=sequence, captured_at=captured_at, **kwargs)

    def test_open_and_submit_do_not_write_sink_before_tick(self):
        adapter = self.adapter()
        self.assertEqual(adapter.handle.origin, Origin.AUDIO_PIPELINE)
        self.assertEqual(adapter.handle.source, Source.AUDIO)
        self.assertEqual(len(self.pipelines), 1)
        result = self.process(adapter)
        self.assertEqual(self.sink.calls, [])
        self.assertTrue(result.processed)
        self.assertEqual(result.admission, Admission.ACCEPTED)
        self.assertEqual(result.request.value, Motors(.4, .2))
        self.assertEqual(result.peak, .5)
        self.assertEqual(self.session.tick().body, result.request.value)
        self.assertEqual(len(self.sink.calls), 1)

    def test_preflight_checks_do_not_replace_input_or_reserve_sequence(self):
        adapter = self.adapter()
        accepted = self.process(adapter).request
        original = self.session.source_view(Source.AUDIO)
        proposal = replace(accepted, sequence=2, value=Motors(.8, .7))
        self.assertEqual(self.session.check_request(proposal), Admission.ACCEPTED)
        self.assertEqual(self.session.check_request(proposal), Admission.ACCEPTED)
        self.assertEqual(self.session.source_view(Source.AUDIO), original)
        self.assertEqual(self.session.check_request(accepted), Admission.REVERSED)
        self.assertEqual(self.session.check_request(replace(proposal, at=11., expires_at=11.15)), Admission.FUTURE)
        self.assertEqual(self.session.source_view(Source.AUDIO), original)
        self.assertEqual(self.session.submit(proposal), Admission.ACCEPTED)
        self.assertEqual(self.session.source_view(Source.AUDIO).request, proposal)

    def test_expired_preflight_does_not_consume_order_but_submit_still_does(self):
        adapter = self.adapter()
        accepted = self.process(adapter).request
        original = self.session.source_view(Source.AUDIO)
        candidate = replace(accepted, sequence=2, at=10.01, expires_at=10.02)
        self.clock.now = 10.03
        self.assertEqual(self.session.check_request(candidate), Admission.EXPIRED)
        self.assertEqual(self.session.source_view(Source.AUDIO), original)
        self.assertEqual(self.session.submit(candidate), Admission.EXPIRED)
        view = self.session.source_view(Source.AUDIO)
        self.assertEqual(view.state, InputState.EXPIRED)
        self.assertEqual(view.request, candidate)
        self.assertEqual(self.session.check_request(accepted), Admission.REVERSED)

    def test_future_stale_and_reversed_packets_never_enter_dsp(self):
        adapter = self.adapter()
        pipeline = self.pipelines[0]
        for at, expected in ((11., Admission.FUTURE), (9., Admission.EXPIRED)):
            with self.subTest(at=at):
                result = self.process(adapter, captured_at=at)
                self.assertEqual(result.admission, expected)
                self.assertFalse(result.processed)
                self.assertIsNone(result.request)
                self.assertIsNone(result.peak)
                self.assertEqual(pipeline.calls, [])
        self.process(adapter, sequence=3)
        for sequence, at in ((3, 10.), (2, 10.), (4, 9.99)):
            with self.subTest(sequence=sequence, at=at):
                result = self.process(adapter, sequence=sequence, captured_at=at)
                self.assertEqual(result.admission, Admission.REVERSED)
                self.assertFalse(result.processed)
                self.assertEqual(len(pipeline.calls), 1)
        self.assertEqual(len(self.pipelines), 1)

    def test_old_source_or_session_never_enters_dsp_or_reopens_itself(self):
        old = self.adapter()
        replacement = self.adapter()
        self.assertEqual(self.process(old).admission, Admission.OLD_SOURCE)
        self.assertEqual(self.pipelines[0].calls, [])
        self.assertEqual(self.session.source_view(Source.AUDIO).handle, replacement.handle)
        self.session.stop()
        self.assertEqual(self.process(replacement).admission, Admission.INACTIVE)
        self.session.start(BINDING, CAPABILITIES)
        self.assertEqual(self.process(replacement).admission, Admission.WRONG_SESSION)
        self.assertEqual(self.pipelines[1].calls, [])
        self.assertEqual(len(self.pipelines), 2)
        self.assertEqual(self.session.source_view(Source.AUDIO).state, InputState.NO_INPUT)

    def test_helper_split_equal_timestamps_keep_original_expiry(self):
        adapter = self.adapter(motors=MotorSettings(stale_ms=100.))
        first = self.process(adapter)
        self.clock.now = 10.09
        second = self.process(adapter, sequence=2)
        self.assertEqual(first.request.at, second.request.at)
        self.assertEqual(first.request.expires_at, 10.1)
        self.assertEqual(second.request.expires_at, 10.1)
        self.assertEqual(len(self.pipelines[0].calls), 2)
        self.clock.now = 10.1
        self.assertEqual(self.session.tick().audio.state, InputState.EXPIRED)

    def test_dsp_delay_cannot_extend_capture_deadline(self):
        self.held_sources()
        adapter = self.adapter(motors=MotorSettings(stale_ms=100.))
        self.pipelines[0].on_process = lambda: setattr(self.clock, 'now', 10.1)
        result = self.process(adapter)
        self.assertTrue(result.processed)
        self.assertEqual(result.admission, Admission.EXPIRED)
        self.assertEqual(result.request.at, 10.)
        self.assertEqual(result.request.expires_at, 10.1)
        frame = self.session.tick()
        self.assertEqual(frame.audio.state, InputState.EXPIRED)
        self.assertEqual(frame.body, Motors(.2, .3))
        self.assertEqual(frame.triggers, TRIGGERS)

    def test_global_stop_during_dsp_rejects_late_result(self):
        adapter = self.adapter()
        self.process(adapter)
        self.session.tick()
        self.pipelines[0].on_process = self.session.stop
        result = self.process(adapter, sequence=2)
        self.assertEqual(result.admission, Admission.INACTIVE)
        self.assertTrue(result.processed)
        self.assertEqual(self.session.phase, Phase.STOPPED)
        self.assertEqual(self.sink.calls[-1]['value'], Motors())
        self.assertEqual(len(self.sink.calls), 2)

    def test_global_restart_during_dsp_cannot_adopt_new_handle(self):
        old = self.adapter()
        new_adapters = []

        def restart():
            self.session.stop()
            self.session.start(BINDING, CAPABILITIES)
            new = self.adapter()
            self.pipelines[-1].result = ((.1, .05), .2)
            self.process(new)
            new_adapters.append(new)

        self.pipelines[0].on_process = restart
        result = self.process(old)
        self.assertEqual(result.admission, Admission.WRONG_SESSION)
        self.assertEqual(result.request.handle, old.handle)
        self.assertEqual(self.session.source_view(Source.AUDIO).handle, new_adapters[0].handle)
        self.assertEqual(self.session.tick().body, Motors(.1, .05))

    def test_source_replacement_during_dsp_rejects_old_result(self):
        old = self.adapter()
        new_adapters = []

        def replace_audio():
            new = self.adapter()
            self.pipelines[-1].result = ((.1, .05), .2)
            self.process(new)
            new_adapters.append(new)

        self.pipelines[0].on_process = replace_audio
        result = self.process(old)
        self.assertEqual(result.admission, Admission.OLD_SOURCE)
        self.assertEqual(self.session.source_view(Source.AUDIO).handle, new_adapters[0].handle)
        self.assertEqual(self.session.tick().body, Motors(.1, .05))

    def test_late_old_error_cannot_end_replacement_audio_or_other_sources(self):
        self.held_sources()
        old = self.adapter()
        new_adapters = []

        def replace_then_fail():
            new = self.adapter()
            self.pipelines[-1].result = ((.1, .05), .2)
            self.process(new)
            new_adapters.append(new)
            raise OSError('late old DSP failure')

        self.pipelines[0].on_process = replace_then_fail
        with self.assertRaisesRegex(OSError, 'late old DSP failure'):
            self.process(old)
        frame = self.session.tick()
        self.assertEqual(frame.audio.handle, new_adapters[0].handle)
        self.assertEqual(frame.audio.state, InputState.ACTIVE)
        self.assertAlmostEqual(frame.body.low, .3)
        self.assertAlmostEqual(frame.body.high, .35)
        self.assertEqual(frame.triggers, TRIGGERS)
        self.assertIn('late old DSP failure', old.error)

    def test_dsp_failure_removes_only_audio_on_next_tick_and_preserves_exception(self):
        self.held_sources()
        adapter = self.adapter()
        self.process(adapter)
        self.session.tick()
        before = list(self.sink.calls)
        failure = OSError('injected DSP failure')

        def fail():
            raise failure

        self.pipelines[0].on_process = fail
        with self.assertRaises(OSError) as caught:
            self.process(adapter, sequence=2)
        self.assertIs(caught.exception, failure)
        self.assertEqual(self.sink.calls, before)
        frame = self.session.tick()
        self.assertEqual(frame.audio.state, InputState.ENDED)
        self.assertEqual(frame.game.state, InputState.ACTIVE)
        self.assertEqual(frame.trigger.state, InputState.ACTIVE)
        self.assertEqual(frame.body, Motors(.2, .3))
        self.assertEqual(frame.triggers, TRIGGERS)
        self.assertEqual(self.session.phase, Phase.RUNNING)
        self.assertEqual(self.process(adapter, sequence=3).admission, Admission.OLD_SOURCE)

    def test_close_does_not_stop_game_or_release_triggers(self):
        self.held_sources()
        adapter = self.adapter()
        self.process(adapter)
        self.session.tick()
        before = len(self.sink.calls)
        self.assertEqual(adapter.close(), Admission.ACCEPTED)
        self.assertEqual(len(self.sink.calls), before)
        frame = self.session.tick()
        self.assertEqual(frame.body, Motors(.2, .3))
        self.assertEqual(frame.triggers, TRIGGERS)
        self.assertEqual(self.session.phase, Phase.RUNNING)
        self.assertEqual(adapter.close(), Admission.OLD_SOURCE)

    def test_factory_failure_ends_only_new_audio_generation(self):
        self.held_sources()
        old = self.adapter()
        self.process(old)
        failure = OSError('native construction failed')

        def factory(*args):
            raise failure

        with self.assertRaises(OSError) as caught:
            AudioHapticsAdapter(self.session, pipeline_factory=factory)
        self.assertIs(caught.exception, failure)
        frame = self.session.tick()
        self.assertEqual(frame.audio.state, InputState.ENDED)
        self.assertEqual(frame.body, Motors(.2, .3))
        self.assertEqual(frame.triggers, TRIGGERS)
        self.assertEqual(self.process(old, sequence=2).admission, Admission.OLD_SOURCE)

    def test_stopped_session_does_not_construct_pipeline(self):
        self.session.stop()
        with self.assertRaises(RuntimeError):
            self.adapter()
        self.assertEqual(self.pipelines, [])

    def test_settings_are_validated_before_replacing_current_audio(self):
        adapter = self.adapter()
        self.process(adapter)
        for kwargs in ({'controls': Controls(mode='pure')}, {'studio': object()}, {'motors': object()}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.adapter(**kwargs)
            self.assertEqual(self.session.source_view(Source.AUDIO).handle, adapter.handle)
        self.assertEqual(len(self.pipelines), 1)

    def test_generation_uses_settings_snapshot_and_read_only_handle(self):
        controls = Controls(bypass=True, strength=.3)
        studio = StudioSettings(mode=2)
        motors = MotorSettings(stale_ms=200.)
        adapter = self.adapter(controls=controls, studio=studio, motors=motors)
        captured = self.pipelines[0].settings
        self.assertEqual(captured, (controls, studio, motors))
        self.assertIsNot(captured[0], controls)
        with self.assertRaises(AttributeError):
            adapter.handle = None
        with self.assertRaises(AttributeError):
            adapter.error = 'forged'
        self.assertEqual(self.process(adapter).request.expires_at, 10.2)

    def test_invalid_metadata_ends_audio_before_dsp_and_preserves_other_sources(self):
        self.held_sources()
        cases = ({'captured_at': float('nan')}, {'captured_at': True}, {'captured_at': '10'},
                 {'captured_at': -1}, {'sequence': 0}, {'sequence': True}, {'sample_rate': 96000})
        for values in cases:
            with self.subTest(values=values):
                adapter = self.adapter()
                with self.assertRaises(ValueError):
                    self.process(adapter, **values)
                self.assertEqual(self.pipelines[-1].calls, [])
                frame = self.session.tick()
                self.assertEqual(frame.audio.state, InputState.ENDED)
                self.assertEqual(frame.body, Motors(.2, .3))
                self.assertEqual(frame.triggers, TRIGGERS)

    def test_invalid_pipeline_output_ends_audio_without_sending_it(self):
        self.held_sources()
        for result in (((float('nan'), .2), .5), ((.2, 2.), .5), ((.2, .3), float('nan')),
                       ((.2, .3), -1.), ((.2, .3), True)):
            with self.subTest(result=result):
                adapter = self.adapter()
                self.pipelines[-1].result = result
                with self.assertRaises(ValueError):
                    self.process(adapter)
                frame = self.session.tick()
                self.assertEqual(frame.audio.state, InputState.ENDED)
                self.assertEqual(frame.body, Motors(.2, .3))

    def test_recursive_processing_rejected_before_second_dsp_call(self):
        adapter = self.adapter()

        def recurse():
            with self.assertRaisesRegex(RuntimeError, 'recursive DSP'):
                self.process(adapter, sequence=2)

        self.pipelines[0].on_process = recurse
        self.assertEqual(self.process(adapter).admission, Admission.ACCEPTED)
        self.assertEqual(len(self.pipelines[0].calls), 1)

    def test_other_thread_cannot_process_or_close_audio(self):
        adapter = self.adapter()
        errors = []

        def other_thread():
            for action in (lambda: self.process(adapter), adapter.close):
                try:
                    action()
                except Exception as exc:
                    errors.append(exc)

        worker = threading.Thread(target=other_thread)
        worker.start()
        worker.join(timeout=1.)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(errors), 2)
        self.assertTrue(all(isinstance(e, RuntimeError) for e in errors))
        self.assertEqual(self.pipelines[0].calls, [])
        self.assertEqual(self.session.source_view(Source.AUDIO).state, InputState.NO_INPUT)


class RealAudioWiringTests(unittest.TestCase):
    def fixture(self, policy=MixPolicy.SUM_CLAMP):
        clock = FakeClock()
        clock.now = 10.
        sink = RecordingSink(clock)
        session = HapticSession(sink, clock=clock, policy=policy)
        session.start(BINDING, CAPABILITIES)
        return clock, sink, session

    def test_rejected_packets_do_not_contaminate_real_dsp_state(self):
        clock, sink, session = self.fixture()
        direct = HapticsPipeline()
        adapter = AudioHapticsAdapter(session)
        expected, _ = direct.process(PCM)
        first = adapter.process(PCM, sequence=1, captured_at=clock())
        self.assertEqual(first.request.value, Motors(*expected))
        poison = np.full((960, 2), -32768, dtype=np.int16)
        for sequence, captured_at, expected_admission in (
                (100, 11., Admission.FUTURE),
                (1, 10., Admission.REVERSED),
                (2, 9.99, Admission.REVERSED)):
            result = adapter.process(poison, sequence=sequence, captured_at=captured_at)
            self.assertEqual(result.admission, expected_admission)
            self.assertFalse(result.processed)
        clock.now = 10.3
        result = adapter.process(poison, sequence=2, captured_at=10.1)
        self.assertEqual(result.admission, Admission.EXPIRED)
        self.assertFalse(result.processed)
        second = np.zeros((241, 2), dtype=np.int16)
        expected, peak = direct.process(second)
        result = adapter.process(second, sequence=2, captured_at=clock())
        self.assertEqual(result.admission, Admission.ACCEPTED)
        self.assertEqual(result.request.value, Motors(*expected))
        self.assertEqual(result.peak, peak)
        self.assertEqual(session.tick().body, Motors(*expected))
        session.stop()

    def test_real_pipeline_values_and_peak_survive_all_modes_and_packet_boundaries(self):
        for policy in MixPolicy:
            for bypass in (False, True):
                for mode in (0, 1, 2):
                    with self.subTest(policy=policy, bypass=bypass, mode=mode):
                        clock, sink, session = self.fixture(policy)
                        controls = Controls(bypass=bypass, strength=.55)
                        studio = StudioSettings(mode=mode, native_level=37 if mode == 0 else 0)
                        motors = MotorSettings()
                        direct = HapticsPipeline(controls, studio, motors)
                        adapter = AudioHapticsAdapter(session, controls=controls, studio=studio, motors=motors)
                        rng = np.random.default_rng(20261201)
                        for sequence, frames in enumerate((1, 239, 240, 241, 480, 777, 960), start=1):
                            pcm = rng.integers(-32768, 32768, (frames, 2), dtype=np.int16)
                            if sequence == 1:
                                pcm[:] = (-32768, 32767)
                            elif sequence == 4:
                                pcm[frames // 2:] = 0
                            original = pcm.copy()
                            expected, peak = direct.process(pcm)
                            clock.now = 10. + sequence * .01
                            result = adapter.process(pcm, sequence=sequence, captured_at=clock())
                            self.assertEqual(result.admission, Admission.ACCEPTED)
                            self.assertEqual(result.request.value, Motors(*expected))
                            self.assertEqual(result.peak, peak)
                            self.assertEqual(result.request.at, clock())
                            self.assertEqual(result.request.expires_at, clock() + motors.stale_ms / 1000.)
                            self.assertEqual(session.tick().body, Motors(*expected))
                            np.testing.assert_array_equal(pcm, original)
                        self.assertTrue(session.stop())

    def test_real_audio_mixes_with_held_game_and_trigger_then_expires_independently(self):
        for policy in MixPolicy:
            with self.subTest(policy=policy):
                clock, sink, session = self.fixture(policy)
                game = session.open_source(Source.GAME, Origin.MOCK)
                trigger = session.open_source(Source.TRIGGER, Origin.MOCK)
                session.submit(Request(game, 1, clock(), Motors(.9, .3)))
                session.submit(Request(trigger, 1, clock(), TRIGGERS))
                adapter = AudioHapticsAdapter(session, controls=Controls(bypass=True),
                                             studio=StudioSettings(mode=0), motors=MotorSettings(stale_ms=100.))
                pcm = np.full((4800, 2), 30000, dtype=np.int16)
                result = adapter.process(pcm, sequence=1, captured_at=clock())
                audio = result.request.value
                self.assertGreater(audio.low, 0.)
                combine = lambda a, b: min(1., a + b) if policy is MixPolicy.SUM_CLAMP else max(a, b)
                frame = session.tick()
                self.assertEqual(frame.body, Motors(combine(audio.low, .9), combine(audio.high, .3)))
                self.assertEqual(frame.triggers, TRIGGERS)
                clock.now = 10.1
                frame = session.tick()
                self.assertEqual(frame.body, Motors(.9, .3))
                self.assertEqual(frame.audio.state, InputState.EXPIRED)
                self.assertEqual(frame.game.state, InputState.ACTIVE)
                self.assertEqual(frame.trigger.state, InputState.ACTIVE)
                session.stop()

    def test_malformed_real_pcm_ends_audio_and_keeps_game_trigger_requests(self):
        invalid_inputs = (np.zeros((480, 2), np.float32), np.zeros((480, 1), np.int16),
                          np.zeros((0, 2), np.int16), np.zeros(480, np.int16))
        for pcm in invalid_inputs:
            with self.subTest(shape=pcm.shape, dtype=pcm.dtype):
                clock, sink, session = self.fixture()
                game = session.open_source(Source.GAME, Origin.MOCK)
                trigger = session.open_source(Source.TRIGGER, Origin.MOCK)
                session.submit(Request(game, 1, clock(), Motors(.2, .3)))
                session.submit(Request(trigger, 1, clock(), TRIGGERS))
                adapter = AudioHapticsAdapter(session)
                adapter.process(PCM, sequence=1, captured_at=clock())
                session.tick()
                before = list(sink.calls)
                with self.assertRaises(ValueError):
                    adapter.process(pcm, sequence=2, captured_at=clock())
                self.assertEqual(sink.calls, before)
                frame = session.tick()
                self.assertEqual(frame.audio.state, InputState.ENDED)
                self.assertEqual(frame.body, Motors(.2, .3))
                self.assertEqual(frame.triggers, TRIGGERS)
                session.stop()

    def test_replacement_adapter_uses_fresh_real_dsp_state(self):
        clock, sink, session = self.fixture()
        controls = Controls(bypass=True)
        studio = StudioSettings(mode=2, gate=0)
        old = AudioHapticsAdapter(session, controls=controls, studio=studio)
        strong = old.process(np.full((4800, 2), 30000, dtype=np.int16), sequence=1, captured_at=clock())
        self.assertGreater(strong.request.value.low, 0.)
        fresh = AudioHapticsAdapter(session, controls=controls, studio=studio)
        self.assertNotEqual(old.handle.generation, fresh.handle.generation)
        zero = np.zeros((480, 2), dtype=np.int16)
        result = fresh.process(zero, sequence=1, captured_at=clock())
        expected, peak = HapticsPipeline(controls, studio, MotorSettings()).process(zero)
        self.assertEqual(result.request.value, Motors(*expected))
        self.assertEqual(result.request.value, Motors())
        self.assertEqual(result.peak, peak)
        self.assertEqual(old.process(PCM, sequence=2, captured_at=clock()).admission, Admission.OLD_SOURCE)
        self.assertEqual(session.tick().body, Motors())


if __name__ == '__main__':
    unittest.main()
