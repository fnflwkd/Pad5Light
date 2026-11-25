import unittest,tempfile,threading
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import test_studio_ui as fixture

class QueryTests(unittest.TestCase):
    setUp=fixture.StudioUITests.setUp
    tearDown=fixture.StudioUITests.tearDown
    pump=fixture.StudioUITests.pump
    def test_cancelled_current_query_requests_retry(self):
        self.pump();p=self.p;generation=p.generation;p.active_generation=generation;p.busy=True
        p.cancel_pending();p.queue.put((generation,'slots',self.slots,None));p.poll()
        self.assertFalse(p.busy);self.assertFalse(p.connected)
        self.assertTrue(self.app.device_read_retry_pending)
    def test_old_result_does_not_cancel_new_job(self):
        self.pump();p=self.p;old=p.generation;p.generation+=1;p.active_generation=p.generation;p.busy=True
        before=p.profile;p.queue.put((old,'slots',self.slots,None));p.poll()
        self.assertTrue(p.busy);self.assertEqual(p.profile,before)
        self.assertFalse(getattr(self.app,'device_read_retry_pending',False))
        p.busy=False
    def test_live_retry_uses_job_queue_without_recovering_active_lease(self):
        from xbox_input import XboxInput
        from automatic_recovery import tick
        self.pump();w=XboxInput();w.thread=Mock();w.thread.is_alive.return_value=True;w.phase='running';w.path=b'mock'
        self.app.studio_window=self.p;self.app.remap_panel=NS(busy=False,stop_preview=Mock(return_value=True))
        self.app.xbox=NS(worker=w,busy=False,pause=Mock());self.app.device_read_retry_pending=True
        with patch.object(w.settings_jobs,'submit',side_effect=lambda worker,fn,**kw:fn()) as submit,patch('task_exclusion.device_work_active',return_value=False),patch('remap_state.has_pending_edits',return_value=False),patch('hidhide.recover_all') as hide,patch('xbox_remap_session.recover_all') as restore:
            tick(self.app,100);self.pump(.8)
            self.assertGreater(submit.call_count,0);hide.assert_not_called();restore.assert_not_called()
        self.assertTrue(self.p.connected);self.assertIn('Audio',self.p.loaded_label.cget('text'))
        w.thread=None

class ScopeTests(unittest.TestCase):
    def test_foreign_journal_does_not_block_current_write_or_xbox_start(self):
        import xbox_remap_session as x
        from task_exclusion import source_settings_blocked
        from xbox_settings_job import run
        from test_xbox import StandaloneDriverTests
        with tempfile.TemporaryDirectory() as folder,patch.object(x,'folder',return_value=Path(folder)):
            x.Session(b'old',None).file.write_text('{}')
            ui=StandaloneDriverTests.make_ui(self);ui.app.remap_panel=NS(busy=False)
            ui.app.studio_window=NS(busy=False,paths=[b'current'],device=NS(current=lambda:0))
            self.assertFalse(source_settings_blocked(ui.app))
            self.assertEqual(run(ui.app,lambda:42,path=b'current'),42)
            ui.enable();self.assertEqual(ui.submit.call_args.args[0],'probe')
            with self.assertRaises(RuntimeError):run(ui.app,lambda:42,path=b'old')
            ui.app.studio_window.paths=[b'old'];self.assertTrue(source_settings_blocked(ui.app))
    def test_foreign_journal_does_not_discard_current_draft(self):
        import xbox_remap_session as x
        from automatic_recovery import tick
        with tempfile.TemporaryDirectory() as folder,patch.object(x,'folder',return_value=Path(folder)):
            x.Session(b'old',None).file.write_text('{}')
            panel=NS(paths=[b'current'],device=NS(current=lambda:0),discover=Mock())
            app=NS(closing=False,studio_window=panel,remap_panel=Mock())
            with patch('task_exclusion.device_work_active',return_value=False),patch('temporary_remap.previous_pending',return_value=False),patch('hidhide.pending',return_value=False):
                tick(app,100)
            app.remap_panel.revert.assert_not_called();panel.discover.assert_not_called()
    def test_live_job_rejects_different_target(self):
        from xbox_settings_job import DeviceJobs,run
        jobs=DeviceJobs();w=NS(alive=True,phase='running',path=b'other',stop_event=threading.Event(),settings_jobs=jobs)
        app=NS(closing=False,xbox=NS(worker=w));fn=Mock()
        with patch.object(jobs,'submit',side_effect=lambda worker,fn:fn()):
            with self.assertRaisesRegex(RuntimeError,'대상 장치'):run(app,fn,path=b'current')
        fn.assert_not_called()
    def test_retry_does_not_rearm_during_close(self):
        from device_read_state import retry,complete
        app=NS(closing=True);retry(app);self.assertFalse(hasattr(app,'device_read_retry_pending'))
        app.closing=False;retry(app);self.assertTrue(app.device_read_retry_pending)
        complete(app);self.assertFalse(app.device_read_retry_pending)

if __name__=='__main__':unittest.main()
