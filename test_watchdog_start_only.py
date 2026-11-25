import unittest
from unittest.mock import Mock,patch
from contextlib import ExitStack
import watchdog_service as w
from xbox_input import XboxInput
import test_xbox as f

class StartOnlyTests(unittest.TestCase):
    def test_running_skips_uac_and_journal(self):
        with patch.object(w,'state',return_value={'State':'Running'}),patch.object(w,'control') as control,patch.object(w,'write') as write:
            w.ensure_running();control.assert_not_called();write.assert_not_called()
    def test_stopped_starts_once_even_if_logging_fails(self):
        with patch.object(w,'state',side_effect=[{'State':'Stopped'},{'State':'Running'}]),patch.object(w,'control') as control,patch.object(w,'write') as write:
            w.ensure_running(Mock(side_effect=OSError('log')));control.assert_called_once_with('start');write.assert_not_called()
    def test_cancel_and_failure_never_stop(self):
        for error in (w.Cancelled('cancel'),RuntimeError('start failed')):
            with patch.object(w,'state',return_value={'State':'Stopped'}),patch.object(w,'control',side_effect=error) as control:
                with self.assertRaises(type(error)):w.ensure_running()
                control.assert_called_once_with('start')
    def test_transition_or_missing_does_not_start(self):
        for value in ('StartPending','StopPending'):
            with patch.object(w,'state',return_value={'State':value}),patch.object(w,'control') as control:
                with self.assertRaises(RuntimeError):w.ensure_running()
                control.assert_not_called()
        with patch.object(w,'state',side_effect=w.Missing()),patch.object(w,'control') as control:
            with self.assertRaises(w.Missing):w.ensure_running()
            control.assert_not_called()
    def test_final_state_must_be_running(self):
        with patch.object(w,'state',return_value={'State':'Stopped'}),patch.object(w,'control') as control:
            with self.assertRaises(RuntimeError):w.ensure_running()
            control.assert_called_once_with('start')
    def test_production_start_stop_and_restore_never_stop_service(self):
        worker=XboxInput();worker.use_hidhide=True;device=f.FakeDevice();backend=f.FakeBackend()
        with ExitStack() as stack:
            for p in (patch('hidhide.preflight',return_value=[]),patch('hidhide.prepare_access'),patch('hidhide.recover'),patch('hidhide.recover_all',return_value='OK'),patch('hidhide.Session'),patch('hid.device',return_value=device),patch('studio_slots.devices',return_value=[{'path':b'fake'}]),patch('xbox_remap_session.Session',return_value=Mock(begin=Mock(return_value=None),reason='unsupported test fixture')),patch('xbox_input.confirm_studio'),patch.object(w,'state',side_effect=[{'State':'Stopped'},{'State':'Running'}])):stack.enter_context(p)
            control=stack.enter_context(patch.object(w,'control'))
            try:worker.start(b'fake',backend_factory=lambda:backend);f.until(lambda:worker.updates>0)
            finally:worker.stop();f.until(lambda:not worker.alive)
            worker.restore_hiding();control.assert_not_called()
            self.assertIsNone(worker.cleanup_error);self.assertIsNone(worker.run_error)
