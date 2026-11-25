"""Rejected mode-transition queries must not revoke valid UI state or drafts."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import test_studio_ui as fixture

class QueryTests(unittest.TestCase):
    setUp=fixture.StudioUITests.setUp
    tearDown=fixture.StudioUITests.tearDown
    pump=fixture.StudioUITests.pump

    def test_transition_query_preserves_connection_profile_and_strengths(self):
        self.pump()
        for phase in ('starting','stopping'):
            self.app.xbox=NS(busy=False,worker=NS(alive=True,phase=phase))
            before=(self.p.connected,self.p.profile,self.p.intensity_known,self.p.generation)
            with patch.object(self.p,'task') as task:self.p.discover()
            task.assert_not_called()
            self.assertEqual((self.p.connected,self.p.profile,self.p.intensity_known,self.p.generation),before)

    def test_preview_stop_failure_preserves_connection(self):
        self.pump();self.app.remap_panel=NS(busy=False,stop_preview=Mock(return_value=False))
        before=(self.p.connected,self.p.profile,self.p.generation)
        with patch.object(self.p,'task') as task:self.p.discover()
        task.assert_not_called()
        self.assertEqual((self.p.connected,self.p.profile,self.p.generation),before)

    def test_discovery_reordering_retains_selected_device(self):
        self.pump()
        self.p.paths=[b'other',b'mock'];self.p.device.configure(values=['other','mock']);self.p.device.current(1)
        with patch('studio_ui.devices',return_value=[{'path':b'mock'},{'path':b'other'}]):
            self.p.discover();self.pump(.8)
        self.assertEqual(self.p.paths[self.p.device.current()],b'mock')
        self.assertTrue(self.p.connected);self.assertTrue(self.p.intensity_known)

class DraftTests(unittest.TestCase):
    def test_preview_cleanup_rejects_before_discarding_draft(self):
        from app import App
        p=NS(busy=False,status=Mock(),revert=Mock(),stop_preview=Mock(return_value=False))
        app=NS(remap_panel=p,closing=False,engine=None,studio_window=NS(busy=False))
        with patch('app.has_pending_edits',return_value=True),patch('app.messagebox.askyesno') as ask:
            self.assertFalse(App.prepare_device_read(app))
        ask.assert_not_called();p.revert.assert_not_called()

    def test_transition_rejects_before_draft_confirmation_or_revert(self):
        from app import App
        for phase in ('starting','stopping'):
            p=NS(status=Mock(),revert=Mock(),stop_preview=Mock())
            app=NS(remap_panel=p,closing=False,xbox=NS(busy=False,worker=NS(alive=True,phase=phase)))
            with patch('app.has_pending_edits',return_value=True) as edits,patch('app.messagebox.askyesno') as ask:
                self.assertFalse(App.prepare_device_read(app))
            edits.assert_not_called();ask.assert_not_called();p.revert.assert_not_called()
            p.stop_preview.assert_not_called()

if __name__=='__main__':unittest.main()
