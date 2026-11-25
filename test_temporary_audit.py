import unittest
from unittest.mock import Mock,patch
from pathlib import Path
from dataclasses import replace
import test_temporary_remap as fixture
import test_pad_combo as combos
import test_xbox_live_settings as jobs
import temporary_remap as temp
from remapping import make_record,EMPTY
from pad_combo import stage
from xbox_source_remap import compile_plan,Unsupported,INDEX
from xbox_remap_session import Session
from test_xbox import packet,until
from xbox_input import NEUTRAL

class TempAuditTests(unittest.TestCase):
    setUp=fixture.TemporaryTests.setUp
    apply=fixture.TemporaryTests.apply
    def test_commit_delete_failure_does_not_rollback(self):
        current=self.apply(self.client.read(),'×');real=Path.unlink;file=temp.path_for(self.path)
        def fail(p,*a,**kw):
            if p==file:raise OSError('delete denied')
            return real(p,*a,**kw)
        with patch.object(Path,'unlink',fail):
            with self.assertRaises(OSError):temp.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        self.assertEqual(temp.load(self.path)['phase'],'committed')
        restored=temp.restore(self.client,self.path);self.assertEqual(restored,current)
    def test_uncertain_flash_blocks_automatic_rollback(self):
        current=self.apply(self.client.read(),'×');original_packet=self.client.packet
        def uncertain(command,*a):
            result=original_packet(command,*a)
            if command==0x19:raise OSError('commit reply lost')
            return result
        with patch.object(self.client,'packet',side_effect=uncertain):
            with self.assertRaises(OSError):temp.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        self.assertEqual(temp.load(self.path)['phase'],'saving')
        with self.assertRaisesRegex(RuntimeError,'미확정'):temp.restore(self.client,self.path)
        self.assertEqual(self.client.read(),current)
        temp.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        self.assertFalse(temp.pending())
    def test_temporary_xbox_off_then_program_restore_order(self):
        original=self.client.read();rows,mask=stage(original.rows,original.disabled,1<<4,['×','○','L1','R1'])
        applied=temp.temporary(self.client,self.path,original,rows,mask,self.tmp.name)
        lease=Session(self.path,self.client,Path(self.tmp.name)/'xbox');self.addCleanup(lease.release)
        lease.begin();self.assertEqual(self.client.read().disabled,0xffffffff)
        lease.close();self.assertEqual(self.client.read(),applied)
        self.assertEqual(temp.restore(self.client,self.path),original)
        self.assertFalse(any(p[2]==0x19 for p in self.device.sent))
    def test_disconnection_retains_record_then_reconnect_restores(self):
        original=self.client.read();self.apply(original,'×')
        with patch.object(self.client,'read',side_effect=OSError('disconnected')):
            with self.assertRaises(OSError):temp.restore(self.client,self.path)
        self.assertTrue(temp.pending());self.assertEqual(temp.restore(self.client,self.path),original)

class ComboAuditTests(unittest.TestCase):
    def test_mixed_replace_flags_rejected(self):
        snapshot=combos.ComboTests.snapshot(self)
        rows=list(snapshot.rows)
        for i in (2,3):
            r=bytearray(rows[i]);r[5]=2;rows[i]=bytes(r)
        with self.assertRaises(Unsupported):compile_plan(replace(snapshot,rows=tuple(rows)))

class WorkerComboTests(unittest.TestCase):
    start_worker=jobs.JobTests.start_worker
    def test_latched_four_outputs_release_on_disconnect(self):
        snapshot=combos.ComboTests.snapshot(self);session=Mock(reason='');session.begin.side_effect=lambda:compile_plan(snapshot)
        w,d,b=self.start_worker(session);d.raw=packet();w.turbo.configure_modes(set(),{INDEX['□']},10)
        n=d.reads;until(lambda:d.reads>n+3);d.raw=packet(0x10)
        until(lambda:b.states[-1][0]==0x3300);d.raw=packet();n=d.reads;until(lambda:d.reads>n+3)
        self.assertEqual(b.states[-1][0],0x3300);d.raw=[];until(lambda:not w.alive)
        self.assertEqual(b.states[-1],NEUTRAL);self.assertFalse(w.turbo.latched);session.close.assert_called_once()

if __name__=='__main__':unittest.main()
