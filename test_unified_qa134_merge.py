"""QA134 fixes across unified ownership; fake devices and isolated real Tk."""
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import test_unified_desktop as desktop
import test_unified_qa_ui as gui
from app import App
from unified_backends import DS5Backend


class CaptureBarrierTests(unittest.TestCase):
    setUp = desktop.DesktopTests.setUp

    def test_failed_enumeration_owner_blocks_both_routes_until_explicit_retry(self):
        pending = [True]
        cleanup = Mock(side_effect=RuntimeError('terminate failed'))
        with patch('audio.pending_cleanup', side_effect=lambda:pending[0]), patch('audio.recover_pending', cleanup):
            self.resources.begin()
            self.assertEqual(self.resources.poll(), (False, ''))
            desktop.ControlledThread.made[-1].finish()
            ready, error = self.resources.poll()
            self.assertFalse(ready)
            self.assertIn('terminate failed', error)
            self.assertFalse(self.resources.pending)
            self.resources.poll()
            self.assertEqual(cleanup.call_count, 1)
            cleanup.side_effect = lambda:pending.__setitem__(0, False)
            self.resources.begin()
            self.assertEqual(self.resources.poll(), (False, ''))
            desktop.ControlledThread.made[-1].finish()
            self.assertEqual(self.resources.poll(), (True, ''))
            self.assertEqual(cleanup.call_count, 2)

    def test_stop_during_inflight_capture_cleanup_keeps_worker_and_no_new_output(self):
        with patch('audio.pending_cleanup', return_value=True), patch('audio.recover_pending'):
            self.resources.begin()
            self.resources.poll()
            owner = self.resources._capture_restore
            self.resources.begin()
            self.assertEqual(self.resources.poll(), (False, ''))
            self.assertIs(self.resources._capture_restore, owner)
            self.assertEqual(len(desktop.ControlledThread.made), 1)


class ProcessCleanupTests(unittest.TestCase):
    def test_stream_close_failure_does_not_skip_registry_or_guard_cleanup(self):
        stream = SimpleNamespace(cleanup_complete=False, close=Mock(side_effect=OSError('first close failed')))
        guard = SimpleNamespace(monitor=None, close=Mock())
        engine = SimpleNamespace(stop_event=threading.Event(), thread=None, cleanup_resources=lambda:True, cleanup_error='',
                                 process_pid=123, process_stream=stream, guard=guard)
        backend = DS5Backend({}, engine_factory=lambda:engine)
        def recovered():stream.cleanup_complete = True
        with patch('process_audio.recover_pending', side_effect=recovered) as registry:
            self.assertFalse(backend.close())
            registry.assert_called_once()
            guard.close.assert_called_once()
            self.assertIn('first close failed', backend._cleanup_error)
            stream.close.side_effect = None
            self.assertTrue(backend.close())

    def test_unconfirmed_stream_and_registry_errors_keep_owner(self):
        stream = SimpleNamespace(cleanup_complete=False, close=Mock(side_effect=OSError('stream failed')))
        engine = SimpleNamespace(stop_event=threading.Event(), thread=None, cleanup_resources=lambda:True, cleanup_error='',
                                 process_pid=123, process_stream=stream, guard=None)
        backend = DS5Backend({}, engine_factory=lambda:engine)
        with patch('process_audio.recover_pending', side_effect=OSError('registry failed')):
            self.assertFalse(backend.close())
        self.assertIs(engine.process_stream, stream)
        self.assertIn('stream failed', backend._cleanup_error)
        self.assertIn('registry failed', backend._cleanup_error)


class UnifiedCloseTests(unittest.TestCase):
    setUp = gui.GUIQA.setUp
    tearDown = gui.GUIQA.tearDown
    pump = gui.GUIQA.pump
    wait = gui.GUIQA.wait
    select = gui.GUIQA.select

    def test_legacy_shutdown_cancel_restores_unified_poll_without_reviving_output(self):
        self.app._auto_tasks = True
        self.app._close_requested = True
        self.app._desktop_shutdown_ready = True
        self.app.closing = True
        self.app.battery.close()
        App._cancel_close(self.app)
        old_poll = self.app._poll_id
        App._cancel_close(self.app)
        self.assertFalse(self.app._close_requested)
        self.assertFalse(self.app._desktop_shutdown_ready)
        self.assertFalse(self.app.battery.closed.is_set())
        self.assertNotEqual(old_poll, self.app._poll_id)
        self.assertNotIn(old_poll, self.root.tk.call('after', 'info'))
        self.assertEqual(self.world, [])
        self.assertIsNone(self.session.snapshot().active)
        self.assertIsNotNone(self.app.tick_timer)

    def test_qa_preset_partial_save_is_preserved_with_output_specific_settings(self):
        a = self.app
        self.select('xinputlight')
        original = a.xinput_panel.document()
        a.slot_name.set('QA merged preset')
        with patch.object(a.features, 'prune', side_effect=OSError('links denied')):
            a.save_slot()
        self.assertEqual(a.store.slots[0]['name'], 'QA merged preset')
        self.assertIn('links denied', a.status.get())
        self.assertEqual(a.xinput_panel.document(), original)
        self.assertEqual(self.session.snapshot().selected, 'xinputlight')
        self.assertIsNone(self.session.snapshot().active)

    def test_shutdown_cancel_inside_scheduled_poll_keeps_one_poll_chain(self):
        a = self.app
        a._auto_tasks = True
        a._close_requested = True
        with patch.object(App, 'close', side_effect=lambda _app:App._cancel_close(_app)), \
             patch.object(self.root, 'after', wraps=self.root.after) as after:
            a.poll_output(schedule=True)
        polls = [call for call in after.call_args_list if call.args[1] == a.poll_output]
        self.assertEqual(len(polls), 1)
        self.assertIsNotNone(a._poll_id)
        self.assertEqual(self.world, [])


if __name__ == '__main__':
    unittest.main()
