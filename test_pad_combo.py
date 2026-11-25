import unittest
from dataclasses import replace
from unittest.mock import Mock
import test_xbox_source_remap as source
import test_remapping as ui
from remapping import EMPTY,make_record
from pad_combo import stage,valid_group
from xbox_source_remap import compile_plan,INDEX,Unsupported
from xbox_turbo import Turbo

class ComboTests(unittest.TestCase):
    def snapshot(self,chord=1<<4):
        rows,mask=stage([EMPTY]*32,0xffffffff,chord,['×','○','L1','R1'])
        return replace(source.SourceTests.snapshot(self),rows=tuple(rows),disabled=mask)
    def test_four_outputs_turbo_release_and_independent_hold(self):
        s=self.snapshot();p=compile_plan(s);t=Turbo();t.configure({INDEX['□']},10)
        self.assertTrue(valid_group(s.rows[:4]))
        held=(0x4000,0,0,0,0,0,0)
        self.assertEqual(p.process(held,t,0,(False,False))[0],0x3300)
        self.assertEqual(p.process(held,t,.075,(False,False))[0],0)
        self.assertEqual(p.process((0x5000,0,0,0,0,0,0),t,.08,(False,False))[0],0x1000)
        self.assertEqual(p.process((0,)*7,t,.1,(False,False)),(0,)*7)
    def test_touch_combo_and_mask_restore(self):
        p=compile_plan(self.snapshot(1<<17));r=bytearray(64);r[0]=1;r[10]=2
        self.assertEqual(p.process((0,)*7,Turbo(),0,(False,False),r)[0],0x3300)
    def test_stage_failure_is_atomic_and_duplicates_stay_rejected(self):
        rows=[EMPTY]*32
        with self.assertRaises(ValueError):stage(rows,0xffffffff,1,['↑','↓'])
        self.assertEqual(rows,[EMPTY]*32)
        s=self.snapshot();r=list(s.rows);r[3]=make_record(1<<4,'R1')
        with self.assertRaises(Unsupported):compile_plan(replace(s,rows=tuple(r)))

class UIComboTests(unittest.TestCase):
    setUp=ui.RemapUITests.setUp
    def test_menu_group_label_clear_and_switch_to_single(self):
        p=self.panel
        self.assertEqual(tuple(p.mode_choice.cget('values')),('기본 키 지정','패드 키 조합','키보드 조합'))
        p.rows,p.disabled=stage(p.rows,p.disabled,1<<4,['×','○','L1','R1']);p.refresh();p.choose_button(4)
        self.assertEqual(p.action_mode.get(),'패드 키 조합');self.assertIn('× + ○',p.button_display(4))
        p.output.set('△');p.output_selected()
        self.assertEqual(len([r for r in p.rows if r!=EMPTY]),1)
        self.assertEqual(p.rows[p.index()][17],4)
        p.rows,p.disabled=stage(p.rows,p.disabled,1<<4,['×','○','L1']);p.refresh();p.choose_button(4);p.clear()
        self.assertTrue(all(r==EMPTY for r in p.rows))


class ProtocolTests(unittest.TestCase):
    setUp=ui.MacroTests.setUp
    def test_group_applies_and_reads_back(self):
        original=self.client.read();rows,mask=stage(original.rows,original.disabled,1<<4,['×','○','L1','R1'])
        result=self.client.apply(original,rows,mask,False,self.tmp.name)
        self.assertEqual(result.rows,tuple(rows));self.assertEqual(result.disabled,mask)

class RestoreTests(unittest.TestCase):
    snapshot=source.SourceTests.snapshot
    setUp=source.LeaseTests.setUp
    def test_combo_lease_restores_all_rows(self):
        rows,mask=stage([EMPTY]*32,0xffffffff,1<<4,['×','○','L1','R1'])
        self.current=replace(self.original,rows=tuple(rows),disabled=mask);expected=self.current
        self.session.begin();self.assertEqual(self.current.disabled,0xffffffff)
        self.session.close();self.assertEqual(self.current,expected)

if __name__=='__main__':unittest.main()

