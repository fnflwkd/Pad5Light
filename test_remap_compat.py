import unittest,tempfile
from pathlib import Path
from unittest.mock import patch,Mock
import temporary_remap as temp
from device_settings import save_current
from remap_connection import apply_common_connected,Applied

class DeviceScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch('temporary_remap.folder',return_value=Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        temp.path_for(b'A').write_text('{}')
    def test_pending_scope_keeps_unknown_global_check(self):
        self.assertTrue(temp.pending());self.assertTrue(temp.pending(b'A'));self.assertFalse(temp.pending(b'B'))
    def test_profile_save_other_device_reaches_validation(self):
        c=Mock();c.studio.firmware.side_effect=ValueError('firmware validation reached')
        with self.assertRaisesRegex(ValueError,'firmware validation'):save_current(c,{},self.tmp.name,path=b'B')
        c.studio.firmware.assert_called_once()
    def test_same_device_still_blocks_before_io(self):
        c=Mock()
        with self.assertRaisesRegex(RuntimeError,'임시 리맵'):save_current(c,{},self.tmp.name,path=b'A')
        c.studio.firmware.assert_not_called()
        with patch('remap_connection.device_operation') as op:
            with self.assertRaisesRegex(RuntimeError,'임시 리맵'):apply_common_connected(b'A',None,[],0,False,self.tmp.name)
            op.assert_not_called()
    def test_common_apply_other_device_is_not_blocked(self):
        snapshot=Mock()
        with patch('remap_connection.device_operation',return_value=(snapshot,1)) as op,patch('remap_connection.ensure_connected',return_value=Applied(snapshot,'done')):
            result=apply_common_connected(b'B',None,[],0,False,self.tmp.name)
        op.assert_called_once();self.assertIs(result.snapshot,snapshot)

if __name__=='__main__':unittest.main()
