import ctypes as C
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from keyboard_preview import Header,Key,KeyboardPreview,key_name

class KeyboardPreviewTests(unittest.TestCase):
    def test_numpad_distinction(self):
        self.assertEqual(key_name(101,76,0),'NUM5')
        self.assertEqual(key_name(12,76,0),'NUM5')
        self.assertEqual(key_name(53,6,0),'5')
        self.assertEqual(key_name(13,28,2),'NUMENTER')
        self.assertEqual(key_name(13,28,0),'ENTER')
    def test_actual_device_filter_repeat_and_release(self):
        p=KeyboardPreview();p.allowed={123};p.old=1;received=[];p.emit=received.append
        data=bytes(Header(1,C.sizeof(Header)+C.sizeof(Key),123,0))+bytes(Key(76,0,0,101,0,0))
        def read(handle,command,buf,size,header_size):
            C.cast(size,C.POINTER(C.c_uint))[0]=len(data)
            if buf:C.memmove(buf,data,len(data));return len(data)
            return 0
        p.user=SimpleNamespace(GetRawInputData=read,CallWindowProcW=Mock(return_value=0))
        p.proc(1,0xff,0,1);p.proc(1,0xff,0,1)
        self.assertEqual(received,['NUM5'])
        data=bytes(Header(1,len(data),123,0))+bytes(Key(76,1,0,101,0,0));p.proc(1,0xff,0,1)
        data=bytes(Header(1,len(data),999,0))+bytes(Key(76,0,0,101,0,0));p.proc(1,0xff,0,1)
        self.assertEqual(received,['NUM5'])
        data=bytes(Header(1,len(data),123,0))+bytes(Key(76,0,0,101,0,0));p.proc(1,0xff,0,1)
        self.assertEqual(received,['NUM5','NUM5']);self.assertFalse(p.error)
    def test_stop_unregisters_and_restores_window(self):
        p=KeyboardPreview();p.old=123;p.hwnd=456;p.held.add(1);p.registered=True
        p.user=SimpleNamespace(RegisterRawInputDevices=Mock(return_value=True),SetWindowLongPtrW=Mock())
        p.stop();p.stop()
        p.user.RegisterRawInputDevices.assert_called_once();p.user.SetWindowLongPtrW.assert_called_once_with(456,-4,123)
        self.assertIsNone(p.old);self.assertFalse(p.held)
    def test_wndproc_cleanup_does_not_remove_a_registration_we_never_owned(self):
        p=KeyboardPreview();p.old=123;p.hwnd=456
        p.user=SimpleNamespace(RegisterRawInputDevices=Mock(),SetWindowLongPtrW=Mock())
        self.assertTrue(p.stop())
        p.user.RegisterRawInputDevices.assert_not_called()
        p.user.SetWindowLongPtrW.assert_called_once_with(456,-4,123)
