import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
from xbox_ui import XboxUI

class UpdaterControlsTests(unittest.TestCase):
    def test_enable_requires_consent_and_uses_official_installer_path(self):
        ui=NS(busy=False,worker=NS(alive=False),app=NS(closing=False,root=None),submit=Mock(),install_component=Mock(),cancel=None,report_progress=Mock())
        with patch('xbox_ui.messagebox.askyesno',return_value=False):XboxUI.check_updates(ui)
        ui.submit.assert_not_called()
        with patch('xbox_ui.messagebox.askyesno',return_value=True):XboxUI.check_updates(ui)
        self.assertEqual(ui.submit.call_args.args[0],'updater_check');ui.submit.call_args.args[1]()
        self.assertEqual(ui.install_component.call_args.kwargs['action'],'check_update')
        self.assertTrue(ui.install_component.call_args.kwargs['consented'])
    def test_busy_prevents_change(self):
        ui=NS(busy=True)
        with patch('xbox_ui.messagebox.askyesno') as ask:XboxUI.check_updates(ui);ask.assert_not_called()
