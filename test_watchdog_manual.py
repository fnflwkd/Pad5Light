import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace as NS
import tkinter as tk
import watchdog_service as w
from xbox_troubleshoot_ui import TroubleshootWindow

class StopTests(unittest.TestCase):
    def test_stop_verified_and_logging_failure_safe(self):
        with patch.object(w,'state',side_effect=[{'State':'Running'},{'State':'Stopped'}]),patch.object(w,'control') as c:
            w.ensure_stopped(Mock(side_effect=ValueError()));c.assert_called_once_with('stop')
    def test_already_off_skips_uac(self):
        with patch.object(w,'state',return_value={'State':'Stopped'}),patch.object(w,'control') as c:w.ensure_stopped();c.assert_not_called()
    def test_failed_stop_not_reported_success(self):
        with patch.object(w,'state',return_value={'State':'Running'}),patch.object(w,'control'):
            with self.assertRaises(RuntimeError):w.ensure_stopped()
    def test_cancel_propagated(self):
        with patch.object(w,'state',return_value={'State':'Running'}),patch.object(w,'control',side_effect=w.Cancelled()):
            with self.assertRaises(w.Cancelled):w.ensure_stopped()
    def test_stop_script_targets_only_watchdog(self):
        import base64
        with patch.object(w.subprocess,'run',return_value=NS(returncode=0)) as run:
            w.control('stop')
            outer=run.call_args.args[0][-1];encoded=outer.split("'-EncodedCommand','")[1].split("'")[0]
            script=base64.b64decode(encoded).decode('utf-16le')
            self.assertIn('Stop-Service -InputObject $s',script);self.assertIn("WaitForStatus('Stopped'",script);self.assertIn(w.SERVICE,script);self.assertNotIn('Set-Service',script)

class WindowTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
        self.owner=NS(app=NS(root=self.root,closing=False),worker=NS(alive=False),busy=False,submit=Mock(),report_progress=Mock())
        self.ui=TroubleshootWindow(self.owner)
    def test_on_off_unknown_display(self):
        for state,label in [('Running','ON'),('Stopped','OFF'),(None,'확인 불가')]:
            self.ui.result(dict(service=state,action=None,text='diagnosis'))
            self.assertIn(label,self.ui.status.cget('text'))
            self.assertEqual(str(self.ui.stop.cget('state')),'normal' if state=='Running' else 'disabled')
    def test_decline_does_not_stop(self):
        self.ui.result(dict(service='Running',action=None,text=''))
        with patch('xbox_troubleshoot_ui.messagebox.askyesno',return_value=False):self.ui.stop_service()
        self.owner.submit.assert_not_called()
    def test_consent_schedules_stop_and_close_does_not_stop(self):
        self.ui.result(dict(service='Running',action=None,text=''))
        with patch('xbox_troubleshoot_ui.messagebox.askyesno',return_value=True):self.ui.stop_service()
        self.assertEqual(self.owner.submit.call_args.args[0],'trouble_stop')
        self.owner.submit.reset_mock();self.ui.window.destroy();self.owner.submit.assert_not_called()
    def test_explicit_start_without_recommended_action(self):
        self.ui.result(dict(service='Stopped',start_mode='Manual',action=None,text=''))
        self.assertEqual(str(self.ui.start.cget('state')),'normal')
        with patch('xbox_troubleshoot_ui.messagebox.askyesno',return_value=False):self.ui.start_service()
        self.owner.submit.assert_not_called()
        with patch('xbox_troubleshoot_ui.messagebox.askyesno',return_value=True):self.ui.start_service()
        kind,fn=self.owner.submit.call_args.args
        self.assertEqual(kind,'trouble_fix')
        with patch('xbox_troubleshoot_ui.watchdog.ensure_running') as start:
            fn();start.assert_called_once_with(self.owner.report_progress)
    def test_start_disabled_when_running_or_unknown(self):
        for state in ('Running',None):
            self.ui.result(dict(service=state,action=None,text=''))
            self.assertEqual(str(self.ui.start.cget('state')),'disabled')
            self.ui.start_service()
        self.owner.submit.assert_not_called()
    def test_failure_clears_stale_on(self):
        self.ui.result(dict(service='Running',action=None,text=''));self.ui.failed(RuntimeError('cancel'))
        self.assertNotIn('ON',self.ui.status.cget('text'));self.assertEqual(str(self.ui.stop.cget('state')),'disabled')

class StartTypeTests(unittest.TestCase):
    def test_manual_changes_type_and_verifies(self):
        with patch.object(w,'state',side_effect=[{'StartMode':'Auto'},{'StartMode':'Manual'}]),patch.object(w,'control') as control:
            w.ensure_manual();control.assert_called_once_with('manual')
    def test_manual_or_disabled_never_changes_execution(self):
        for mode in ('Manual','Disabled',None):
            with patch.object(w,'state',return_value={'StartMode':mode}),patch.object(w,'control') as control:
                if mode=='Manual':w.ensure_manual()
                else:
                    with self.assertRaises(RuntimeError):w.ensure_manual()
                control.assert_not_called()
    def test_manual_result_must_be_verified(self):
        with patch.object(w,'state',return_value={'StartMode':'Auto'}),patch.object(w,'control'):
            with self.assertRaises(RuntimeError):w.ensure_manual()
    def test_manual_script_does_not_start_or_stop(self):
        import base64
        with patch.object(w.subprocess,'run',return_value=NS(returncode=0)) as run:
            w.control('manual')
            outer=run.call_args.args[0][-1];encoded=outer.split("'-EncodedCommand','")[1].split("'")[0]
            script=base64.b64decode(encoded).decode('utf-16le')
            self.assertIn('Set-Service -InputObject $s -StartupType Manual',script)
            self.assertNotIn('Start-Service',script);self.assertNotIn('Stop-Service',script)
    def test_manual_button_requires_consent(self):
        root=tk.Tk();root.withdraw()
        try:
            owner=NS(app=NS(root=root,closing=False),worker=NS(alive=False),busy=False,submit=Mock(),report_progress=Mock())
            ui=TroubleshootWindow(owner);ui.result(dict(service='Running',start_mode='Auto',action=None,text=''))
            self.assertIn('시작 유형: 자동',ui.status.cget('text'))
            with patch('xbox_troubleshoot_ui.messagebox.askyesno',return_value=False):ui.manual_service()
            owner.submit.assert_not_called()
            with patch('xbox_troubleshoot_ui.messagebox.askyesno',return_value=True):ui.manual_service()
            self.assertEqual(owner.submit.call_args.args[0],'trouble_manual')
            ui.result(dict(service='Running',start_mode='Manual',action=None,text=''))
            self.assertIn('ON',ui.status.cget('text'));self.assertIn('시작 유형: 수동',ui.status.cget('text'))
            self.assertEqual(str(ui.manual.cget('state')),'disabled')
        finally:root.destroy()
