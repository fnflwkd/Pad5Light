import unittest
from dataclasses import replace
from types import SimpleNamespace
import numpy as np
from core import Controls
from live_gain import GainMailbox
from unified_session import SessionLease, UnifiedSession
from studio_pipeline import StudioSettings
from bridge_pipeline import BridgePipeline
from xinput_pipeline import HapticsPipeline


class LiveGainTests(unittest.TestCase):
    def test_both_real_pipelines_apply_latest_gain_without_reset(self):
        pcm = (np.sin(np.arange(480)[:, None] * .03) * np.array([[20000, 10000]])).astype(np.int16)
        for factory in (BridgePipeline, HapticsPipeline):
            with self.subTest(factory=factory):
                mailbox = GainMailbox(); mailbox.lease = SessionLease(1)
                actual = mailbox.wrap(factory)(Controls(bypass=True), StudioSettings())
                expected = factory(Controls(bypass=True), StudioSettings())
                actual.process(pcm); expected.process(pcm)
                analysis, waveform = actual.inner.processing.analysis, actual.inner.processing.waveform
                self.assertTrue(mailbox.offer(120, 1.6)); self.assertTrue(mailbox.offer(170, 1.9))
                self.assertEqual(actual.inner.processing.studio.intensity, 100)
                expected.processing.studio = replace(expected.processing.studio, intensity=170, haptics_gain=1.9)
                a, b = actual.process(pcm), expected.process(pcm)
                if factory is BridgePipeline:self.assertEqual(a.data, b.data)
                else:self.assertEqual(a, b)
                self.assertIs(actual.inner.processing.analysis, analysis)
                self.assertIs(actual.inner.processing.waveform, waveform)
                mailbox.offer(0, 1.)
                mailbox.lease.invalidate()
                self.assertFalse(mailbox.offer(200, 2.))
                actual.process(pcm)
                self.assertEqual(actual.inner.processing.studio.intensity, 170)

    def test_session_gate_rejects_old_generation_selection_and_stop(self):
        session = UnifiedSession({}, selected='xinputlight')
        mailbox = GainMailbox(); mailbox.lease = SessionLease(4)
        session._owner = SimpleNamespace(request_gains=mailbox.offer)
        session._lease = mailbox.lease
        session._set(generation=4, phase='running', active='xinputlight', owner_mode='xinputlight')
        self.assertFalse(session.request_gains('xinputlight', 3, 120, 1.5))
        self.assertTrue(session.request_gains('xinputlight', 4, 120, 1.5))
        session.select('ds5bridgelight')
        self.assertFalse(session.request_gains('xinputlight', 4, 120, 1.5))
        session.select('xinputlight');mailbox.lease.invalidate()
        self.assertFalse(session.request_gains('xinputlight', 4, 120, 1.5))

    def test_invalid_request_does_not_replace_pending(self):
        mailbox = GainMailbox();mailbox.lease = SessionLease(1)
        mailbox.offer(120, 1.5)
        for intensity, gain in ((201, 1.), (True, 1.), (100, float('nan')), (100, 0.)):
            with self.assertRaises(ValueError):mailbox.offer(intensity, gain)
        self.assertEqual(mailbox._pending, (120, 1.5))
