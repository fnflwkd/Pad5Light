"""Output safety tests use fake DLLs/backends and never actuate a real pad."""

import ctypes
import threading
import time
import unittest
from unittest.mock import patch

from xinput_output import (
    ERROR_DEVICE_NOT_CONNECTED, RumbleOutput, XInputBackend, XInputError,
    _Gamepad, _State, _Vibration,
)


class FakeBackend:
    def __init__(self):
        self.connected = {0, 1}
        self.calls = []
        self.failure = None
        self.lock = threading.Lock()

    def is_connected(self, slot):
        return slot in self.connected

    def set_state(self, slot, low, high):
        with self.lock:
            if slot not in self.connected:
                raise XInputError(ERROR_DEVICE_NOT_CONNECTED, "fake set", slot)
            if self.failure is not None:
                raise XInputError(self.failure, "fake set", slot)
            self.calls.append((slot, low, high))

    def history(self):
        with self.lock:
            return list(self.calls)


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def eventually(condition):
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.002)
    raise AssertionError("output worker did not reach expected state")


class OutputLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.backend = FakeBackend()
        self.clock = FakeClock()
        self.output = RumbleOutput(self.backend, update_interval=0.005,
                                   stale_timeout=0.040, clock=self.clock)
        self.addCleanup(self.output.close)

    def start_motor(self):
        self.output.arm(0)
        self.assertTrue(self.output.submit(1.0, 0.5))
        eventually(lambda: (0, 65535, 32768) in self.backend.history())

    def test_explicit_arm_normalization_and_stop(self):
        self.assertFalse(self.output.submit(1.0, 1.0))
        self.assertEqual(self.backend.history(), [])
        self.start_motor()
        self.output.stop("capture error")
        self.assertEqual(self.backend.history()[-1], (0, 0, 0))
        self.assertFalse(self.output.snapshot().armed)
        self.assertEqual(self.output.snapshot().reason, "capture error")
        count = len(self.backend.history())
        self.assertFalse(self.output.submit(1.0, 1.0))
        time.sleep(0.020)
        self.assertEqual(len(self.backend.history()), count)

    def test_watchdog_expires_without_capture_callback(self):
        self.start_motor()
        self.clock.now += 0.041
        eventually(lambda: not self.output.snapshot().armed)
        self.assertEqual(self.output.snapshot().reason, "stale input")
        self.assertEqual(self.backend.history()[-1], (0, 0, 0))
        self.assertFalse(self.output.submit(1.0, 1.0))
        self.output.arm(0)
        self.assertTrue(self.output.submit(0.5, 0.5))

    def test_waiting_for_first_input_keeps_zero(self):
        self.output.arm(0)
        self.clock.now += 1.0
        time.sleep(0.020)
        self.assertTrue(self.output.snapshot().armed)
        self.assertTrue(all(low == high == 0 for _, low, high in self.backend.history()))

    def test_disconnect_disarms_until_explicit_rearm(self):
        self.start_motor()
        self.backend.connected.clear()
        eventually(lambda: not self.output.snapshot().armed)
        self.assertEqual(self.output.snapshot().reason, "output error")
        self.assertIn("1167", self.output.snapshot().error)
        self.assertTrue(self.output.snapshot().endpoint_absent)
        self.assertEqual(self.output.snapshot().low_frequency, 65535)
        self.backend.connected.add(0)
        count = len(self.backend.history())
        time.sleep(0.020)
        self.assertEqual(len(self.backend.history()), count)
        self.assertFalse(self.output.submit(1.0, 1.0))
        self.output.arm(0)
        self.assertEqual(self.backend.history()[-1], (0, 0, 0))
        self.assertIsNone(self.output.snapshot().error)
        self.assertFalse(self.output.snapshot().endpoint_absent)

    def test_zero_failure_is_visible_and_retried_before_switching_slot(self):
        self.start_motor()
        self.backend.failure = 5
        self.output.stop()
        self.assertFalse(self.output.snapshot().armed)
        self.assertIn("5", self.output.snapshot().error)
        self.assertFalse(self.output.snapshot().endpoint_absent)
        self.assertEqual(self.output.snapshot().low_frequency, 65535)
        with self.assertRaises(OSError):
            self.output.arm(1)
        self.backend.failure = None
        self.output.arm(1)
        self.assertEqual(self.backend.history()[-2:], [(0, 0, 0), (1, 0, 0)])

    def test_stale_future_and_invalid_values_stop_output(self):
        for values, kwargs, raises in [
            ((1.0, 1.0), {"captured_at": 99.0}, False),
            ((1.0, 1.0), {"captured_at": 101.0}, True),
            ((float("nan"), 0.0), {}, True),
            ((float("inf"), 0.0), {}, True),
            ((-0.1, 0.0), {}, True),
            ((1.1, 0.0), {}, True),
            ((True, 0.0), {}, True),
        ]:
            with self.subTest(values=values, kwargs=kwargs):
                self.start_motor()
                if raises:
                    with self.assertRaises(ValueError):
                        self.output.submit(*values, **kwargs)
                else:
                    self.assertFalse(self.output.submit(*values, **kwargs))
                self.assertFalse(self.output.snapshot().armed)
                self.assertEqual(self.backend.history()[-1], (0, 0, 0))

    def test_out_of_order_input_cannot_refresh_deadline(self):
        self.start_motor()
        self.clock.now += 0.010
        self.assertFalse(self.output.submit(0.2, 0.2, captured_at=99.999))
        self.clock.now += 0.031
        eventually(lambda: not self.output.snapshot().armed)
        self.assertEqual(self.output.snapshot().reason, "stale input")

    def test_equal_helper_timestamp_is_allowed_but_cannot_renew_expiry(self):
        self.start_motor()
        self.clock.now += .020
        self.assertTrue(self.output.submit(.5, .25, captured_at=100.))
        self.assertAlmostEqual(self.output.snapshot().last_input_age, .020)
        self.clock.now += .021
        eventually(lambda: not self.output.snapshot().armed)
        self.assertEqual(self.output.snapshot().reason, 'stale input')
        self.assertEqual(self.backend.history()[-1], (0, 0, 0))

    def test_default_clock_accepts_real_qpc_timestamp(self):
        output = RumbleOutput(self.backend)
        try:
            output.arm(0)
            self.assertTrue(output.submit(.5, .25, captured_at=time.perf_counter()))
            self.assertGreaterEqual(output.snapshot().last_input_age, 0.)
        finally:
            output.close()
        self.assertEqual(self.backend.history()[-1], (0, 0, 0))

    def test_arm_failure_does_not_enable_output(self):
        with self.assertRaises(XInputError):
            self.output.arm(3)
        self.assertFalse(self.output.snapshot().armed)
        self.assertEqual(self.output.snapshot().reason, "arm failed")
        self.assertFalse(self.output.submit(1, 1))
        self.assertEqual(self.backend.history(), [])

    def test_close_is_idempotent_and_rejects_rearm(self):
        self.start_motor()
        self.output.close()
        self.assertTrue(self.output.snapshot().closed)
        self.assertFalse(self.output._thread.is_alive())
        self.assertEqual(self.backend.history()[-1], (0, 0, 0))
        count = len(self.backend.history())
        self.output.close()
        self.assertEqual(len(self.backend.history()), count)
        with self.assertRaises(RuntimeError):
            self.output.arm(0)

    def test_stop_retries_failed_zero_after_worker_is_closed(self):
        self.start_motor()
        self.backend.failure = 5
        self.output.close()
        self.assertTrue(self.output.snapshot().closed)
        self.assertEqual(self.output.snapshot().low_frequency, 65535)
        self.backend.failure = None
        self.output.stop('retry zero after close')
        self.assertEqual(self.backend.history()[-1], (0, 0, 0))
        self.assertEqual(self.output.snapshot().low_frequency, 0)
        self.assertEqual(self.output.snapshot().high_frequency, 0)
        self.assertIn('5', self.output.snapshot().error)
        self.assertFalse(self.output._thread.is_alive())

    def test_disconnect_is_reported_without_claiming_zero_was_delivered(self):
        self.start_motor()
        self.backend.connected.clear()
        self.output.close()
        state = self.output.snapshot()
        self.assertTrue(state.closed)
        self.assertFalse(state.armed)
        self.assertTrue(state.endpoint_absent)
        self.assertEqual((state.low_frequency, state.high_frequency), (65535, 32768))
        self.assertFalse(self.output._thread.is_alive())
        # A later generic error is not evidence that the endpoint is absent.
        self.backend.connected.add(0)
        self.backend.failure = 5
        self.output.stop('retry')
        self.assertFalse(self.output.snapshot().endpoint_absent)
        self.backend.failure = None
        self.output.stop('retry')
        self.assertEqual(self.output.snapshot().low_frequency, 0)

    def test_invalid_timing_and_slot(self):
        for interval, timeout in [(0, 1), (-1, 1), (0.1, 0.1), (0.1, float("nan"))]:
            with self.subTest(interval=interval, timeout=timeout):
                with self.assertRaises(ValueError):
                    RumbleOutput(self.backend, update_interval=interval, stale_timeout=timeout)
        for slot in (-1, 4, True, 0.0):
            with self.assertRaises(ValueError):
                self.output.arm(slot)

    def test_stop_serializes_with_inflight_write(self):
        entered, release, stopped = threading.Event(), threading.Event(), threading.Event()
        original = self.backend.set_state

        def delayed(slot, low, high):
            if low:
                entered.set()
                if not release.wait(1.0):
                    raise RuntimeError("test timed out")
            original(slot, low, high)

        self.backend.set_state = delayed
        self.output.arm(0)
        self.output.submit(1.0, 0.5)
        self.assertTrue(entered.wait(1.0))

        def stop():
            self.output.stop()
            stopped.set()

        thread = threading.Thread(target=stop)
        thread.start()
        try:
            self.assertFalse(stopped.wait(0.010))
            release.set()
            self.assertTrue(stopped.wait(1.0))
        finally:
            release.set()
            thread.join(1.0)
        count = len(self.backend.history())
        time.sleep(0.020)
        self.assertEqual(self.backend.history()[-1], (0, 0, 0))
        self.assertEqual(len(self.backend.history()), count)


class FakeFunction:
    def __init__(self, callback):
        self.callback = callback

    def __call__(self, *args):
        return self.callback(*args)


class BackendContractTests(unittest.TestCase):
    def test_fixed_width_abi_and_dword_return_codes(self):
        self.assertEqual(ctypes.sizeof(_Gamepad), 12)
        self.assertEqual(ctypes.sizeof(_State), 16)
        self.assertEqual(ctypes.sizeof(_Vibration), 4)
        calls = []
        result = [0]

        def set_state(slot, pointer):
            value = ctypes.cast(pointer, ctypes.POINTER(_Vibration)).contents
            calls.append((slot, value.low_frequency, value.high_frequency))
            return result[0]

        class Library:
            XInputGetState = FakeFunction(lambda slot, state: 0 if slot in (0, 2) else 1167)
            XInputSetState = FakeFunction(set_state)

        with patch("xinput_output.os.name", "nt"), patch("xinput_output.ctypes.WinDLL", return_value=Library(), create=True) as loader:
            backend = XInputBackend()
            loader.assert_called_once_with("xinput1_4.dll", winmode=0x00000800)
        self.assertEqual(backend.connected_slots(), [0, 2])
        self.assertEqual(calls, [])
        backend.set_state(2, 65535, 123)
        self.assertEqual(calls, [(2, 65535, 123)])
        result[0] = 5
        with self.assertRaises(XInputError) as error:
            backend.set_state(0, 0, 0)
        self.assertEqual(error.exception.code, 5)
        backend._get_state = lambda *args: 87
        with self.assertRaises(XInputError) as error:
            backend.is_connected(0)
        self.assertEqual(error.exception.code, 87)
        for values in ((-1, 0), (0, 65536), (0.5, 0), (True, 0)):
            with self.assertRaises(ValueError):
                backend.set_state(0, *values)


if __name__ == "__main__":
    unittest.main()
