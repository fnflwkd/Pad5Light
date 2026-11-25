import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
import test_xbox_source_remap as fixture
from remapping import make_record,make_swipe
from xbox_source_remap import compile_plan,Unsupported,INDEX
from xbox_turbo import Turbo

class ClickTests(unittest.TestCase):
    snapshot=fixture.SourceTests.snapshot
    def plan(self):return compile_plan(self.snapshot([make_record(1<<17,'×')]))
    def raw(self,down):
        r=bytearray(64);r[0]=1;r[10]=2 if down else 0;return r
    def output(self,p,t,down,now,state=(0,)*7):return p.process(state,t,now,(False,False),self.raw(down))
    def test_hold_turbo_release_and_other_button_merge(self):
        p=self.plan();t=Turbo();t.configure({24},10)
        self.assertEqual(self.output(p,t,True,0)[0],0x1000)
        self.assertEqual(self.output(p,t,True,.075)[0],0)
        self.assertEqual(self.output(p,t,True,.075,(0x1000,0,0,0,0,0,0))[0],0x1000)
        self.assertEqual(self.output(p,t,False,.08)[0],0)
    def test_toggle_requires_release_and_toggles_off(self):
        p=self.plan();t=Turbo();t.configure_modes(set(),{24},10)
        self.assertEqual(self.output(p,t,True,0)[0],0)
        self.output(p,t,False,.1)
        self.assertEqual(self.output(p,t,True,.2)[0],0x1000)
        self.assertEqual(self.output(p,t,False,.3)[0],0x1000)
        self.assertEqual(self.output(p,t,True,.4)[0],0)
        p.reset();t.reset();self.assertEqual(self.output(p,t,False,.5)[0],0)
    def test_toggle_turbo_and_swipe_ids_are_separate(self):
        p=self.plan();t=Turbo();t.configure_modes({24},{24},10)
        self.output(p,t,False,0);self.assertEqual(self.output(p,t,True,.1)[0],0x1000)
        self.assertEqual(self.output(p,t,False,.175)[0],0)
        self.assertEqual(self.output(p,t,False,.225)[0],0x1000)
        self.assertEqual(self.output(p,t,True,.3)[0],0)
        with self.assertRaises(ValueError):t.configure_modes({16},set(),10)
    def test_keyboard_block_and_duplicate_rejected(self):
        p=compile_plan(self.snapshot([make_record(1<<17,'Keyboard','A')]))
        self.assertEqual(p.blocked,frozenset({24}));self.assertFalse(p.clicks)
        with self.assertRaises(Unsupported):compile_plan(self.snapshot([make_record(1<<17,'Keyboard','A'),make_record(1<<17,'×')]))

class RestoreTests(unittest.TestCase):
    setUp=fixture.LeaseTests.setUp
    snapshot=fixture.SourceTests.snapshot
    def test_touch_mask_restores_on_close(self):
        self.current=self.snapshot([make_record(1<<17,'×')]);original=self.current
        self.assertEqual(self.session.begin().clicks,{24:0});self.assertEqual(self.current.disabled,0xffffffff)
        self.session.close();self.assertEqual(self.current,original)

class UIMessageTests(unittest.TestCase):
    def test_message_height_stable_and_fit_clamped(self):
        import tkinter as tk
        from tkinter import ttk
        from ui_viewport import message_area,fit_content
        root=tk.Tk();root.withdraw()
        try:
            body=ttk.Frame(root);body.pack();frame=message_area(body,3)
            label=ttk.Label(frame,text='short',wraplength=200);label.pack()
            root.update_idletasks();height=frame.winfo_reqheight()
            label.configure(text='long message '*100);root.update_idletasks()
            self.assertEqual(frame.winfo_reqheight(),height)
            with patch('ui_viewport.work_area',return_value=(0,0,800,600)):fit_content(root,body)
            root.deiconify();root.update_idletasks()
            self.assertEqual((root.winfo_width(),root.winfo_height()),(776,536))
        finally:root.destroy()


class PanelTests(unittest.TestCase):
    setUp=fixture.PanelTests.setUp
    def test_click_turbo_does_not_require_toggle(self):
        self.worker.alive=True;self.worker.updates=1;self.worker.source_active=True
        self.worker.source_plan=compile_plan(fixture.SourceTests.snapshot(self,[make_record(1<<17,'×')]))
        for i,v in enumerate(self.remap.inputs):v.set(i==17)
        self.panel.render();self.assertNotIn('disabled',self.panel.toggle.state())
        self.panel.enabled.set(True);self.panel.change()
        self.assertEqual(self.worker.turbo.config[0],frozenset({24}));self.assertFalse(self.worker.turbo.toggles)
        self.panel.latched.set(True);self.panel.change_latch();self.assertEqual(self.worker.turbo.toggles,frozenset({24}))
        self.panel.latched.set(False);self.panel.change_latch();self.assertEqual(self.worker.turbo.config[0],frozenset({24}))

if __name__=='__main__':unittest.main()

