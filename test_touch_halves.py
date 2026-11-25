import unittest
from types import SimpleNamespace
from unittest.mock import patch
from remapping import BUTTONS,EMPTY,make_record,editable,describe
from touch_click import TouchClick
from xbox_source_remap import compile_plan,Unsupported
from xbox_turbo import Turbo
from test_xbox_source_remap import SourceTests
from test_remapping import RemapUITests


def report(x=300,click=False,touch=True):
    raw=bytearray(64);raw[0]=1;raw[8]=8;raw[10]=2 if click else 0
    raw[33]=0 if touch else 128;raw[34]=x&255;raw[35]=(x>>8)&15
    raw[37]=128
    return raw


class ZoneTests(unittest.TestCase):
    def test_firmware_boundaries_and_no_contact(self):
        for x,expected in ((0,32),(799,32),(800,None),(959,None),(1118,None),(1119,33),(1919,33),(1920,None)):
            with self.subTest(x=x):self.assertEqual(TouchClick().update(report(x,True)),(True,expected))
        self.assertEqual(TouchClick().update(report(300,True,False)),(True,None))

    def test_landing_zone_hold_release_and_reset(self):
        zone=TouchClick();zone.update(report(300))
        self.assertEqual(zone.update(report(1600,True)),(True,32))
        self.assertEqual(zone.update(report(1600,True,False)),(True,32))
        zone.update(report(1600,False,False))
        self.assertEqual(zone.update(report(1600,True)),(True,33))
        self.assertEqual(zone.update(None),(True,33))
        self.assertEqual(zone.update(bytes(3)),(False,None))
        zone.reset();self.assertEqual(zone.update(None),(False,None))


class PlanTests(unittest.TestCase):
    snapshot=SourceTests.snapshot
    def plan(self,extra=()):
        return compile_plan(self.snapshot([make_record(1<<23,'×'),make_record(1<<24,'○'),*extra]))
    def output(self,p,t,raw,now=0):return p.process((0,)*7,t,now,(False,False),raw)[0]
    def test_wire_bits_and_reserved_preservation(self):
        for bit in (23,24):
            row=make_record(1<<bit,'Keyboard','CTRL+Q')
            self.assertEqual(int.from_bytes(row[:4],'little'),1<<bit)
            self.assertTrue(editable(row));self.assertEqual(describe(row)[0],BUTTONS[bit])
        for bit in (19,20,21,22,25):
            row=bytearray(make_record(1,'×'));row[:4]=(1<<bit).to_bytes(4,'little')
            self.assertFalse(editable(row))
            with self.assertRaises(ValueError):make_record(1<<bit,'×')
    def test_halves_override_legacy_only_for_configured_zones(self):
        p=self.plan([make_record(1<<17,'□')]);t=Turbo()
        self.assertEqual(self.output(p,t,report(300,True)),0x1000)
        self.output(p,t,report(300,False,False))
        self.assertEqual(self.output(p,t,report(1500,True)),0x2000)
        self.output(p,t,report(1500,False,False))
        self.assertEqual(self.output(p,t,report(960,True)),0x4000)
        self.assertEqual(self.output(p,t,report(960,False)),0)
    def test_independent_turbo_toggle_and_reset(self):
        p=self.plan();t=Turbo();t.configure_modes({32},{33},10)
        self.output(p,t,report(0,False,False))
        self.assertEqual(self.output(p,t,report(300,True),.1),0x1000)
        self.assertEqual(self.output(p,t,report(300,True),.175),0)
        self.output(p,t,report(0,False,False),.2)
        self.assertEqual(self.output(p,t,report(1500,True),.3),0x2000)
        self.assertEqual(self.output(p,t,report(0,False,False),.4),0x2000)
        self.assertEqual(self.output(p,t,report(1500,True),.5),0)
        p.reset();t.reset();self.assertEqual(self.output(p,t,report(0,False,False),.6),0)
    def test_keyboard_retained_and_unsafe_overlap_declined(self):
        p=compile_plan(self.snapshot([make_record(1<<23,'Keyboard','A'),make_record(1<<24,'Mouse right')]))
        self.assertEqual(p.retained,3);self.assertEqual(p.blocked,frozenset({32,33}))
        with self.assertRaises(Unsupported):self.plan([make_record(1<<17,'Keyboard','A')])
        with self.assertRaises(Unsupported):self.plan([make_record(1<<23,'□')])


class UITests(unittest.TestCase):
    setUp=RemapUITests.setUp
    def test_split_hitboxes_and_preset_roundtrip(self):
        p=self.panel;p.draw_pad()
        with patch('remap_ui.device_operation') as io:
            for bit,key in ((23,'A'),(24,'B')):
                x,y,_,_=p.hit_regions[bit]
                p.pad_click(SimpleNamespace(x=x,y=y));self.assertTrue(p.inputs[bit].get())
                p.output.set('Keyboard');p.keys.set(key);p.edit()
            original=list(p.rows);p.preset_store.save(0,'halves',p.rows,p.disabled)
            self.assertEqual(p.preset_store.load(0),(original,p.disabled))
            p.choose_button(23);p.clear()
            self.assertTrue(any(int.from_bytes(r[:4],'little')==1<<24 for r in p.rows))
            self.assertFalse(any(int.from_bytes(r[:4],'little')==1<<23 for r in p.rows))
            io.assert_not_called()
    def test_keyboard_navigation_skips_reserved_bits(self):
        p=self.panel;p.choose_button(18);p.step_button(1)
        self.assertEqual(p.selected_button,23)
        p.step_button(-1);self.assertEqual(p.selected_button,18)


class TurboUITests(unittest.TestCase):
    from test_xbox_source_remap import PanelTests as Fixture
    setUp=Fixture.setUp
    def test_each_half_can_toggle_and_turbo_without_swipe_lookup(self):
        self.worker.alive=True;self.worker.updates=1;self.worker.source_active=True
        self.worker.source_plan=compile_plan(SourceTests.snapshot(self,[make_record(1<<23,'×'),make_record(1<<24,'○')]))
        for bit,source in ((23,32),(24,33)):
            for i,v in enumerate(self.remap.inputs):v.set(i==bit)
            self.panel.render();self.assertEqual(self.panel.source(),source)
            self.assertNotIn('disabled',self.panel.toggle.state())
            self.panel.enabled.set(True);self.panel.change()
            self.assertIn(source,self.worker.turbo.config[0])
            self.panel.latched.set(True);self.panel.change_latch()
            self.assertIn(source,self.worker.turbo.toggles)


if __name__=='__main__':unittest.main()
