import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
from test_xbox import fake_process
import xbox_install
from xbox_ui import XboxUI

class UpdaterExitCodeTests(unittest.TestCase):
    def test_registration_removal_success_200(self):
        with patch('xbox_install.subprocess.Popen', return_value=fake_process(200)):
            self.assertEqual(xbox_install.install(True, action='disable_updater', component='hidhide'), 0)

    def test_200_is_not_general_success(self):
        for action in ('check_update', 'uninstall'):
            with self.subTest(action=action), patch('xbox_install.subprocess.Popen', return_value=fake_process(200)):
                with self.assertRaisesRegex(RuntimeError, '200'):
                    xbox_install.install(True, action=action, component='hidhide')

    def test_success_200_still_requires_state_verification(self):
        ui=SimpleNamespace(reboot_gate=Mock(), report_progress=Mock(), driver_reboot=False)
        with patch('updater_state.read_state', return_value={'run_count':1,'tasks':[]}), patch('xbox_install.subprocess.Popen', return_value=fake_process(200)), patch('updater_state.verify', side_effect=RuntimeError('registration remains')) as verify:
            with self.assertRaisesRegex(RuntimeError, 'registration remains'):
                XboxUI.install_component(ui, consented=True, action='disable_updater', component='hidhide')
            verify.assert_called_once_with(False)

    def test_off_button_skips_updater_when_already_off(self):
        ui=SimpleNamespace(reboot_gate=Mock(), report_progress=Mock(), driver_reboot=False)
        with patch('updater_state.read_state', return_value={'run_count':0,'tasks':[]}), patch('xbox_ui.install') as run:
            self.assertEqual(XboxUI.install_component(ui, consented=True, action='disable_updater', component='hidhide'), 0)
            run.assert_not_called()
        ui.reboot_gate.current.assert_not_called()

    def test_off_button_query_failure_does_not_launch_updater(self):
        ui=SimpleNamespace(reboot_gate=Mock(), report_progress=Mock(), driver_reboot=False)
        with patch('updater_state.read_state', side_effect=RuntimeError('query failed')), patch('xbox_ui.install') as run:
            with self.assertRaisesRegex(RuntimeError, 'query failed'):
                XboxUI.install_component(ui, consented=True, action='disable_updater', component='hidhide')
            run.assert_not_called()

    def test_timeout_with_off_verified_completes(self):
        with patch('xbox_install.subprocess.Popen', return_value=fake_process(1460)), patch('updater_state.verify',return_value='OFF') as verify:
            self.assertEqual(xbox_install.install(True,action='disable_updater',component='hidhide'),0)
            verify.assert_called_once_with(False)

    def test_timeout_does_not_claim_success_when_registered(self):
        with patch('xbox_install.subprocess.Popen', return_value=fake_process(1460)), patch('updater_state.verify',side_effect=RuntimeError('still ON')):
            with self.assertRaisesRegex(RuntimeError,'OFF 미확인'):
                xbox_install.install(True,action='disable_updater',component='hidhide')

    def test_failed_cleanup_is_not_success(self):
        with patch('xbox_install.subprocess.Popen', return_value=fake_process(1461)):
            with self.assertRaisesRegex(RuntimeError,'종료 확인 실패'):
                xbox_install.install(True,action='disable_updater',component='hidhide')
