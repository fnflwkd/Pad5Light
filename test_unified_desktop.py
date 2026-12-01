"""Offline handoff of fake DS5 auxiliary owners; no GUI or device calls."""
from types import SimpleNamespace
import threading
import unittest
from unittest.mock import Mock, patch

from unified_desktop import DesktopResources


class ControlledThread:
    """Explicit completion makes restoration ordering deterministic."""
    made = []

    def __init__(self, *, target, name, daemon):
        self.target = target
        self.alive = False
        self.made.append(self)

    def start(self):
        self.alive = True

    def is_alive(self):
        return self.alive

    def finish(self):
        try:
            self.target()
        finally:
            self.alive = False


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.worker = SimpleNamespace(alive=False, cleanup_error=None, cleanup_errors=[],
                                      restore_hiding=Mock())
        self.app = SimpleNamespace(
            root=SimpleNamespace(after_cancel=Mock()),
            studio_window=SimpleNamespace(cancel_pending=Mock(), startup_id='studio-timer', busy=False),
            remap_panel=SimpleNamespace(stop_preview=Mock(return_value=True), busy=False),
            shortcut=SimpleNamespace(stop_event=threading.Event(), finish_stop=Mock(return_value=True)),
            xbox=SimpleNamespace(disable=Mock(), busy=False, worker=self.worker),
            battery=SimpleNamespace(busy=False),
            recovery_active=False, recovery_thread=None)
        self.resources = DesktopResources(self.app)
        ControlledThread.made = []
        self.thread_patch = patch('unified_desktop.threading.Thread', ControlledThread)
        self.thread_patch.start()
        self.addCleanup(self.thread_patch.stop)

    def test_construct_has_no_side_effect(self):
        self.assertEqual(self.resources.poll(), (True, ''))
        self.app.studio_window.cancel_pending.assert_not_called()
        self.app.xbox.disable.assert_not_called()
        self.app.remap_panel.stop_preview.assert_not_called()
        self.assertFalse(self.app.shortcut.stop_event.is_set())

    def test_begin_invalidates_late_studio_read_and_requests_stop(self):
        self.resources.begin()
        self.app.studio_window.cancel_pending.assert_called_once_with()
        self.app.root.after_cancel.assert_called_once_with('studio-timer')
        self.assertIsNone(self.app.studio_window.startup_id)
        self.assertTrue(self.app.shortcut.stop_event.is_set())
        self.app.remap_panel.stop_preview.assert_called_once_with()
        self.app.xbox.disable.assert_called_once_with()
        self.assertTrue(self.resources.pending)
        self.assertEqual(self.resources.poll(), (True, ''))
        self.assertFalse(self.resources.pending)

    def test_pending_owners_block_until_each_reports_completion(self):
        self.resources.begin()
        for owner in (self.app.studio_window, self.app.remap_panel, self.app.xbox, self.app.battery):
            owner.busy = True
            self.assertEqual(self.resources.poll(), (False, ''))
            self.assertTrue(self.resources.pending)
            owner.busy = False
        self.app.recovery_active = True
        self.assertEqual(self.resources.poll(), (False, ''))
        self.app.recovery_active = False
        self.app.recovery_thread = SimpleNamespace(is_alive=lambda: True)
        self.assertEqual(self.resources.poll(), (False, ''))
        self.app.recovery_thread = None
        self.worker.alive = True
        self.assertEqual(self.resources.poll(), (False, ''))
        self.worker.alive = False
        self.assertEqual(self.resources.poll(), (True, ''))

    def test_preview_and_shortcut_release_are_separate_requirements(self):
        self.resources.begin()
        self.app.remap_panel.stop_preview.return_value = False
        self.assertEqual(self.resources.poll(), (False, ''))
        self.app.shortcut.finish_stop.assert_not_called()
        self.app.remap_panel.stop_preview.return_value = True
        self.app.shortcut.finish_stop.return_value = False
        self.assertEqual(self.resources.poll(), (False, ''))
        self.app.shortcut.finish_stop.return_value = True
        self.assertEqual(self.resources.poll(), (True, ''))

    def test_running_ds5_xbox_can_be_retained_for_ds5_audio(self):
        self.worker.alive = True
        self.resources.begin(stop_xbox=False)
        self.app.xbox.disable.assert_not_called()
        self.assertEqual(self.resources.poll(), (True, ''))

    def test_failed_xbox_ownership_cannot_be_ignored_when_retaining_mode(self):
        self.worker.cleanup_error = 'unconfirmed rumble release'
        self.worker.cleanup_errors = [SimpleNamespace(kind='rumble')]
        self.resources.begin(stop_xbox=False)
        ready, error = self.resources.poll()
        self.assertFalse(ready)
        self.assertIn('unconfirmed rumble release', error)
        self.assertIsNotNone(self.worker.cleanup_error)

    def test_unacknowledged_rumble_stop_is_not_restoration_success(self):
        self.worker.cleanup_error = 'USB transfer failed'
        self.worker.cleanup_errors = [SimpleNamespace(kind='rumble')]
        self.resources.begin()
        ready, error = self.resources.poll()
        self.assertFalse(ready)
        self.assertIn('USB transfer failed', error)
        self.assertFalse(self.resources.pending)
        self.worker.restore_hiding.assert_not_called()
        self.assertEqual(len(ControlledThread.made), 0)
        for _ in range(3):
            self.assertEqual(self.resources.poll(), (False, error))
        self.assertEqual(self.worker.cleanup_error, 'USB transfer failed')

    def test_restore_waits_for_stopped_worker_then_confirmed_cleanup(self):
        self.worker.cleanup_error = 'hide restore failed'
        self.worker.cleanup_errors = [SimpleNamespace(kind='hide')]
        self.worker.alive = True
        self.resources.begin()
        self.assertEqual(self.resources.poll(), (False, ''))
        self.assertEqual(ControlledThread.made, [])
        self.worker.alive = False
        self.assertEqual(self.resources.poll(), (False, ''))
        self.assertEqual(len(ControlledThread.made), 1)
        for _ in range(3):
            self.assertEqual(self.resources.poll(), (False, ''))
        self.assertEqual(len(ControlledThread.made), 1)
        def restored(**kwargs):
            self.worker.cleanup_error = None
            self.worker.cleanup_errors = []
        self.worker.restore_hiding.side_effect = restored
        ControlledThread.made[0].finish()
        self.worker.restore_hiding.assert_called_once_with(connected_only=True)
        self.assertEqual(self.resources.poll(), (True, ''))

    def test_failed_restore_is_retained_until_explicit_retry(self):
        self.worker.cleanup_error = 'hide failure'
        self.worker.cleanup_errors = [SimpleNamespace(kind='hide')]
        self.worker.restore_hiding.side_effect = OSError('restore failed')
        self.resources.begin()
        self.assertEqual(self.resources.poll(), (False, ''))
        ControlledThread.made[0].finish()
        ready, error = self.resources.poll()
        self.assertFalse(ready)
        self.assertIn('restore failed', error)
        for _ in range(3):
            self.assertEqual(self.resources.poll(), (False, error))
        self.assertEqual(len(ControlledThread.made), 1)
        self.resources.begin()
        self.assertEqual(self.resources.poll(), (False, ''))
        self.assertEqual(len(ControlledThread.made), 2)
        def restored(**kwargs):
            self.worker.cleanup_error = None
            self.worker.cleanup_errors = []
        self.worker.restore_hiding.side_effect = restored
        ControlledThread.made[1].finish()
        self.assertEqual(self.resources.poll(), (True, ''))

    def test_return_from_restore_without_clearing_failure_is_not_success(self):
        self.worker.cleanup_error = 'unconfirmed ownership'
        self.worker.cleanup_errors = []
        self.resources.begin()
        self.assertEqual(self.resources.poll(), (False, ''))
        ControlledThread.made[0].finish()
        ready, error = self.resources.poll()
        self.assertFalse(ready)
        self.assertIn('unconfirmed ownership', error)

    def test_repeated_stop_does_not_cancel_or_skip_inflight_restoration(self):
        self.worker.cleanup_error = 'hide failure'
        self.worker.cleanup_errors = [SimpleNamespace(kind='hide')]
        self.resources.begin()
        self.resources.poll()
        self.resources.begin()
        self.assertEqual(self.resources.poll(), (False, ''))
        self.assertEqual(len(ControlledThread.made), 1)
        def restored(**kwargs):
            self.worker.cleanup_error = None
        self.worker.restore_hiding.side_effect = restored
        ControlledThread.made[0].finish()
        self.assertEqual(self.resources.poll(), (True, ''))


class EntryGateTests(unittest.TestCase):
    def test_connection_recovery_blocks_open_or_late_xinput_callback(self):
        from connection_recovery import request
        app = SimpleNamespace(closing=False, status=Mock(),
                              output_management_reason=Mock(return_value='XInput selected'))
        with patch('connection_recovery.Recovery') as recovery:
            request(app)
        recovery.assert_not_called()
        app.status.set.assert_called_once_with('XInput selected')

    def test_connection_recovery_keeps_legacy_and_ds5_entry(self):
        from connection_recovery import request
        for gate in (None, Mock(return_value='')):
            app = SimpleNamespace(closing=False, status=Mock())
            if gate is not None:app.output_management_reason = gate
            with patch('connection_recovery.Recovery') as recovery:
                request(app)
            recovery.assert_called_once_with(app)

    def test_xbox_late_start_and_management_jobs_cannot_reactivate(self):
        from xbox_ui import XboxUI
        owner = SimpleNamespace(app=SimpleNamespace(output_management_reason=lambda: 'XInput selected'),
                                start_requested=True, worker=SimpleNamespace(status=''))
        action = Mock()
        XboxUI.submit(owner, 'probe', action)
        self.assertFalse(owner.start_requested)
        self.assertEqual(owner.worker.status, 'XInput selected')
        action.assert_not_called()
        owner.start_requested = True
        XboxUI.begin(owner)
        self.assertFalse(owner.start_requested)
        self.assertEqual(owner.worker.status, 'XInput selected')

    def test_readonly_studio_jobs_still_use_output_gate(self):
        from task_exclusion import management_reason
        app = SimpleNamespace(output_management_reason=Mock(return_value='XInput selected'))
        self.assertEqual(management_reason(app, readonly=True), 'XInput selected')
        app.output_management_reason.assert_called_once_with(readonly=True)


class AudioPauseHookTests(unittest.TestCase):
    def make_app(self):
        engine = SimpleNamespace(errors=0, stop_event=threading.Event(), guard=None,
                                 thread=SimpleNamespace(is_alive=lambda: False))
        app = SimpleNamespace(engine=engine, stopping=False, closing=False,
                              intent_generation=0, stop=Mock(), root=SimpleNamespace(after=Mock()))
        panel = SimpleNamespace(app=app, target=lambda: 'selected-studio', status=Mock())
        return app, panel

    def test_internal_remap_pause_uses_audio_only_hook(self):
        from remap_audio_pause import AudioPause
        app, panel = self.make_app()
        def pause():
            app.intent_generation += 1
            app.engine.stop_event.set()
        app.pause_audio_for_remap = Mock(side_effect=pause)
        with patch('xbox_settings_job.bind', return_value='existing-xbox-binding'):
            paused = AudioPause(panel)
        app.pause_audio_for_remap.assert_called_once_with()
        app.stop.assert_not_called()
        self.assertEqual(paused.intent, 1)
        self.assertEqual(paused.xbox_binding, 'existing-xbox-binding')
        self.assertTrue(paused.resume_allowed)

    def test_legacy_remap_pause_retains_existing_stop(self):
        from remap_audio_pause import AudioPause
        app, panel = self.make_app()
        with patch('xbox_settings_job.bind', return_value=None):
            AudioPause(panel)
        app.stop.assert_called_once_with()

    def test_remap_wait_does_not_release_before_coordinator_cleanup(self):
        from remap_audio_pause import AudioPause
        app, panel = self.make_app()
        with patch('xbox_settings_job.bind', return_value=None):
            paused = AudioPause(panel)
        app.audio_cleanup_pending = lambda: True
        paused.valid = lambda: True
        ready, failed = Mock(), Mock()
        paused.wait(ready, failed)
        ready.assert_not_called()
        failed.assert_not_called()
        self.assertIs(app.engine, paused.engine)
        self.assertEqual(app.root.after.call_args.args[0], 50)

    def test_async_resume_reports_accepted_request(self):
        from remap_audio_pause import AudioPause
        app, panel = self.make_app()
        with patch('xbox_settings_job.bind', return_value=None):
            paused = AudioPause(panel)
        app.engine = None
        app.start = Mock(return_value=True)
        paused.valid = lambda: True
        self.assertTrue(paused.resume())
        app.start.assert_called_once_with()


class RecoveryRefreshTests(unittest.TestCase):
    def refresh_success(self, recovery):
        from connection_recovery import RecoveryResult
        recovery.refresh(RecoveryResult(recovery.path, restored_saved_profile=True))

    def make_recovery(self, pending=None):
        from connection_recovery import Recovery
        app = SimpleNamespace(
            closing=False, recovery_active=True, recovery_waiting=False,
            status=Mock(), root=SimpleNamespace(after=Mock()),
            studio_window=SimpleNamespace(discover=Mock(), invalidate=Mock(), busy=True),
            remap_panel=SimpleNamespace(revert=Mock(), invalidate_snapshot=Mock(), busy=False),
            xbox=SimpleNamespace(worker=SimpleNamespace(path='studio', run_error='old',
                                                       clear_cleanup_kinds=Mock())))
        if pending is not None:app.output_cleanup_pending = Mock(return_value=pending)
        recovery = Recovery.__new__(Recovery)
        recovery.app, recovery.path = app, 'studio'
        recovery.cancel = threading.Event()
        return app, recovery

    def test_successful_reset_waits_for_unified_cleanup_before_read(self):
        app, recovery = self.make_recovery(pending=True)
        with patch('connection_recovery.time.monotonic', return_value=100):
            self.refresh_success(recovery)
            app.studio_window.discover.assert_not_called()
            self.assertFalse(recovery.refresh_started)
            self.assertEqual(recovery.phase, 'refresh')
            self.assertFalse(app.recovery_active)
            self.assertTrue(app.shared_read_pending)
            recovery._tick()
            app.studio_window.discover.assert_not_called()
            app.output_cleanup_pending.return_value = False
            recovery._tick()
        self.assertTrue(recovery.refresh_started)
        app.studio_window.discover.assert_called_once_with(restore=False, preferred_path='studio')

    def test_pending_cleanup_timeout_does_not_bypass_output_gate(self):
        app, recovery = self.make_recovery(pending=True)
        with patch('connection_recovery.time.monotonic', return_value=100):
            self.refresh_success(recovery)
        with patch('connection_recovery.time.monotonic', return_value=161):
            recovery._tick()
        app.studio_window.discover.assert_not_called()
        self.assertEqual(recovery.phase, 'done')
        self.assertFalse(app.shared_read_pending)
        self.assertIn('출력 정리가 확인되지', app.status.set.call_args.args[0])

    def test_legacy_recovery_still_reads_immediately(self):
        app, recovery = self.make_recovery()
        self.refresh_success(recovery)
        app.studio_window.discover.assert_called_once_with(restore=False, preferred_path='studio')
        self.assertTrue(recovery.refresh_started)

    def test_close_cancels_deferred_read(self):
        app, recovery = self.make_recovery(pending=True)
        self.refresh_success(recovery)
        app.closing = True
        app.output_cleanup_pending.return_value = False
        recovery._tick()
        self.assertTrue(recovery.cancel.is_set())
        app.studio_window.discover.assert_not_called()


if __name__ == '__main__':
    unittest.main()
