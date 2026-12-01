"""Independent Win32 work-area/cache regression; no monitor or device writes."""
import ctypes
import gc
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import ui_viewport as viewport


class NativeCall:
    def __init__(self, fn):self.fn=fn
    def __call__(self,*args):return self.fn(*args)


class Window:
    def wm_frame(self):return '0x1234'
    def winfo_screenwidth(self):return 1280
    def winfo_screenheight(self):return 720


class WorkAreaRetentionTests(unittest.TestCase):
    def fake_user32(self, success=True, monitor=0x5678):
        calls=[]
        def read(handle, ptr):
            calls.append((handle, ptr._obj.size))
            ptr._obj.work.left=-1920;ptr._obj.work.top=-20
            ptr._obj.work.right=0;ptr._obj.work.bottom=1020
            return success
        user=SimpleNamespace(MonitorFromWindow=NativeCall(lambda hwnd,flags:monitor),
                             GetMonitorInfoW=NativeCall(read))
        return user,calls

    def test_repeated_work_area_does_not_retain_structure_types(self):
        user,calls=self.fake_user32()
        with patch.object(ctypes,'windll',SimpleNamespace(user32=user)):
            gc.collect();before=len(ctypes._pointer_type_cache)
            for _ in range(250):
                self.assertEqual(viewport.work_area(Window()),(-1920,-20,1920,1040))
            gc.collect();growth=len(ctypes._pointer_type_cache)-before
        self.assertLessEqual(growth,1, f'{growth} pointer types retained for 250 identical work_area calls')
        self.assertEqual(len(calls),250)
        self.assertEqual(len({size for _,size in calls}),1)
        self.assertEqual(calls[0][1],40)

    def test_geometry_is_read_each_time_without_caching_monitor_result(self):
        user,calls=self.fake_user32()
        with patch.object(ctypes,'windll',SimpleNamespace(user32=user)):
            first=viewport.work_area(Window())
            def changed(handle,ptr):
                ptr._obj.work.left=200;ptr._obj.work.top=100
                ptr._obj.work.right=1480;ptr._obj.work.bottom=820
                return True
            user.GetMonitorInfoW=NativeCall(changed)
            self.assertEqual(viewport.work_area(Window()),(200,100,1280,720))
        self.assertEqual(first,(-1920,-20,1920,1040))
        self.assertEqual(len(calls),1)

    def test_missing_monitor_or_failed_api_keeps_screen_fallback(self):
        for success,monitor in ((False,0x5678),(True,0)):
            with self.subTest(success=success,monitor=monitor):
                user,_=self.fake_user32(success,monitor)
                with patch.object(ctypes,'windll',SimpleNamespace(user32=user)):
                    self.assertEqual(viewport.work_area(Window()),(0,0,1280,720))

    def test_invalid_window_handle_keeps_screen_fallback(self):
        user,_=self.fake_user32()
        window=Window();window.wm_frame=lambda:'gone'
        with patch.object(ctypes,'windll',SimpleNamespace(user32=user)):
            self.assertEqual(viewport.work_area(window),(0,0,1280,720))


if __name__=='__main__':unittest.main(verbosity=2)
