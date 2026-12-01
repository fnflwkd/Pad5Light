import threading,unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from dataclasses import replace
from xbox_settings_job import bind,run,DeviceJobs
import test_remap_audio_pause as audio_fixture
import test_xbox_source_remap as lease_fixture
import test_xbox as xbox_fixture
from remapping import make_record

class BindingTests(unittest.TestCase):
    def worker(self):return NS(alive=True,phase='running',stop_event=threading.Event(),settings_jobs=DeviceJobs())
    def test_stop_or_restart_before_dispatch_never_writes(self):
        for mode in ('stop','restart'):
            w=self.worker();app=NS(xbox=NS(worker=w),closing=False);ticket=bind(app);fn=Mock()
            if mode=='stop':w.alive=False;w.stop_event.set()
            else:w.stop_event=threading.Event()
            with self.assertRaises(RuntimeError):run(app,fn,ticket)
            fn.assert_not_called()
    def test_offline_recovery_record_blocks_dispatch(self):
        fn=Mock()
        with patch('xbox_remap_session.pending',return_value=True):
            with self.assertRaises(RuntimeError):run(NS(closing=False),fn,(None,None))
        fn.assert_not_called()
    def test_rechecks_binding_on_owner_thread(self):
        w=self.worker();app=NS(xbox=NS(worker=w),closing=False);fn=Mock();ticket=bind(app)
        def submit(worker,checked,**kwargs):w.stop_event.set();return checked()
        w.settings_jobs.submit=submit
        with self.assertRaises(RuntimeError):run(app,fn,ticket)
        fn.assert_not_called()
    def test_new_xbox_session_cannot_take_over_offline_job(self):
        app=NS(xbox=NS(worker=self.worker()),closing=False);fn=Mock()
        with self.assertRaises(RuntimeError):run(app,fn,(None,None))
        fn.assert_not_called()

class AudioTests(unittest.TestCase):
    setup_pause=audio_fixture.PauseTests.setup_pause
    def test_xbox_stop_blocks_audio_restart(self):
        pause,app,engine=self.setup_pause();w=BindingTests.worker(self);app.xbox=NS(worker=w);pause.xbox_binding=(w,w.stop_event)
        pause.wait(Mock(),Mock());w.stop_event.set();w.alive=False
        self.assertFalse(pause.resume());app.start.assert_not_called()
    def test_audio_shutdown_error_blocks_settings_write(self):
        pause,app,engine=self.setup_pause();engine.errors+=1;ready=Mock();failed=Mock()
        pause.wait(ready,failed);ready.assert_not_called();failed.assert_called_once()

class RestoreTests(unittest.TestCase):
    setUp=lease_fixture.LeaseTests.setUp
    snapshot=lease_fixture.SourceTests.snapshot
    def test_settings_then_xbox_off_restores_new_mapping_not_old(self):
        self.session.begin();self.session.close()
        rows=list(self.current.rows);rows[0]=make_record(1<<15,'□')
        self.current=replace(self.current,rows=tuple(rows));new=self.current
        self.session.begin();self.assertEqual(self.current.disabled,0xffffffff)
        self.session.close();self.assertEqual(self.current,new);self.assertFalse(self.session.file.exists())

class PSLayoutTests(unittest.TestCase):
    setUp=audio_fixture.UIFlowTests.setUp
    def test_ps_tile_disabled_and_cannot_be_clicked(self):
        p=self.panel;p.ps_enabled.set(True);p.ps_changed();p.draw_pad()
        tile=p.pad.find_withtag('button-16')[0]
        self.assertEqual(p.pad.itemcget(tile,'fill'),'#151b25')
        x,y,rx,ry=p.hit_regions[16];event=NS(x=x,y=y)
        with patch.object(p,'choose_button') as choose:p.pad_click(event);choose.assert_not_called()
        p.pad_hover(event);self.assertEqual(p.pad.cget('cursor'),'')
        self.assertEqual(p.ps_help.cget('text'),'?');self.assertTrue(p.ps_help.bind('<Enter>'))
        p.ps_enabled.set(False);p.ps_changed();p.draw_pad()
        self.assertNotEqual(p.pad.itemcget(p.pad.find_withtag('button-16')[0],'fill'),'#151b25')
    def test_preview_does_not_recolour_disabled_ps(self):
        from xbox_preview import XboxPreview
        from xbox_input import XboxInput
        p=self.panel;w=XboxInput();w.thread=Mock();w.thread.is_alive.return_value=True;w.phase='running'
        self.app.xbox=NS(worker=w,busy=False);p.ps_enabled.set(True);p.ps_changed()
        with patch.object(p.frame,'winfo_viewable',return_value=True):
            p.toggle_preview();w.preview.publish((0x400,0,0,0,0,0,0));p.update_preview()
        self.assertEqual(p.pad.itemcget(p.pad.find_withtag('button-16')[0],'fill'),'#151b25');p.stop_preview()

class DisplayTests(unittest.TestCase):
    def test_failed_cleanup_revokes_snapshot_only_once(self):
        u=xbox_fixture.StandaloneDriverTests.make_ui(self);p=Mock();u.app.remap_panel=p
        from xbox_input import CleanupIssue
        u.worker.path=b'a';u.app.studio_window.paths=[b'a'];u.app.studio_window.device.current=lambda:0
        u.worker.set_cleanup_errors([CleanupIssue('remap','restore failed')]);u.tick();u.tick()
        p.invalidate_snapshot.assert_called_once();p.update_availability.assert_called_once_with(force=True)
    def test_other_device_disconnect_cannot_revoke_current_editor(self):
        u=xbox_fixture.StandaloneDriverTests.make_ui(self);p=Mock();u.app.remap_panel=p
        u.app.studio_window.paths=[b'current'];u.app.studio_window.device.current=lambda:0
        u.worker.path=b'old';u.worker.run_error='disconnected';u.worker.input_lost=True
        u.tick();u.tick()
        self.assertEqual(u.app.disconnected_paths,{b'old'})
        p.invalidate_snapshot.assert_not_called()
    def test_clean_off_keeps_confirmed_labels(self):
        u=xbox_fixture.StandaloneDriverTests.make_ui(self);p=Mock();u.app.remap_panel=p;u.tick()
        p.invalidate_snapshot.assert_not_called()

if __name__=='__main__':unittest.main()
