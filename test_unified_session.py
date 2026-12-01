"""Exclusive handoff and engine-adapter contracts; no real device I/O."""
from dataclasses import replace
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from unified_session import BackendState, SessionLease, UnifiedSession
from unified_backends import DS5Backend, XInputBackend


def eventually(check):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(.002)
    raise AssertionError('session did not reach expected state')


class FakeBackend:
    def __init__(self, world, mode, settings):
        self.world, self.mode, self.settings = world, mode, settings
        self.state = BackendState()
        self.lease = None
        self.close_error = ''
        self.start_hook = lambda: None
        self.close_hook = lambda: None
        self.stops = 0
        self.closes = 0

    def start(self, lease):
        self.lease = lease
        self.start_hook()
        def activate():
            self.world.events.append(('start', self.mode))
            self.world.active.add(self)
            self.world.maximum = max(self.world.maximum, len(self.world.active))
            self.state = BackendState(ready=True, message=self.mode)
        lease.dispatch(activate)

    def request_stop(self):
        self.stops += 1
        self.world.events.append(('cancel', self.mode))

    def close(self):
        self.closes += 1
        self.close_hook()
        if self.close_error:
            raise RuntimeError(self.close_error)
        self.world.events.append(('close', self.mode))
        self.world.active.discard(self)
        self.state = BackendState(finished=True)
        return True

    def snapshot(self):
        return self.state


class World:
    def __init__(self):
        self.events = []
        self.active = set()
        self.maximum = 0
        self.backends = []
        self.hook = lambda backend: None
        self.factory_error = ''

    def factory(self, mode):
        def create(settings):
            if self.factory_error:
                raise RuntimeError(self.factory_error)
            backend = FakeBackend(self, mode, settings)
            self.hook(backend)
            self.backends.append(backend)
            return backend
        return create


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.world = World()
        self.session = UnifiedSession({m: self.world.factory(m) for m in ('ds5light', 'xinputlight')})

    def tearDown(self):
        for backend in self.world.backends:
            backend.close_error = ''
            backend.close_hook = lambda: None
        self.session.close()

    def running(self, mode='ds5light'):
        eventually(lambda: self.session.snapshot().active == mode)

    def phase(self, phase):
        eventually(lambda: self.session.snapshot().phase == phase)

    def test_construction_and_selection_do_not_create_or_start_engines(self):
        self.session.select('xinputlight')
        self.assertEqual(self.world.backends, [])
        self.assertIsNone(self.session.snapshot().active)
        self.assertEqual(self.session.snapshot().phase, 'stopped')

    def test_bidirectional_handoff_closes_before_next_start(self):
        self.assertTrue(self.session.start({'setting': 1}))
        self.running()
        self.assertTrue(self.session.switch('xinputlight', {'setting': 2}))
        self.running('xinputlight')
        self.assertTrue(self.session.switch('ds5light', {'setting': 3}))
        self.running()
        self.assertEqual(self.world.maximum, 1)
        starts_and_closes = [e for e in self.world.events if e[0] != 'cancel']
        self.assertEqual(starts_and_closes, [('start', 'ds5light'), ('close', 'ds5light'),
                                            ('start', 'xinputlight'), ('close', 'xinputlight'),
                                            ('start', 'ds5light')])

    def test_selected_is_independent_from_active(self):
        self.session.start({})
        self.running()
        self.session.select('xinputlight')
        self.assertEqual(self.session.snapshot().selected, 'xinputlight')
        self.assertEqual(self.session.snapshot().active, 'ds5light')

    def test_duplicate_start_is_noop(self):
        self.session.start({})
        self.running()
        self.assertFalse(self.session.start({'setting': 2}))
        self.assertEqual(len(self.world.backends), 1)

    def test_repeated_requests_during_start_are_rejected(self):
        entered, release = threading.Event(), threading.Event()
        self.world.hook = lambda backend: setattr(backend, 'start_hook', lambda: (entered.set(), release.wait(2)))
        self.session.start({})
        self.assertTrue(entered.wait(1))
        self.assertFalse(self.session.start({}))
        self.assertFalse(self.session.switch('xinputlight', {}))
        release.set()
        self.running()
        self.assertEqual(len(self.world.backends), 1)
        self.assertEqual(self.session.snapshot().selected, 'xinputlight')

    def test_stop_during_initialization_blocks_output_and_cannot_be_cleared(self):
        entered, release = threading.Event(), threading.Event()
        self.world.hook = lambda backend: setattr(backend, 'start_hook', lambda: (entered.set(), release.wait(2)))
        self.session.start({})
        self.assertTrue(entered.wait(1))
        self.session.stop()
        self.assertFalse(self.session.start({}))
        release.set()
        self.phase('stopped')
        self.assertEqual(self.world.maximum, 0)

    def test_stop_overrides_pending_switch_while_cleanup_blocks(self):
        self.session.start({})
        self.running()
        entered, release = threading.Event(), threading.Event()
        self.world.backends[0].close_hook = lambda: (entered.set(), release.wait(2))
        self.session.switch('xinputlight', {})
        self.assertTrue(entered.wait(1))
        self.session.stop()
        self.assertFalse(self.session.switch('ds5light', {}))
        release.set()
        self.phase('stopped')
        self.assertEqual(len(self.world.backends), 1)

    def test_old_session_callback_cannot_target_new_owner(self):
        self.session.start({})
        self.running()
        old = self.world.backends[0].lease
        self.session.switch('xinputlight', {})
        self.running('xinputlight')
        received = []
        self.assertFalse(old.dispatch(received.append, 'old'))
        self.assertTrue(self.world.backends[1].lease.dispatch(received.append, 'new'))
        self.assertEqual(received, ['new'])

    def test_failed_cleanup_keeps_owner_and_blocks_target_until_explicit_retry(self):
        self.session.start({})
        self.running()
        old = self.world.backends[0]
        old.close_error = 'zero delivery unconfirmed'
        self.session.switch('xinputlight', {})
        self.phase('cleanup_failed')
        state = self.session.snapshot()
        self.assertIsNone(state.active)
        self.assertTrue(state.cleanup_pending)
        self.assertEqual(state.owner_mode, 'ds5light')
        self.assertIn('zero delivery unconfirmed', state.error)
        self.assertFalse(self.session.start({}))
        self.assertEqual(len(self.world.backends), 1)
        old.close_error = ''
        self.session.stop()
        self.phase('error')  # Original cleanup error remains visible after retry.
        self.assertFalse(self.session.snapshot().cleanup_pending)
        self.assertEqual(len(self.world.backends), 1)  # Retry does not restart target.
        self.session.start({})
        self.running('xinputlight')

    def test_failed_new_initialization_does_not_fallback(self):
        self.session.start({})
        self.running()
        self.world.factory_error = 'XInput unavailable'
        self.session.switch('xinputlight', {})
        self.phase('error')
        state = self.session.snapshot()
        self.assertEqual(state.selected, 'xinputlight')
        self.assertIsNone(state.active)
        self.assertIn('XInput unavailable', state.error)
        self.assertFalse(self.world.active)

    def test_partial_start_failure_is_cleaned(self):
        def fail():
            raise RuntimeError('partial init')
        self.world.hook = lambda backend: setattr(backend, 'start_hook', fail)
        self.session.start({})
        self.phase('error')
        self.assertEqual(self.world.backends[0].closes, 1)
        self.assertIn('partial init', self.session.snapshot().error)

    def test_runtime_failure_cleans_without_restart(self):
        self.session.start({})
        self.running()
        self.world.backends[0].state = BackendState(finished=True, error='capture stopped')
        self.phase('error')
        self.assertFalse(self.world.active)
        self.assertEqual(len(self.world.backends), 1)

    def test_confirmed_disconnect_is_not_fabricated_zero(self):
        self.session.start({})
        self.running()
        backend = self.world.backends[0]
        backend.state = BackendState(finished=True, error='confirmed endpoint absent; zero not delivered')
        self.phase('error')
        self.assertIn('zero not delivered', self.session.snapshot().error)
        self.assertFalse(self.session.snapshot().cleanup_pending)

    def test_settings_are_snapshotted_on_acceptance(self):
        self.session.set_start_barrier(False)
        settings = {'setting': 1}
        self.session.start(settings)
        settings['setting'] = 2
        self.session.set_start_barrier(True)
        self.running()
        self.assertEqual(self.world.backends[0].settings, {'setting': 1})

    def test_desktop_barrier_precedes_factory_and_stop_cancels_pending(self):
        self.session.set_start_barrier(False)
        self.session.start({})
        self.phase('stopping')
        self.assertEqual(self.world.backends, [])
        self.session.stop()
        self.phase('stopped')
        self.session.set_start_barrier(True)
        self.assertEqual(self.world.backends, [])

    def test_desktop_failure_cancels_pending(self):
        self.session.set_start_barrier(False)
        self.session.start({})
        self.session.set_start_barrier(False, 'Xbox cleanup failed')
        self.phase('error')
        self.session.set_start_barrier(True)
        self.assertEqual(self.world.backends, [])
        self.assertIn('Xbox cleanup failed', self.session.snapshot().error)

    def test_idle_validation_failure_has_stable_error_state(self):
        self.session.set_start_barrier(False, 'invalid settings')
        self.assertEqual(self.session.snapshot().phase, 'error')
        self.assertIsNone(self.session.snapshot().active)
        self.assertEqual(self.world.backends, [])
        self.session.set_start_barrier(True)
        self.session.start({})
        self.running()

    def test_invalid_mode_rejected_without_side_effects(self):
        with self.assertRaises(ValueError):
            self.session.select('both')
        self.assertEqual(self.world.backends, [])


class AdapterTests(unittest.TestCase):
    def xinput_fixture(self):
        from core import Controls
        from xinput_capture import CaptureConfig, CapturePacket
        from xinput_pipeline import StudioSettings, MotorSettings
        from xinput_engine import XInputEngine
        class Capture:
            reads = 0
            closed = False
            def open(self):pass
            def read(self):
                self.reads += 1
                if self.reads == 1:
                    return CapturePacket(bytes(64), time.perf_counter(), 48000, 2)
                return None
            def close(self):self.closed = True
        class Pipeline:
            calls = 0
            def process(self, pcm):
                self.calls += 1
                return (.25, .75), .5
        class Output:
            armed = False
            closed = False
            low_frequency = 0
            high_frequency = 0
            error = ''
            endpoint_absent = False
            fail_zero = False
            def __init__(self):
                self.submissions = []
                self.arm_hook = lambda:None
            def arm(self, slot):
                self.arm_hook()
                self.armed = True
            def submit(self, low, high, *, captured_at):
                self.submissions.append((low, high))
                self.low_frequency, self.high_frequency = round(low * 65535), round(high * 65535)
                return self.armed
            def snapshot(self):
                return SimpleNamespace(armed=self.armed, closed=self.closed, reason='fake', error=self.error,
                                       low_frequency=self.low_frequency, high_frequency=self.high_frequency,
                                       endpoint_absent=self.endpoint_absent)
            def stop(self, reason=''):
                self.armed = False
                if self.fail_zero:
                    self.error = 'zero not delivered'
                else:
                    self.low_frequency = self.high_frequency = 0
            def close(self):
                self.stop()
                self.closed = True
        capture, pipeline, output = Capture(), Pipeline(), Output()
        engine = XInputEngine(capture_factory=lambda config:capture, pipeline_factory=lambda *args:pipeline,
                              output_factory=lambda **kwargs:output)
        settings = dict(capture=CaptureConfig(), controls=Controls(), studio=StudioSettings(), motors=MotorSettings(), slot=0)
        backend = XInputBackend(settings, engine_factory=lambda:engine)
        self.addCleanup(backend.close)
        return backend, capture, pipeline, output

    def test_ds5_uses_existing_engine_without_pc_studio_pipeline(self):
        from audio import Engine
        backend = DS5Backend({'input_name': 'saved input', 'output_name': 'saved Studio', 'process_channels': 8})
        self.assertIsInstance(backend.engine, Engine)
        self.assertEqual(backend.engine.input_name, 'saved input')
        self.assertEqual(backend.engine.output_name, 'saved Studio')
        with patch.object(backend.engine, 'start') as start, patch('studio_runtime.StudioRuntime', side_effect=AssertionError('double DSP')):
            lease = SessionLease(1)
            backend.start(lease)
            start.assert_called_once()
            self.assertIs(backend.engine.stop_event, lease.cancelled)

    def test_ds5_cancelled_before_start_never_starts(self):
        backend = DS5Backend({})
        lease = SessionLease(1)
        lease.invalidate()
        with patch.object(backend.engine, 'start') as start:
            backend.start(lease)
        start.assert_not_called()

    def test_xinput_does_not_require_studio_guard_or_device(self):
        from core import Controls
        from xinput_pipeline import StudioSettings, MotorSettings
        from xinput_capture import CaptureConfig
        from xinput_engine import XInputEngine
        settings = dict(capture=CaptureConfig(), controls=Controls(), studio=StudioSettings(), motors=MotorSettings(), slot=0)
        with patch('runtime_guard.RuntimeGuard', side_effect=AssertionError('Studio not allowed')):
            backend = XInputBackend(settings)
            self.assertIsInstance(backend.engine, XInputEngine)
            lease = SessionLease(1)
            lease.invalidate()
            backend.start(lease)
            self.assertFalse(backend.engine.busy)
            self.assertTrue(backend.close())

    def test_external_cancel_during_xinput_pipeline_init_never_creates_capture(self):
        from core import Controls
        from xinput_pipeline import StudioSettings, MotorSettings
        from xinput_capture import CaptureConfig
        from xinput_engine import XInputEngine
        lease = SessionLease(1)
        captures = []
        def pipeline(*args):
            lease.invalidate()
            return object()
        engine = XInputEngine(pipeline_factory=pipeline, capture_factory=lambda cfg: captures.append(cfg))
        engine.start(CaptureConfig(), Controls(), StudioSettings(), MotorSettings(), 0, cancellation=lease.cancelled)
        eventually(lambda: not engine.busy)
        self.assertEqual(captures, [])
        self.assertTrue(engine.close())

    def test_ds5_cleanup_owner_retained_then_retried(self):
        from audio import Engine
        engine = Engine()
        class Stream:
            failing = True
            def stop_stream(self):
                raise OSError('stop failed')
            def close(self):
                if self.failing:
                    raise OSError('close failed')
                engine._owned_streams.remove(self)
        stream = Stream()
        engine._owned_streams.append(stream)
        self.assertFalse(engine.cleanup_resources())
        self.assertTrue(engine.cleanup_pending)
        self.assertIn('close failed', engine.cleanup_error)
        stream.failing = False
        self.assertTrue(engine.cleanup_resources())
        self.assertFalse(engine.cleanup_pending)

    def test_ds5_legacy_swallowed_stream_close_is_retained_by_real_wrapper(self):
        import audio
        from unittest.mock import Mock
        rows = [dict(index=1, name='input', hostApi=0, isLoopbackDevice=True,
                     maxInputChannels=2, maxOutputChannels=0, defaultSampleRate=48000),
                dict(index=2, name='output', hostApi=0, isLoopbackDevice=False,
                     maxInputChannels=0, maxOutputChannels=4, defaultSampleRate=48000)]
        raw_streams = []
        class RawStream:
            failing = True
            def get_input_latency(self):return 0
            def get_output_latency(self):return 0
            def stop_stream(self):pass
            def close(self):
                if self.failing:raise OSError('stream close unconfirmed')
        class Host:
            def get_host_api_info_by_type(self, kind):return {'index': 0}
            def get_device_info_generator(self):return iter(rows)
            def get_device_info_by_index(self, index):return rows[index - 1]
            def open(self, **kwargs):
                stream = RawStream()
                raw_streams.append(stream)
                return stream
            def terminate(self):pass
        def namespace(module):
            def run(args):
                host = module.PyAudio()
                streams = [host.open(input=True, input_device_index=1, channels=2, rate=48000),
                           host.open(output=True, output_device_index=2, channels=4, rate=48000)]
                for stream in streams:
                    try:stream.stop_stream();stream.close()
                    except OSError:pass  # The actual legacy run has this boundary.
                try:host.terminate()
                except RuntimeError:pass
                return 0
            return dict(run=run, map_stereo_to_4ch=lambda data, mode:data,
                        find_default_loopback=lambda host:1)
        guard = Mock(connection='confirmed', error=None, monitor=None)
        guard.before_output.return_value = rows[1]
        backend = DS5Backend({'input_name': 'input', 'output_name': 'output'})
        with patch('audio.RuntimeGuard', return_value=guard), patch('audio.bridge_conflict'), \
             patch('audio.devices', return_value=rows), patch('audio.attach_endpoint_ids', side_effect=lambda data:data), \
             patch('audio.pa.PyAudio', Host), patch('audio.original_namespace', namespace):
            backend.engine._worker()
            self.assertTrue(backend.engine.cleanup_pending)
            self.assertEqual(len(backend.engine._owned_streams), 2)
            self.assertEqual(len(backend.engine._owned_pa), 1)
            self.assertFalse(backend.close())
            for stream in raw_streams:stream.failing = False
            self.assertTrue(backend.close())
            self.assertFalse(backend.engine.cleanup_pending)

    def test_ds5_input_open_alone_is_not_running_output(self):
        backend = DS5Backend({})
        backend.engine.thread = SimpleNamespace(is_alive=lambda:True)
        backend.engine.phase = 'running'
        backend.engine._owned_streams = [SimpleNamespace(kwargs={'input': True}, closing=False)]
        self.assertFalse(backend.snapshot().ready)
        backend.engine._owned_streams.append(SimpleNamespace(kwargs={'output': True}, closing=False))
        self.assertTrue(backend.snapshot().ready)

    def test_xinput_normal_start_and_pcm_path_never_consults_studio(self):
        backend, capture, pipeline, output = self.xinput_fixture()
        forbidden = AssertionError('XInput must not inspect Studio')
        with patch('audio.RuntimeGuard', side_effect=forbidden), \
             patch('runtime_guard.RuntimeGuard', side_effect=forbidden), \
             patch('audio.devices', side_effect=forbidden):
            backend.start(SessionLease(1))
            eventually(lambda: len(output.submissions) == 1 and backend.snapshot().ready)
            self.assertEqual(pipeline.calls, 1)
            self.assertEqual(output.submissions, [(.25, .75)])
            self.assertTrue(backend.close())
        self.assertTrue(capture.closed)
        self.assertFalse(output.armed)

    def test_external_cancel_inside_arm_has_no_nonzero_submission_or_ready_state(self):
        backend, capture, pipeline, output = self.xinput_fixture()
        lease = SessionLease(1)
        output.arm_hook = lease.invalidate
        backend.start(lease)
        eventually(lambda: not backend.engine.busy)
        self.assertFalse(backend.snapshot().ready)
        self.assertEqual(capture.reads, 0)
        self.assertEqual(pipeline.calls, 0)
        self.assertEqual(output.submissions, [])
        self.assertTrue(output.closed)
        self.assertTrue(backend.close())

    def test_cancel_after_ds5_guard_creation_prevents_transport_initialization(self):
        from unittest.mock import Mock
        lease = SessionLease(1)
        guard = Mock(error=None, monitor=None)
        def make_guard(*args, **kwargs):
            lease.invalidate()
            return guard
        backend = DS5Backend({})
        with patch('audio.bridge_conflict'), patch('audio.RuntimeGuard', side_effect=make_guard), \
             patch('audio.devices', side_effect=AssertionError('cancelled session enumerated audio')), \
             patch.object(backend.engine.output_processor, 'prepare'):
            backend.start(lease)
            eventually(lambda: backend.engine.finished.is_set())
            self.assertEqual(backend.engine.opens, [])
            self.assertEqual(backend.engine.errors, 0)
            self.assertTrue(backend.close())
        self.assertTrue(guard.close.called)

    def test_xinput_cleanup_distinguishes_unconfirmed_zero_and_confirmed_absence(self):
        backend, capture, pipeline, output = self.xinput_fixture()
        backend.start(SessionLease(1))
        eventually(lambda: bool(output.submissions))
        sent = (output.low_frequency, output.high_frequency)
        output.fail_zero = True
        self.assertFalse(backend.close())
        self.assertIs(backend.engine._pending_output, output)
        self.assertEqual((output.low_frequency, output.high_frequency), sent)
        # Only explicit endpoint-absence evidence allows releasing this owner.
        output.endpoint_absent = True
        self.assertTrue(backend.close())
        self.assertIsNone(backend.engine._pending_output)
        self.assertEqual((output.low_frequency, output.high_frequency), sent)
        self.assertIn('zero not delivered', backend.snapshot().error)


if __name__ == '__main__':
    unittest.main()
