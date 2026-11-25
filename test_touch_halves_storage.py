import unittest
import test_remapping as protocol
import test_xbox_source_remap as source
import test_input_preview as preview
from remapping import make_record
from test_touch_halves import report


class SaveTests(unittest.TestCase):
    setUp=protocol.MacroTests.setUp
    def test_both_halves_write_readback_preserve_legacy(self):
        self.device.rows[2]=make_record(1<<17,'Keyboard','C')
        original=self.client.read();rows=list(original.rows)
        rows[0]=make_record(1<<23,'Keyboard','A')
        rows[1]=make_record(1<<24,'Keyboard','B')
        saved=self.client.apply(original,rows,0xfffffff8,False,self.tmp.name)
        self.assertEqual(saved.rows,tuple(rows));self.assertEqual(saved.disabled,0xfffffff8)
        self.assertEqual([p[3] for p in self.device.writes() if p[2]==0x18],[0,1])
        self.assertEqual(sum(p[2]==0x19 for p in self.device.writes()),1)


class RestoreTests(unittest.TestCase):
    setUp=source.LeaseTests.setUp
    snapshot=source.SourceTests.snapshot
    def test_halves_restore_original_enable_mask(self):
        original=self.snapshot([make_record(1<<23,'×'),make_record(1<<24,'○')])
        self.current=original;plan=self.session.begin()
        self.assertEqual(plan.clicks,{32:0,33:1})
        self.assertEqual(self.current.disabled,0xffffffff)
        self.session.close();self.assertEqual(self.current,original)
        self.assertTrue(all(cmd==1 and field==0x6c for cmd,field,value in self.writes))


class PreviewTests(unittest.TestCase):
    setUp=preview.PreviewTests.setUp
    run_monitor=preview.PreviewTests.run_monitor
    def test_observed_halves_and_release_without_device_writes(self):
        import threading
        seen=threading.Event()
        data=[report(300,True),report(0,False,False),report(1500,True),report(0,False,False),[]]
        def read(n):
            if data:return data.pop(0)
            seen.set();return []
        monitor,device=self.run_monitor(read);self.assertTrue(seen.wait(1));monitor.stop()
        names=[name for _,name in monitor.events]
        self.assertIn('터치패드 좌측 클릭',names);self.assertIn('터치패드 우측 클릭',names)
        self.assertEqual(monitor.state[0],0);device.send_feature_report.assert_not_called()


if __name__=='__main__':unittest.main()
