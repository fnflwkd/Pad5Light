import unittest
from unittest.mock import Mock,patch
import test_xbox_live_settings as worker_fixture
import test_xbox_source_remap as source_fixture
from xbox_source_remap import Plan,compile_plan,Unsupported,SPECIAL_SOURCES
from remapping import make_record
from dataclasses import replace

class ReadTests(unittest.TestCase):
    start_worker=worker_fixture.JobTests.start_worker
    def test_read_timeout_keeps_same_backend_and_plan(self):
        session=Mock(reason='');session.begin.return_value=Plan({})
        w,d,b=self.start_worker(session);plan=w.source_plan
        with self.assertRaises(TimeoutError):w.settings_jobs.submit(w,Mock(side_effect=TimeoutError('query timeout')),readonly=True)
        self.assertTrue(w.alive);self.assertIs(w.source_plan,plan);self.assertFalse(b.closed)
        self.assertEqual(w.settings_jobs.submit(w,lambda:42,readonly=True),42)
        session.begin.assert_called_once();session.close.assert_not_called();self.assertIsNone(w.run_error)
    def test_read_timeout_plus_input_failure_still_stops(self):
        w,d,b=self.start_worker()
        with patch('xbox_input.fresh_input',side_effect=OSError('input lost')):
            with self.assertRaisesRegex(OSError,'input lost'):w.settings_jobs.submit(w,Mock(side_effect=TimeoutError('query')),readonly=True)
        from test_xbox import until
        until(lambda:not w.alive);self.assertTrue(b.closed)

class SessionTests(unittest.TestCase):
    setUp=source_fixture.LeaseTests.setUp
    snapshot=source_fixture.SourceTests.snapshot
    def test_supported_retry_clears_stale_reason(self):
        self.current=self.snapshot([make_record(1<<16,'Touchpad')])
        self.assertIsNone(self.session.begin());self.assertIn('1번 리맵',self.session.reason);self.session.close()
        self.current=self.original;self.assertIsNotNone(self.session.begin());self.assertEqual(self.session.reason,'')
    def test_special_keyboard_does_not_disable_normal_turbo_and_restores(self):
        for source,blocked in ((16,SPECIAL_SOURCES['PS']),(17,24),(18,SPECIAL_SOURCES['Mute'])):
            for output,keys in (('Keyboard','A'),('Mouse left','')):
                self.current=self.snapshot([make_record(1<<4,'×'),make_record(1<<source,output,keys)])
                original=self.current;plan=self.session.begin()
                self.assertIsNotNone(plan);self.assertEqual(plan.retained,2)
                self.assertEqual(self.current.disabled&3,1);self.assertEqual(plan.blocked,frozenset({blocked}))
                self.session.close();self.assertEqual(self.current,original)
    def test_rejection_identifies_source_row(self):
        snapshot=self.snapshot([make_record(1<<4,'×'),make_record(1<<16,'Touchpad')])
        with self.assertRaisesRegex(Unsupported,'2번 리맵.*PS'):compile_plan(snapshot)


class RemapTransitionTests(unittest.TestCase):
    start_worker=worker_fixture.JobTests.start_worker
    snapshot=source_fixture.SourceTests.snapshot
    def test_live_keyboard_mouse_to_pad_refreshes_controls(self):
        from xbox_turbo import SourceTurboPanel
        from types import SimpleNamespace as NS
        from xbox_source_remap import INDEX
        reused=patch('xbox_turbo.id',return_value=123,create=True)
        reused.start();self.addCleanup(reused.stop)
        for output,keys in [('Keyboard','A'),('Mouse left','')]:
            current=[self.snapshot([make_record(1<<4,output,keys)])]
            session=Mock(reason='');session.begin.side_effect=lambda:compile_plan(current[0])
            w,d,b=self.start_worker(session)
            panel=SourceTurboPanel.__new__(SourceTurboPanel)
            panel.app=NS(xbox=NS(worker=w,busy=False),closing=False,studio_window=NS(busy=False))
            panel.remap=NS(busy=False);panel.source=lambda:INDEX['□'];panel.last_view=None
            for name in ('state_label','toggle','latch_toggle','rate','clear_button','enabled','latched','note'):setattr(panel,name,Mock())
            panel.render();panel.toggle.configure.assert_called_with(state='disabled')
            panel.latch_toggle.configure.assert_called_with(state='disabled')
            updated=self.snapshot([make_record(1<<4,'×')])
            w.settings_jobs.submit(w,lambda:current.__setitem__(0,updated))
            panel.render()
            self.assertTrue(panel.available(), (output,panel.reason(),w.source_active,w.alive))
            self.assertNotIn(INDEX['□'],w.source_plan.blocked)
            panel.toggle.configure.assert_called_with(state='normal')
            panel.latch_toggle.configure.assert_called_with(state='normal')
            self.assertTrue(w.alive);self.assertFalse(b.closed)
            w.stop()

class TransitionRestoreTests(unittest.TestCase):
    setUp=source_fixture.LeaseTests.setUp
    snapshot=source_fixture.SourceTests.snapshot
    def test_keyboard_mouse_to_pad_restores_new_mapping_on_off(self):
        for output,keys in [('Keyboard','A'),('Mouse left','')]:
            self.current=self.snapshot([make_record(1<<4,output,keys)])
            self.assertTrue(self.session.begin().blocked);self.session.close()
            self.current=self.snapshot([make_record(1<<4,'×')]);updated=self.current
            self.assertFalse(self.session.begin().blocked)
            self.session.close();self.assertEqual(self.current,updated)
            self.assertFalse(self.session.file.exists())


class AudioResumeReviewTests(unittest.TestCase):
    def setup_pause(self):
        from test_remap_audio_pause import PauseTests
        return PauseTests.setup_pause(self)
    def test_success_cannot_start_twice(self):
        pause,app,engine=self.setup_pause();pause.wait(Mock(),Mock())
        self.assertTrue(pause.resume());self.assertFalse(pause.resume())
        app.start.assert_called_once()
    def test_close_while_waiting_cancels_apply_and_restart(self):
        pause,app,engine=self.setup_pause();engine.thread.is_alive.return_value=True
        ready=Mock();failed=Mock();pause.wait(ready,failed)
        app.closing=True;engine.thread.is_alive.return_value=False
        app.root.after.call_args.args[1]()
        ready.assert_not_called();failed.assert_called_once()
        self.assertFalse(pause.resume());app.start.assert_not_called()

if __name__=='__main__':unittest.main()
