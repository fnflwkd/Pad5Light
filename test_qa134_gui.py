"""Standalone GUI QA: real Tk with fake engines and isolated settings."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch
import tkinter as tk

import app
from presets import PresetStore
from session_settings import SessionStore
from feature_settings import FeatureStore
from remap_presets import RemapPresets


def settings():
    return dict(name='Legacy preset', game_exe='', scope='device', channels=6,
                input=app.AUTO, output=app.AUTO,
                controls=dict(mode='normal', bypass=False, strength=.73,
                              background=True, transient=False))


class StoreFailureTests(unittest.TestCase):
    def test_metadata_access_errors_are_latched_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'settings.json'
            path.write_bytes(b'untouched')
            for cls in (PresetStore, SessionStore, FeatureStore, RemapPresets):
                with self.subTest(store=cls.__name__):
                    with patch.object(Path,'exists',side_effect=PermissionError('metadata denied')):
                        store=cls(path)
                    self.assertIn('metadata denied',store.error)
                    self.assertEqual(path.read_bytes(),b'untouched')

    def test_legacy_presets_and_session_backup_survive_migration(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'presets.json';session_path=Path(folder)/'last.json'
            preset=settings()
            path.write_text(json.dumps(dict(version=1,slots=[preset]+[None]*11)),encoding='utf-8')
            doc=dict(version=1,settings=preset,sort='name',slot=0,details=False)
            session_path.write_text(json.dumps(doc),encoding='utf-8')
            old_preset=path.read_bytes();old_session=session_path.read_bytes()
            store=PresetStore(path);new=copy.deepcopy(preset);new['channels']=8
            store.save(1,new)
            session=SessionStore(session_path);doc=copy.deepcopy(doc);doc['version']=2;doc['settings']=new;session.save(doc)
            self.assertEqual(path.with_name('presets.v1.backup.json').read_bytes(),old_preset)
            self.assertEqual(session_path.with_name('last.v1.backup.json').read_bytes(),old_session)
            self.assertEqual(PresetStore(path).slots[1],new)
            self.assertEqual(SessionStore(session_path).value,doc)


class GUISettingsQA(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack();self.addCleanup(self.stack.close)
        folder=self.stack.enter_context(tempfile.TemporaryDirectory(prefix='ds5-qa134-gui-'))
        self.folder=Path(folder)
        self.stack.enter_context(patch.dict(os.environ,{'APPDATA':folder,'LOCALAPPDATA':folder}))
        self.stack.enter_context(patch.object(sys,'argv',['app','--preset-test-path',str(self.folder/'presets.json')]))
        self.stack.enter_context(patch('app.devices',return_value=[]))
        self.stack.enter_context(patch('studio_ui.devices',return_value=[]))
        self.stack.enter_context(patch('app.process_list',return_value=[]))
        self.stack.enter_context(patch('app.BatteryMonitor.tick'))
        self.stack.enter_context(patch('automatic_recovery.tick'))
        self.io=self.stack.enter_context(patch('studio_ui.run_device',side_effect=AssertionError('Unexpected physical write/read')))
        self.root=tk.Tk();self.root.withdraw();self.errors=[]
        self.root.report_callback_exception=lambda cls,value,tb:self.errors.append(str(value))
        self.a=app.App(self.root);self.a.close_callback=Mock()
        self.root.update_idletasks()
        self.cancel_timers()

    def cancel_timers(self):
        for timer in self.root.tk.call('after','info'):
            self.root.tk.call('after','cancel',timer)
        self.a.session_timer=None

    def tearDown(self):
        self.a.session_ready=False
        self.cancel_timers()
        self.root.destroy()
        self.assertEqual(self.errors,[])
        self.io.assert_not_called()

    def pump(self,seconds=.05):
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            self.root.update();time.sleep(.005)

    def test_preset_save_partial_failure_keeps_display_in_sync(self):
        a=self.a;a.slot_name.set('Saved despite link error')
        with patch.object(a.features,'prune',side_effect=PermissionError('links denied')),patch('app.messagebox.showerror') as error:
            a.save_slot()
        self.assertEqual(PresetStore(a.store.path).slots[0]['name'],'Saved despite link error')
        self.assertIn('Saved despite link error',a.slot.get())
        self.assertIn('Saved despite link error',a.notice.get())
        self.assertIn('links denied',a.status.get())
        error.assert_not_called()

    def test_preset_delete_partial_failure_keeps_display_in_sync(self):
        a=self.a;a.store.save(0,settings());a.refresh_slots(0)
        with patch.object(a.features,'prune',side_effect=PermissionError('links denied')):
            a.delete_slot()
        self.assertIsNone(PresetStore(a.store.path).slots[0])
        self.assertNotIn('Legacy preset',a.slot.get())
        self.assertIn('links denied',a.status.get())

    def test_corrupt_feature_file_is_preserved_when_pc_preset_is_saved(self):
        a=self.a;original=b'{broken feature settings';a.features.path.write_bytes(original)
        a.features=FeatureStore(a.features.path);a.slot_name.set('Independent PC preset')
        with patch('app.messagebox.showerror') as error:a.save_slot()
        self.assertEqual(a.features.path.read_bytes(),original)
        self.assertEqual(PresetStore(a.store.path).slots[0]['name'],'Independent PC preset')
        self.assertIn('Independent PC preset',a.slot.get())
        self.assertIn('Unreadable feature settings',a.status.get())
        error.assert_not_called()

    def test_preset_write_failure_keeps_original_and_display(self):
        a=self.a;a.store.save(0,settings());a.refresh_slots(0);original=a.store.path.read_bytes();a.slot_name.set('New name')
        with patch('presets.os.replace',side_effect=PermissionError('preset denied')),patch('app.messagebox.showerror') as error:
            a.save_slot()
        self.assertEqual(a.store.path.read_bytes(),original)
        self.assertIn('Legacy preset',a.slot.get())
        error.assert_called_once()

    def test_keyboard_switch_and_small_screen_focus_access(self):
        a=self.a;self.root.deiconify();self.root.geometry('640x400');self.pump()
        def focus_ready(widget):
            # Windows may deliver activation/focus after the geometry/scroll events.
            # Do not send a synthetic key until its actual recipient is confirmed.
            deadline=time.monotonic()+1.0
            while time.monotonic()<deadline:
                widget.focus_force();self.pump()
                if self.root.focus_get() is widget:return
                time.sleep(0.01)
            self.assertIs(self.root.focus_get(),widget,'Keyboard QA could not acquire focus')
        for scale in (1.0,2.0):
            self.root.tk.call('tk','scaling',scale)
            a.viewport.schedule();self.pump()
            focus_ready(a.filter_switch)
            before=a.filter_on.get();a.filter_switch.event_generate('<space>');self.pump()
            self.assertEqual(a.filter_on.get(),not before)
            self.assertEqual(a.controls.bypass,before)
            focus_ready(a.details_button)
            canvas=a.viewport.canvas;button=a.details_button
            self.assertGreaterEqual(button.winfo_rooty(),canvas.winfo_rooty()-1)
            self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),canvas.winfo_rooty()+canvas.winfo_height()+1)
            focus_ready(a.start_button)
            self.assertGreaterEqual(a.start_button.winfo_rootx(),canvas.winfo_rootx()-1)
            self.assertLessEqual(a.start_button.winfo_rootx()+a.start_button.winfo_width(),canvas.winfo_rootx()+canvas.winfo_width()+1)

    def test_settings_start_change_stop_and_restore_flow(self):
        a=self.a
        class FakeEngine:
            def __init__(self,*args,**kwargs):
                self.stop_event=threading.Event();self.controls=args[2];self.capture_channels=6;self.capture_layout=63
                self.guard=None;self.status='fake running';self.phase='running'
                self.thread=SimpleNamespace(is_alive=lambda:not self.stop_event.is_set())
                self.cleanup_pending=False
            def start(self):pass
            def request_controls(self,value):self.controls=value
            def stats(self):return dict(fake=True)
        self.assertIsNone(a.engine)
        a.store.save(0,settings());a.refresh_slots(0)
        with patch.object(a,'refresh_games'):
            a.load_slot()
        self.assertEqual(a.strength.get(),73)
        with patch('app.Engine',FakeEngine):a.start()
        self.assertIsNotNone(a.engine)
        a.strength.set(24);a.update_controls();self.assertEqual(a.engine.controls.strength,.24)
        a.stop();a._tick();self.assertIsNone(a.engine)
        a.save_session();original=a.session.path.read_bytes()
        self.cancel_timers();self.root.destroy()
        self.root=tk.Tk();self.root.withdraw()
        self.root.report_callback_exception=lambda cls,value,tb:self.errors.append(str(value))
        self.a=app.App(self.root);self.a.close_callback=Mock();a=self.a
        self.root.update_idletasks();self.cancel_timers()
        self.assertEqual(a.strength.get(),24);self.assertIsNone(a.engine)
        self.assertEqual(a.session.path.read_bytes(),original)


    def test_badge_tracks_preparation_running_stopping_and_pending_cleanup(self):
        a=self.a
        a.engine=SimpleNamespace(capture_channels=6,phase='open_input')
        a.render();self.assertEqual(a.badge.cget('text'),app.tr('연결 중…'))
        a.engine.phase='running';a.render()
        self.assertEqual(a.badge.cget('text'),app.tr('실행 중'))
        a.stopping=True;a.render();self.assertEqual(a.badge.cget('text'),app.tr('정지 중'))
        a.engine=None;a.stopping=False
        with patch('audio.pending_cleanup',return_value=True):
            a.render();self.assertEqual(a.badge.cget('text'),app.tr('정리 미확인'))
            self.assertEqual(str(a.start_button['state']),'disabled')
            with patch('app.Engine') as engine:a.start()
            engine.assert_not_called()
            self.assertFalse(a.prepare_device_read())

    def test_close_cancel_preserves_window_and_restarts_no_output(self):
        from shutdown_cleanup import CaptureCleanup
        a=self.a;a.closing=True;a.battery.close()
        a.capture_cleanup=CaptureCleanup();a.capture_cleanup.busy=True
        a.capture_cleanup.jobs.put(RuntimeError('audio close denied'))
        a.temporary_cleanup=SimpleNamespace(finish=lambda root:True)
        with patch.object(a.xbox,'finish_close',return_value=True),patch('shutdown_cleanup.record_failure',return_value=True),patch('shutdown_cleanup.messagebox.askretrycancel',return_value=False):
            a.close()
        self.assertFalse(a.closing);self.assertIsNone(a.close_timer)
        self.assertIsNone(a.engine);a.close_callback.assert_not_called()
        self.assertFalse(a.battery.closed.is_set());self.assertIn('종료 취소',a.status.get())
        self.assertTrue(self.root.winfo_exists())
        # A later close is a new cleanup attempt; the cancelled helper is not reused.
        with patch.object(a.xbox,'finish_close',return_value=True),patch('audio.pending_cleanup',return_value=False):
            a.close()
        a.close_callback.assert_called_once()

    def test_retained_game_link_cannot_apply_replaced_preset(self):
        a=self.a;a.store.save(0,settings());a.features.link('C:/game.exe',0,a.store.slots[0]);original=a.features.path.read_bytes()
        a.slot_name.set('Replacement')
        with patch.object(a.features,'prune',side_effect=PermissionError('links denied')):a.save_slot()
        self.assertEqual(a.features.path.read_bytes(),original)
        self.assertIsNone(a.features.resolve('C:/game.exe',a.store.slots))
        a.prune_preset_links();self.assertEqual(a.features.value['games'],{})


    def test_failed_preview_stop_still_cancels_all_other_owners(self):
        a=self.a
        stopped=threading.Event()
        a.engine=SimpleNamespace(stop_event=stopped,thread=SimpleNamespace(is_alive=lambda:False),capture_channels=6,phase='stopping')
        with patch.object(a.remap_panel,'stop_preview',side_effect=RuntimeError('preview stop failed')),patch.object(a.shortcut,'stop') as shortcut,patch.object(a.battery,'close',wraps=a.battery.close) as battery,patch.object(a.xbox,'close') as xbox,patch.object(a.studio_window,'cancel_pending') as studio,patch('app.messagebox.askretrycancel',return_value=False),patch('shutdown_cleanup.record_failure',return_value=True):
            a.close()
        self.assertTrue(stopped.is_set());shortcut.assert_called_once();battery.assert_called_once();xbox.assert_called_once()
        self.assertGreaterEqual(studio.call_count,1)
        self.assertFalse(a.closing);a.close_callback.assert_not_called()
        self.assertIn('preview',a.shutdown_stop_errors)
        with patch('app.Engine') as engine:a.start()
        engine.assert_not_called()

    def test_audio_cancel_precedes_failing_studio_cancel(self):
        a=self.a;stopped=threading.Event();a.engine=SimpleNamespace(stop_event=stopped)
        with patch.object(a.studio_window,'cancel_pending',side_effect=RuntimeError('studio cancel failed')):
            with self.assertRaisesRegex(RuntimeError,'studio cancel failed'):a.stop()
        self.assertTrue(stopped.is_set())


    def test_retry_only_repeats_failed_shutdown_requests(self):
        a=self.a;order=[]
        a.recovery_controller=SimpleNamespace(cancel_for_close=lambda:order.append('cancel'))
        def fail_once():
            self.assertEqual(order,['cancel'])
            if preview.call_count==1:raise RuntimeError('preview failed once')
            return True
        with patch.object(a.remap_panel,'stop_preview',side_effect=fail_once) as preview,patch.object(a.shortcut,'stop',return_value=True) as shortcut,patch.object(a.xbox,'close') as xbox,patch.object(a.xbox,'finish_close',return_value=True),patch('app.messagebox.askretrycancel',return_value=True),patch('shutdown_cleanup.record_failure',return_value=True):
            a.close();self.assertEqual(a.shutdown_stop_errors,{})
            self.assertIsNotNone(a.close_timer);a.close_callback.assert_not_called()
            a.close()
        self.assertEqual(preview.call_count,2);shortcut.assert_called_once();xbox.assert_called_once()
        a.close_callback.assert_called_once()

    def test_unconfirmed_shortcut_stop_prevents_exit(self):
        a=self.a
        with patch.object(a.shortcut,'stop',return_value=False),patch('app.messagebox.askretrycancel',return_value=False),patch('shutdown_cleanup.record_failure',return_value=True):
            a.close()
        self.assertFalse(a.closing);a.close_callback.assert_not_called()
        self.assertIn('shortcut',a.shutdown_stop_errors)

    def test_repeated_close_cancel_keeps_one_poll_timer(self):
        a=self.a
        a.tick_timer=self.root.after(1000,a.tick)
        a._cancel_close();first=a.tick_timer
        a._cancel_close();second=a.tick_timer
        jobs=self.root.tk.call('after','info')
        self.assertNotIn(first,jobs);self.assertIn(second,jobs)
        ticks=[timer for timer in jobs if str(self.root.tk.call('after','info',timer)[0]).endswith('tick')]
        self.assertEqual(ticks,[second])


class BatteryCancellationQA(unittest.TestCase):
    def finish(self,monitor):
        result=monitor.queue.get(timeout=2);monitor.queue.put(result)
        monitor.tick(paused=True,preferred=monitor.preferred)

    def test_cancelled_enumeration_cannot_start_a_read_after_resume(self):
        from battery import BatteryMonitor
        entered=threading.Event();release=threading.Event();self.addCleanup(release.set)
        def enumerate_devices():
            entered.set();release.wait(2);return [dict(path=b'p')]
        enum=Mock(side_effect=enumerate_devices);read=Mock(return_value=dict(percent=20,state=0))
        monitor=BatteryMonitor(enum,read)
        monitor.tick(preferred=b'p');self.assertTrue(entered.wait(2))
        previous=monitor.closed;monitor.close();monitor.resume()
        self.assertTrue(previous.is_set());self.assertIsNot(previous,monitor.closed)
        monitor.tick(preferred=b'p');self.assertEqual(enum.call_count,1)
        release.set();self.finish(monitor);read.assert_not_called()
        self.assertFalse(monitor.busy)
        monitor.tick(preferred=b'p');self.finish(monitor)
        read.assert_called_once();self.assertEqual(monitor.value['percent'],20)
        monitor.close()

    def test_late_read_sample_does_not_replace_new_generation_state(self):
        from battery import BatteryMonitor
        entered=threading.Event();release=threading.Event();self.addCleanup(release.set)
        def read_device(*args,**kwargs):
            entered.set();release.wait(2);return dict(percent=90,state=0)
        read=Mock(side_effect=read_device)
        monitor=BatteryMonitor(lambda:[dict(path=b'p')],read)
        monitor.tick(preferred=b'p');self.assertTrue(entered.wait(2))
        monitor.close();monitor.resume();release.set();self.finish(monitor)
        self.assertIsNone(monitor.value);self.assertEqual(monitor.state,'waiting')
        read.side_effect=None;read.return_value=dict(percent=20,state=0)
        monitor.tick(preferred=b'p');self.finish(monitor)
        self.assertEqual(monitor.value['percent'],20)
        monitor.close()


if __name__=='__main__':unittest.main()
