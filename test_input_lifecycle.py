import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
from keyboard_preview import KeyboardPreview
import test_xbox_preview as preview_fixture
import test_review_cleanup as app_fixture

class KeyboardCleanupTests(unittest.TestCase):
    def observer(self):
        p=KeyboardPreview();p.old=123;p.callback=object();p.hwnd=456;p.registered=True
        p.user=NS(RegisterRawInputDevices=Mock(return_value=True),SetWindowLongPtrW=Mock(return_value=999))
        return p
    def test_unregister_failure_is_retryable_after_hook_restored(self):
        p=self.observer();p.user.RegisterRawInputDevices.side_effect=[False,True]
        self.assertFalse(p.stop());self.assertTrue(p.registered);self.assertIsNone(p.old);self.assertIsNone(p.callback)
        self.assertTrue(p.stop());self.assertFalse(p.registered);p.user.SetWindowLongPtrW.assert_called_once()
    def test_restore_failure_keeps_callback_and_blocks_replacement(self):
        p=self.observer();callback=p.callback;p.user.SetWindowLongPtrW.return_value=0
        self.assertFalse(p.stop());self.assertIs(p.callback,callback);self.assertEqual(p.old,123)
        with patch('keyboard_preview.hid_container') as container:
            with self.assertRaises(RuntimeError):p.start(456,b'a',Mock())
            container.assert_not_called()
        p.user.SetWindowLongPtrW.return_value=999;self.assertTrue(p.stop());self.assertIsNone(p.callback)

class PreviewCleanupTests(unittest.TestCase):
    setUp=preview_fixture.PreviewUITests.setUp
    tearDown=preview_fixture.PreviewUITests.tearDown
    worker=preview_fixture.PreviewUITests.worker
    def test_keyboard_failure_still_stops_controller_preview(self):
        p=self.panel
        with patch.object(p.keyboard_preview,'stop',side_effect=OSError('cleanup failed')),patch.object(p.preview,'stop') as pad:
            self.assertFalse(p.stop_preview());pad.assert_called_once();self.assertIsNone(p.preview_timer)
        self.assertIn('정리 미완료',p.status.get())
    def test_xbox_preview_start_error_releases_keyboard(self):
        w=self.worker();p=self.panel
        with patch.object(p.keyboard_preview,'start'),patch.object(p.keyboard_preview,'stop') as stop,patch.object(w.preview,'start',side_effect=RuntimeError('failed')):
            p.toggle_preview();stop.assert_called();self.assertIsNone(p.preview_timer);self.assertEqual(p.preview_mode,'device')
        self.assertTrue(w.alive);self.assertIn('시작 실패',p.status.get())
    def test_remap_waits_for_previous_reader_cleanup(self):
        p=self.panel;work=Mock()
        with patch.object(p,'stop_preview',return_value=False):p.task(work)
        self.assertFalse(p.busy);work.assert_not_called()
    def test_replaced_xbox_owner_ends_old_preview(self):
        old=self.worker();p=self.panel
        with patch.object(p.frame,'winfo_viewable',return_value=True),patch.object(p.keyboard_preview,'start'),patch.object(p.keyboard_preview,'stop') as stop:
            p.toggle_preview();self.worker();p.update_preview();stop.assert_called();self.assertFalse(old.preview.enabled)
            self.assertIsNone(p.preview_timer)

class StartOrderTests(unittest.TestCase):
    def test_audio_starts_only_after_preview_stops(self):
        from app import App
        a=app_fixture.ProcessIdentityTests.app(self);order=[]
        a.remap_panel=NS(busy=False,stop_preview=Mock(side_effect=lambda:order.append('preview') or True))
        with patch('app.process_identity',return_value=a.selected_process[1]),patch('app.Engine') as engine:
            engine.return_value.start.side_effect=lambda:order.append('audio');App.start(a)
        self.assertEqual(order,['preview','audio'])
    def test_audio_not_started_if_preview_cleanup_failed(self):
        from app import App
        a=app_fixture.ProcessIdentityTests.app(self);a.remap_panel=NS(busy=False,stop_preview=Mock(return_value=False))
        with patch('app.process_identity',return_value=a.selected_process[1]),patch('app.Engine') as engine:App.start(a);engine.assert_not_called()
    def test_close_stops_preview_before_xbox(self):
        from app import App
        order=[];a=NS(closing=False,close=Mock(),root=Mock(),studio_window=Mock(),engine=NS(thread=Mock(is_alive=lambda:True)),remap_panel=NS(stop_preview=lambda:order.append('preview')),stop=Mock(),shortcut=Mock(),battery=Mock(),xbox=NS(close=lambda:order.append('xbox')))
        App.close(a);self.assertEqual(order,['preview','xbox'])
    def test_xbox_start_blocked_on_preview_cleanup_failure(self):
        from xbox_ui import XboxUI
        ui=XboxUI.__new__(XboxUI);ui.pending_path=b'a';ui.worker=Mock();ui.record=Mock()
        ui.app=NS(closing=False,studio_window=NS(busy=False,paths=[b'a'],device=Mock(current=lambda:0)),remap_panel=NS(busy=False,stop_preview=Mock(return_value=False)),shortcut=Mock())
        ui.begin();ui.worker.start.assert_not_called();ui.app.shortcut.stop.assert_not_called()

if __name__=='__main__':unittest.main()
