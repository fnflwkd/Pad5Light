import unittest,threading
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
from xbox_ui import XboxUI
from xbox_install import DriverCancelled,install

class ManualPolicyTests(unittest.TestCase):
    def ui(self):return NS(reboot_gate=Mock(),report_progress=Mock(),driver_reboot=False)
    def test_install_finishes_with_auto_registration_off(self):
        ui=self.ui()
        with patch('xbox_ui.install',side_effect=[0,0]) as run,patch('updater_state.verify',side_effect=[RuntimeError('registered'),'OFF']):
            XboxUI.install_component(ui,consented=True,component='hidhide',action='install')
        self.assertEqual([c.kwargs['action'] for c in run.call_args_list],['install','disable_updater'])
    def test_manual_update_cleans_before_and_after(self):
        ui=self.ui()
        with patch('xbox_ui.install',side_effect=[0,203,0]) as run,patch('updater_state.verify',side_effect=[RuntimeError('registered'),'OFF',RuntimeError('recreated'),'OFF']):
            XboxUI.install_component(ui,consented=True,component='hidhide',action='check_update')
        self.assertEqual([c.kwargs['action'] for c in run.call_args_list],['disable_updater','check_update','disable_updater'])
        self.assertTrue(ui.driver_reboot);ui.reboot_gate.mark.assert_called_once()
    def test_failed_update_still_cleans_registration(self):
        ui=self.ui()
        with patch('xbox_ui.install',side_effect=[RuntimeError('network'),0]) as run,patch('updater_state.verify',side_effect=['OFF',RuntimeError('registered'),'OFF']):
            with self.assertRaisesRegex(RuntimeError,'network'):XboxUI.install_component(ui,consented=True,component='hidhide',action='check_update')
        self.assertEqual(run.call_args.kwargs['action'],'disable_updater')
    def test_cleanup_failure_is_not_success(self):
        with patch('xbox_ui.install',side_effect=[0,RuntimeError('UAC denied')]),patch('updater_state.verify',side_effect=RuntimeError('registered')):
            with self.assertRaisesRegex(RuntimeError,'차단 미확인'):XboxUI.install_component(self.ui(),consented=True,component='hidhide',action='install')
    def test_no_consent_or_precancel_never_changes_policy(self):
        for consent,cancel in [(False,None),(True,threading.Event())]:
            if cancel:cancel.set()
            with patch('xbox_ui.install') as run,patch('updater_state.verify') as verify:
                with self.assertRaises((PermissionError,DriverCancelled)):XboxUI.install_component(self.ui(),consented=consent,cancel=cancel,component='hidhide',action='check_update')
                run.assert_not_called();verify.assert_not_called()
    def test_enable_action_removed(self):
        with self.assertRaises(ValueError):install(consented=True,component='hidhide',action='enable_updater')
    def test_already_off_does_not_run_extra_updater(self):
        with patch('xbox_ui.install',return_value=202) as run,patch('updater_state.verify',return_value='OFF'):
            XboxUI.install_component(self.ui(),consented=True,component='hidhide',action='check_update')
        run.assert_called_once_with(consented=True,component='hidhide',action='check_update')
