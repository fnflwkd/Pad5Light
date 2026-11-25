"""Regression checks for profile races, offline drafts and filter reactivation."""
import ast
import copy
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import audio
from core import Controls
from common_remap import CommonRemap
import test_common_remap as common_fixture
import test_remapping as remap_fixture
from remapping import Snapshot,EMPTY,make_record
from remap_state import has_pending_edits

class ProfileRaceTests(unittest.TestCase):
    setUp=common_fixture.CommonRemapTests.setUp
    def switch(self):
        self.d.active=2;self.d.live=copy.deepcopy(self.d.profiles[2]);self.d.disabled=0xffffffff;self.d.ps=1
    def test_change_after_live_validation_prevents_mask_write(self):
        op=CommonRemap(self.c);body=op.body;switched=[];writes=[];send=self.d.send_feature_report
        def read(index):
            result=body(index)
            if index is None and self.d.activated==[0] and not switched:self.switch();switched.append(True)
            return result
        def record(packet):
            if packet[2]==1:writes.append(self.d.active)
            return send(packet)
        op.body=read;self.d.send_feature_report=record
        with self.assertRaisesRegex(RuntimeError,'프로필'):op.apply(self.original,self.rows,0xfffffffe,False,self.tmp.name)
        self.assertTrue(switched);self.assertNotIn(2,writes);self.assertFalse(self.d.saved)
    def test_change_after_mask_prevents_ps_write(self):
        op=CommonRemap(self.c);send=self.d.send_feature_report;writes=[]
        def record(packet):
            if packet[2]==1:writes.append((self.d.active,packet[3]))
            result=send(packet)
            if self.d.activated==[0] and packet[2:4]==bytes([1,0x6c]):self.switch()
            return result
        self.d.send_feature_report=record
        with self.assertRaisesRegex(RuntimeError,'프로필'):op.apply(self.original,self.rows,0xfffffffe,True,self.tmp.name)
        self.assertNotIn((2,0x0e),writes);self.assertFalse(self.d.saved)
    def test_renamed_slot_prevents_save(self):
        op=CommonRemap(self.c);info=op.info(0);self.d.profiles[0]['name']=b'Changed'.ljust(16,b'\0')
        with self.assertRaisesRegex(RuntimeError,'프로필'):op.save(info)
        self.assertFalse(self.d.saved)

class DraftTests(unittest.TestCase):
    setUp=remap_fixture.RemapUITests.setUp
    def draft(self):
        p=self.panel;a=dict(index=0,name='A',edited=False)
        p.snapshot=Snapshot('1.42.0',a,0xffffffff,0,(EMPTY,)*32);p.studio_profile_at_read=a
        p.rows[0]=make_record(1,'Keyboard','A');p.disabled=0xfffffffe
        self.app.studio_window.profile=dict(index=1,name='B',edited=False);p.update_availability()
        return p
    def test_invalidated_draft_can_be_saved_without_device_permission(self):
        p=self.draft()
        self.assertEqual(str(p.save_preset_button['state']),'normal')
        with patch('remap_ui.device_operation') as io:
            p.save_preset();io.assert_not_called()
        rows,mask=p.preset_store.load(0)
        self.assertEqual(rows,p.rows);self.assertEqual(mask,p.disabled)
        self.assertIsNone(p.snapshot);self.assertEqual(str(p.apply_button['state']),'disabled')
    def test_invalidated_draft_can_be_discarded_without_reauthorizing(self):
        p=self.draft();self.assertEqual(str(p.revert_button['state']),'normal')
        p.revert_button.invoke()
        self.assertFalse(has_pending_edits(p));self.assertIsNone(p.snapshot)
        self.assertEqual(str(p.apply_button['state']),'disabled')
    def test_busy_draft_and_incomplete_keyboard_cannot_be_saved(self):
        p=self.draft();p.busy=True;p.update_availability()
        p.save_preset();self.assertIsNone(p.preset_store.slots[0])
        self.assertEqual(str(p.revert_button['state']),'disabled')
        p.busy=False;p.pending_keyboard=True;p.update_availability()
        p.save_preset();self.assertIsNone(p.preset_store.slots[0])
        self.assertEqual(str(p.save_preset_button['state']),'disabled')

class ReactivationTests(unittest.TestCase):
    def test_reactivation_prepares_off_stream_and_matches_previous_pcm(self):
        tree=ast.parse((Path(__file__).parent/'tests/fixtures/audio_before_exact.py').read_text(encoding='utf-8'))
        node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='OutputProcessor')
        ns=dict(vars(audio));exec(compile(ast.Module(body=[node],type_ignores=[]),'previous_audio','exec'),ns)
        previous=ns['OutputProcessor']();engine=audio.Engine();engine.output_processor.prepare(engine.controls)
        rng=np.random.default_rng(72);raw=rng.integers(-16000,16000,1920,dtype=np.int16).tobytes()
        factory=audio.Processor
        for mode in ('bypass','pure','bypass'):
            for _ in range(3):self.assertEqual(engine.output_processor.process(raw,engine.controls),previous.process(raw,engine.controls))
            off=Controls(bypass=mode=='bypass',mode='pure' if mode=='pure' else 'normal')
            engine.request_controls(off)
            self.assertEqual(engine.output_processor.process(raw,engine.controls),previous.process(raw,off))
            gate=threading.Event();entered=threading.Event();threads=[]
            def prepare():
                threads.append(threading.get_ident());entered.set();gate.wait(3);return factory()
            with patch('audio.Processor',side_effect=prepare) as create:
                engine.request_controls(Controls(strength=.2));self.assertTrue(entered.wait(1))
                self.assertEqual(engine.controls,off)
                latest=Controls(strength=.8);engine.request_controls(latest)
                self.assertEqual(engine.output_processor.process(raw,engine.controls),previous.process(raw,off))
                gate.set();engine.filter_thread.join(3);engine.apply_prepared_controls()
                self.assertEqual(engine.controls,latest)
                self.assertEqual(engine.output_processor.process(raw,engine.controls),previous.process(raw,latest))
                self.assertEqual(create.call_count,1);self.assertNotEqual(threads,[threading.get_ident()])
    def test_reactivation_failure_keeps_bypass_and_retry_works(self):
        engine=audio.Engine();engine.output_processor.prepare(engine.controls)
        engine.request_controls(Controls(bypass=True));engine.output_processor.process(bytes(1920),engine.controls)
        with patch('audio.threading.Thread.start',side_effect=RuntimeError('unavailable')):engine.request_controls(Controls())
        self.assertTrue(engine.controls.bypass);self.assertFalse(engine.filter_preparing)
        engine.request_controls(Controls());engine.filter_thread.join(3);engine.apply_prepared_controls()
        with patch('audio.Processor',side_effect=AssertionError('audio path constructed filter')):
            engine.output_processor.process(bytes(1920),engine.controls)

if __name__=='__main__':unittest.main()
