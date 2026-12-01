"""Unified GUI QA with real Tk, fake engines, and isolated user settings."""
from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import tkinter as tk

from unified_app import UnifiedApp, LABELS, AUTO
from unified_session import UnifiedSession, BackendState
from unified_desktop import DesktopResources


class FakeBackend:
    def __init__(self, world, mode, settings):
        self.world, self.mode = world, mode
        self.settings = settings
        self.ready = False
        self.complete = True
        self.error = ''
        self.controls_seen = []
        self.engine = SimpleNamespace(capture_channels=2, capture_layout=3, guard=None,
                                      status='fake output', errors=0, stop_event=threading.Event(),
                                      stats=lambda: {'fake': True}, request_controls=self.controls_seen.append,
                                      thread=SimpleNamespace(is_alive=lambda: self.ready))
        world.append(self)

    def start(self, lease):
        self.lease = lease
        self.engine.stop_event = lease.cancelled
        self.ready = True

    def snapshot(self):return BackendState(ready=self.ready, error=self.error)
    def request_stop(self):self.ready = False
    def close(self):self.ready = False;return self.complete


class GUIQA(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory(prefix='unified-qa-'))
        self.directory = Path(folder)/'settings'
        self.stack.enter_context(patch.dict(os.environ, {'LOCALAPPDATA':folder, 'APPDATA':folder}))
        self.stack.enter_context(patch('app.devices', side_effect=AssertionError('Actual device enumeration')))
        self.stack.enter_context(patch('runtime_guard.RuntimeGuard', side_effect=AssertionError('Actual Studio')))
        self.stack.enter_context(patch('xinput_capture.list_loopback_devices', return_value=[dict(index=1,name='Fake speakers',endpoint_id='fake',is_default=True)]))
        self.world = []
        self.session = UnifiedSession({mode: (lambda settings, mode=mode: FakeBackend(self.world, mode, settings)) for mode in LABELS})
        self.root = tk.Tk()
        self.root.withdraw()
        self.callback_errors = []
        self.root.report_callback_exception = lambda kind, value, trace: self.callback_errors.append(str(value))
        self.app = UnifiedApp(self.root, settings_dir=self.directory, coordinator=self.session,
                              enumerate_devices=False, auto_tasks=False)
        self.app.close_callback = Mock()
        self.root.update_idletasks()

    def tearDown(self):
        for backend in self.world:backend.complete = True
        self.session.close()
        self.app.session_ready = False
        for timer in self.root.tk.call('after', 'info'):
            # Tcl/ttk also owns timers whose script is a Tcl list. Tkinter's
            # after_cancel tries to delete that list as a Python command.
            # Cancel all timers in Tcl; root.destroy owns Python commands.
            self.root.tk.call('after', 'cancel', timer)
        self.root.destroy()
        self.assertEqual(self.callback_errors, [])

    def pump(self, seconds=.05):
        until = time.perf_counter()+seconds
        while time.perf_counter()<until:
            self.app.poll_output(schedule=False)
            self.root.update()
            time.sleep(.005)

    def wait(self, phase, active=None):
        deadline = time.perf_counter()+3
        while time.perf_counter()<deadline:
            self.pump(.01)
            state = self.session.snapshot()
            if state.phase==phase and state.active==active:return state
        self.fail(str(self.session.snapshot()))

    def select(self, mode):
        self.app.output_choice.set(LABELS[mode])
        self.app.select_output()

    def test_startup_and_restore_never_start_engines(self):
        self.pump()
        self.assertEqual(self.world, [])
        self.assertIsNone(self.session.snapshot().active)

    def test_idle_polling_does_not_starve_debounced_settings_save(self):
        self.app.device_channel_cache[AUTO] = 2
        self.app.strength.set(67)
        self.app.update_controls()
        self.pump(1.1)
        self.assertTrue(self.app.output_store.path.exists(), 'UI polling postponed every pending save')
        self.assertEqual(self.app.session.value['settings']['controls']['strength'], .67)

    def test_stable_poll_does_not_rewrite_channel_selection(self):
        self.app.device_channel_cache[AUTO] = 2
        self.app.poll_output(schedule=False)
        writes = Mock()
        trace = self.app.channel.trace_add('write', writes)
        for _ in range(10):self.app.poll_output(schedule=False)
        self.app.channel.trace_remove('write', trace)
        writes.assert_not_called()

    def test_xinput_connection_popup_locks_and_unlocks_capture_controls(self):
        self.select('xinputlight')
        self.app.start()
        self.wait('running', 'xinputlight')
        self.app.open_connection()
        self.root.update_idletasks()
        self.assertTrue(all(str(w['state'])=='disabled' for w in self.app.conn_widgets.values()))
        self.app.stop()
        self.wait('stopped')
        self.app.render_connection()
        self.assertEqual(str(self.app.conn_widgets['source']['state']), 'readonly')

    def test_bridge_controls_preserved_and_external_owner_blocks_studio_operations(self):
        self.app.bridge_panel.variables['intensity'].set('137')
        self.app.xinput_panel.variables['master'].set('0.42')
        self.select('ds5bridgelight')
        self.app.start()
        self.wait('running', 'ds5bridgelight')
        self.assertEqual(self.world[-1].settings['studio'].intensity, 137)
        self.assertIn('미구현', self.app.xinput_note['text'])
        self.select('ds5light')
        self.assertTrue(self.app.output_management_reason())
        self.assertTrue(self.app.output_recovery_reason())
        self.app.open_connection()
        self.assertTrue(all(str(w['state']) == 'disabled' for w in self.app.conn_widgets.values()))
        self.app.start()
        self.wait('running', 'ds5light')
        self.select('xinputlight')
        self.app.start()
        self.wait('running', 'xinputlight')
        self.select('ds5bridgelight')
        self.app.start()
        self.wait('running', 'ds5bridgelight')
        self.assertEqual(self.world[-1].settings['studio'].intensity, 137)
        self.assertEqual(self.app.xinput_panel.document()['motors']['master'], .42)

    def test_actual_default_bridge_reports_blocked_without_input_enumeration(self):
        from unified_bridge_backend import BridgeBackend
        self.session._factories['ds5bridgelight'] = BridgeBackend
        self.app.start()
        self.wait('running', 'ds5light')
        old = self.world[-1]
        self.select('ds5bridgelight')
        with patch('xinput_capture.list_loopback_devices', side_effect=AssertionError('Real capture enumeration')):
            self.app.start()
            self.wait('error')
            self.pump(.02)  # Render the worker status observed by wait().
        self.assertTrue(old.lease.cancelled.is_set())
        self.assertIsNone(self.session.snapshot().owner_mode)
        self.assertIn('수동 raw', self.app.status.get())
        self.assertIn('없음', self.app.actual.get())
        self.assertEqual(len(self.world), 1)

    def test_selection_changes_do_not_retarget_active_engine(self):
        self.app.start()
        self.wait('running', 'ds5light')
        old = self.world[0]
        self.select('xinputlight')
        self.assertEqual(self.session.snapshot().active, 'ds5light')
        self.assertEqual(len(self.world), 1)
        before = len(old.controls_seen)
        self.app.strength.set(31)
        self.app.update_controls()
        self.assertEqual(len(old.controls_seen), before)
        self.app.start()
        self.wait('running', 'xinputlight')
        self.assertTrue(old.lease.cancelled.is_set())
        self.assertEqual(self.world[-1].settings['controls'].strength, .31)

    def test_ds5_refresh_waits_for_stop_and_runs_exactly_once(self):
        self.app.start()
        self.wait('running', 'ds5light')
        with patch.object(self.app, 'prepare_device_read', return_value=True), patch.object(self.app.studio_window, 'discover') as discover:
            self.app.refresh_device()
            discover.assert_not_called()
            self.wait('stopped')
            self.pump()
            discover.assert_called_once_with()

    def test_explicit_stop_cancels_pending_refresh(self):
        self.app.start()
        self.wait('running', 'ds5light')
        with patch.object(self.app.studio_window, 'discover') as discover:
            self.app.refresh_device()
            self.app.stop()
            self.wait('stopped')
            discover.assert_not_called()
            self.assertFalse(self.app.device_read_after_stop)

    def test_selection_cancels_pending_refresh_and_late_refresh_cannot_stop_ds5(self):
        self.app.start()
        self.wait('running', 'ds5light')
        self.select('xinputlight')
        self.app.refresh_device()
        self.assertEqual(self.session.snapshot().active, 'ds5light')
        self.select('ds5light')
        with patch.object(self.app.studio_window, 'discover') as discover:
            self.app.refresh_device()
            self.select('xinputlight')
            self.wait('stopped')
            discover.assert_not_called()

    def test_game_refresh_blocks_start_before_capture_snapshot(self):
        self.app.games_busy = True
        self.app.render()
        self.assertEqual(str(self.app.start_button['state']), 'disabled')
        with patch.object(self.app, '_launch_settings') as launch:
            self.assertFalse(self.app.start())
            launch.assert_not_called()
        self.assertEqual(self.world, [])

    def test_cleanup_exception_stops_all_owners_and_never_starts_new_output(self):
        self.app.start()
        self.wait('running', 'ds5light')
        self.select('xinputlight')
        with patch.object(self.app.remap_panel, 'stop_preview', side_effect=OSError('retained preview failure')), patch.object(self.app.xbox, 'disable') as disable:
            self.assertFalse(self.app.start())
            self.wait('error')
            disable.assert_called_once()
            self.assertIn('retained preview failure', self.app.actual.get() + self.app.status.get())
            self.assertEqual(len(self.world), 1)
            self.assertIsNone(self.session.snapshot().active)
        self.app.stop()
        self.wait('stopped')
        self.app.start()
        self.wait('running', 'xinputlight')

    def test_close_failure_can_cancel_close_and_recover_without_restart(self):
        self.app.xbox.worker.cleanup_error = 'unconfirmed zero'
        self.app.xbox.worker.cleanup_errors = [SimpleNamespace(kind='rumble')]
        with patch.object(self.app.xbox, 'disable'), patch('unified_app.App.close') as original_close:
            self.app.close()
            self.pump()
            original_close.assert_not_called()
            self.assertTrue(self.app._close_requested)
            self.assertEqual(self.app.start_button['text'], '종료 취소')
            self.assertTrue(self.app.output_recovery_reason())
            self.app.start_button.invoke()
            self.assertFalse(self.app._close_requested)
            self.assertEqual(self.app.output_recovery_reason(), '')
            self.assertTrue(self.app.output_management_reason())
            self.assertEqual(str(self.app.studio_window.recover['state']), 'normal')
            self.assertEqual(self.world, [])
            self.app.xbox.worker.cleanup_error = None
            self.app.xbox.worker.cleanup_errors = []
            self.app.stop()
            self.wait('stopped')

    def test_original_shutdown_begins_only_after_cleanup_confirmed(self):
        self.app.start()
        self.wait('running', 'ds5light')
        self.world[0].complete = False
        with patch('unified_app.App.close') as original_close:
            self.app.close()
            self.wait('cleanup_failed')
            original_close.assert_not_called()
            self.world[0].complete = True
            self.app.stop()
            # Successful retry releases the owner while preserving its error.
            self.wait('error')
            original_close.assert_called()
            self.assertTrue(self.app._desktop_shutdown_ready)
        self.app.cancel_close()

    def test_ds5_battery_keeps_selected_path_and_pauses_during_device_work(self):
        panel = self.app.studio_window
        panel.paths = [b'selected-studio']
        panel.device.configure(values=['Selected Studio'])
        panel.device.current(0)
        with patch.object(self.app.battery, 'tick') as battery, patch.object(self.app, 'sync_shortcut'), patch('automatic_recovery.tick'):
            self.app.remap_panel.busy = True
            self.app.tick()
            battery.assert_called_once_with(paused=True, preferred=b'selected-studio')
            self.app.remap_panel.busy = False

    def test_close_intent_is_latched_before_immediate_cancel(self):
        latch = Mock()
        self.app.recovery_controller = SimpleNamespace(closing_requested=latch)
        with patch('unified_app.App.close'):
            self.app.close()
            latch.assert_called_once_with()
            self.app.cancel_close()
        self.assertEqual(self.world, [])

    def test_guard_sync_waits_for_management_then_retries_same_revision(self):
        self.app.start()
        self.wait('running', 'ds5light')
        self.world[0].engine.guard = SimpleNamespace(revision=7, connection='same')
        with patch('guard_ui_sync.sync') as sync, patch('automatic_recovery.tick'), patch.object(self.app, 'sync_shortcut'), patch.object(self.app.battery, 'tick'):
            self.app.xbox.busy = True
            self.app.tick()
            sync.assert_not_called()
            self.app.xbox.busy = False
            self.app.tick()
            sync.assert_called_once_with(self.app.studio_window, self.world[0].engine.guard)


class CleanupExceptionQA(unittest.TestCase):
    def test_preview_stop_failure_does_not_skip_xbox_or_shortcut_stop(self):
        app = SimpleNamespace(
            root=SimpleNamespace(after_cancel=Mock()),
            studio_window=SimpleNamespace(cancel_pending=Mock(), startup_id=None, busy=False),
            remap_panel=SimpleNamespace(stop_preview=Mock(side_effect=OSError('preview cleanup failed')),busy=False),
            shortcut=SimpleNamespace(stop_event=threading.Event(),finish_stop=Mock(return_value=True)),
            xbox=SimpleNamespace(disable=Mock(),busy=False,worker=SimpleNamespace(alive=False,cleanup_error=None)),
            battery=SimpleNamespace(busy=False))
        resources = DesktopResources(app)
        resources.begin()
        app.xbox.disable.assert_called_once()
        self.assertTrue(app.shortcut.stop_event.is_set())
        self.assertIn('preview cleanup failed', resources.error)
        self.assertEqual(resources.poll(), (False, resources.error))
        app.remap_panel.stop_preview.side_effect = None
        app.remap_panel.stop_preview.return_value = True
        resources.begin()
        self.assertEqual(resources.poll(), (True, ''))


if __name__ == '__main__':unittest.main()
