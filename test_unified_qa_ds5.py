"""DS5 integration regressions with fake owners; no hardware or user settings."""
from types import SimpleNamespace
import queue
import threading
import time
import unittest
from unittest.mock import Mock, patch

from unified_app import UnifiedApp, LABELS
from unified_session import SessionStatus


class Value:
    def __init__(self, value):self.value=value
    def get(self):return self.value
    def set(self, value):self.value=value


class Widget:
    def __init__(self):self.values={}
    def configure(self, **kwargs):self.values.update(kwargs)
    def cget(self, key):return self.values.get(key)


class RecoveryGateTests(unittest.TestCase):
    def test_explicit_recovery_uses_narrow_gate_while_normal_controls_stay_blocked(self):
        from connection_recovery import request
        app=SimpleNamespace(closing=False, status=Mock(),
                            output_management_reason=Mock(return_value='cleanup failure retained'),
                            output_recovery_reason=Mock(return_value=''))
        with patch('connection_recovery.Recovery') as recovery:
            request(app)
        recovery.assert_called_once_with(app)
        app.output_management_reason.assert_not_called()

    def test_live_or_wrong_route_recovery_gate_still_refuses_device_reset(self):
        from connection_recovery import request
        app=SimpleNamespace(closing=False, status=Mock(),
                            output_management_reason=Mock(return_value=''),
                            output_recovery_reason=Mock(return_value='XInput owner still active'))
        with patch('connection_recovery.Recovery') as recovery:
            request(app)
        recovery.assert_not_called()
        app.status.set.assert_called_once_with('XInput owner still active')

    def test_finished_audio_thread_with_cleanup_owner_blocks_recovery_writes(self):
        from connection_recovery import Recovery
        app=SimpleNamespace(closing=False,
                            engine=SimpleNamespace(thread=SimpleNamespace(is_alive=lambda:False)),
                            audio_cleanup_pending=Mock(return_value=True),
                            output_cleanup_pending=Mock(side_effect=AssertionError('circular desktop barrier')),
                            root=SimpleNamespace(after=Mock()),
                            shortcut=SimpleNamespace(finish_stop=lambda:True),
                            remap_panel=SimpleNamespace(stop_preview=lambda:True, busy=False),
                            studio_window=SimpleNamespace(busy=False), battery=SimpleNamespace(busy=False),
                            xbox=SimpleNamespace(worker=SimpleNamespace(alive=False), busy=False))
        recovery=Recovery.__new__(Recovery)
        recovery.app=app;recovery.phase='stop';recovery.deadline=time.monotonic()+30
        recovery.launch=Mock()
        recovery._tick()
        recovery.launch.assert_not_called()
        app.root.after.assert_called_once()
        app.audio_cleanup_pending.return_value=False
        recovery._tick()
        recovery.launch.assert_called_once_with()
        app.output_cleanup_pending.assert_not_called()

    def test_recovery_blocker_names_retained_audio_resource(self):
        from task_exclusion import recovery_blockers
        app=SimpleNamespace(engine=SimpleNamespace(thread=SimpleNamespace(is_alive=lambda:False)),
                            audio_cleanup_pending=lambda:True)
        self.assertIn('오디오 자원 정리 확인',recovery_blockers(app))

    def test_open_xbox_troubleshooter_disables_after_route_change(self):
        from xbox_troubleshoot_ui import TroubleshootWindow
        reason=Value('')
        app=SimpleNamespace(closing=False, output_management_reason=reason.get)
        window=TroubleshootWindow.__new__(TroubleshootWindow)
        window.owner=SimpleNamespace(app=app,busy=False,worker=SimpleNamespace(alive=False))
        self.assertTrue(window.available())
        reason.set('XInput selected')
        self.assertFalse(window.available())
        reason.set('')
        self.assertTrue(window.available())

    def test_late_troubleshooter_callback_never_opens_confirmation_or_submits(self):
        from xbox_troubleshoot_ui import TroubleshootWindow
        window=TroubleshootWindow.__new__(TroubleshootWindow)
        window.owner=SimpleNamespace(app=SimpleNamespace(closing=False,output_management_reason=lambda:'XInput selected'),
                                     busy=False,worker=SimpleNamespace(alive=False),submit=Mock())
        window.data={'action':'restore'}
        with patch('xbox_troubleshoot_ui.messagebox.askyesno') as confirm:
            window.repair()
        confirm.assert_not_called()
        window.owner.submit.assert_not_called()

    def test_late_driver_probe_cannot_prompt_install_after_output_selection(self):
        from test_xbox import StandaloneDriverTests
        from xbox_backend import DriverMissing
        owner=StandaloneDriverTests().make_ui()
        owner.app.output_management_reason=lambda:'XInput selected'
        owner.jobs.put(('driver_probe',None,DriverMissing()))
        with patch('xbox_ui.messagebox.askyesno',return_value=True) as confirm:
            owner.tick()
        confirm.assert_not_called()
        owner.submit.assert_not_called()

    def test_late_install_result_preserves_reboot_without_followup_probe(self):
        from test_xbox import StandaloneDriverTests
        for kind in ('driver_install','install','hide_install'):
            with self.subTest(kind=kind):
                owner=StandaloneDriverTests().make_ui()
                owner.start_requested=False
                owner.app.output_management_reason=lambda:'XInput selected'
                owner.jobs.put((kind,3010,None))
                owner.tick()
                self.assertTrue(owner.driver_reboot)
                self.assertIn('3010',owner.worker.status)
                self.assertIn('재부팅',owner.worker.status)
                owner.submit.assert_not_called()
                owner.begin.assert_not_called()

    def test_open_xbox_dialog_controls_follow_output_gate(self):
        from test_xbox import StandaloneDriverTests
        owner=StandaloneDriverTests().make_ui()
        reason=Value('XInput selected')
        owner.app.output_management_reason=reason.get
        owner.dialog=SimpleNamespace(winfo_exists=lambda:True)
        owner.label=Widget();owner.on=Widget();owner.off=Widget();owner.driver=Widget()
        owner.remove=Widget();owner.trouble=Widget();owner.elapsed=Widget()
        owner.progress=SimpleNamespace(stop=lambda:None)
        owner.rendered_revision=owner.log_revision=0
        owner.tick()
        for widget in (owner.on,owner.driver,owner.remove,owner.trouble):
            self.assertEqual(widget.cget('state'),'disabled')
        self.assertIn('XInput selected',owner.label.cget('text'))
        reason.set('')
        owner.tick()
        self.assertEqual(owner.on.cget('state'),'normal')


class ConnectionPopupTests(unittest.TestCase):
    def app(self, state):
        app=UnifiedApp.__new__(UnifiedApp)
        app._integrated_ready=True
        app._close_requested=False
        app.engine=None
        app.closing=False
        app.resources=SimpleNamespace(pending=False,error='')
        app.coordinator=SimpleNamespace(snapshot=lambda:state)
        app.conn_widgets={key:Widget() for key in ('source','output','channel')}
        app.normal_button=Widget()
        app.scope=Value('device')
        app.capture_channels=lambda:6
        return app

    def test_open_connection_popup_cannot_edit_active_xinput_capture(self):
        app=self.app(SessionStatus('xinputlight',active='xinputlight',owner_mode='xinputlight',phase='running'))
        app.render_connection()
        for key in ('source','channel'):
            self.assertEqual(app.conn_widgets[key].cget('state'),'disabled',key)

    def test_connection_popup_unlocks_common_input_after_full_stop(self):
        app=self.app(SessionStatus('xinputlight'))
        app.render_connection()
        self.assertEqual(app.conn_widgets['source'].cget('state'),'readonly')
        self.assertEqual(app.conn_widgets['channel'].cget('state'),'readonly')


class LateIntentTests(unittest.TestCase):
    def test_output_selection_cancels_remap_resume_without_starting_other_output(self):
        from remap_audio_pause import AudioPause
        from dataclasses import replace
        app=UnifiedApp.__new__(UnifiedApp)
        state=Value(SessionStatus('ds5light',active='ds5light',owner_mode='ds5light',phase='running'))
        app.coordinator=SimpleNamespace(snapshot=state.get,
            select=lambda mode:state.set(replace(state.get(),selected=mode)))
        app.output_choice=Value(LABELS['xinputlight'])
        app.intent_generation=5;app.closing=False;app.engine=None
        app.studio_window=SimpleNamespace(cancel_pending=Mock())
        app.bridge_panel=SimpleNamespace(reset_manual_confirmation=Mock())
        app._show_route=Mock();app.schedule_session=Mock();app.start=Mock()
        pause=AudioPause.__new__(AudioPause)
        pause.app=app;pause.panel=SimpleNamespace(target=lambda:b'old-studio')
        pause.path=b'old-studio';pause.selection=();pause.intent=5
        pause.xbox_binding=object();pause.resume_allowed=True
        pause.engine=SimpleNamespace(errors=0);pause.errors=0;pause.guard=None
        with patch('xbox_settings_job.validate'):
            self.assertTrue(pause.valid())
            app.select_output()
            self.assertFalse(pause.resume())
        self.assertEqual(state.get().selected,'xinputlight')
        self.assertEqual(state.get().active,'ds5light')
        app.start.assert_not_called()
        app.studio_window.cancel_pending.assert_called_once()
        app.bridge_panel.reset_manual_confirmation.assert_called_once()


class RecoveryCloseTests(unittest.TestCase):
    def recovery(self):
        from connection_recovery import Recovery
        app=SimpleNamespace(closing=False,_close_requested=False,recovery_active=True,recovery_waiting=False,
                            root=SimpleNamespace(after=Mock()),status=Mock(),
                            studio_window=SimpleNamespace(discover=Mock()))
        recovery=Recovery.__new__(Recovery)
        recovery.app=app;recovery.path=b'owned-studio';recovery.phase='restore'
        recovery.cancel=threading.Event();recovery.results=queue.Queue()
        recovery._close_cancelled=False;recovery.thread=None
        return app,recovery

    def test_close_intent_retains_inflight_worker_then_cannot_resume_after_close_cancel(self):
        app,recovery=self.recovery()
        alive=Value(True)
        worker=SimpleNamespace(is_alive=alive.get)
        recovery.thread=app.recovery_thread=worker
        app._close_requested=True
        recovery._tick()
        self.assertTrue(recovery.cancel.is_set())
        self.assertTrue(app.recovery_active)
        self.assertEqual(recovery.phase,'close_wait')
        self.assertIs(recovery.thread,worker)
        app._close_requested=False
        with patch('connection_recovery.threading.Thread') as new_worker:
            recovery.launch()
        new_worker.assert_not_called()
        self.assertTrue(recovery.cancel.is_set())
        self.assertTrue(app.recovery_active)
        alive.set(False)
        recovery._tick()
        self.assertFalse(app.recovery_active)
        self.assertEqual(recovery.phase,'done')
        recovery.begin_refresh()
        app.studio_window.discover.assert_not_called()

    def test_native_valid_callback_latches_close_before_next_gui_tick(self):
        app,recovery=self.recovery()
        checks=[]
        def reset(path,valid):
            self.assertEqual(path,b'owned-studio')
            app._close_requested=True
            checks.append(valid())
            app._close_requested=False
            checks.append(valid())
            return path
        with patch('connection_recovery.threading.Thread') as thread, \
             patch('connection_recovery.reset_device',side_effect=reset):
            recovery.launch()
            thread.call_args.kwargs['target']()
        self.assertEqual(checks,[False,False])
        self.assertTrue(recovery.cancel.is_set())
        self.assertTrue(recovery._close_cancelled)

    def test_close_intent_blocks_new_recovery_before_actual_window_shutdown(self):
        from connection_recovery import request
        app,_=self.recovery();app._close_requested=True
        with patch('connection_recovery.Recovery') as recovery:
            request(app)
        recovery.assert_not_called()


if __name__=='__main__':unittest.main()
