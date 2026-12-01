"""Isolated lifecycle regressions; no real HID, audio, drivers or injected keys."""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch

import automatic_recovery
import test_minimal_reconnect as recovery_fixture
import test_xbox_live_settings as xbox_fixture
import test_xbox as input_fixture
import test_xbox_preview as preview_fixture
from input_preview import InputPreview


class AutomaticTests(unittest.TestCase):
    app=recovery_fixture.RecoveryTests.app
    def run_tick(self,app,draft=False):
        with patch('remap_state.has_pending_edits',return_value=draft),patch('xbox_remap_session.pending',return_value=False),patch('temporary_remap.previous_pending',return_value=False),patch('hidhide.pending',return_value=False):
            automatic_recovery._tick(app,100)
    def test_metadata_retry_preserves_edit_and_defers_read(self):
        a=self.app();a.xbox.worker.run_error=None;a.device_read_retry_pending=True
        self.run_tick(a,True)
        a.remap_panel.revert.assert_not_called();a.studio_window.read.assert_not_called()
        self.assertTrue(a.device_read_retry_pending)
    def test_startup_failure_without_disconnect_keeps_draft_and_temporary(self):
        a=self.app();a.xbox.worker.path=b'a'
        self.run_tick(a,True)
        a.remap_panel.revert.assert_not_called();a.studio_window.discover.assert_not_called()
    def test_native_disconnect_waits_for_old_device_job_then_recovers_same_target(self):
        a=self.app();a.xbox.worker.run_error=None;a.disconnected_paths={b'a'}
        a.remap_panel.busy=True;self.run_tick(a,True);a.studio_window.discover.assert_not_called()
        a.remap_panel.busy=False;self.run_tick(a,True)
        a.remap_panel.revert.assert_called_once()
        a.studio_window.discover.assert_called_once_with(preferred_path=b'a')
    def test_healthy_temporary_owner_not_released(self):
        a=self.app();a.xbox.worker.run_error=None
        with patch('temporary_remap.release') as release:self.run_tick(a);release.assert_not_called()


class XboxReadTests(unittest.TestCase):
    start_worker=xbox_fixture.JobTests.start_worker
    def setUp(self):
        import gc
        gc.collect()  # Dispose prior Tk fixtures before starting any worker.
    def test_failed_lease_read_keeps_xbox_only_after_revalidation(self):
        session=Mock(reason='');session.begin.return_value=None
        w,d,b=self.start_worker(session)
        with self.assertRaisesRegex(OSError,'query timeout'):
            w.settings_jobs.submit(w,Mock(side_effect=OSError('query timeout')),restore_read=True)
        self.assertTrue(w.alive);self.assertFalse(b.closed)
        self.assertEqual(session.begin.call_count,2);session.close.assert_called_once()
        self.assertIsNone(w.run_error)
    def test_failed_lease_rebuild_still_stops_xbox(self):
        session=Mock(reason='');session.begin.side_effect=[None,OSError('rebuild failed')]
        w,d,b=self.start_worker(session)
        with self.assertRaisesRegex(OSError,'rebuild failed'):
            w.settings_jobs.submit(w,Mock(side_effect=OSError('query timeout')),restore_read=True)
        input_fixture.until(lambda:not w.alive)
        self.assertTrue(b.closed);self.assertIn('rebuild failed',w.run_error)


class PreviewTests(unittest.TestCase):
    def test_nonblocking_failure_never_enters_reader(self):
        p=InputPreview();d=Mock();d.set_nonblocking.return_value=-1
        p.run(b'a',lambda:d)
        self.assertIn('비차단',p.error);d.read.assert_not_called();d.close.assert_called_once()
        d.send_feature_report.assert_not_called()
    def test_silent_input_ends_without_stale_pressed_state(self):
        p=InputPreview();d=Mock();d.read.return_value=[]
        with patch('input_preview.time.monotonic',side_effect=[0,2]):p.run(b'a',lambda:d)
        self.assertIn('새 입력 없음',p.error);self.assertEqual(p.state[0],0);d.close.assert_called_once()
    def test_close_failure_retains_original_error(self):
        p=InputPreview();d=Mock();d.read.side_effect=OSError('read lost');d.close.side_effect=OSError('close failed')
        p.run(b'a',lambda:d)
        self.assertIn('read lost',p.error);self.assertIn('close failed',p.error)
        self.assertIs(p.pending_device,d);self.assertFalse(p.stop())
        with self.assertRaises(RuntimeError):p.start(b'a',Mock())
        d.close.side_effect=None
        self.assertTrue(p.stop());self.assertIsNone(p.pending_device)
    def test_disconnect_invalidates_both_views_and_clears_only_on_success(self):
        from device_read_state import disconnected,complete
        a=NS(studio_window=NS(paths=[b'a'],device=Mock(current=lambda:0),invalidate=Mock()),remap_panel=NS(invalidate_snapshot=Mock()))
        disconnected(a,b'a')
        self.assertEqual(a.disconnected_paths,{b'a'});self.assertTrue(a.device_read_retry_pending)
        a.studio_window.invalidate.assert_called_once();a.remap_panel.invalidate_snapshot.assert_called_once()
        complete(a);self.assertFalse(a.disconnected_paths);self.assertFalse(a.device_read_retry_pending)


class ForcedExitTests(unittest.TestCase):
    def test_killed_preview_preserves_journal_then_restores_baseline_without_flash(self):
        self.check_crash(False)
    def test_killed_xbox_preview_restores_xbox_lease_before_discarding_temporary(self):
        self.check_crash(True)
    def check_crash(self,xbox):
        # Kill only our synthetic child. Its device and input are Python fakes;
        # the actual app and any running user processes are never touched.
        script=r'''
import sys,time,threading,json
from pathlib import Path
from unittest.mock import Mock
from test_remapping import FakeDevice
from remapping import MacroClient,make_record
from temporary_remap import temporary,pack
from input_preview import InputPreview
root=Path(sys.argv[1]);d=FakeDevice();c=MacroClient(d,sleep=lambda _:None)
original=c.read();rows=list(original.rows);rows[0]=make_record(1<<4,'×');rows[1]=make_record(1<<5,'Keyboard','A')
temporary(c,b'crash-preview',original,rows,0xfffffffc,root)
if sys.argv[2]=='xbox':
    from xbox_remap_session import Session
    from xbox_preview import XboxPreview
    lease=Session(b'crash-preview',c);lease.begin()
    preview=XboxPreview();preview.start()
else:
    preview=InputPreview();device=Mock();device.read.return_value=[]
    preview.start(b'crash-preview',lambda:device)
(root/'device.json').write_text(json.dumps(pack(c.read())))
try:
    (root/'ready').touch()
    threading.Event().wait(60)
finally:
    preview.stop();(root/'normal-cleanup').touch()
'''
        import temporary_remap as temp
        import xbox_remap_session as xbox_remap
        import json
        from remapping import MacroClient
        from test_remapping import FakeDevice
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);env=dict(os.environ,LOCALAPPDATA=folder,PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1')
            child=subprocess.Popen([sys.executable,'-B','-c',script,folder,'xbox' if xbox else 'native'],cwd=Path(__file__).parent,env=env,
                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:
                deadline=time.monotonic()+5
                while not (root/'ready').exists() and child.poll() is None and time.monotonic()<deadline:time.sleep(.01)
                self.assertTrue((root/'ready').exists(),'synthetic child did not start')
                child.kill();child.wait(timeout=5)
                self.assertFalse((root/'normal-cleanup').exists())
                with patch.object(temp,'folder',return_value=root/'DS5Light'/'temporary-remap'),patch.object(xbox_remap,'folder',return_value=root/'DS5Light'/'xbox-remap'):
                    path=b'crash-preview';self.assertTrue(temp.previous_pending(path))
                    record=temp.load(path);original=temp.unpack(record['original']);applied=temp.unpack(json.loads((root/'device.json').read_text()))
                    d=FakeDevice();d.rows=list(applied.rows);d.disabled=applied.disabled;d.ps=applied.ps_shortcut
                    c=MacroClient(d,sleep=lambda _:None)
                    if xbox:
                        self.assertTrue(xbox_remap.pending(path))
                        with self.assertRaises(RuntimeError):temp.restore(c,path)
                        self.assertFalse(d.sent)
                        with patch('hid.device',return_value=Mock()),patch.object(xbox_remap,'MacroClient',return_value=c),patch('studio_slots.devices',return_value=[{'path':path}]):
                            self.assertFalse(xbox_remap.recover_all(connected_only=True))
                        self.assertFalse(xbox_remap.pending(path))
                    with patch.object(temp,'device_operation',side_effect=lambda p,fn:fn(c)):
                        self.assertEqual(temp.recover_previous([path]),[])
                    self.assertTrue(temp.same(c.read(),original));self.assertFalse(temp.pending(path))
                    self.assertFalse(any(p[2]==0x19 for p in d.sent))
                    self.assertIsNone(InputPreview().thread)
            finally:
                if child.poll() is None:child.kill();child.wait(timeout=5)
                child.stderr.close()


class PreviewUITests(unittest.TestCase):
    setUp=preview_fixture.PreviewUITests.setUp
    tearDown=preview_fixture.PreviewUITests.tearDown
    worker=preview_fixture.PreviewUITests.worker
    def test_event_queue_cleared_by_xbox_shutdown_does_not_break_ui_timer(self):
        w=self.worker();p=self.panel
        class ClearedQueue:
            def __bool__(self):return True
            def popleft(self):raise IndexError('concurrent clear')
        with patch.object(p.frame,'winfo_viewable',return_value=True),patch.object(p.keyboard_preview,'start'):
            p.toggle_preview();w.preview.events=ClearedQueue();p.update_preview()
            self.assertIsNotNone(p.preview_timer)
            from collections import deque
            w.preview.events=deque()
    def test_native_reader_error_revokes_snapshot_and_requests_recovery(self):
        p=self.panel;self.app.remap_panel=p
        p.device_preview.thread=Mock(is_alive=lambda:False)
        p.device_preview.error='disconnected';p.device_preview.path=p.path
        p.device_preview.input_lost=True
        p.device_preview.state=(0,'disconnected')
        self.app.studio_window.invalidate=Mock()
        with patch.object(p.frame,'winfo_viewable',return_value=True):p.update_preview()
        self.assertIsNone(p.snapshot);self.assertTrue(self.app.device_read_retry_pending)
        self.app.studio_window.invalidate.assert_called_once()
    def test_invalid_preview_report_does_not_revoke_snapshot(self):
        p=self.panel;self.app.remap_panel=p;snapshot=p.snapshot
        p.device_preview.thread=Mock(is_alive=lambda:False)
        p.device_preview.error='invalid report';p.device_preview.path=p.path
        p.device_preview.state=(0,'invalid report')
        self.app.studio_window.invalidate=Mock()
        with patch.object(p.frame,'winfo_viewable',return_value=True):p.update_preview()
        self.assertIs(p.snapshot,snapshot)
        self.app.studio_window.invalidate.assert_not_called()
    def test_recovery_gate_disables_read_and_apply_but_not_recovery_request(self):
        p=self.panel;self.app.recovery_active=True
        p.update_availability(force=True)
        for button in (p.read_button,p.apply_button,p.temporary_button):
            self.assertEqual(str(button.cget('state')),'disabled')


if __name__=='__main__':unittest.main()
