"""QA 1.3.4 physical-owner contracts at the integrated output barrier.

Only fake HID/keyboard transports are used; these are not device checks.
"""
from types import SimpleNamespace as NS
import threading
import unittest
from unittest.mock import Mock, patch

from connection_recovery import Recovery, RecoveryResult, request
from mute_shortcut import ShortcutMonitor
from task_exclusion import management_reason
from unified_desktop import DesktopResources
from xbox_input import XboxInput


class DeferredThread:
    made = []

    def __init__(self, *, target, name, daemon):
        self.target = target
        self.live = False
        self.made.append(self)

    def start(self):self.live = True
    def is_alive(self):return self.live
    def finish(self):
        try:self.target()
        finally:self.live = False


class OwnerBarrierTests(unittest.TestCase):
    def setUp(self):
        DeferredThread.made = []
        self.shortcut = ShortcutMonitor()
        self.worker = XboxInput()
        self.app = NS(
            closing=False, engine=None, status=Mock(), root=Mock(),
            studio_window=NS(cancel_pending=Mock(), startup_id=None, busy=False),
            remap_panel=NS(stop_preview=Mock(return_value=True), busy=False),
            shortcut=self.shortcut,
            xbox=NS(disable=Mock(), worker=self.worker, busy=False),
            battery=NS(busy=False), recovery_active=False, recovery_thread=None)
        self.resources = DesktopResources(self.app)

    def test_shortcut_close_failure_is_a_latched_barrier_until_explicit_retry(self):
        device = Mock()
        device.close.side_effect = OSError('retained HID')
        self.shortcut.pending_device = device
        self.resources.begin()
        ready, error = self.resources.poll()
        self.assertFalse(ready)
        self.assertIn('retained HID', error)
        self.assertIs(self.shortcut.pending_device, device)
        attempts = device.close.call_count
        device.close.side_effect = None
        self.assertEqual(self.resources.poll(), (False, error))
        self.assertEqual(device.close.call_count, attempts)
        self.resources.begin()
        self.assertEqual(self.resources.poll(), (True, ''))
        self.assertIsNone(self.shortcut.pending_device)

    def test_xbox_failed_handle_blocks_transition_then_retries_exact_owner(self):
        device = Mock()
        device.close.side_effect = OSError('owned Xbox handle')
        self.worker.retain_failed_device(device, OSError('owned Xbox handle'))
        with patch('unified_desktop.threading.Thread', DeferredThread), \
             patch('xbox_input.recover_pending'), \
             patch('xbox_remap_session.recover_all') as restore_remap, \
             patch('hidhide.recover_all'):
            self.resources.begin()
            self.assertEqual(self.resources.poll(), (False, ''))
            DeferredThread.made[-1].finish()
            ready, error = self.resources.poll()
            self.assertFalse(ready)
            self.assertIn('owned Xbox handle', error)
            self.assertIs(self.worker.pending_device, device)
            restore_remap.assert_not_called()
            device.close.side_effect = None
            self.resources.begin()
            self.assertEqual(self.resources.poll(), (False, ''))
            DeferredThread.made[-1].finish()
            self.assertEqual(self.resources.poll(), (True, ''))
        self.assertIsNone(self.worker.pending_device)
        self.assertEqual(device.close.call_count, 2)

    def test_retained_shortcut_blocks_normal_controls_but_not_explicit_recovery(self):
        self.shortcut.pending_device = Mock()
        self.app.output_management_reason = lambda **kwargs: ''
        self.app.output_recovery_reason = lambda: ''
        self.assertIn('단축키', management_reason(self.app, readonly=True))
        with patch('connection_recovery.Recovery') as recover:
            request(self.app)
        recover.assert_called_once_with(self.app)

    def test_wrong_output_gate_has_priority_over_retained_ds5_cleanup(self):
        self.shortcut.pending_device = Mock()
        self.app.output_management_reason = lambda **kwargs: 'XInput owner active'
        self.app.output_recovery_reason = lambda: 'XInput owner active'
        self.assertEqual(management_reason(self.app, readonly=True), 'XInput owner active')
        with patch('connection_recovery.Recovery') as recover:
            request(self.app)
        recover.assert_not_called()


class RecoveryMergeTests(unittest.TestCase):
    def test_no_slot_result_waits_for_barrier_and_close_cancels_late_refresh(self):
        app = NS(closing=False, _close_requested=False, status=Mock(), root=Mock(),
                 output_cleanup_pending=Mock(return_value=True),
                 studio_window=NS(discover=Mock()), remap_panel=Mock(),
                 xbox=NS(worker=NS(path=b'owned', run_error=None, clear_cleanup_kinds=Mock())))
        recovery = Recovery.__new__(Recovery)
        recovery.app = app
        recovery.cancel = threading.Event()
        recovery.thread = None
        recovery.refresh(RecoveryResult(b'owned', restored_saved_profile=False))
        self.assertFalse(recovery.refresh_started)
        self.assertFalse(recovery.restored_saved_profile)
        self.assertIn('슬롯 번호', app.status.set.call_args.args[0])
        app.studio_window.discover.assert_not_called()
        app._close_requested = True
        recovery._tick()
        app._close_requested = False
        app.output_cleanup_pending.return_value = False
        recovery.begin_refresh()
        app.studio_window.discover.assert_not_called()
        self.assertEqual(recovery.phase, 'done')
        self.assertTrue(recovery.cancel.is_set())


class DeferredXboxFollowupTests(unittest.TestCase):
    def owner(self):
        from test_xbox import StandaloneDriverTests
        owner = StandaloneDriverTests().make_ui()
        panel = owner.app.studio_window
        panel.device.current = lambda:0
        panel.paths = [b'owned']
        panel.connected = True
        panel.refresh_slot_match_after_xbox = Mock(return_value=True)
        owner.app.sync_shortcut = Mock()
        owner.app.intent_generation = 7
        owner.session_output_intent = 7
        owner.shortcut_restore_path = b'owned'
        owner.slot_match_xbox_path = b'owned'
        owner.worker.path = b'owned'
        return owner

    def test_normal_same_intent_stop_preserves_standalone_followups(self):
        owner = self.owner()
        owner.tick()
        owner.app.sync_shortcut.assert_called_once_with()
        owner.app.studio_window.refresh_slot_match_after_xbox.assert_called_once_with(b'owned')

    def test_whole_stop_or_output_change_retires_late_followups(self):
        owner = self.owner()
        owner.app.intent_generation += 1
        owner.tick()
        owner.app.sync_shortcut.assert_not_called()
        owner.app.studio_window.refresh_slot_match_after_xbox.assert_not_called()
        self.assertIsNone(owner.shortcut_restore_path)
        self.assertIsNone(owner.slot_match_xbox_path)


if __name__ == '__main__':unittest.main()
