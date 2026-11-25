import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import watchdog_service as watchdog
import test_xbox as fixtures
from xbox_input import XboxInput
from xbox_rumble import Rumble,packet


class LifecycleTests(unittest.TestCase):
    def test_sustained_rumble_resumes_without_new_callback(self):
        r=Rumble();d=fixtures.FakeDevice();r.receive(100,150);r.pump(d,1)
        r.pump(d,2,True);r.pump(d,3)
        self.assertEqual(d.writes,[packet(100,150),packet(0,0),packet(100,150)])
    def test_stop_received_during_pause_prevents_resume(self):
        r=Rumble();d=fixtures.FakeDevice();r.receive(100,150);r.pump(d,1)
        r.pump(d,2,True);r.receive(0,0);r.pump(d,3)
        self.assertEqual(d.writes,[packet(100,150),packet(0,0)])
    def test_stop_does_not_erase_input_failure(self):
        w=XboxInput()
        def fail():w.stop_event.set();raise RuntimeError('fixture input failure')
        w.start(b'fake',fail,fixtures.FakeBackend);fixtures.until(lambda:not w.alive);w.stop()
        self.assertEqual(w.status,'fixture input failure');self.assertEqual(w.mode_label,'OFF')
