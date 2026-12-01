"""Disconnected shutdown and explicit reconnect regressions; no real devices."""
import threading,unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import test_studio_ui as studio
import test_xbox_source_remap as source
import test_remapping as remap
from xbox_input import XboxInput,CleanupIssue

class JournalTests(unittest.TestCase):
    setUp=source.LeaseTests.setUp
    snapshot=source.SourceTests.snapshot
    def test_absent_shutdown_preserves_journal_then_return_restores(self):
        from xbox_remap_session import recover_all
        self.session.begin();self.session.release();before=self.session.file.read_bytes()
        with patch('xbox_remap_session.folder',return_value=self.session.root),patch('studio_slots.devices',return_value=[]),patch('xbox_remap_session.recover') as recover:
            self.assertEqual(recover_all(connected_only=True),[self.session.file.name]);recover.assert_not_called()
            self.assertEqual(self.session.file.read_bytes(),before)
        with patch('xbox_remap_session.folder',return_value=self.session.root),patch('xbox_remap_session.recover',side_effect=lambda path:self.session.close()):
            self.session.acquire();recover_all()
        self.assertEqual(self.current,self.original);self.assertFalse(self.session.file.exists())
    def test_absent_remap_does_not_prevent_unhide(self):
        worker=XboxInput();worker.set_cleanup_errors([CleanupIssue('remap','missing'),CleanupIssue('rumble','disconnected')])
        with patch('xbox_input.recover_pending'),patch('xbox_remap_session.recover_all',return_value=['pending']) as recover,patch('hidhide.recover_all') as unhide:
            worker.restore_hiding(connected_only=True)
        recover.assert_called_once_with(connected_only=True);unhide.assert_called_once()
        self.assertEqual(worker.cleanup_error,'disconnected')

class CloseTests(unittest.TestCase):
    def test_nested_close_has_single_step_and_timer(self):
        from app import App
        app=NS(root=Mock(),close_timer='old')
        def nested(owner):App.close(owner)
        with patch.object(App,'_close_step',side_effect=nested) as step:App.close(app)
        step.assert_called_once_with(app);app.root.after_cancel.assert_called_once_with('old')
        self.assertFalse(app.close_advancing)
    def test_disconnected_rumble_does_not_prompt_for_reconnection(self):
        from xbox_ui import XboxUI
        ui=XboxUI.__new__(XboxUI);ui.worker=XboxInput();ui.worker.set_cleanup_errors([CleanupIssue('rumble','USB absent')])
        ui.busy=False;ui.close_retry=True;ui.close_error=None;ui.close_ack=False
        with patch('xbox_ui.messagebox.askretrycancel') as ask:self.assertTrue(ui.finish_close())
        ask.assert_not_called()
    def test_refresh_requests_stop_before_device_read(self):
        from app import App
        app=NS(engine=object(),stop=Mock(),prepare_device_read=Mock())
        App.refresh_device(app)
        self.assertTrue(app.device_read_after_stop);app.stop.assert_called_once();app.prepare_device_read.assert_not_called()
    def test_close_leaves_temporary_journal_when_input_preview_cannot_finish(self):
        from app import App
        app=NS(closing=False,engine=None,studio_window=Mock(busy=False),remap_panel=Mock(busy=False),root=Mock(),stop=Mock(),
               shortcut=Mock(),battery=Mock(),save_session=Mock(return_value=True),close_callback=Mock())
        app.remap_panel.stop_preview.return_value=False
        with patch('temporary_remap.restore_owned') as restore,patch('temporary_remap.owned_pending',return_value=True),patch('shutdown_cleanup.record_failure') as record:
            App.close(app)
        self.assertEqual(app.remap_panel.stop_preview.call_count,2)
        restore.assert_not_called()
        record.assert_called_once()
        app.close_callback.assert_called_once()

class ReconnectUITests(unittest.TestCase):
    setUp=studio.StudioUITests.setUp
    tearDown=studio.StudioUITests.tearDown
    pump=studio.StudioUITests.pump
    def test_explicit_read_recovers_pending_mask_and_strengths(self):
        self.pump();pending=[True]
        worker=XboxInput();worker.run_error='read error';worker.set_cleanup_errors([CleanupIssue('remap','absent')])
        self.app.xbox=NS(worker=worker,pause=Mock(),busy=False)
        def recover(**kwargs):pending[0]=False
        with patch('xbox_remap_session.pending',side_effect=lambda path=None:pending[0]),patch('xbox_remap_session.recover_all',side_effect=recover) as restore,patch('hidhide.pending',return_value=False):
            self.p.discover();self.pump(.9)
        restore.assert_called_once_with(connected_only=True,preserve_current=True,connected_paths=[b'mock']);self.assertTrue(self.p.connected);self.assertTrue(self.p.intensity_known)
        self.assertEqual(worker.status,'OFF');self.assertIsNone(worker.run_error);self.assertIsNone(worker.cleanup_error)
    def test_absent_read_finishes_without_trying_missing_device(self):
        self.pump()
        with patch('studio_ui.devices',return_value=[]),patch('xbox_remap_session.pending',return_value=True),patch('xbox_remap_session.recover_all') as restore,patch('hidhide.pending',return_value=False):
            self.p.discover();self.pump()
        restore.assert_not_called();self.assertFalse(self.p.busy);self.assertFalse(self.p.connected)
        self.assertEqual(str(self.p.refresh['state']),'normal')
    def test_discovery_cannot_unhide_until_virtual_pad_cleanup_succeeds(self):
        self.pump()
        with patch('xbox_backend.pending_cleanup',return_value=True),patch('xbox_backend.recover_pending',side_effect=RuntimeError('virtual pad in use')) as backend,patch('hidhide.pending',return_value=True),patch('hidhide.recover_all') as unhide:
            self.p.discover();self.pump()
        backend.assert_called_once();unhide.assert_not_called()
        self.assertIn('virtual pad in use',self.p.recovery_warning)
    def test_manual_read_of_disconnected_device_rolls_back_before_loading_without_adopting_peer(self):
        from device_read_state import disconnected
        self.pump();a=self.app;a.studio_window=self.p
        disconnected(a,b'mock')
        order=[]
        with patch('studio_ui.devices',return_value=[{'path':b'other'}]) as devices,patch('temporary_remap.release',side_effect=lambda path:order.append(('release',path))),patch('xbox_remap_session.pending',return_value=True),patch('xbox_remap_session.recover',side_effect=lambda path,**kw:order.append(('xbox',path))),patch('temporary_remap.recover_previous',side_effect=lambda paths:order.extend(('temporary',path) for path in paths) or []):
            self.p.discover();self.pump(.6)
            self.assertEqual(self.p.device.current(),-1)
            self.assertFalse(self.p.connected)
            self.assertEqual(a.reconnect_path,b'mock')
            self.assertEqual(order,[('release',b'mock')])
            devices.return_value.append({'path':b'mock'})
            self.p.discover();self.pump(.8)
        self.assertEqual(order[-3:],[('release',b'mock'),('xbox',b'mock'),('temporary',b'mock')])
        self.assertEqual(self.p.paths[self.p.device.current()],b'mock')
        self.assertTrue(self.p.connected)
    def test_native_audio_return_restores_connected_and_strengths(self):
        from guard_ui_sync import sync
        self.pump();p=self.p
        guard=NS(lock=threading.RLock(),connection='absent',profile=self.values['profile'],identity={'path':b'mock'},ah=1)
        sync(p,guard);self.assertFalse(p.connected)
        guard.connection='confirmed';sync(p,guard);self.pump()
        self.assertTrue(p.connected);self.assertTrue(p.intensity_known)
    def test_edited_flag_does_not_disable_native_strengths(self):
        from guard_ui_sync import sync
        self.pump();p=self.p
        guard=NS(lock=threading.RLock(),connection='confirmed',profile=dict(p.profile,edited=True),identity={'path':b'mock'},ah=1)
        with patch.object(p,'read') as read:sync(p,guard)
        read.assert_not_called();self.assertTrue(p.connected);self.assertTrue(p.intensity_known)

class LayoutTests(unittest.TestCase):
    setUp=remap.RemapUITests.setUp
    def test_half_buttons_compact_with_titles_above(self):
        p=self.panel;p.draw_pad()
        titles=p.pad.find_withtag('touch-half-title')
        self.assertEqual([p.pad.itemcget(i,'text') for i in titles],['좌 버튼','우 버튼'])
        for bit,title in zip((23,24),titles):
            x1,y1,x2,y2=p.pad.coords(f'button-{bit}')
            self.assertLessEqual(y2-y1,38);self.assertLess(p.pad.coords(title)[1],y1)

class RecoveryWorkflowTests(unittest.TestCase):
    def test_successful_troubleshooting_refreshes_editor_once_after_diagnosis(self):
        from test_xbox import StandaloneDriverTests
        ui=StandaloneDriverTests.make_ui(self)
        ui.app.root=Mock();ui.app.refresh_device=Mock()
        ui.app.remap_panel=Mock(busy=False)
        ui.worker.run_error='read error'
        ui.worker.set_cleanup_errors([CleanupIssue('rumble','USB absent')])
        ui.jobs.put(('trouble_restore','restored',None));ui.tick()
        self.assertIsNone(ui.worker.run_error);self.assertEqual(ui.worker.cleanup_error,'USB absent')
        ui.app.remap_panel.invalidate_snapshot.assert_not_called()
        ui.app.root.after_idle.assert_not_called()
        self.assertEqual(ui.submit.call_args.args[0],'trouble_probe')
        ui.jobs.put(('trouble_probe',{'text':'ready'},None));ui.tick()
        ui.app.root.after_idle.assert_called_once_with(ui.app.refresh_device)
        ui.tick();ui.app.root.after_idle.assert_called_once()
    def test_failed_restore_never_reenables_editor_or_refreshes(self):
        from test_xbox import StandaloneDriverTests
        ui=StandaloneDriverTests.make_ui(self)
        ui.app.root=Mock();ui.app.refresh_device=Mock()
        ui.jobs.put(('trouble_restore',None,RuntimeError('device absent')));ui.tick()
        ui.app.root.after_idle.assert_not_called()
        self.assertIn('device absent',ui.worker.status)

if __name__=='__main__':unittest.main()
