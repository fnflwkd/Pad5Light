import unittest,time
from unittest.mock import patch,Mock
import test_remap_full_audit as capture_fixture
import test_temporary_remap as temp_fixture
import temporary_remap as temp
from remapping import make_record

class CaptureReconnectTests(unittest.TestCase):
    setUp=capture_fixture.CaptureTests.setUp
    controls=capture_fixture.CaptureTests.controls
    def test_disconnect_before_first_neutral_stops_capture(self):
        p,b,w=self.controls(initial_mask=1);p.stop_preview();time.sleep(.04);self.root.update()
        self.assertIsNone(p.pad_combo_capture_event);self.assertTrue(w.winfo_exists());b['취소'].invoke()
    def test_first_neutral_wait_has_deadline(self):
        p,b,w=self.controls(initial_mask=1);future=time.monotonic()+20;time.sleep(.04)
        with patch('remap_ui.time.monotonic',return_value=future):self.root.update()
        self.assertIsNone(p.pad_combo_capture_event);b['취소'].invoke()
    def test_restarted_reader_cannot_use_previous_collection(self):
        p,b,w=self.controls();p.pad_combo_capture_event('×',time.monotonic());p.pad_combo_capture_event('○',time.monotonic())
        before=list(p.rows);p.preview.thread=Mock();p.preview.thread.is_alive.return_value=True
        b['조합 선택 완료'].invoke();self.assertEqual(p.rows,before);b['취소'].invoke()

class RestoreReconnectTests(unittest.TestCase):
    setUp=temp_fixture.TemporaryTests.setUp
    def partial_restore(self):
        original=self.client.read();rows=list(original.rows);rows[0]=make_record(1<<4,'×');rows[1]=make_record(1<<5,'○')
        temp.temporary(self.client,self.path,original,rows,0xfffffffc,self.tmp.name)
        packet=self.client.packet
        def fail(command,*a):
            if command==0x18 and a[0]==1:raise OSError('USB lost during restore')
            return packet(command,*a)
        with patch.object(self.client,'packet',side_effect=fail):
            with self.assertRaises(OSError):temp.restore(self.client,self.path)
        self.assertEqual(temp.load(self.path)['phase'],'restoring');return original
    def test_partial_restore_resumes_after_process_restart(self):
        original=self.partial_restore();temp.release(self.path)
        self.assertEqual(temp.restore(self.client,self.path),original);self.assertFalse(temp.pending())
        self.assertFalse(any(p[2]==0x19 for p in self.device.sent))
    def test_external_change_during_restore_remains_blocked(self):
        self.partial_restore();self.device.rows[2]=make_record(1<<6,'L1');before=len(self.device.writes())
        with self.assertRaises(RuntimeError):temp.restore(self.client,self.path)
        self.assertEqual(len(self.device.writes()),before);self.assertTrue(temp.pending())
    def test_incomplete_restore_blocks_new_save(self):
        self.partial_restore();current=self.client.read()
        with self.assertRaisesRegex(RuntimeError,'이전 복원'):temp.saved(self.client,self.path,current,current.rows,current.disabled,False,self.tmp.name)

if __name__=='__main__':unittest.main()
