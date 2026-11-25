import unittest,time
from unittest.mock import patch,Mock
import test_remapping as ui
import test_temporary_remap as temp_fixture
import temporary_remap as temp
from remapping import make_record

class CaptureTests(unittest.TestCase):
    setUp=ui.RemapUITests.setUp
    def controls(self,initial_mask=0):
        p=self.panel;p.choose_button(4)
        self.app.closing=False;p.capture_pad_combo();win=p.dialogs['pad_combo']
        def all_widgets(w):
            for child in w.winfo_children():
                yield child;yield from all_widgets(child)
        buttons={w.cget('text'):w for w in all_widgets(win) if w.winfo_class()=='TButton'}
        def start():
            p.preview_timer=self.root.after(100000,lambda:None)
            p.preview.state=(initial_mask,'ready');p.preview.last_received=time.monotonic()
        with patch.object(p,'toggle_preview',side_effect=start):buttons['입력 받기 / 다시 받기'].invoke()
        return p,buttons,win
    def test_fast_events_record_and_callback_removed(self):
        p,b,w=self.controls()
        p.pad_combo_capture_event('✕',time.monotonic());p.pad_combo_capture_event('○',time.monotonic())
        b['조합 선택 완료'].invoke()
        self.assertFalse(w.winfo_exists());self.assertIsNone(p.pad_combo_capture_event)
        self.assertIn('× + ○',p.button_display(4))
    def test_stop_blocks_old_collection(self):
        p,b,w=self.controls();p.pad_combo_capture_event('✕',time.monotonic());p.pad_combo_capture_event('○',time.monotonic())
        previous=list(p.rows);p.stop_preview();b['조합 선택 완료'].invoke()
        self.assertTrue(w.winfo_exists());self.assertEqual(p.rows,previous);b['취소'].invoke()
    def test_old_event_before_arming_is_ignored(self):
        p,b,w=self.controls();p.pad_combo_capture_event('✕',0);p.pad_combo_capture_event('○',0)
        b['조합 선택 완료'].invoke();self.assertTrue(w.winfo_exists());b['취소'].invoke()

class SaveTests(unittest.TestCase):
    setUp=temp_fixture.TemporaryTests.setUp
    def test_normal_save_failure_has_retry_record(self):
        current=self.client.read();rows=list(current.rows);rows[0]=make_record(1<<4,'×');packet=self.client.packet
        def fail(command,*args):
            if command==0x19:raise OSError('lost')
            return packet(command,*args)
        with patch.object(self.client,'packet',side_effect=fail):
            with self.assertRaises(OSError):temp.saved(self.client,self.path,current,rows,0xfffffffe,False,self.tmp.name)
        self.assertEqual(temp.load(self.path)['phase'],'saving')
        result=temp.retry_saved(self.client,self.path,self.tmp.name)
        self.assertEqual(result.rows,tuple(rows));self.assertFalse(temp.pending())

if __name__=='__main__':unittest.main()
