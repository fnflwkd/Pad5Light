import unittest
from unittest.mock import patch,Mock
from pathlib import Path
import test_temporary_remap as fixture
import temporary_remap as temp
from remapping import make_record
from studio_slots import run_device

class RetryTests(unittest.TestCase):
    setUp=fixture.TemporaryTests.setUp
    apply=fixture.TemporaryTests.apply
    def partial(self):
        current=self.apply(self.client.read(),'×');rows=list(current.rows)
        rows[0]=make_record(1<<4,'○');rows[1]=make_record(1<<5,'△')
        packet=self.client.packet
        def fail(command,*args):
            if command==0x18 and args[0]==1:raise OSError('second row lost')
            return packet(command,*args)
        with patch.object(self.client,'packet',side_effect=fail):
            with self.assertRaises(OSError):temp.saved(self.client,self.path,current,rows,0xfffffffc,False,self.tmp.name)
        return rows,self.client.read()
    def test_partial_save_retries_same_intent(self):
        rows,partial=self.partial()
        result=temp.retry_saved(self.client,self.path,self.tmp.name)
        self.assertEqual(result.rows,tuple(rows));self.assertFalse(temp.pending())
    def test_partial_external_edit_still_blocked(self):
        rows,partial=self.partial();self.device.rows[2]=make_record(1<<6,'L1')
        current=self.client.read();before=len(self.device.writes())
        with self.assertRaisesRegex(RuntimeError,'범위 밖'):temp.saved(self.client,self.path,current,rows,0xfffffffc,False,self.tmp.name)
        self.assertEqual(len(self.device.writes()),before);self.assertTrue(temp.pending())
    def test_committed_cleanup_retry_does_not_flash_again(self):
        current=self.apply(self.client.read(),'×');file=temp.path_for(self.path);real=Path.unlink
        def fail(p,*a,**kw):
            if p==file:raise OSError('locked')
            return real(p,*a,**kw)
        with patch.object(Path,'unlink',fail):
            with self.assertRaises(OSError):temp.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        n=sum(p[2]==0x19 for p in self.device.sent)
        temp.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        self.assertEqual(sum(p[2]==0x19 for p in self.device.sent),n)
    def switch(self,activate):
        self.device.open_path=Mock();self.device.close=Mock()
        with patch('hid.device',return_value=self.device),patch('remapping.MacroClient',return_value=self.client),patch('studio_slots.StudioClient.activate',side_effect=activate) as call:
            return run_device(self.path,2),call
    def test_profile_switch_restores_first(self):
        original=self.client.read();self.apply(original,'×')
        def activate(index):
            self.assertEqual(self.client.read(),original);self.assertFalse(temp.pending());return 'new profile'
        result,call=self.switch(activate);self.assertEqual(result,'new profile');call.assert_called_once_with(2)
    def test_failed_restore_blocks_profile_switch(self):
        self.apply(self.client.read(),'×');self.device.rows[0]=make_record(1<<4,'L1');activate=Mock()
        with self.assertRaises(RuntimeError):self.switch(activate)
        activate.assert_not_called();self.assertTrue(temp.pending())

if __name__=='__main__':unittest.main()
