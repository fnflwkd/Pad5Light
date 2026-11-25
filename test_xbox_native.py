"""Real Windows native thread/callback tests with fake I/O; no driver opened."""
import ctypes as c
import gc
from pathlib import Path
import threading
import time
import unittest
import weakref
from unittest.mock import Mock,patch
import xbox_backend as backend
import test_xbox as fixtures

class NativeLifetimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(__file__).parent/'work/native_toolchain/DS5LightViGEmClient-test.dll'
        # Required, not skipped: build native/build-vigem.ps1 before this suite.
        loader=c.CDLL;dll=loader(str(path))
        with patch.object(backend.c,'CDLL',return_value=dll):cls.dll=backend.library()
        cls.dll.ds5test_prepare.argtypes=[c.c_void_p,c.c_void_p,c.c_long]
        cls.dll.ds5test_prepare.restype=None
        cls.dll.ds5test_stat.argtypes=[c.c_long];cls.dll.ds5test_stat.restype=c.c_long
    def make_backend(self,mode=0):
        b=backend.XboxBackend.__new__(backend.XboxBackend)
        b.dll=self.dll;b.client=self.dll.vigem_alloc();b.target=self.dll.vigem_target_x360_alloc()
        self.assertTrue(b.client and b.target)
        b.callback=None;b.attached=False
        self.dll.ds5test_prepare(b.client,b.target,mode)
        self.addCleanup(b.close)
        return b
    def test_cancel_pending_io_is_drained_before_join_returns(self):
        b=self.make_backend();b.set_feedback(Mock())
        fixtures.until(lambda:self.dll.ds5test_stat(0)>0)
        b.close()
        self.assertEqual(self.dll.ds5test_stat(1),1);self.assertEqual(self.dll.ds5test_stat(2),1)
        self.assertIsNone(b.callback);self.assertIsNone(b.target);self.assertIsNone(b.client)
    def test_callback_running_during_close_is_joined_before_free(self):
        b=self.make_backend(1);entered=threading.Event();release=threading.Event();returned=threading.Event()
        def receive(*values):entered.set();release.wait(3)
        b.set_feedback(receive);self.assertTrue(entered.wait(2));ref=weakref.ref(b.callback)
        thread=threading.Thread(target=lambda:(b.close(),returned.set()))
        thread.start()
        try:
            self.assertFalse(returned.wait(.04));gc.collect();self.assertIsNotNone(ref())
            self.assertIsNotNone(b.target);self.assertIsNotNone(b.client)
        finally:release.set();thread.join(3)
        self.assertFalse(thread.is_alive());self.assertTrue(returned.is_set())
        gc.collect();self.assertIsNone(ref());self.assertNotIn(b,backend._LIVE)
    def test_synchronous_and_overlapped_feedback_keep_motor_values(self):
        for mode in (1,3):
            with self.subTest(mode=mode):
                b=self.make_backend(mode);values=[];b.set_feedback(lambda *v:values.append(v))
                fixtures.until(lambda:bool(values));self.assertEqual(values,[(123,45)]);b.close()
    def test_disconnected_io_exits_without_busy_loop(self):
        b=self.make_backend(2);b.set_feedback(Mock())
        fixtures.until(lambda:self.dll.ds5light_x360_error(b.target)!=0)
        with self.assertRaisesRegex(RuntimeError,'1167'):b.check_health()
        self.assertEqual(self.dll.ds5test_stat(0),1);b.close()
    def test_incomplete_result_is_cancelled_and_drained(self):
        b=self.make_backend(4);receive=Mock();b.set_feedback(receive)
        fixtures.until(lambda:self.dll.ds5test_stat(2)>0);receive.assert_not_called()
        with self.assertRaises(RuntimeError):b.check_health()
        b.close();self.assertEqual(self.dll.ds5test_stat(1),1)
    def test_double_register_rejected_and_close_is_idempotent(self):
        b=self.make_backend();b.set_feedback(Mock())
        with self.assertRaises(RuntimeError):b.set_feedback(Mock())
        b.close();b.close()
    def test_callback_self_stop_is_rejected_without_freeing_owner(self):
        b=self.make_backend(1);values=[]
        b.set_feedback(lambda *v:values.append(self.dll.ds5light_x360_stop(b.target)))
        fixtures.until(lambda:bool(values));self.assertEqual(values,[0]);self.assertIsNotNone(b.target)
        b.close()
    def test_repeated_sessions_do_not_leak_windows_handles(self):
        k=c.WinDLL('kernel32');k.GetCurrentProcess.restype=c.c_void_p
        k.GetProcessHandleCount.argtypes=[c.c_void_p,c.POINTER(c.c_uint32)]
        def count():
            n=c.c_uint32();self.assertTrue(k.GetProcessHandleCount(k.GetCurrentProcess(),c.byref(n)));return n.value
        b=self.make_backend();b.set_feedback(Mock());b.close();gc.collect();before=count()
        for _ in range(50):
            b=self.make_backend();b.set_feedback(Mock());fixtures.until(lambda:self.dll.ds5test_stat(0)>0);b.close()
        gc.collect();self.assertLessEqual(count(),before+1)
    def test_unsafe_stop_retains_native_owners_and_callback_for_retry(self):
        b=self.make_backend();b.set_feedback(Mock());original=b.dll
        proxy=Mock(wraps=original);proxy.ds5light_x360_stop.return_value=0;b.dll=proxy
        try:
            with self.assertRaises(RuntimeError):b.close()
            self.assertIn(b,backend._LIVE);self.assertIsNotNone(b.callback)
            proxy.vigem_target_free.assert_not_called();proxy.vigem_free.assert_not_called()
        finally:b.dll=original;b.close()
    def test_production_dll_has_safe_abi_and_no_test_exports(self):
        dll=backend.library();self.assertEqual(dll.ds5light_client_abi(),2)
        with self.assertRaises(AttributeError):getattr(dll,'ds5test_prepare')
    def test_native_session_never_opens_a_socket_or_process(self):
        with patch('subprocess.Popen',side_effect=AssertionError('No helper process')),patch('socket.socket',side_effect=AssertionError('No IPC')):
            b=self.make_backend(1);values=[];b.set_feedback(lambda *v:values.append(v))
            fixtures.until(lambda:bool(values));b.close()
    def test_worker_notices_native_failure_with_unchanged_input(self):
        from xbox_input import XboxInput
        w=XboxInput();b=fixtures.FakeBackend();d=fixtures.FakeDevice()
        b.check_health=Mock(side_effect=RuntimeError('native feedback lost'))
        w.start(b'fake',lambda:d,lambda:b);fixtures.until(lambda:not w.alive)
        self.assertEqual(w.run_error,'native feedback lost');self.assertTrue(d.closed)

if __name__=='__main__':unittest.main()
