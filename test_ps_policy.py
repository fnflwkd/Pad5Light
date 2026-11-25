import copy,json,unittest
from unittest.mock import Mock,patch
from dataclasses import replace
from remapping import make_record,Snapshot,EMPTY
from common_remap import CommonRemap
from device_settings import save_current
from remap_state import has_pending_edits
import test_device_settings as device_fixture
import test_remapping as ui_fixture

class PolicyTests(unittest.TestCase):
    setUp=device_fixture.DeviceSettingsTests.setUp
    def original(self,ps):
        self.d.live['fields'][0x0e]=bytes([ps])+bytes(7);return self.c.read()
    def test_enable_disables_ps_rows_before_shortcut(self):
        original=self.original(0);rows=list(original.rows);rows[0]=make_record(1<<16,'Keyboard','A')
        result=self.c.apply(original,rows,0xfffffffe,False,self.temp.name,ps_enabled=True)
        self.assertEqual(result.rows[0],rows[0]);self.assertEqual(result.disabled,0xffffffff);self.assertEqual(result.ps_shortcut,1)
        # Existing active PS row is disabled before turning the shortcut on.
        self.d.disabled=0xfffffffe;self.d.live['fields'][0x6c]=(0xfffffffe).to_bytes(4,'little')+bytes(4);self.d.ps=0;self.d.live['fields'][0x0e]=bytes(8)
        original=self.c.read();self.d.sent.clear()
        self.c.apply(original,original.rows,original.disabled,False,self.temp.name,ps_enabled=True)
        controls=[p[3] for p in self.d.sent if p[2]==1];self.assertEqual(controls,[0x6c,0x0e])
    def test_disable_before_enabling_ps_mapping(self):
        original=self.original(1);rows=list(original.rows);rows[0]=make_record(1<<16,'Keyboard','A');self.d.sent.clear()
        result=self.c.apply(original,rows,0xfffffffe,False,self.temp.name,ps_enabled=False)
        controls=[p[3] for p in self.d.sent if p[2]==1];self.assertEqual(controls,[0x0e,0x6c]);self.assertEqual(result.ps_shortcut,0)
    def test_off_does_not_reenable_disabled_definitions(self):
        original=self.original(1)
        result=self.c.apply(original,original.rows,original.disabled,False,self.temp.name,ps_enabled=False)
        self.assertEqual(result.disabled,original.disabled);self.assertEqual(result.ps_shortcut,0)
    def test_current_profile_save_preserves_applied_choice(self):
        original=self.original(0);applied=self.c.apply(original,original.rows,original.disabled,False,self.temp.name,ps_enabled=True)
        saved=save_current(self.c,applied.profile,self.temp.name)
        self.assertEqual(self.d.profiles[0]['fields'][0x0e][0],1);self.assertFalse(saved['profile']['edited'])
    def test_common_save_enables_shortcut_and_disables_ps_rows_all_slots(self):
        # Fixture has clean stored profiles; retain PS definitions but disable them everywhere.
        self.d.live=copy.deepcopy(self.d.profiles[0]);self.d.ps=self.d.live['fields'][0x0e][0]
        original=self.c.read();rows=list(original.rows);rows[0]=make_record(1<<16,'Keyboard','A')
        result,count=CommonRemap(self.c).apply(original,rows,0xfffffffe,False,self.temp.name,ps_enabled=True)
        self.assertEqual(count,3);self.assertEqual(result.ps_shortcut,1)
        for profile in self.d.profiles.values():
            self.assertEqual(profile['fields'][0x0e][0],1);self.assertEqual(int.from_bytes(profile['fields'][0x6c][:4],'little')&1,1)

class FailureOrderTests(unittest.TestCase):
    def test_mask_failure_prevents_shortcut_enable(self):
        from ps_policy import write_policy
        c=Mock();c.field.return_value=bytes(64)
        with self.assertRaises(RuntimeError):write_policy(c,lambda:None,0,1,0,1)
        c.studio.control_packet.assert_called_once_with(1,0x6c,(1).to_bytes(4,'little'))
    def test_shortcut_failure_prevents_remap_enable(self):
        from ps_policy import write_policy
        c=Mock();c.field.return_value=bytes(4)+b'\x01'+bytes(59)
        with self.assertRaises(RuntimeError):write_policy(c,lambda:None,1,0,1,0)
        c.studio.control_packet.assert_called_once_with(1,0x0e,b'\x00')

class UITests(unittest.TestCase):
    setUp=ui_fixture.RemapUITests.setUp
    def tearDown(self):
        import gc
        for timer in self.root.tk.call('after','info'):self.root.after_cancel(timer)
        gc.collect()
    def test_default_off_toggle_keeps_definitions_and_does_not_auto_reenable(self):
        p=self.panel;self.assertFalse(p.ps_enabled.get());self.assertEqual(p.ps_check.cget('text'),'Studio PS 단축키 사용')
        row=make_record(1<<16,'Keyboard','A');p.rows[0]=row;p.disabled=0xfffffffe
        with patch('remap_ui.device_operation') as io:
            p.ps_enabled.set(True);p.ps_changed();self.assertTrue(p.disabled&1);self.assertEqual(p.rows[0],row)
            p.ps_enabled.set(False);p.ps_changed();self.assertTrue(p.disabled&1);io.assert_not_called()
    def test_ps_edit_blocked_other_buttons_available(self):
        p=self.panel;p.ps_enabled.set(True);p.choose_button(16);p.update_availability(True)
        self.assertEqual(str(p.output.cget('state')),'disabled');before=list(p.rows);self.assertFalse(p.edit());self.assertEqual(p.rows,before)
        p.choose_button(5);p.update_availability(True);self.assertEqual(str(p.output.cget('state')),'readonly')
    def test_read_state_and_dirty_tracking(self):
        p=self.panel;self.app.studio_window.sync_remap_profile=Mock()
        result=Snapshot('1.42.0',{'index':0,'name':'test'},0xffffffff,1,(EMPTY,)*32)
        p.results.put((result,None));p.poll();self.assertTrue(p.ps_enabled.get());self.assertFalse(has_pending_edits(p))
        p.ps_enabled.set(False);self.assertTrue(has_pending_edits(p));p.revert();self.assertTrue(p.ps_enabled.get())

if __name__=='__main__':unittest.main()
