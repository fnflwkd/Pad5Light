import unittest,subprocess,sys,time
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import test_temporary_remap as fixture

class RecoveryUITests(unittest.TestCase):
    def test_keep_current_success_clears_stale_errors_and_refreshes_once(self):
        from test_xbox import StandaloneDriverTests
        from xbox_input import CleanupIssue
        ui=StandaloneDriverTests.make_ui(self)
        ui.app.root=Mock();ui.app.refresh_device=Mock();ui.app.remap_panel=Mock(busy=False)
        ui.worker.run_error='old disconnect'
        ui.worker.set_cleanup_errors([CleanupIssue('remap','old recovery')])
        ui.jobs.put(('trouble_keep_current','archived',None));ui.tick()
        self.assertIsNone(ui.worker.run_error);self.assertIsNone(ui.worker.cleanup_error)
        ui.app.remap_panel.invalidate_snapshot.assert_not_called()
        self.assertEqual(ui.submit.call_args.args[0],'trouble_probe')
        ui.jobs.put(('trouble_probe',{'text':'ready'},None));ui.tick();ui.tick()
        ui.app.root.after_idle.assert_called_once_with(ui.app.refresh_device)

    def test_keep_current_failure_does_not_clear_error(self):
        from test_xbox import StandaloneDriverTests
        ui=StandaloneDriverTests.make_ui(self);ui.app.root=Mock();ui.app.refresh_device=Mock()
        ui.worker.run_error='original error'
        ui.jobs.put(('trouble_keep_current',None,RuntimeError('disk unavailable')));ui.tick()
        self.assertEqual(ui.worker.run_error,'original error')
        ui.app.root.after_idle.assert_not_called()
        self.assertIn('disk unavailable',ui.worker.status)

    def test_failure_without_journal_retries_with_draft_but_not_live_worker(self):
        from automatic_recovery import tick
        for draft,alive in ((False,False),(True,False),(False,True)):
            studio=NS(paths=[b'a'],device=Mock(current=lambda:0),discover=Mock())
            app=NS(closing=False,remap_panel=Mock(),studio_window=studio,
                   disconnected_paths={b'a'} if not alive else set(),
                   xbox=NS(worker=NS(alive=alive,run_error='input disconnected',cleanup_error=None)))
            with patch('task_exclusion.device_work_active',return_value=False),patch('task_exclusion.management_busy',return_value=False),patch('remap_state.has_pending_edits',return_value=draft),patch('xbox_remap_session.pending',return_value=False),patch('temporary_remap.previous_pending',return_value=False),patch('hidhide.pending',return_value=False):
                tick(app,100);tick(app,101)
            self.assertEqual(app.studio_window.discover.call_count,0 if alive else 1)
            self.assertEqual(app.remap_panel.revert.call_count,int(draft and not alive))

class AbruptRecoveryTests(unittest.TestCase):
    setUp=fixture.TemporaryTests.setUp
    apply=fixture.TemporaryTests.apply

    def test_double_journal_after_abrupt_exit_restores_in_order(self):
        import temporary_remap as t
        import xbox_remap_session as x
        original=self.client.read();applied=self.apply(original,'×')
        root=Path(self.tmp.name)/'xbox';lease=x.Session(self.path,self.client,root)
        self.addCleanup(lease.release);lease.begin()
        lease.release();t.release(self.path)  # process exit releases locks, not journals
        with patch.object(x,'folder',return_value=root),patch('hid.device',return_value=Mock()),patch.object(x,'MacroClient',return_value=self.client),patch('studio_slots.devices',return_value=[{'path':self.path}]),patch.object(t,'device_operation',side_effect=lambda path,fn:fn(self.client)):
            x.recover_all(connected_only=True,preserve_current=True)
            self.assertEqual(self.client.read(),applied)
            self.assertEqual(t.recover_previous([self.path]),[])
        self.assertEqual(self.client.read(),original)
        self.assertFalse(lease.file.exists());self.assertFalse(t.pending())
        self.assertFalse(any(p[2]==0x19 for p in self.device.sent))

    def test_terminated_process_releases_windows_lease_without_deleting_journal(self):
        from xbox_remap_session import Session
        root=Path(self.tmp.name)/'lock-test';lease=Session(self.path,self.client,root)
        self.addCleanup(lease.release)
        self.apply(self.client.read(),'×');lease.begin();lease.release()
        evidence=lease.file.read_bytes();ready=root/'ready'
        code="from xbox_remap_session import Session;from pathlib import Path;import sys,time;s=Session(bytes.fromhex(sys.argv[2]),None,sys.argv[1]);s.acquire();Path(sys.argv[3]).write_text('ready');time.sleep(30)"
        child=subprocess.Popen([sys.executable,'-c',code,str(root),self.path.hex(),str(ready)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=0x08000000)
        try:
            deadline=time.monotonic()+8
            while not ready.exists() and child.poll() is None and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(ready.exists(),'lock helper did not start')
            with self.assertRaises(RuntimeError):lease.acquire()
            child.kill();child.wait(timeout=5)
            self.assertEqual(lease.file.read_bytes(),evidence)
            # Windows may signal process termination before all file locks
            # are observable as released. Recovery retries, never steals a lock.
            deadline=time.monotonic()+2
            while True:
                try:lease.acquire();break
                except RuntimeError:
                    if time.monotonic()>=deadline:raise
                    time.sleep(.02)
            lease.restore()
            self.assertFalse(lease.file.exists())
        finally:
            if child.poll() is None:child.kill();child.wait(timeout=5)
            child.stderr.close()

import test_studio_ui as studio_fixture
class ReadFailureTests(unittest.TestCase):
    setUp=studio_fixture.StudioUITests.setUp
    tearDown=studio_fixture.StudioUITests.tearDown
    pump=studio_fixture.StudioUITests.pump
    def test_enumeration_alone_does_not_clear_input_failure(self):
        from xbox_input import XboxInput
        self.pump();worker=XboxInput();worker.run_error='input disconnected'
        self.app.xbox=NS(worker=worker,busy=False,pause=Mock())
        with patch.object(self.p,'io',side_effect=OSError('device still unavailable')):
            self.p.discover();self.pump(.8)
        self.assertEqual(worker.run_error,'input disconnected')
        self.assertFalse(self.p.connected);self.assertFalse(self.p.busy)
        self.p.discover();self.pump(.8)
        self.assertTrue(self.p.connected);self.assertIsNotNone(self.p.profile)
        self.assertIsNone(worker.run_error)

if __name__=='__main__':unittest.main()
