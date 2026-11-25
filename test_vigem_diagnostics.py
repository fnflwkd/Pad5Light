import ctypes as c
import unittest
from unittest.mock import Mock,patch
from pathlib import Path
import xbox_backend as xb

class CreationDiagnosticsTests(unittest.TestCase):
    def test_windows_error_detail_is_reported(self):
        with self.assertRaisesRegex(RuntimeError,'Windows 5'):
            xb.check(0xE0000017,'create',5)
    def test_other_codes_do_not_report_stale_windows_error(self):
        with self.assertRaises(RuntimeError) as caught:xb.check(0xE0000002,'create',5)
        self.assertNotIn('Windows',str(caught.exception))
    def test_success_ignores_stale_windows_error(self):
        xb.check(xb.SUCCESS,'create',5)
    def test_creation_error_keeps_detail_after_cleanup(self):
        dll=Mock();dll.vigem_alloc.return_value=1;dll.vigem_target_x360_alloc.return_value=2;dll.vigem_connect.return_value=xb.SUCCESS
        def fail(*args):c.set_last_error(5);return 0xE0000017
        dll.vigem_target_add.side_effect=fail;dll.vigem_disconnect.side_effect=lambda *args:c.set_last_error(6)
        with patch.object(xb,'library',return_value=dll):
            with self.assertRaisesRegex(RuntimeError,'Windows 5'):xb.XboxBackend()
        dll.vigem_target_free.assert_called_once_with(2);dll.vigem_free.assert_called_once_with(1)
        self.assertFalse(xb.pending_cleanup())
    def test_real_native_invalid_handle_preserves_windows_error(self):
        dll=c.CDLL(str(Path('work/native_toolchain/DS5LightViGEmClient-test.dll').resolve()),use_last_error=True)
        with patch.object(xb.c,'CDLL',return_value=dll):dll=xb.library()
        dll.ds5test_prepare.argtypes=[c.c_void_p,c.c_void_p,c.c_long];dll.ds5test_prepare.restype=None
        client=dll.vigem_alloc();target=dll.vigem_target_x360_alloc()
        try:
            dll.ds5test_prepare(client,target,0);c.set_last_error(1234)
            code=dll.vigem_target_add(client,target);error=c.get_last_error()
            self.assertEqual(code,0xE0000017);self.assertEqual(error,6)
        finally:dll.vigem_target_free(target);dll.vigem_free(client)

if __name__=='__main__':unittest.main()
