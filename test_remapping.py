import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from remapping import *

class FakeDevice:
    def __init__(self):
        self.rows=[EMPTY]*32;self.disabled=0xffffffff;self.ps=1
        self.reply=b'';self.sent=[];self.bad_write=False
    def send_feature_report(self,p):
        self.sent.append(p);cmd=p[2];r=bytearray(64);r[:3]=bytes([0x84,0x66,cmd])
        if cmd==0x17:r[4]=p[3];r[5:40]=self.rows[p[3]]
        elif cmd==0x18:
            r[4]=p[3]
            if not self.bad_write:self.rows[p[3]]=p[4:39]
        elif cmd in (1,4):
            r[0]=0x81
            if cmd==4:
                r[3]=p[3];r[4:8]=(self.disabled if p[3]==0x6c else self.ps).to_bytes(4,'little')
            elif p[3]==0x6c:self.disabled=int.from_bytes(p[4:8],'little')
            elif p[3]==0x0e:self.ps=p[4]
        elif cmd==5:r[0]=0x81;r[3:9]=b'1.42.0'
        elif cmd==0x67:r[0]=0x81;r[4]=0;r[6:10]=b'Test'
        self.reply=bytes(r);return 64
    def get_feature_report(self,*args):return self.reply
    def writes(self):return [p for p in self.sent if p[2] in (1,0x18,0x19)]

class MacroTests(unittest.TestCase):
    def setUp(self):
        self.device=FakeDevice();self.client=MacroClient(self.device,sleep=lambda _:None)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    def test_input_ps_mute_and_hid_keys(self):
        r=make_record((1<<16)|(1<<18),'Keyboard','CTRL+SHIFT+A')
        self.assertEqual(r[:4],b'\0\0\x05\0');self.assertEqual(r[7:11],bytes([224,225,4,0]))
        self.assertEqual(describe(r),('PS+Mute','CTRL+SHIFT+A'));self.assertEqual(len(r),35)
    def test_invalid_combinations(self):
        for text in ('','CTRL+A+A','CTRL+SHIFT+ALT+WIN+A','INVALID'):
            with self.assertRaises(ValueError):parse_keys(text)
        for output in ('PS','Mute'):
            with self.assertRaises(ValueError):make_record(1,output)
        with self.assertRaises(ValueError):make_record(1,'×',hold=False,replace=True)
    def test_read_has_no_setting_writes(self):
        s=self.client.read();self.assertEqual(s.rows,(EMPTY,)*32);self.assertEqual(self.device.writes(),[])
    def test_no_change_has_no_writes_or_backup(self):
        s=self.client.read();self.client.apply(s,s.rows,s.disabled,False,self.tmp.name)
        self.assertEqual(self.device.writes(),[]);self.assertEqual(list(Path(self.tmp.name).iterdir()),[])
    def test_single_changed_row_commit_and_preserve_opaque(self):
        opaque=bytearray(35);opaque[4]=7;opaque[12]=45;self.device.rows[3]=bytes(opaque)
        s=self.client.read();rows=list(s.rows);rows[31]=make_record(1<<18,'Keyboard','ALT+F4')
        result=self.client.apply(s,rows,0x7fffffff,False,self.tmp.name)
        self.assertEqual(result.rows[3],bytes(opaque));self.assertEqual(result.disabled,0x7fffffff)
        writes=self.device.writes();self.assertEqual([p[2] for p in writes],[0x18,0x19,1])
        self.assertEqual(writes[0][3],31);self.assertEqual(writes[-1][3],0x6c)
        self.assertEqual(len(list(Path(self.tmp.name).glob('*.json'))),1)
    def test_external_change_blocks_write(self):
        s=self.client.read();self.device.disabled=0;rows=list(s.rows);rows[0]=make_record(1,'×')
        with self.assertRaises(RuntimeError):self.client.apply(s,rows,0xfffffffe,False,self.tmp.name)
        self.assertEqual(self.device.writes(),[])
    def test_ps_requires_explicit_shortcut_change(self):
        s=self.client.read();rows=list(s.rows);rows[0]=make_record(1<<16,'×')
        with self.assertRaises(ValueError):self.client.apply(s,rows,0xfffffffe,False,self.tmp.name)
        self.assertEqual(self.device.writes(),[])
        self.assertEqual(self.client.apply(s,rows,0xfffffffe,True,self.tmp.name).ps_shortcut,0)
    def test_failed_ram_verification_does_not_commit(self):
        s=self.client.read();rows=list(s.rows);rows[0]=make_record(1,'×');self.device.bad_write=True
        with self.assertRaises(RuntimeError):self.client.apply(s,rows,s.disabled,False,self.tmp.name)
        self.assertEqual([p[2] for p in self.device.writes()],[0x18])
    def test_cancellation_sends_nothing(self):
        self.client.valid=lambda:False
        with self.assertRaises(RuntimeError):self.client.read()
        self.assertEqual(self.device.sent,[])
    def test_wrong_response_and_short_response_rejected(self):
        self.device.get_feature_report=Mock(return_value=b'\x84\x66\x18\x00\x00'+bytes(59))
        with self.assertRaises(TimeoutError):self.client.packet(0x17,0)
        self.device.get_feature_report=Mock(return_value=b'\x84\x66\x17\x00\x00')
        with self.assertRaises(RuntimeError):self.client.packet(0x17,0)
    def test_opaque_edit_blocked(self):
        s=self.client.read();rows=list(s.rows);r=bytearray(EMPTY);r[4]=2;rows[0]=bytes(r)
        with self.assertRaises(ValueError):self.client.apply(s,rows,s.disabled,False,self.tmp.name)
        self.assertEqual(self.device.writes(),[])
    def test_duplicate_active_trigger_blocked(self):
        s=self.client.read();rows=list(s.rows);rows[0]=make_record(1,'×');rows[1]=make_record(1,'○')
        with self.assertRaises(ValueError):self.client.apply(s,rows,0xfffffffc,False,self.tmp.name)
        self.assertEqual(self.device.writes(),[])

class RemapUITests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from types import SimpleNamespace
        from remap_ui import RemapPanel
        self.root=tk.Tk();self.root.withdraw()
        def cleanup_tk():
            import gc
            self.root.destroy()
            self.panel=None;self.app=None;self.root=None
            gc.collect()  # Tk objects must be finalized on the test/main thread.
        self.addCleanup(cleanup_tk)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.app=SimpleNamespace(root=self.root,closing=False,engine=None,
            store=SimpleNamespace(path=Path(self.tmp.name)/'presets.json'),
            studio_window=SimpleNamespace(busy=False,paths=[b'a'],device=Mock(current=lambda:0),cancel_pending=Mock()))
        self.panel=RemapPanel(self.app,self.root)
        self.panel.snapshot=Snapshot('1.42.0',{},0xffffffff,0,(EMPTY,)*32);self.panel.path=b'a'
    def test_local_edit_does_not_call_device(self):
        from unittest.mock import patch
        p=self.panel
        with patch('remap_ui.device_operation') as io:
            p.table.selection_set('0');p.inputs[18].set(True);p.output.set('Keyboard');p.keys.set('CTRL+A')
            p.edit();self.assertNotEqual(p.rows[0],EMPTY);io.assert_not_called()
            p.revert();self.assertEqual(p.rows[0],EMPTY)
    def test_target_change_blocks_local_edit(self):
        p=self.panel;self.app.studio_window.paths=[b'b'];p.inputs[5].set(True);p.output.set('×');p.edit()
        self.assertEqual(p.rows[0],EMPTY);self.assertIn('바뀌',p.status.get())
    def test_busy_read_preserves_snapshot_target(self):
        self.app.engine=object();self.app.studio_window.paths=[b'b'];self.panel.read()
        self.assertEqual(self.panel.path,b'a');self.assertFalse(self.panel.busy)
    def test_no_idle_timer_or_worker(self):
        self.assertFalse(self.panel.busy);self.assertEqual(self.root.tk.call('after','info'),'')
    def test_pad_selection_reopens_mapping_in_same_row(self):
        p=self.panel;p.choose_button(16);p.output.set('Keyboard');p.keys.set('CTRL+A');p.edit()
        row=p.index();p.choose_button(5);p.choose_button(16)
        self.assertEqual(p.index(),row);self.assertEqual(p.keys.get(),'CTRL+A')
        self.assertEqual(sum(v.get() for v in p.inputs),1);self.assertTrue(p.inputs[16].get())
    def test_preset_roundtrip_has_no_hid_calls(self):
        from unittest.mock import patch
        p=self.panel;p.choose_button(18);p.output.set('Keyboard');p.keys.set('ALT+F4');p.edit()
        expected=list(p.rows)
        with patch('remap_ui.device_operation') as io,patch('remap_ui.messagebox.askyesno',return_value=True):
            p.choose_preset(3);p.preset_name.set('게임 설정');p.save_preset();p.clear();p.load_preset()
            self.assertEqual(p.rows,expected);io.assert_not_called()
    def test_preset_cannot_replace_opaque_device_row(self):
        p=self.panel;p.save_preset()
        raw=bytearray(35);raw[4]=9
        p.snapshot=Snapshot('1.42.0',{},0xffffffff,0,(bytes(raw),)+(EMPTY,)*31)
        p.rows=list(p.snapshot.rows);p.load_preset()
        self.assertEqual(p.rows[0],bytes(raw));self.assertIn('차단',p.status.get())
    def test_reset_all_preserves_presets_and_opaque_data_without_io(self):
        from unittest.mock import patch
        p=self.panel;p.choose_button(5);p.output.set('Keyboard');p.keys.set('A');p.edit();p.save_preset()
        before=p.preset_store.path.read_bytes();raw=bytearray(35);raw[4]=9;p.rows[31]=bytes(raw)
        p.snapshot=Snapshot('1.42.0',{},0xffffffff,0,(EMPTY,)*31+(bytes(raw),))
        p.disabled=0;p.ps_enabled.set(True)
        with patch('remap_ui.messagebox.askyesno',return_value=True),patch('remap_ui.device_operation') as io:
            p.reset_all();io.assert_not_called()
        self.assertEqual(p.rows[:31],[EMPTY]*31);self.assertEqual(p.rows[31],bytes(raw))
        self.assertEqual(p.disabled,0xffffffff);self.assertFalse(p.ps_enabled.get())
        self.assertEqual(p.preset_store.path.read_bytes(),before)
    def test_reset_cancel_leaves_editor_unchanged(self):
        from unittest.mock import patch
        p=self.panel;p.choose_button(5);p.output.set('Keyboard');p.keys.set('A');p.edit()
        before=list(p.rows);mask=p.disabled
        with patch('remap_ui.messagebox.askyesno',return_value=False):p.reset_all()
        self.assertEqual(p.rows,before);self.assertEqual(p.disabled,mask)
    def test_illustration_button_centers_select_correct_input(self):
        from types import SimpleNamespace
        p=self.panel;p.draw_pad()
        for i,(x,y,rx,ry) in enumerate(p.hit_regions):
            if rx<0:continue  # Reserved firmware bits have no selectable region.
            self.assertEqual(p.pad_hit(SimpleNamespace(x=x,y=y)),i)
            p.pad_click(SimpleNamespace(x=x,y=y));self.assertTrue(p.inputs[i].get())
    def test_new_edits_always_hold_and_enable(self):
        p=self.panel;p.hold.set(False);p.replace.set(True);p.mode_changed()
        self.assertTrue(p.hold.get());self.assertEqual(str(p.keep_original['state']),'normal')
        p.choose_button(18);p.output.set('Keyboard');p.keys.set('Q');p.enabled.set(False);p.edit()
        self.assertEqual(p.rows[p.index()][5],6);self.assertFalse(p.disabled&(1<<p.index()))
        self.assertEqual(p.button_label(18),'Q')
    def test_swipe_editor_and_button_switch_preserve_each_other(self):
        p=self.panel;p.choose_trigger(0,0x8b);p.keys.set('NUMENTER');p.edit()
        self.assertEqual(p.rows[0],make_swipe(3,False,True,'Keyboard','NUMENTER'))
        p.choose_button(18);p.output.set('Keyboard');p.keys.set('Q');p.edit()
        self.assertEqual(p.rows[1],make_record(1<<18,'Keyboard','Q'))
        p.choose_trigger(0,0x8b);self.assertEqual(p.index(),0)
        self.assertEqual(p.keys.get(),'NUMENTER')
    def test_once_macro_and_held_are_distinct(self):
        p=self.panel;p.choose_button(5);p.output.set('Keyboard');p.keys.set('CTRL+Q')
        p.action_mode.set('키를 순서대로 한 번 입력');p.edit()
        self.assertEqual(p.rows[p.index()][5],0)
        p.action_mode.set('기본 키 지정');p.replace.set(True);p.edit()
        self.assertEqual(p.rows[p.index()][5],6)
    def test_unavailable_controls_and_read_values(self):
        p=self.panel;p.snapshot=None;p.update_availability(force=True)
        self.assertEqual(str(p.output['state']),'disabled');self.assertEqual(str(p.apply_button['state']),'disabled')
        p.snapshot=Snapshot('1.42.0',{},0xfffffffe,0,(make_record(1<<18,'Keyboard','Q'),)+(EMPTY,)*31)
        p.rows=list(p.snapshot.rows);p.disabled=p.snapshot.disabled;p.refresh();p.choose_button(18)
        self.assertEqual(p.button_label(18),'Q');self.assertEqual(str(p.output['state']),'readonly')
        self.app.engine=object();p.update_availability()
        self.assertEqual(str(p.output['state']),'readonly');self.assertEqual(str(p.apply_button['state']),'normal')
    def test_selected_preset_previews_without_device(self):
        p=self.panel;rows=[EMPTY]*32;rows[0]=make_record(1<<18,'Keyboard','Q')
        p.preset_store.save(2,'Test',rows,0xfffffffe);p.snapshot=None
        p.choose_preset(2)
        self.assertEqual(p.button_label(18),'Q');self.assertEqual(str(p.apply_button['state']),'disabled')
    def test_preset_cancel_keeps_selection_and_mapping(self):
        from unittest.mock import patch
        p=self.panel;rows=[EMPTY]*32;rows[0]=make_record(1<<18,'Keyboard','Q')
        p.preset_store.save(2,'Other',rows,0xfffffffe)
        p.choose_button(5);p.output.set('Keyboard');p.keys.set('A');p.edit()
        before=list(p.rows)
        with patch('remap_ui.messagebox.askyesno',return_value=False):p.choose_preset(2)
        self.assertEqual(p.preset_index,0);self.assertEqual(p.rows,before)

    def test_observed_profile_change_requires_read(self):
        p=self.panel;p.studio_profile_at_read={'index':0,'name':'A'}
        self.app.studio_window.profile={'index':1,'name':'B'};p.update_availability()
        self.assertIsNone(p.snapshot);self.assertEqual(str(p.apply_button['state']),'disabled')

    def test_easy_group_edit_and_clear(self):
        p=self.panel;p.choose_trigger(0,0x80);p.swipe_group=0;p.keys.set('NUM5');p.edit()
        self.assertEqual(sum(is_swipe(r) for r in p.rows),4)
        p.clear();self.assertEqual(p.rows,[EMPTY]*32)
    def test_history_wraps_horizontally_in_four_rows(self):
        from remap_ui import history_lines
        lines=history_lines(['A','B','X','Y']*10,len,18)
        self.assertEqual(len(lines),4);self.assertTrue(all(len(line)<=18 for line in lines))
        self.assertTrue(any(' · ' in line for line in lines));self.assertTrue(lines[-1].endswith('Y'))
        self.assertEqual(history_lines(['LONG'*10],len,8),['LONGLON…'])
    def test_history_can_keep_more_than_eight_inputs(self):
        import time
        p=self.panel;now=time.monotonic();p.recent_inputs.extend((now,str(i)) for i in range(40))
        p.draw_history();self.assertEqual(len(p.recent_inputs),32)
        self.assertEqual(p.recent_inputs[-1][1],'39')
        texts=[p.pad.itemcget(i,'text') for i in p.pad.find_withtag('history') if p.pad.type(i)=='text']
        self.assertLessEqual(len(texts),5)

    def test_history_expiry_is_ordered_and_bounded(self):
        import time
        p=self.panel;now=time.monotonic()
        p.recent_inputs.extend([(now-3,'✕'),(now,'NUM5')]);p.draw_history()
        self.assertEqual([name for _,name in p.recent_inputs],['NUM5'])
        p.stop_preview();self.assertFalse(p.recent_inputs)

    def test_inline_swipe_selection_opens_no_dialog(self):
        p=self.panel
        for gesture in range(0x80,0x88):
            p.select_swipe(gesture)
            self.assertEqual(p.gesture,gesture)
        self.assertNotIn('swipe',p.dialogs)
    def test_swipe_hit_boxes_map_eight_distinct_gestures(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        p=self.panel
        with patch.object(p.pad,'winfo_width',return_value=924):p.draw_pad()
        self.assertEqual(len(p.swipe_regions),8)
        for g,x1,y1,x2,y2 in p.swipe_regions:
            self.assertLess(g,0x88)
            self.assertEqual(p.swipe_hit(SimpleNamespace(x=(x1+x2)/2,y=(y1+y2)/2)),g)
        p.select_swipe(0x87);p.keys.set('NUM5');p.edit()
        self.assertEqual(p.swipe_value(0x87),'NUM5')
        self.assertEqual(sum(is_swipe(r) for r in p.rows),1)
    def test_common_apply_disabled_until_profile_saved(self):
        p=self.panel;p.common_apply.set(True);p.common_changed()
        self.assertEqual(str(p.apply_button['state']),'disabled')
        p.snapshot=Snapshot('1.42.0',dict(index=0,edited=False),0xffffffff,0,(EMPTY,)*32)
        p.update_availability(force=True)
        self.assertEqual(str(p.apply_button['state']),'normal')
    def test_list_has_explicit_readable_palette(self):
        from tkinter import ttk
        p=self.panel;p.toggle_advanced()
        style=ttk.Style()
        self.assertNotEqual(style.lookup('Remap.Treeview','foreground'),style.lookup('Remap.Treeview','background'))
        self.assertEqual(str(p.advanced_list['style']),'Remap.Treeview')

    def test_preview_stop_has_no_idle_timer(self):
        p=self.panel;p.stop_preview()
        self.assertIsNone(p.preview_timer);self.assertIsNone(p.preview.thread)

    def test_focused_capture_replaces_text_and_commits_without_hid(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        p=self.panel;p.choose_button(18);p.output.set('Keyboard')
        with patch('remap_ui.device_operation') as io,patch('remap_ui.apply_connected') as apply:
            q=SimpleNamespace(keysym='q',keycode=81)
            for _ in range(12):self.assertEqual(p.capture_press(q),'break')
            p.capture_release(q)
            self.assertEqual(p.keys.get(),'Q');self.assertEqual(p.button_label(18),'Q')
            back=SimpleNamespace(keysym='BackSpace',keycode=8)
            p.capture_press(back);p.capture_release(back)
            self.assertEqual(p.keys.get(),'BACKSPACE');self.assertEqual(p.rows[p.index()][7],42)
            io.assert_not_called();apply.assert_not_called()

class SwipeTests(unittest.TestCase):
    def test_easy_swipe_all_start_zones_atomic_capacity_and_preservation(self):
        rows=[EMPTY]*32;rows[0]=make_record(1<<18,'Keyboard','NUM5')
        updated,mask=easy_swipe(rows,0xfffffffe,3,'Keyboard','Q')
        self.assertEqual(updated[0],rows[0]);self.assertEqual(sum(is_swipe(r) for r in updated),4)
        self.assertEqual({r[4] for r in updated if is_swipe(r)},{131,135,139,143})
        self.assertEqual(mask,0xffffffe0);self.assertEqual(rows[1],EMPTY)
        full=[make_record(1,'×')]*31+[EMPTY]
        with self.assertRaises(ValueError):easy_swipe(full,0xffffffff,0,'Keyboard','A')
        self.assertEqual(full[-1],EMPTY)

    def test_all_gestures_roundtrip_and_invalid_preserved(self):
        for direction in range(4):
            for right in (False,True):
                for two in (False,True):
                    r=make_swipe(direction,right,two,'Keyboard','CTRL+Q')
                    self.assertTrue(editable(r));self.assertTrue(is_swipe(r))
                    self.assertEqual(r[4],128|direction|(4 if right else 0)|(8 if two else 0))
                    self.assertEqual(r[:4],bytes(4));self.assertEqual(r[5],0)
                    self.assertIn('스와이프',describe(r)[0]);self.assertEqual(describe(r)[1],'CTRL+Q')
        r=bytearray(r);r[5]=2;self.assertFalse(editable(r))
        r[5]=0;r[4]|=16;self.assertFalse(editable(r))
    def test_swipe_apply_and_duplicate_rejected(self):
        d=FakeDevice();c=MacroClient(d,sleep=lambda _:None);original=c.read()
        rows=list(original.rows);rows[0]=make_swipe(2,False,False,'Keyboard','Q')
        with tempfile.TemporaryDirectory() as tmp:
            result=c.apply(original,rows,0xfffffffe,False,tmp)
            self.assertEqual(result.rows[0],rows[0]);self.assertEqual(result.disabled,0xfffffffe)
            rows[1]=rows[0]
            with self.assertRaises(ValueError):c.apply(result,rows,0xfffffffc,False,tmp)
        self.assertFalse(any(p[2] in (2,3,7,0x1a) for p in d.sent))

class RemapPresetTests(unittest.TestCase):
    def setUp(self):
        from remap_presets import RemapPresets
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'remap.json';self.store=RemapPresets(self.path)
    def test_all_four_slots_survive_restart_and_are_independent(self):
        from remap_presets import RemapPresets
        for i in range(4):
            rows=[EMPTY]*32;rows[i]=make_record(1<<i,'×');self.store.save(i,f'설정 {i+1}',rows,0xffffffff^(1<<i))
        reopened=RemapPresets(self.path)
        for i in range(4):
            rows,mask=reopened.load(i);self.assertEqual(rows[i],make_record(1<<i,'×'));self.assertEqual(mask,0xffffffff^(1<<i))
        with self.assertRaises(ValueError):reopened.load(4)
    def test_bad_file_is_preserved(self):
        from remap_presets import RemapPresets
        self.path.write_text('broken',encoding='utf8');store=RemapPresets(self.path)
        with self.assertRaises(ValueError):store.save(0,'A',[EMPTY]*32,0xffffffff)
        self.assertEqual(self.path.read_text(),'broken')
    def test_atomic_replace_failure_preserves_previous(self):
        from unittest.mock import patch
        self.store.save(0,'A',[EMPTY]*32,0xffffffff);before=self.path.read_bytes()
        with patch('remap_presets.os.replace',side_effect=OSError('test')):
            with self.assertRaises(OSError):self.store.save(0,'B',[EMPTY]*32,0xffffffff)
        self.assertEqual(self.path.read_bytes(),before);self.assertEqual(self.store.slots[0]['name'],'A')

if __name__=='__main__':unittest.main()
