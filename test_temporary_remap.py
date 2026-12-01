import unittest,tempfile
from pathlib import Path
from unittest.mock import patch,Mock
import test_remapping as fixture
import temporary_remap as temp
from remapping import make_record

class TemporaryTests(unittest.TestCase):
    def setUp(self):
        fixture.MacroTests.setUp(self)
        self.path=b'unit-temporary';self.root=Path(self.tmp.name)/'journal'
        p=patch('temporary_remap.folder',return_value=self.root);p.start();self.addCleanup(p.stop)
        self.addCleanup(lambda:temp.release(self.path))
    def apply(self,original,output):
        rows=list(original.rows);rows[0]=make_record(1<<4,output)
        return temp.temporary(self.client,self.path,original,rows,0xfffffffe,self.tmp.name)
    def test_repeated_temporary_restore_without_flash(self):
        original=self.client.read();first=self.apply(original,'×');second=self.apply(first,'○')
        self.assertTrue(temp.pending());self.assertTrue(temp.owned_pending())
        restored=temp.restore(self.client,self.path);self.assertEqual(restored,original)
        self.assertFalse(temp.pending());self.assertFalse(any(p[2]==0x19 for p in self.device.sent))
    def test_save_unchanged_temporary_commits_once(self):
        current=self.apply(self.client.read(),'×')
        result=temp.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)
        self.assertEqual(result,current);self.assertFalse(temp.pending())
        self.assertEqual(sum(p[2]==0x19 for p in self.device.sent),1)
    def test_external_edit_preserved_with_journal(self):
        self.apply(self.client.read(),'×');self.device.rows[0]=make_record(1<<4,'△')
        before=list(self.device.rows)
        with self.assertRaisesRegex(RuntimeError,'자동 덮어쓰기'):temp.restore(self.client,self.path)
        self.assertEqual(self.device.rows,before);self.assertTrue(temp.pending())
    def test_new_process_recovers_existing_journal(self):
        original=self.client.read();self.apply(original,'×');temp.release(self.path)
        self.assertEqual(temp.restore(self.client,self.path),original)
    def test_rejected_apply_verified_unchanged_clears_record_without_flash(self):
        original=self.client.read();self.device.bad_write=True
        with self.assertRaises(RuntimeError):self.apply(original,'×')
        self.assertFalse(temp.pending());self.device.bad_write=False
        self.assertEqual(temp.restore(self.client,self.path),original)

    def test_failed_rollback_is_recoverable_by_background_read_or_shutdown(self):
        original=self.client.read()
        with patch.object(self.client,'apply',side_effect=OSError('disconnected')),patch.object(self.client,'read',side_effect=OSError('still absent')):
            with self.assertRaisesRegex(RuntimeError,'복구 기록 보존'):self.apply(original,'×')
        self.assertTrue(temp.previous_pending(self.path))
        self.assertTrue(temp.owned_pending())
        with patch.object(temp,'device_operation',side_effect=lambda path,fn:fn(self.client)):
            self.assertEqual(temp.recover_previous([self.path]),[])
        self.assertEqual(self.client.read(),original)
        self.assertFalse(temp.owned_pending());self.assertFalse(temp.previous_pending(self.path))

if __name__=='__main__':unittest.main()
