"""Simulated device RAM/flash states after PC reset; no real power operations."""
import itertools,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import test_temporary_remap as fixture
import temporary_remap as t
import xbox_remap_session as x
from driver_state import atomic_json

class PowerRecoveryTests(unittest.TestCase):
    setUp=fixture.TemporaryTests.setUp
    apply=fixture.TemporaryTests.apply
    def restore_state(self,snapshot):
        self.device.rows=list(snapshot.rows);self.device.disabled=snapshot.disabled;self.device.ps=snapshot.ps_shortcut

    def test_pending_xbox_blocks_temporary_retirement_without_io(self):
        self.apply(self.client.read(),'×');record=t.load(self.path);record['phase']='saving'
        atomic_json(t.path_for(self.path),record);t.release(self.path)
        evidence=t.path_for(self.path).read_bytes()
        with patch.object(x,'pending',return_value=True),patch.object(t,'device_operation') as io:
            errors=t.recover_previous([self.path])
        self.assertEqual(len(errors),1);io.assert_not_called()
        self.assertEqual(t.path_for(self.path).read_bytes(),evidence)

    def test_shutdown_restore_does_not_overtake_failed_xbox_cleanup(self):
        self.apply(self.client.read(),'×');evidence=t.path_for(self.path).read_bytes()
        with patch.object(x,'pending',return_value=True),patch.object(self.client,'read') as read:
            with self.assertRaisesRegex(RuntimeError,'Xbox 리맵 복원'):t.restore(self.client,self.path)
            read.assert_not_called()
        self.assertEqual(t.path_for(self.path).read_bytes(),evidence)

    def test_unrelated_xbox_record_does_not_block_selected_device(self):
        original=self.client.read();self.apply(original,'×');t.release(self.path)
        root=Path(self.tmp.name)/'xbox';other=x.Session(b'other',None,root)
        atomic_json(other.file,{'unrelated':'kept'})
        with patch.object(x,'folder',return_value=root),patch.object(t,'device_operation',side_effect=lambda path,fn:fn(self.client)):
            self.assertEqual(t.recover_previous([self.path]),[])
        self.assertEqual(self.client.read(),original);self.assertTrue(other.file.exists())

    def test_reset_matrix_mode_pico_power_and_save_phase(self):
        original=self.client.read();root=Path(self.tmp.name)/'xbox'
        for index,(xbox,power_lost,phase) in enumerate(itertools.product((False,True),(False,True),('temporary','saving','committed'))):
            with self.subTest(xbox=xbox,pico_power_lost=power_lost,phase=phase):
                self.path=('reset-'+str(index)).encode();self.restore_state(original)
                applied=self.apply(original,'×')
                if phase!='temporary':
                    record=t.load(self.path);record['phase']=phase
                    if phase=='committed':
                        record.update(original=t.pack(applied),previous=t.pack(applied),expected=t.pack(applied))
                    atomic_json(t.path_for(self.path),record)
                lease=x.Session(self.path,self.client,root)
                if xbox:lease.begin();lease.release()
                t.release(self.path)
                # A retained Pico keeps RAM. A powered-off Pico loads its saved
                # state: old state for uncommitted cases, new for committed.
                if power_lost:self.restore_state(applied if phase=='committed' else original)
                before_flash=sum(p[2]==0x19 for p in self.device.sent)
                with patch.object(x,'folder',return_value=root),patch('hid.device',return_value=Mock()),patch.object(x,'MacroClient',return_value=self.client),patch('studio_slots.devices',return_value=[{'path':self.path}]),patch.object(t,'device_operation',side_effect=lambda path,fn:fn(self.client)):
                    x.recover_all(connected_only=True,preserve_current=True)
                    after_xbox=self.client.read()
                    self.assertEqual(t.recover_previous([self.path]),[])
                    self.assertFalse(x.pending(self.path));self.assertFalse(t.pending(self.path))
                self.assertEqual(self.client.read(),original if phase=='temporary' else after_xbox)
                self.assertEqual(sum(p[2]==0x19 for p in self.device.sent),before_flash)

if __name__=='__main__':unittest.main()
