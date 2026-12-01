import unittest,tempfile,threading
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
from pathlib import Path
from remapping import Snapshot,EMPTY,make_record,make_swipe,BUTTONS
from xbox_source_remap import compile_plan,Plan,INDEX,Unsupported,PS_SOURCE,MUTE_SOURCE
from xbox_turbo import Turbo,SourceTurboPanel
from xbox_remap_session import Session

class SourceTests(unittest.TestCase):
    def snapshot(self,records=()):
        return Snapshot('1.42.0',{'index':0,'name':'test'},0xffffffff ^ ((1<<len(records))-1),0,tuple(records)+(EMPTY,)*(32-len(records)))
    def test_same_output_original_button_stays_held(self):
        plan=compile_plan(self.snapshot([make_record(1<<BUTTONS.index('□'),'×')]))
        turbo=Turbo();turbo.configure({INDEX['□']},10)
        held=(0x5000,0,0,1,2,3,4)
        turbo.apply(held,0)
        self.assertEqual(plan.apply(turbo.apply(held,.075)),(0x1000,0,0,1,2,3,4))
        only_square=(0x4000,0,0,1,2,3,4)
        self.assertEqual(plan.apply(turbo.apply(only_square,.075)),(0,0,0,1,2,3,4))
        self.assertEqual(plan.apply(turbo.apply(only_square,.125)),(0x1000,0,0,1,2,3,4))
    def test_nonrecursive_swap_and_keep(self):
        plan=compile_plan(self.snapshot([make_record(1<<5,'□'),make_record(1<<4,'×')]))
        self.assertEqual(plan.apply((0x1000,0,0,0,0,0,0))[0],0x4000)
        plan=compile_plan(self.snapshot([make_record(1<<4,'×',replace=False)]))
        self.assertEqual(plan.apply((0x4000,0,0,0,0,0,0))[0],0x5000)
    def test_trigger_merge_preserves_other_source(self):
        plan=Plan({INDEX['□']:(INDEX['L2'],False)})
        turbo=Turbo();turbo.configure({INDEX['□']},10)
        state=(0x4000,73,91,1,2,3,4);turbo.apply(state,0)
        self.assertEqual(plan.apply(turbo.apply(state,.075)),(0,73,91,1,2,3,4))
        self.assertEqual(plan.apply(turbo.apply(state,.125)),(0,255,91,1,2,3,4))
    def test_unsupported_preserved(self):
        for record in (make_record(3,'×'),make_record(1<<4,'×',hold=False,replace=False)):
            with self.subTest(record=record),self.assertRaises(Unsupported):compile_plan(self.snapshot([record]))
    def test_mixed_keyboard_record_is_not_silently_lost(self):
        record=bytearray(make_record(1<<4,'×'));record[7]=4
        with self.assertRaises(Unsupported):compile_plan(self.snapshot([bytes(record)]))
    def test_trigger_remap_respects_digital_press_point(self):
        plan=Plan({INDEX['L2']:(INDEX['R2'],False)});turbo=Turbo();turbo.configure({INDEX['L2']},10)
        state=(0,17,0,0,0,0,0)
        self.assertEqual(plan.process(state,turbo,0,(False,False)),state)
        self.assertEqual(plan.process(state,turbo,1,(True,False)),(0,0,17,0,0,0,0))
        self.assertEqual(plan.process(state,turbo,1.075,(True,False)),(0,0,0,0,0,0,0))
        self.assertEqual(plan.process(state,turbo,1.08,(False,False)),state)
    def test_identity_all_buttons(self):
        state=(0xffff,67,93,1,2,-3,-4)
        self.assertEqual(Plan({}).apply(state),state)
    def test_special_mappings_keep_same_output_independent_of_face_button_turbo(self):
        records=[make_record(1<<18,'×'),make_record(1<<16,'○')]
        plan=compile_plan(self.snapshot(records))
        turbo=Turbo();turbo.configure({INDEX['×']},10)
        face=(0x1000,0,0,0,0,0,0)
        both=(0x1400,0,0,0,0,0,0)
        mute=bytearray(64);mute[0]=1;mute[10]=4
        self.assertEqual(plan.process(face,turbo,0,(False,False))[0],0x1000)
        self.assertEqual(plan.process(face,turbo,.075,(False,False))[0],0)
        self.assertEqual(plan.process(both,turbo,.08,(False,False),mute)[0],0x3000)
        self.assertEqual(plan.process(both,turbo,.09,(False,False))[0],0x3000)
        mute[10]=0
        self.assertEqual(plan.process(both,turbo,.095,(False,False),mute)[0],0x2000)
    def test_special_toggle_and_keep_guide(self):
        plan=compile_plan(self.snapshot([make_record(1<<16,'○',replace=False)]))
        turbo=Turbo();turbo.configure_modes([], [PS_SOURCE], 10)
        held=(0x400,0,0,0,0,0,0);released=(0,)*7
        self.assertEqual(plan.process(released,turbo,0,(False,False))[0],0)
        self.assertEqual(plan.process(held,turbo,.1,(False,False))[0],0x2400)
        self.assertEqual(plan.process(released,turbo,.2,(False,False))[0],0x2000)
        self.assertEqual(plan.process(held,turbo,.3,(False,False))[0],0x400)
    def test_special_remap_respects_ps_shortcut_and_gyro_conflicts(self):
        snapshot=self.snapshot([make_record(1<<16,'×')])
        with self.assertRaisesRegex(Unsupported,'PS 단축키'):
            compile_plan(replace(snapshot,ps_shortcut=1))
        with self.assertRaisesRegex(Unsupported,'자이로'):
            compile_plan(self.snapshot([make_record(1<<18,'Gyro toggle'),make_record(1<<18,'×')]))

class LeaseTests(unittest.TestCase):
    snapshot=SourceTests.snapshot
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.original=self.snapshot([make_record(1<<4,'×')]);self.current=self.original
        self.client=Mock();self.client.read.side_effect=lambda:self.current
        self.writes=[]
        def write(command,field,value):
            self.writes.append((command,field,value));self.current=replace(self.current,disabled=int.from_bytes(value,'little'))
        self.client.studio.control_packet.side_effect=write
        self.session=Session(b'test',self.client,self.tmp.name)
        self.addCleanup(self.session.release)
    def test_begin_restore_ram_only(self):
        self.session.begin();self.assertEqual(self.current.disabled,0xffffffff);self.assertTrue(self.session.file.exists())
        self.session.close();self.assertEqual(self.current,self.original);self.assertFalse(self.session.file.exists())
        self.assertTrue(all(cmd==1 and field==0x6c for cmd,field,v in self.writes))
    def test_special_pad_remaps_transition_and_restore_original_mask(self):
        records=[make_record(1<<18,'×'),make_record(1<<16,'○'),make_record(1<<23,'Keyboard','A')]
        original=self.current=self.snapshot(records)
        plan=self.session.begin()
        self.assertEqual(set(plan.specials),{PS_SOURCE,MUTE_SOURCE})
        self.assertEqual(self.current.disabled,0xfffffffb)
        self.session.close()
        self.assertEqual(self.current,original)
        self.assertFalse(self.session.file.exists())
    def test_recover_after_process_loss(self):
        self.session.begin();self.session.release()
        other=Session(b'test',self.client,self.tmp.name);other.acquire()
        try:other.restore()
        finally:other.release()
        self.assertEqual(self.current,self.original)
    def test_profile_change_never_overwrites(self):
        self.session.begin();self.current=replace(self.current,profile={'index':1,'name':'other'})
        with self.assertRaisesRegex(RuntimeError,'복구 필요'):self.session.close()
        self.assertEqual(len(self.writes),1);self.assertTrue(self.session.file.exists())
    def test_write_failure_preserves_journal_and_restores(self):
        self.client.studio.control_packet.side_effect=OSError('disconnect')
        with self.assertRaises(OSError):self.session.begin()
        self.assertTrue(self.session.file.exists());self.session.close();self.assertFalse(self.session.file.exists())
    def test_unsupported_does_not_write(self):
        self.current=self.snapshot([make_swipe(0,False,False,'Keyboard','A')]);plan=self.session.begin();self.assertIsNotNone(plan);self.assertIn(16,plan.blocked);self.session.close();self.assertFalse(self.writes)
    def test_restore_failure_retains_evidence(self):
        self.session.begin();self.client.studio.control_packet.side_effect=OSError('disconnect')
        with self.assertRaises(RuntimeError):self.session.close()
        self.assertTrue(self.session.file.exists());self.assertEqual(self.current.disabled,0xffffffff)
    def test_uncertain_write_can_be_recovered(self):
        def uncertain(*args):
            self.current=replace(self.current,disabled=0xffffffff)
            raise OSError('reply lost')
        self.client.studio.control_packet.side_effect=uncertain
        with self.assertRaises(OSError):self.session.begin()
        self.client.studio.control_packet.side_effect=lambda command,field,value:setattr(self,'current',replace(self.current,disabled=int.from_bytes(value,'little')))
        self.session.close();self.assertEqual(self.current,self.original)
    def test_second_owner_cannot_restore(self):
        self.session.begin();other=Session(b'test',self.client,self.tmp.name)
        with self.assertRaises(RuntimeError):other.acquire()
        other.close();self.assertEqual(self.current.disabled,0xffffffff)
    def test_corrupt_record_blocks_without_write(self):
        self.session.root.mkdir(exist_ok=True);self.session.file.write_text('{}')
        with self.assertRaises(RuntimeError):self.session.begin()
        self.assertFalse(self.writes)

class PanelTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
        self.worker=NS(alive=False,updates=0,source_active=False,source_plan=Plan({INDEX['□']:(INDEX['×'],False)}),source_reason='',stop_event=threading.Event(),paused=threading.Event(),turbo=Turbo())
        self.remap=NS(gesture=0,busy=False,inputs=[tk.BooleanVar(value=i==4) for i in range(len(BUTTONS))])
        self.app=NS(xbox=NS(worker=self.worker,busy=False),closing=False,studio_window=NS(busy=False))
        self.panel=SourceTurboPanel(self.app,self.root,self.remap)
    def test_off_grey_and_no_change(self):
        self.assertIn('disabled',self.panel.toggle.state());self.panel.enabled.set(True);self.panel.change();self.assertFalse(self.worker.turbo.config[0])
    def test_selected_source_and_stop(self):
        self.worker.alive=True;self.worker.updates=1;self.worker.source_active=True;self.panel.render()
        self.panel.enabled.set(True);self.panel.change();self.assertEqual(self.worker.turbo.config[0],frozenset({INDEX['□']}))
        self.assertIn('□ → A',self.panel.note.cget('text'))
        self.worker.stop_event.set();self.panel.render();self.assertIn('disabled',self.panel.toggle.state())
    def test_unsupported_and_swipe_grey(self):
        self.worker.alive=True;self.worker.updates=1;self.panel.render();self.assertIn('disabled',self.panel.toggle.state())
        self.worker.source_active=True;self.remap.gesture=128;self.panel.render();self.assertIn('disabled',self.panel.toggle.state())
    def test_face_controls_enabled_with_special_pad_remaps(self):
        self.worker.alive=True;self.worker.updates=1;self.worker.source_active=True
        records=[make_record(1<<18,'○'),make_record(1<<16,'×')]
        self.worker.source_plan=compile_plan(SourceTests.snapshot(self,records))
        self.remap.inputs[4].set(False);self.remap.inputs[5].set(True)
        self.panel.render()
        self.assertNotIn('disabled',self.panel.toggle.state())
        self.assertNotIn('disabled',self.panel.latch_toggle.state())
        self.remap.inputs[5].set(False);self.remap.inputs[18].set(True)
        self.panel.render()
        self.assertNotIn('disabled',self.panel.toggle.state())
        self.panel.latched.set(True);self.panel.change_latch()
        self.assertEqual(self.worker.turbo.toggles,{MUTE_SOURCE})

class WorkerSourceTests(unittest.TestCase):
    def run_case(self,begin_error=False):
        from xbox_input import XboxInput,NEUTRAL
        from test_xbox import FakeDevice,FakeBackend,packet,until
        device=FakeDevice(packet(0x10));backend=FakeBackend();worker=XboxInput()
        plan=Plan({INDEX['□']:(INDEX['×'],False)})
        session=Mock(reason='');session.begin.return_value=plan
        if begin_error:session.begin.side_effect=RuntimeError('transition failed')
        worker.turbo.configure({INDEX['□']},20)
        with patch('hid.device',return_value=device),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',return_value=session):
            try:
                worker.start(b'fake',backend_factory=lambda:backend)
                if begin_error:until(lambda:not worker.alive)
                else:
                    until(lambda:len(backend.states)>=3)
                    self.assertEqual([s[0] for s in backend.states[:3]],[0x1000,0,0x1000])
                    device.raw=packet(0x30)
                    until(lambda:device.reads>50)
                    self.assertEqual(backend.states[-1][0],0x1000)
            finally:
                worker.stop()
                if worker.thread:worker.thread.join(2)
        self.assertFalse(worker.alive);self.assertFalse(worker.source_active);session.close.assert_called_once()
        if not begin_error:self.assertEqual(backend.states[-1],NEUTRAL)
        else:self.assertIn('transition failed',worker.status)
    def test_real_worker_source_gate_before_merge(self):self.run_case()
    def test_start_failure_restores_session(self):self.run_case(True)
    def test_read_error_clears_runtime_input_and_keeps_turbo_configuration_for_manual_restart(self):
        import threading
        from xbox_input import XboxInput,NEUTRAL
        from xbox_rumble import packet as motor_packet
        from test_xbox import FakeDevice,FakeBackend,packet,until

        disconnected=threading.Event()
        class ReadFailingDevice(FakeDevice):
            def read(self,length,timeout):
                if disconnected.is_set():raise OSError('read error')
                return super().read(length,timeout)

        first=ReadFailingDevice();second=FakeDevice(packet(0x10))
        old_backend=FakeBackend();new_backend=FakeBackend()
        worker=XboxInput();worker.use_hidhide=True
        source=INDEX['□'];settings=(frozenset(),20,frozenset({source}))
        worker.turbo.configure_modes(settings[0],settings[2],settings[1])
        self.addCleanup(worker.stop)
        sessions=[Mock(reason=''),Mock(reason='')]
        for session in sessions:session.begin.return_value=Plan({source:(INDEX['×'],False)})
        hiding=[Mock(),Mock()]
        with patch('hid.device',side_effect=[first,second]),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_input.confirm_studio'),patch('xbox_remap_session.Session',side_effect=sessions),patch('hidhide.preflight'),patch('hidhide.prepare_access'),patch('hidhide.Session',side_effect=hiding),patch('hidhide.recover'):
            worker.start(b'fake',backend_factory=lambda:old_backend)
            until(lambda:worker.updates>0)
            first.raw=packet(0x10)
            until(lambda:old_backend.states[-1][0]==0x1000)
            old_backend.receive(30,40)
            until(lambda:bool(first.writes))
            disconnected.set()
            until(lambda:not worker.alive)
            self.assertTrue(worker.input_lost);self.assertEqual(worker.run_error,'read error')
            self.assertFalse(worker.turbo.latched);self.assertFalse(worker.source_active)
            self.assertEqual(old_backend.states[-1],NEUTRAL)
            self.assertEqual(first.writes[0],motor_packet(30,40))
            self.assertEqual(first.writes[-1],motor_packet(0,0))
            self.assertTrue(first.closed);self.assertTrue(old_backend.closed)
            sessions[0].close.assert_called_once();hiding[0].close.assert_called_once()
            worker.start(b'fake',backend_factory=lambda:new_backend)
            until(lambda:worker.updates>0)
            self.assertEqual(worker.turbo.settings[:3],settings)
            self.assertEqual(new_backend.states[-1],NEUTRAL)
            second.raw=packet()
            until(lambda:source not in worker.turbo.down)
            second.raw=packet(0x10)
            until(lambda:new_backend.states[-1][0]==0x1000)
            worker.stop()
        self.assertTrue(second.closed);self.assertTrue(new_backend.closed)
        sessions[1].close.assert_called_once();hiding[1].close.assert_called_once()
