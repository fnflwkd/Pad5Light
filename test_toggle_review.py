import unittest,tempfile,json,hashlib
from pathlib import Path
from dataclasses import replace
from unittest.mock import Mock,patch
from xbox_turbo import Turbo
from xbox_source_remap import Plan
from xbox_input import XboxInput,NEUTRAL,CleanupIssue
from test_xbox_toggle import touch,A,ZERO
import test_xbox_source_remap as fixtures

class ModeRevisionTests(unittest.TestCase):
    def test_fast_off_on_drops_latched_input(self):
        t=Turbo();t.configure_modes([],[0],10);t.apply(ZERO,0);t.apply(A,.1)
        self.assertEqual(t.apply(ZERO,.2),A)
        t.configure_modes([],[],10);t.configure_modes([],[0],10)
        self.assertEqual(t.apply(ZERO,.3),ZERO)
    def test_fast_off_on_discards_in_progress_swipe(self):
        t=Turbo();t.configure_modes([],[16],10);p=Plan({}, {16:0})
        p.process(ZERO,t,0,(False,False),touch());p.process(ZERO,t,.1,(False,False),touch(True));p.process(ZERO,t,.2,(False,False),touch(True,y=200))
        t.configure_modes([],[],10);t.configure_modes([],[16],10)
        self.assertEqual(p.process(ZERO,t,.25,(False,False),touch()),ZERO)
    def test_one_frame_uses_one_settings_snapshot(self):
        t=Turbo();t.configure_modes([],[6],10);p=Plan({6:(7,False)})
        p.process(ZERO,t,0,(False,False));p.process((0,81,0,0,0,0,0),t,.1,(True,False))
        original=t.levels
        def racing(*args):
            result=original(*args);t.configure_modes([],[],10);return result
        with patch.object(t,'levels',side_effect=racing):
            self.assertEqual(p.process(ZERO,t,.2,(False,False)),(0,0,81,0,0,0,0))
        self.assertEqual(p.process(ZERO,t,.3,(False,False)),ZERO)

class RestoreVerificationTests(unittest.TestCase):
    snapshot=fixtures.SourceTests.snapshot
    setUp=fixtures.LeaseTests.setUp
    def changed_after_write(self,**changed):
        self.session.begin()
        def write(command,field,value):self.current=replace(self.current,disabled=int.from_bytes(value,'little'),**changed)
        self.client.studio.control_packet.side_effect=write
        with self.assertRaisesRegex(RuntimeError,'복원 확인 실패'):self.session.close()
        self.assertTrue(self.session.file.exists())
    def test_prewrite_change_leaves_no_false_recovery_record(self):
        other=replace(self.original,disabled=0xffffffff)
        self.client.read.side_effect=[self.original,other]
        with self.assertRaisesRegex(RuntimeError,'직전'):self.session.begin()
        self.assertFalse(self.writes);self.assertFalse(self.session.file.exists())
        self.session.close()
    def test_prewrite_read_failure_leaves_no_false_recovery_record(self):
        self.client.read.side_effect=[self.original,OSError('read failed')]
        with self.assertRaises(OSError):self.session.begin()
        self.assertFalse(self.writes);self.assertFalse(self.session.file.exists())
        self.session.close()
    def test_ps_change_preserves_journal(self):self.changed_after_write(ps_shortcut=1)
    def test_firmware_change_preserves_journal(self):self.changed_after_write(firmware='different')

class RecoveryIsolationTests(unittest.TestCase):
    def test_remap_failure_does_not_block_unhide(self):
        w=XboxInput();w.cleanup_errors=[CleanupIssue('remap','old'),CleanupIssue('hide','old')]
        with patch('xbox_input.recover_pending'),patch('xbox_remap_session.recover_all',side_effect=RuntimeError('Pico disconnected')),patch('hidhide.recover_all',return_value='restored') as unhide:
            with self.assertRaisesRegex(RuntimeError,'Pico disconnected'):w.restore_hiding()
            unhide.assert_called_once()
        self.assertEqual([e.kind for e in w.cleanup_errors],['remap'])
    def test_both_failures_are_retained(self):
        w=XboxInput()
        with patch('xbox_input.recover_pending'),patch('xbox_remap_session.recover_all',side_effect=RuntimeError('remap failed')),patch('hidhide.recover_all',side_effect=RuntimeError('hide failed')):
            with self.assertRaisesRegex(RuntimeError,'remap failed.*hide failed'):w.restore_hiding()
        self.assertEqual({e.kind for e in w.cleanup_errors},{'remap','hide'})
    def test_unavailable_device_does_not_block_other_recovery(self):
        from xbox_remap_session import recover_all
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for value in (b'a',b'b'):(root/(hashlib.sha256(value).hexdigest()+'.json')).write_text(json.dumps({'path':value.hex()}))
            visited=[]
            def restore(path):
                visited.append(path)
                if path==b'a':raise OSError('unavailable')
            with patch('xbox_remap_session.folder',return_value=root),patch('xbox_remap_session.recover',side_effect=restore):
                with self.assertRaisesRegex(RuntimeError,'unavailable'):recover_all()
            self.assertEqual(set(visited),{b'a',b'b'})
    def test_mismatched_journal_filename_never_writes_device(self):
        from xbox_remap_session import recover_all
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'wrong.json').write_text(json.dumps({'path':b'a'.hex()}))
            with patch('xbox_remap_session.folder',return_value=root),patch('xbox_remap_session.recover') as restore:
                with self.assertRaises(RuntimeError):recover_all()
                restore.assert_not_called()
    def test_neutral_is_sent_before_backend_teardown(self):
        from test_xbox import FakeDevice,FakeBackend,packet,until
        d=FakeDevice(packet(0x20));b=FakeBackend();w=XboxInput();old_close=b.close;observed=[]
        def close():observed.append(b.states[-1]);old_close()
        b.close=close
        try:w.start(b'fake',lambda:d,lambda:b);until(lambda:w.updates>0)
        finally:
            w.stop()
            if w.thread:w.thread.join(2)
        self.assertEqual(observed,[NEUTRAL]);self.assertFalse(w.alive)
