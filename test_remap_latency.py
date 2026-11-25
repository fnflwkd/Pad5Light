import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from dataclasses import replace
from types import SimpleNamespace
from studio_slots import response_waits
from remapping import MacroClient,make_record,EMPTY
import test_remapping as fixture
import test_temporary_remap as temporary_fixture

class ProtocolTests(unittest.TestCase):
    setUp=fixture.MacroTests.setUp
    def test_early_probe_preserves_timeout_budget(self):
        for n in (10,30):
            self.assertAlmostEqual(sum(response_waits(n,True)),n*.06)
            self.assertEqual(response_waits(n,True)[:2],(.01,.05))
            self.assertEqual(response_waits(n),(.06,)*n)
    def test_busy_read_falls_back_without_resending(self):
        delays=[];self.client.studio.sleep=delays.append
        actual=self.device.get_feature_report;calls=[]
        def reply(*args):
            calls.append(1)
            if len(calls)==1:return bytes([0x84,0x66,0x17,0xfe,0])+bytes(59)
            return actual(*args)
        self.device.get_feature_report=reply
        self.assertEqual(self.client.packet(0x17,0),EMPTY)
        self.assertEqual(delays,[.01,.05]);self.assertEqual(len(self.device.sent),1)
    def test_wrong_echo_waits_full_budget_and_never_retries_command(self):
        delays=[];self.client.studio.sleep=delays.append
        self.device.get_feature_report=lambda *args:bytes([0x84,0x66,0x17,0,31])+bytes(59)
        with self.assertRaises(TimeoutError):self.client.packet(0x17,0)
        self.assertAlmostEqual(sum(delays),.6);self.assertEqual(len(self.device.sent),1)
    def test_writes_keep_original_wait(self):
        delays=[];self.client.studio.sleep=delays.append;self.client.packet(0x18,0,EMPTY);self.client.packet(0x19)
        self.assertEqual(delays,[.06,.06])
    def test_live_metadata_is_accepted_but_external_changes_are_not(self):
        original=self.client.read();edited=replace(original,profile=dict(original.profile,edited=True))
        rows=list(original.rows);rows[0]=make_record(1,'×')
        with patch.object(self.client,'read',return_value=edited):
            self.assertEqual(self.client.apply(original,original.rows,original.disabled,False,self.tmp.name,allow_edited=True),edited)
        for changed in (replace(edited,disabled=0),replace(edited,ps_shortcut=0),replace(edited,rows=(rows[0],)+edited.rows[1:]),replace(edited,firmware='other'),replace(edited,profile=dict(edited.profile,index=2))):
            self.device.sent.clear()
            with patch.object(self.client,'read',return_value=changed):
                with self.assertRaises(RuntimeError):self.client.apply(original,rows,0xfffffffe,False,self.tmp.name,allow_edited=True)
            self.assertEqual(self.device.writes(),[])
    def test_final_full_read_detects_unrelated_row_corruption(self):
        original=self.client.read();rows=list(original.rows);rows[0]=make_record(1,'×');send=self.device.send_feature_report
        def corrupt(p):
            result=send(p)
            if p[2]==0x18:self.device.rows[31]=make_record(2,'○')
            return result
        self.device.send_feature_report=corrupt
        with self.assertRaisesRegex(RuntimeError,'적용 후 검증'):self.client.apply(original,rows,0xfffffffe,False,self.tmp.name,persist=False)

class TemporaryFastTests(unittest.TestCase):
    setUp=temporary_fixture.TemporaryTests.setUp
    apply=temporary_fixture.TemporaryTests.apply
    def test_repeated_temp_has_one_durable_snapshot_and_no_history_copies(self):
        import temporary_remap as t
        original=self.client.read();current=original
        for n in range(20):current=self.apply(current,'×' if n%2 else '○')
        self.assertEqual(len(list(self.root.glob('*.json'))),1)
        self.assertEqual(list(Path(self.tmp.name).glob('macros-*.json')),[])
        self.assertTrue(t.same(t.unpack(t.load(self.path)['original']),original))
        self.assertEqual(t.restore(self.client,self.path),original)
        self.assertEqual(list((self.root/'backups').glob('*.json')),[])
        self.assertEqual(sum(p[2]==0x19 for p in self.device.sent),0)
    def test_failed_journal_prevents_any_write(self):
        original=self.client.read();self.device.sent.clear()
        with patch('temporary_remap.atomic_json',side_effect=OSError('full disk')):
            with self.assertRaises(OSError):self.apply(original,'×')
        self.assertEqual(self.device.writes(),[])
    def test_live_apply_uses_two_full_reads_not_three(self):
        from remap_connection import apply_connected
        original=self.client.read();rows=list(original.rows);rows[0]=make_record(1,'×');self.device.sent.clear()
        with patch('remap_connection.device_operation',side_effect=lambda p,fn,v:fn(self.client)):
            result=apply_connected(self.path,original,rows,0xfffffffe,False,self.tmp.name,live=True,temporary=True)
        self.assertEqual(result.snapshot.rows,tuple(rows))
        self.assertEqual(sum(p[2]==0x17 for p in self.device.sent),65) # 32 pre + one row + 32 final

class LoggingTests(unittest.TestCase):
    def test_rotation_and_failed_logging_do_not_break_work(self):
        import remap_diagnostics as d
        with tempfile.TemporaryDirectory() as root,patch.object(d,'folder',return_value=Path(root)),patch.object(d,'LIMIT',128):
            for _ in range(30):d.log('x'*150)
            self.assertEqual(len(list(Path(root).glob('remap.log*'))),3)
            self.assertLess(sum(p.stat().st_size for p in Path(root).glob('remap.log*')),1200)
            with patch.object(d,'folder',side_effect=OSError('full disk')):
                self.assertEqual(d.timed('test')(lambda:42)(),42)

class UITests(unittest.TestCase):
    setUp=fixture.RemapUITests.setUp
    def test_recovery_is_separate_and_reopen_safe(self):
        p=self.panel;self.assertIsNone(p.restore_temporary_button)
        p.remap_troubleshoot();win=p.dialogs['remap_troubleshoot']
        self.assertEqual(p.restore_temporary_button.winfo_toplevel(),win)
        self.assertEqual(p.retry_save_button.winfo_toplevel(),win)
        p.busy=True;p.update_availability(True)
        self.assertEqual(str(p.retry_save_button.cget('state')),'disabled')
        win.destroy();p.update_availability(True);p.busy=False;p.remap_troubleshoot()
        self.assertTrue(p.retry_save_button.winfo_exists())
    def test_device_diagnostic_text_is_bounded(self):
        import tkinter as tk
        from device_settings_ui import DeviceSettingsWindow
        text=tk.Text(self.root);obj=SimpleNamespace(win=self.root,text=text,active=False)
        for i in range(900):DeviceSettingsWindow.log(obj,str(i))
        self.assertLessEqual(int(text.index('end-1c').split('.')[0]),400)
        self.assertIn('899',text.get('1.0','end'))
        text.destroy()

if __name__=='__main__':unittest.main()
