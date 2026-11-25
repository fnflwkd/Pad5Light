import os,threading,unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import test_xbox_live_settings as live_fixture
from xbox_source_remap import Plan
from guard_ui_sync import sync

class ReadonlyTests(unittest.TestCase):
    start_worker=live_fixture.JobTests.start_worker
    def test_readonly_queries_skip_restore_and_rebuild(self):
        session=Mock(reason='');session.begin.return_value=Plan({})
        w,d,b=self.start_worker(session);original=w.source_plan
        for i in range(10):self.assertEqual(w.settings_jobs.submit(w,lambda:i,readonly=True),i)
        self.assertIs(w.source_plan,original);self.assertTrue(w.source_active)
        session.begin.assert_called_once();session.close.assert_not_called()
    def test_mutation_still_restores_and_rebuilds(self):
        session=Mock(reason='');session.begin.return_value=Plan({})
        w,d,b=self.start_worker(session)
        for i in range(10):w.settings_jobs.submit(w,lambda:42)
        self.assertEqual(session.begin.call_count,11);self.assertEqual(session.close.call_count,10)

class GuardDisplayTests(unittest.TestCase):
    def test_confirmed_metadata_does_not_start_full_query(self):
        profile=dict(index=1,name='test',edited=False)
        p=NS(profile=profile,connected=True,device=NS(current=lambda:0),paths=[b'a'],invalidate=Mock(),show_profile=Mock(),strength_state=Mock(),read=Mock())
        g=NS(lock=threading.RLock(),connection='confirmed',profile=profile,identity=dict(path=b'a'),ah=1)
        sync(p,g);p.invalidate.assert_not_called();p.read.assert_not_called();p.show_profile.assert_called_once_with(profile);self.assertEqual(p.ah,1)
        g.profile=dict(profile,index=2);sync(p,g);p.invalidate.assert_not_called();p.read.assert_called_once()
    def test_unknown_device_revokes_ui_without_query(self):
        p=NS(profile=None,device=NS(current=lambda:0),paths=[b'a'],invalidate=Mock(),show_profile=Mock(),read=Mock())
        g=NS(lock=threading.RLock(),connection='absent',profile=None,identity=None,ah=None)
        sync(p,g);p.invalidate.assert_called_once();p.show_profile.assert_not_called();p.read.assert_not_called()

class TurboReasonTests(unittest.TestCase):
    def test_disabled_reason_is_never_blank(self):
        from xbox_turbo import SourceTurboPanel
        w=NS(alive=True,stop_event=threading.Event(),paused=threading.Event(),updates=1,source_active=False,source_reason='')
        p=object.__new__(SourceTurboPanel);p.worker=lambda:w;p.remap=NS(busy=False)
        p.app=NS(xbox=NS(busy=False),studio_window=NS(busy=False))
        self.assertIn('미준비',p.reason())
        w.source_active=True;w.paused.set();self.assertIn('일시정지',p.reason())
        w.paused.clear();p.app.studio_window.busy=True;self.assertIn('작업 중',p.reason())

class BridgeTests(unittest.TestCase):
    def test_no_candidate_skips_shell(self):
        from audio import bridge_conflict
        with patch('process_list.processes',return_value=[('python.exe',os.getpid()),('game.exe',1234)]),patch('audio.subprocess.run') as command:
            bridge_conflict();command.assert_not_called()
    def test_candidate_or_enumeration_error_preserves_check(self):
        from audio import bridge_conflict
        for rows,error in [([('pythonw.exe',os.getpid()+1)],None),(None,OSError('scan failed'))]:
            with patch('process_list.processes',return_value=rows,side_effect=error),patch('audio.subprocess.run',return_value=NS(returncode=0,stdout='')) as command:
                bridge_conflict();command.assert_called_once()
    def test_conflict_still_rejected(self):
        from audio import bridge_conflict
        with patch('process_list.processes',return_value=[('python.exe',os.getpid()+1)]),patch('audio.subprocess.run',return_value=NS(returncode=0,stdout='bridge')):
            with self.assertRaises(RuntimeError):bridge_conflict()

if __name__=='__main__':unittest.main()
