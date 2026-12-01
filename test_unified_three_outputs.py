"""Three-route ownership matrix with fake backends; no hardware compatibility claim."""
from itertools import permutations
import threading
import unittest

from test_unified_session import World, eventually
from unified_session import BackendState, UnifiedSession


MODES = ('ds5light', 'ds5bridgelight', 'xinputlight')


class ThreeOutputSessionTests(unittest.TestCase):
    def create(self, selected='ds5light'):
        world = World()
        session = UnifiedSession({mode: world.factory(mode) for mode in MODES}, selected=selected)
        def cleanup():
            for backend in world.backends:
                backend.close_error = ''
                backend.close_hook = lambda: None
            self.assertTrue(session.close())
        self.addCleanup(cleanup)
        return world, session

    def active(self, session, mode):
        eventually(lambda: session.snapshot().active == mode)

    def phase(self, session, phase):
        eventually(lambda: session.snapshot().phase == phase)

    def test_all_six_directed_transitions_close_before_new_factory_and_start(self):
        for source, target in permutations(MODES, 2):
            with self.subTest(source=source, target=target):
                world, session = self.create(source)
                self.assertTrue(session.start({'route': source}))
                self.active(session, source)
                old = world.backends[0]
                old.close_hook = lambda: self.assertTrue(old.lease.cancelled.is_set())
                world.hook = lambda backend: self.assertFalse(world.active)
                self.assertTrue(session.switch(target, {'route': target}))
                self.active(session, target)
                self.assertEqual(world.maximum, 1)
                self.assertEqual(world.backends[1].settings, {'route': target})
                self.assertEqual([event for event in world.events if event[0] != 'cancel'],
                                 [('start', source), ('close', source), ('start', target)])
                self.assertFalse(old.lease.dispatch(world.events.append, ('late-output', source)))
                self.assertTrue(session.close())

    def test_same_route_repeated_request_never_creates_another_owner(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                world, session = self.create(mode)
                session.start({})
                self.active(session, mode)
                for _ in range(4):
                    self.assertFalse(session.switch(mode, {'changed': True}))
                self.assertEqual(len(world.backends), 1)
                self.assertTrue(session.close())

    def test_fast_requests_and_stop_during_initialization_for_each_route(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                world, session = self.create(mode)
                entered, release = threading.Event(), threading.Event()
                self.addCleanup(release.set)
                world.hook = lambda backend: setattr(backend, 'start_hook',
                    lambda: (entered.set(), release.wait(2)))
                self.assertTrue(session.start({}))
                self.assertTrue(entered.wait(1))
                for target in MODES:
                    self.assertFalse(session.switch(target, {}))
                session.stop()
                release.set()
                self.phase(session, 'stopped')
                self.assertEqual(world.maximum, 0)
                self.assertEqual(len(world.backends), 1)
                self.assertTrue(world.backends[0].lease.cancelled.is_set())

    def test_stop_beats_each_directed_switch_and_late_barrier(self):
        for source, target in permutations(MODES, 2):
            with self.subTest(source=source, target=target):
                world, session = self.create(source)
                session.start({})
                self.active(session, source)
                session.set_start_barrier(False)
                self.assertTrue(session.switch(target, {}))
                eventually(lambda: len(world.events) >= 3)
                session.stop()
                session.set_start_barrier(True)
                self.phase(session, 'stopped')
                self.assertEqual(len(world.backends), 1)
                self.assertEqual(world.maximum, 1)
                self.assertFalse(world.active)

    def test_prior_cleanup_failure_keeps_each_owner_and_requires_explicit_restart(self):
        for source, target in permutations(MODES, 2):
            with self.subTest(source=source, target=target):
                world, session = self.create(source)
                session.start({})
                self.active(session, source)
                old = world.backends[0]
                old.close_error = 'owned output/buffer cleanup unconfirmed'
                session.switch(target, {})
                self.phase(session, 'cleanup_failed')
                state = session.snapshot()
                self.assertEqual(state.owner_mode, source)
                self.assertTrue(state.cleanup_pending)
                self.assertIsNone(state.active)
                self.assertEqual(len(world.backends), 1)
                self.assertFalse(session.start({}))
                old.close_error = ''
                session.stop()
                self.phase(session, 'error')
                self.assertFalse(world.active)
                self.assertEqual(len(world.backends), 1)
                session.start({})
                self.active(session, target)
                self.assertTrue(session.close())

    def test_each_new_route_initialization_failure_has_no_fallback(self):
        for source, target in permutations(MODES, 2):
            with self.subTest(source=source, target=target):
                world, session = self.create(source)
                session.start({})
                self.active(session, source)
                def fail():
                    raise RuntimeError('new target initialization failed')
                world.hook = lambda backend: setattr(backend, 'start_hook', fail)
                session.switch(target, {})
                self.phase(session, 'error')
                self.assertEqual(session.snapshot().selected, target)
                self.assertIsNone(session.snapshot().active)
                self.assertEqual(len(world.backends), 2)
                self.assertEqual(world.backends[-1].closes, 1)
                self.assertFalse(world.active)

    def test_late_ready_response_and_output_after_termination_do_not_reactivate(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                world, session = self.create(mode)
                session.start({})
                self.active(session, mode)
                old = world.backends[-1]
                session.stop()
                self.phase(session, 'stopped')
                old.state = BackendState(ready=True, message='late reconnect response')
                self.assertFalse(old.lease.dispatch(world.events.append, ('late-output', mode)))
                self.assertIsNone(session.snapshot().active)
                self.assertEqual(session.snapshot().phase, 'stopped')
                self.assertFalse(world.active)

    def test_absence_reconnect_or_mode_change_errors_never_autostart(self):
        for mode in MODES:
            for error in ('target absent', 'connection generation changed', 'firmware/host mode changed'):
                with self.subTest(mode=mode, error=error):
                    world, session = self.create(mode)
                    session.start({})
                    self.active(session, mode)
                    old = world.backends[-1]
                    old.state = BackendState(finished=True, error=error)
                    self.phase(session, 'error')
                    self.assertIn(error, session.snapshot().error)
                    old.state = BackendState(ready=True)
                    session.set_start_barrier(True)
                    self.assertIsNone(session.snapshot().active)
                    self.assertEqual(len(world.backends), 1)
                    self.assertFalse(world.active)


if __name__ == '__main__':
    unittest.main()
