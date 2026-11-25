"""Failure/race regressions; synthetic devices only."""
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from audio import Engine
from core import Controls
import test_device_settings as settings_tests
import test_remapping as macro_tests


class FilterPreparationTests(unittest.TestCase):
    def test_cold_prepare_keeps_stream_output_and_latest_controls(self):
        engine=Engine(controls=Controls(bypass=True));gate=threading.Event();entered=threading.Event()
        processor=object()
        def slow():entered.set();gate.wait(3);return processor
        with patch('audio.Processor',side_effect=slow) as factory:
            engine.request_controls(Controls(strength=.2))
            self.assertTrue(entered.wait(1))
            raw=bytes(range(128))
            for _ in range(20):
                engine.apply_prepared_controls()
                self.assertEqual(engine.output_processor.process(raw,engine.controls),raw)
            latest=Controls(strength=.8);engine.request_controls(latest)
            gate.set();engine.filter_thread.join(2);engine.apply_prepared_controls()
            self.assertIs(engine.output_processor.processor,processor)
            self.assertEqual(engine.controls,latest);factory.assert_called_once()
    def test_switch_off_during_preparation_is_respected(self):
        engine=Engine(controls=Controls(bypass=True));gate=threading.Event()
        with patch('audio.Processor',side_effect=lambda: (gate.wait(2),object())[1]):
            engine.request_controls(Controls());engine.request_controls(Controls(bypass=True))
            gate.set();engine.filter_thread.join(2);engine.apply_prepared_controls()
        self.assertTrue(engine.controls.bypass)
    def test_stop_discards_late_preparation(self):
        engine=Engine(controls=Controls(bypass=True));gate=threading.Event()
        with patch('audio.Processor',side_effect=lambda:(gate.wait(2),object())[1]):
            engine.request_controls(Controls());engine.stop();gate.set();engine.filter_thread.join(2)
        engine.apply_prepared_controls();self.assertIsNone(engine.output_processor.processor)
    def test_start_failure_keeps_original_output_and_allows_retry(self):
        engine=Engine(controls=Controls(bypass=True))
        with patch('audio.threading.Thread.start',side_effect=RuntimeError('thread unavailable')):
            engine.request_controls(Controls())
        self.assertFalse(engine.filter_preparing);self.assertTrue(engine.controls.bypass)
        self.assertIn('thread unavailable',engine.filter_error)
        with patch('audio.Processor',return_value=object()):
            engine.request_controls(Controls());engine.filter_thread.join(2)
        engine.apply_prepared_controls();self.assertFalse(engine.controls.bypass)


class ProfileCacheTests(unittest.TestCase):
    setUp=settings_tests.SettingsRegressionTests.setUp
    tearDown=settings_tests.SettingsRegressionTests.tearDown
    pump=settings_tests.SettingsRegressionTests.pump
    make_dialog=settings_tests.SettingsRegressionTests.make_dialog
    def test_options_for_new_profile_do_not_save_old_strengths(self):
        d=self.make_dialog();self.p.settings_dialog=d
        self.p.intensity_value.set(151)
        d.done(dict(profile=dict(index=3,name='Other',edited=False),values=dict(polling=2,idle_minutes=40,never_disconnect=1),errors={},firmware='1.42.0'),None)
        self.assertFalse(self.p.intensity_known);self.assertFalse(self.p.confirmed)
        with patch('device_settings_ui.messagebox.askyesno',return_value=True),patch.object(d,'launch') as launch,patch.object(d,'run',side_effect=lambda path,fn:fn('client')),patch('device_settings_ui.save_current') as save:
            d.save();launch.call_args.args[0]()
            self.assertEqual(save.call_args.kwargs['changes'],dict(polling=2,idle_minutes=40,never_disconnect=1))
    def test_profile_change_invalidates_old_options(self):
        d=self.make_dialog();self.p.settings_dialog=d
        self.p.show_profile(dict(index=3,name='Other',edited=False))
        self.assertIsNone(d.data);self.assertEqual(str(d.save_button['state']),'disabled')


class MacroProfileRaceTests(unittest.TestCase):
    setUp=macro_tests.MacroTests.setUp
    def test_profile_changes_during_commit_stop_mask_write(self):
        from remapping import make_record
        state=self.client.read();rows=list(state.rows);rows[0]=make_record(1,'×')
        current=dict(state.profile);original=self.device.send_feature_report
        def send(packet):
            result=original(packet)
            if packet[2]==0x19:current.update(index=1,name='Other')
            return result
        with patch.object(self.client.studio,'profile',side_effect=lambda:dict(current)),patch.object(self.device,'send_feature_report',side_effect=send):
            with self.assertRaisesRegex(RuntimeError,'프로필'):self.client.apply(state,rows,0xfffffffe,False,self.tmp.name)
        self.assertFalse([p for p in self.device.writes() if p[2]==1])


class WorkerFailureTests(unittest.TestCase):
    def test_battery_start_failure_recovers_and_can_retry(self):
        from battery import BatteryMonitor
        m=BatteryMonitor(enumerate_devices=lambda:[])
        with patch('battery.threading.Thread.start',side_effect=RuntimeError('start')):m.tick()
        self.assertFalse(m.busy);self.assertEqual(m.state,'unavailable')
        m.refresh()
        with patch('battery.threading.Thread.start') as start:m.tick();start.assert_called_once()
    def test_game_list_start_failure_reaches_normal_completion(self):
        from app import App,PROCESS_SORT
        app=SimpleNamespace(closing=False,games_busy=False,engine=None,games_queue=queue.Queue(),
            refresh_button=Mock(),order_box=Mock(),game=Mock(),start_button=Mock(),
            process_order=Mock(get=lambda:next(iter(PROCESS_SORT))),root=Mock(),finish_games=Mock(),
            game_map={},game_names={},status=Mock(),render=Mock(),bind_game=Mock())
        with patch('app.threading.Thread.start',side_effect=RuntimeError('start')):App.refresh_games(app)
        app.root.after.assert_called_once_with(100,app.finish_games)
        App.finish_games(app);self.assertFalse(app.games_busy);app.render.assert_called_once()
    def test_xbox_remove_error_is_reported_after_cleanup(self):
        from xbox_backend import XboxBackend
        backend=XboxBackend.__new__(XboxBackend)
        backend.dll=Mock();backend.client=1;backend.target=2;backend.attached=True;backend.callback=None
        backend.dll.vigem_target_remove.return_value=0xe0000002
        with self.assertRaisesRegex(RuntimeError,'미확인'):backend.close()
        backend.dll.vigem_target_free.assert_called_once_with(2)
        backend.dll.vigem_disconnect.assert_called_once_with(1)
        backend.dll.vigem_free.assert_called_once_with(1)
        self.assertIsNone(backend.client);self.assertIsNone(backend.target);self.assertFalse(backend.attached)
        backend.close()


class PopupResizeTests(unittest.TestCase):
    def test_popup_can_be_shrunk_after_first_map(self):
        import tkinter as tk
        from tkinter import ttk
        from ui_viewport import watch_popups
        root=tk.Tk();self.addCleanup(root.destroy);watch_popups(root)
        with patch('ui_viewport.work_area',return_value=(0,0,1200,900)):
            win=tk.Toplevel(root);ttk.Frame(win,width=600,height=600).pack();root.update()
            self.assertFalse(hasattr(win,'_viewport'))
            win.geometry('300x200');root.update()
            self.assertTrue(hasattr(win,'_viewport'))
            win._viewport.canvas.yview_moveto(1);root.update()
            self.assertEqual(win._viewport.canvas.yview()[1],1)

    def test_work_area_uses_window_monitor(self):
        from ui_viewport import work_area
        api=Mock();api.MonitorFromWindow.return_value=123
        def info(monitor,pointer):
            self.assertEqual(monitor,123)
            pointer._obj.work.left=-1200;pointer._obj.work.top=0
            pointer._obj.work.right=0;pointer._obj.work.bottom=800
            return True
        api.GetMonitorInfoW.side_effect=info
        with patch('ui_viewport.ctypes.windll.user32',api):
            self.assertEqual(work_area(Mock(wm_frame=lambda:'0x42')),(-1200,0,1200,800))
        api.MonitorFromWindow.assert_called_once_with(0x42,2)

if __name__=='__main__':unittest.main()
