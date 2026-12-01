import threading,unittest,queue
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import test_xbox as fixtures
import test_remapping as ui_fixture
from xbox_input import XboxInput,NEUTRAL
from xbox_settings_job import DeviceJobs,run
from xbox_ui import XboxUI

class JobTests(unittest.TestCase):
    def start_worker(self,session=None):
        w=XboxInput();d=fixtures.FakeDevice(fixtures.packet(0x20));b=fixtures.FakeBackend()
        self.addCleanup(w.stop)
        if session:
            for context in [patch('hid.device',return_value=d),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',return_value=session),patch('xbox_remap_session.pending',return_value=False)]:
                context.start();self.addCleanup(context.stop)
            w.start(b'fake',backend_factory=lambda:b)
        else:w.start(b'fake',lambda:d,lambda:b)
        fixtures.until(lambda:w.updates>0)
        return w,d,b
    def test_same_owner_thread_and_same_virtual_pad(self):
        session=Mock();session.begin.return_value=None;session.reason=''
        w,d,b=self.start_worker(session);order=[]
        session.close.side_effect=lambda:order.append('restore')
        session.begin.side_effect=lambda:order.append('begin')
        def work():
            order.append('work');self.assertEqual(threading.get_ident(),w.thread.ident)
            self.assertEqual(b.states[-1],NEUTRAL);self.assertFalse(b.closed);return 42
        self.assertEqual(w.settings_jobs.submit(w,work),42)
        self.assertEqual(order,['restore','work','begin']);self.assertTrue(w.alive)
        fixtures.until(lambda:b.states[-1]!=NEUTRAL)
        self.assertEqual(b.states[-1][0],0x1000)
    def test_restore_failure_never_runs_job(self):
        session=Mock();session.begin.return_value=None;session.reason=''
        w,d,b=self.start_worker(session);fn=Mock();session.close.side_effect=RuntimeError('restore failed')
        with self.assertRaisesRegex(RuntimeError,'restore failed'):w.settings_jobs.submit(w,fn)
        fn.assert_not_called();fixtures.until(lambda:not w.alive)
        self.assertTrue(b.closed);self.assertEqual(b.states[-1],NEUTRAL)
    def test_job_failure_stops_and_releases_input(self):
        w,d,b=self.start_worker()
        with self.assertRaisesRegex(ValueError,'failure'):w.settings_jobs.submit(w,Mock(side_effect=ValueError('failure')))
        fixtures.until(lambda:not w.alive);self.assertTrue(b.closed);self.assertEqual(b.states[-1],NEUTRAL)
    def test_reprepare_failure_reported_not_false_success(self):
        session=Mock();session.reason='';session.begin.side_effect=[None,RuntimeError('resume failed')]
        w,d,b=self.start_worker(session);fn=Mock(return_value=42)
        with self.assertRaisesRegex(RuntimeError,'resume failed'):w.settings_jobs.submit(w,fn)
        fn.assert_called_once();fixtures.until(lambda:not w.alive);self.assertTrue(b.closed)
    def test_stop_during_job_does_not_resume(self):
        w,d,b=self.start_worker()
        def work():w.stop_event.set();return 42
        with self.assertRaises(RuntimeError):w.settings_jobs.submit(w,work)
        fixtures.until(lambda:not w.alive);self.assertEqual(b.states[-1],NEUTRAL)
        self.assertIsNone(w.run_error);self.assertFalse(w.input_lost)
    def test_other_pico_journal_does_not_interrupt_live_apply(self):
        session=Mock(reason='');session.begin.return_value=None
        w,_,_=self.start_worker(session)
        with patch('xbox_remap_session.pending',side_effect=lambda path=None:path!=b'fake') as pending:
            self.assertEqual(w.settings_jobs.submit(w,lambda:42),42)
        pending.assert_called_once_with(b'fake')
        self.assertTrue(w.alive)
    def test_idle_dispatch_and_pending_cancel(self):
        w=XboxInput();fn=Mock(return_value=4);self.assertEqual(run(NS(xbox=NS(worker=w)),fn),4)
        with self.assertRaises(RuntimeError):w.settings_jobs.submit(w,fn)
        from xbox_settings_job import Job
        job=Job(fn);w.settings_jobs.queue.put(job);w.settings_jobs.cancel()
        self.assertTrue(job.done.is_set());self.assertIsNotNone(job.error)
    def test_stop_drains_a_setting_submitted_at_the_same_time(self):
        jobs=DeviceJobs();event=threading.Event()
        worker=NS(alive=True,phase='running',stop_event=event)
        entering=threading.Event();resume=threading.Event();finished=threading.Event()
        fn=Mock();errors=queue.Queue();original_put=jobs.queue.put
        def put(job):
            entering.set()
            if not resume.wait(2):raise AssertionError('enqueuing did not resume')
            original_put(job)
        def submit():
            try:jobs.submit(worker,fn)
            except Exception as exc:errors.put(exc)
        def cancel():
            event.set();jobs.cancel();finished.set()
        with patch.object(jobs.queue,'put',side_effect=put):
            submitting=threading.Thread(target=submit,daemon=True);submitting.start()
            self.assertTrue(entering.wait(2))
            stopping=threading.Thread(target=cancel,daemon=True);stopping.start()
            try:
                self.assertTrue(event.wait(2))
                self.assertFalse(finished.wait(.05))
            finally:resume.set()
            submitting.join(2);stopping.join(2)
        self.assertFalse(submitting.is_alive());self.assertFalse(stopping.is_alive())
        self.assertIn('취소',str(errors.get_nowait()));self.assertIsNone(jobs.take())
        fn.assert_not_called()
    def test_previous_session_cannot_enqueue_after_restart(self):
        jobs=DeviceJobs();previous=threading.Event();previous.set()
        worker=NS(alive=True,phase='running',stop_event=threading.Event())
        with self.assertRaises(RuntimeError):jobs.submit(worker,Mock(),event=previous)
        self.assertIsNone(jobs.take())
    def test_active_owner_allows_settings_with_lease(self):
        from task_exclusion import source_settings_blocked
        w,d,b=self.start_worker();w.source_plan=NS(process=lambda state,*args:state,reset=lambda:None);w.source_active=True
        with patch('xbox_remap_session.pending',return_value=True):self.assertFalse(source_settings_blocked(NS(xbox=NS(worker=w))))

class BaselineTests(unittest.TestCase):
    def test_only_edited_metadata_may_change(self):
        from remap_connection import live_baseline
        from remapping import Snapshot,EMPTY
        from dataclasses import replace
        original=Snapshot('1.42.0',dict(index=1,name='test',edited=False),0xffffffff,0,(EMPTY,)*32)
        current=replace(original,profile=dict(original.profile,edited=True));client=Mock();client.read.return_value=current
        self.assertEqual(live_baseline(client,original),current)
        for changed in [replace(current,disabled=0),replace(current,ps_shortcut=1),replace(current,profile=dict(current.profile,index=2))]:
            client.read.return_value=changed
            with self.assertRaises(RuntimeError):live_baseline(client,original)

class UIControls(unittest.TestCase):
    setUp=ui_fixture.RemapUITests.setUp
    def test_running_xbox_does_not_lock_editor(self):
        w=XboxInput();w.source_active=True
        self.app.xbox=NS(worker=w,busy=False)
        self.panel.update_availability(True)
        self.assertEqual(str(self.panel.output.cget('state')),'readonly')
    def test_preview_red_until_stopped(self):
        from xbox_preview import XboxPreview
        w=NS(alive=True,phase='running',stop_event=threading.Event(),paused=threading.Event(),preview=XboxPreview())
        self.app.xbox=NS(worker=w,busy=False)
        p=self.panel
        with patch.object(p.frame,'winfo_viewable',return_value=True):p.toggle_preview()
        self.assertEqual(p.preview_button.cget('background'),'#b83b3b')
        self.assertIn('종료',p.preview_button.cget('text'))
        p.stop_preview();self.assertEqual(p.preview_button.cget('background'),'#263445')

    def test_labels_keep_source_keyboard_full_and_dirty(self):
        from remapping import make_record
        p=self.panel;p.rows[0]=make_record(1<<5,'Keyboard','CTRL+SHIFT+F');p.disabled=0xfffffffe
        self.assertEqual(p.button_caption(5),('✕','CTRL+SHIFT+F',True))
        p.draw_pad();texts=[p.pad.itemcget(i,'text') for i in p.pad.find_withtag('mapping-label')]
        self.assertTrue(any('✕ →' in text for text in texts))
        from dataclasses import replace
        p.snapshot=replace(p.snapshot,rows=tuple(p.rows),disabled=p.disabled)
        self.assertFalse(p.button_caption(5)[2])
    def test_multiple_and_disabled_labels_not_false_single_mapping(self):
        from remapping import make_record
        p=self.panel;p.rows[0]=make_record(1<<5,'Keyboard','F');p.rows[1]=make_record(1<<5,'○');p.disabled=0xfffffffc
        self.assertEqual(p.button_caption(5)[1],'여러 동작')
        p.disabled=0xffffffff;self.assertIsNone(p.button_caption(5)[1])
    def test_original_plus_mapping_is_explicit(self):
        from remapping import make_record
        p=self.panel;p.rows[0]=make_record(1<<5,'Keyboard','Q',replace=False);p.disabled=0xfffffffe
        self.assertEqual(p.button_caption(5)[1],'✕ + Q')

class AutoCloseTests(unittest.TestCase):
    def test_clean_stop_refreshes_slot_once_when_settings_are_idle(self):
        u=fixtures.StandaloneDriverTests.make_ui(self)
        refresh=Mock(side_effect=[False,True])
        u.app.studio_window=NS(device=NS(current=lambda:0),paths=[b'fake'],refresh_slot_match_after_xbox=refresh)
        u.worker.path=b'fake';u.slot_match_xbox_path=b'fake'
        for _ in range(3):u.tick()
        self.assertEqual([call.args for call in refresh.call_args_list],[(b'fake',),(b'fake',)])
        self.assertIsNone(u.slot_match_xbox_path)

    def test_closes_once_after_success_not_when_reopened(self):
        u=fixtures.StandaloneDriverTests.make_ui(self);u.close_on_running=True
        u.app.studio_window=NS(device=NS(current=lambda:0),paths=[b'fake'],busy=False)
        u.app.remap_panel=NS(busy=False);u.worker=NS(alive=True,path=b'fake',phase='running',updates=1,stop_event=threading.Event(),paused=threading.Event(),mode_label='ON')
        dialog=Mock();u.dialog=dialog;u.progress=Mock()
        u.tick();dialog.destroy.assert_called_once();self.assertIsNone(u.dialog);self.assertFalse(u.close_on_running)
    def test_start_error_does_not_close(self):
        u=fixtures.StandaloneDriverTests.make_ui(self);u.close_on_running=True
        # No dialog widgets needed: absence is preserved and auto-close intent cleared.
        u.tick();self.assertFalse(u.close_on_running)

if __name__=='__main__':unittest.main()
