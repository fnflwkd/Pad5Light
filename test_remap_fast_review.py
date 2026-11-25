import unittest
from unittest.mock import patch
import test_temporary_remap as fixture
import test_remapping as macro_fixture
import temporary_remap as t
from remapping import make_record,PreflightChanged
from common_remap import CommonRemap

class RecoveryTests(unittest.TestCase):
    setUp=fixture.TemporaryTests.setUp
    apply=fixture.TemporaryTests.apply
    def partial(self):
        original=self.client.read();rows=list(original.rows)
        rows[0]=make_record(1,'×');rows[1]=make_record(2,'○')
        packet=self.client.packet;lost=[False]
        def fail(command,*args):
            if command==0x18 and args[0]==1:lost[0]=True
            if lost[0]:raise OSError('USB lost')
            return packet(command,*args)
        with patch.object(self.client,'packet',side_effect=fail):
            with self.assertRaisesRegex(RuntimeError,'복구 기록 보존'):t.temporary(self.client,self.path,original,rows,0xfffffffc,self.tmp.name)
        return original
    def test_partial_temporary_restores_after_restart(self):
        original=self.partial();t.release(self.path)
        self.assertEqual(t.restore(self.client,self.path),original)
        self.assertFalse(t.pending(self.path));self.assertFalse(any(p[2]==0x19 for p in self.device.sent))
    def test_partial_temporary_external_edit_not_overwritten(self):
        self.partial();self.device.rows[31]=make_record(4,'△');writes=len(self.device.writes())
        with self.assertRaises(RuntimeError):t.restore(self.client,self.path)
        self.assertEqual(len(self.device.writes()),writes);self.assertTrue(t.pending(self.path))
    def test_partial_temporary_shutdown_restore_owned(self):
        original=self.partial()
        with patch('temporary_remap.device_operation',side_effect=lambda p,fn:fn(self.client)):t.restore_owned()
        self.assertEqual(self.client.read(),original);self.assertNotIn(self.path,t._owners)
    def test_preflight_save_abort_preserves_previous_temporary_intent(self):
        current=self.apply(self.client.read(),'×');previous=t.load(self.path)
        self.device.rows[31]=make_record(4,'△');writes=len(self.device.writes())
        with self.assertRaises(PreflightChanged):t.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name,allow_edited=True)
        self.assertEqual(t.load(self.path),previous);self.assertEqual(len(self.device.writes()),writes)
    def test_new_save_preflight_abort_leaves_no_false_pending(self):
        current=self.client.read();self.device.rows[31]=make_record(4,'△')
        with self.assertRaises(PreflightChanged):t.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        self.assertFalse(t.pending(self.path));self.assertNotIn(self.path,t._owners);self.assertFalse(self.device.writes())
    def test_preflight_temporary_abort_preserves_existing_journal(self):
        current=self.apply(self.client.read(),'×');previous=t.load(self.path)
        self.device.rows[31]=make_record(4,'△')
        with self.assertRaises(PreflightChanged):self.apply(current,'○')
        self.assertEqual(t.load(self.path),previous)
    def test_shutdown_cancel_before_write_preserves_temporary_recovery(self):
        current=self.apply(self.client.read(),'×');previous=t.load(self.path);writes=len(self.device.writes())
        self.client.valid=lambda:False
        with self.assertRaises(PreflightChanged):t.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        self.assertEqual(t.load(self.path),previous);self.assertEqual(len(self.device.writes()),writes)
        self.client.valid=lambda:True;t.restore(self.client,self.path);self.assertFalse(t.pending(self.path))
    def test_disconnected_preflight_does_not_create_false_save_uncertainty(self):
        current=self.client.read()
        with patch.object(self.client,'read',side_effect=OSError('disconnected')):
            with self.assertRaises(PreflightChanged):t.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        self.assertFalse(t.pending(self.path));self.assertFalse(self.device.writes())
    def test_real_write_failure_keeps_saving_record(self):
        original=self.client.read();rows=list(original.rows);rows[0]=make_record(1,'×');self.device.bad_write=True
        with self.assertRaises(RuntimeError):t.saved(self.client,self.path,original,rows,0xfffffffe,False,self.tmp.name)
        self.assertEqual(t.load(self.path)['phase'],'saving')
        with self.assertRaises(RuntimeError):t.restore(self.client,self.path)
        self.device.bad_write=False;t.retry_saved(self.client,self.path,self.tmp.name)
        self.assertEqual(self.client.read().rows,tuple(rows));self.assertFalse(t.pending(self.path))
    def test_partial_then_power_reset_original_needs_no_writes(self):
        original=self.partial();self.device.rows=list(original.rows);self.device.disabled=original.disabled;self.device.ps=original.ps_shortcut
        before=len(self.device.writes());self.assertEqual(t.restore(self.client,self.path),original)
        self.assertEqual(len(self.device.writes()),before)

class ReceptionTests(unittest.TestCase):
    setUp=macro_fixture.MacroTests.setUp
    def test_early_transient_read_error_recovers_without_resend(self):
        waits=[];self.client.studio.sleep=waits.append;actual=self.device.get_feature_report
        n=0
        def receive(*args):
            nonlocal n
            n+=1
            if n==1:raise OSError('not ready')
            return actual(*args)
        self.device.get_feature_report=receive
        self.assertEqual(self.client.packet(0x17,0),self.device.rows[0]);self.assertEqual(waits,[.01,.05]);self.assertEqual(len(self.device.sent),1)
    def test_common_read_error_waits_but_write_error_is_not_retried(self):
        reader=CommonRemap(self.client);waits=[];self.client.studio.sleep=waits.append
        self.device.get_feature_report=lambda *a:(_ for _ in ()).throw(OSError('disconnected'))
        with self.assertRaises(TimeoutError):reader.packet(0x0d,b'\0\1',b'\0\1')
        self.assertAlmostEqual(sum(waits),1.8);self.assertEqual(len(self.device.sent),1)
        waits.clear();self.device.sent.clear()
        with self.assertRaises(OSError):reader.packet(8,b'\0',b'\0')
        self.assertEqual(waits,[.06]);self.assertEqual(len(self.device.sent),1)
    def test_old_command_or_row_not_accepted_at_early_probe(self):
        actual=self.device.get_feature_report;responses=[bytes([0x84,0x66,0x18,0,0])+bytes(59),bytes([0x84,0x66,0x17,0,31])+bytes(59)]
        def receive(*args):return responses.pop(0) if responses else actual(*args)
        self.device.get_feature_report=receive;self.assertEqual(self.client.packet(0x17,0),self.device.rows[0]);self.assertEqual(len(self.device.sent),1)

if __name__=='__main__':unittest.main()
