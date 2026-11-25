import unittest
from types import SimpleNamespace,MethodType
from unittest.mock import Mock
from app import App

class CommonControlsTests(unittest.TestCase):
    def fixture(self):
        p=SimpleNamespace(snapshot=None,busy=False,stop_preview=Mock(),read=Mock(),status=Mock())
        studio=SimpleNamespace(busy=False,connected=True,profile={'index':0},discover=Mock(),activate=Mock())
        a=SimpleNamespace(engine=None,remap_panel=p,studio_window=studio,shared_read_pending=False)
        a.prepare_device_read=MethodType(App.prepare_device_read,a)
        return a
    def test_common_read_waits_for_studio_chain_once(self):
        a=self.fixture();App.refresh_device(a)
        a.studio_window.discover.assert_called_once();a.remap_panel.read.assert_not_called()
        a.studio_window.busy=True;App.finish_device_read(a);a.remap_panel.read.assert_not_called()
        a.studio_window.busy=False;App.finish_device_read(a);App.finish_device_read(a)
        a.remap_panel.read.assert_called_once()
    def test_busy_does_not_discover_or_invalidate(self):
        a=self.fixture();a.remap_panel.busy=True;App.refresh_device(a)
        a.studio_window.discover.assert_not_called();self.assertFalse(a.shared_read_pending)
    def test_failed_discovery_does_not_read_old_target(self):
        a=self.fixture();a.shared_read_pending=True;a.studio_window.connected=False
        App.finish_device_read(a);a.remap_panel.read.assert_not_called();self.assertFalse(a.shared_read_pending)

class OptionsChainTests(unittest.TestCase):
    fixture=CommonControlsTests.fixture
    def test_options_finish_before_remap_and_only_once(self):
        a=self.fixture();a.shared_read_pending=True
        def start():a.studio_window.busy=True
        a.studio_window.settings_dialog=SimpleNamespace(read=Mock(side_effect=start))
        App.finish_device_read(a)
        a.studio_window.settings_dialog.read.assert_called_once();a.remap_panel.read.assert_not_called()
        App.finish_device_read(a);a.remap_panel.read.assert_not_called()
        a.studio_window.busy=False;App.finish_device_read(a);App.finish_device_read(a)
        a.remap_panel.read.assert_called_once();a.studio_window.settings_dialog.read.assert_called_once()
    def test_options_failure_stops_chain(self):
        a=self.fixture();a.shared_read_pending='remap';a.studio_window.connected=False
        App.finish_device_read(a)
        self.assertFalse(a.shared_read_pending);a.remap_panel.read.assert_not_called()

import test_studio_ui as studio_fixture
from unittest.mock import patch

class CommonOptionsUITests(unittest.TestCase):
    setUp=studio_fixture.StudioUITests.setUp
    tearDown=studio_fixture.StudioUITests.tearDown
    pump=studio_fixture.StudioUITests.pump
    def test_refresh_and_profile_load_enable_real_option_widgets(self):
        self.pump();a=self.app;a.studio_window=self.p;a.closing=False;a.shared_read_pending=False
        a.remap_panel=SimpleNamespace(snapshot=None,busy=False,stop_preview=Mock(),read=Mock(),status=Mock())
        a.prepare_device_read=MethodType(App.prepare_device_read,a)
        a.finish_device_read=MethodType(App.finish_device_read,a)
        result=dict(profile=dict(self.p.profile),values=dict(polling=1,idle_minutes=30,never_disconnect=0),errors={},firmware='1.42.0')
        with patch('device_settings_ui.device_operation',return_value=result) as query:
            for action in (App.refresh_device,App.load_device_profile):
                action(a);self.pump(1)
                d=self.p.settings_dialog
                self.assertEqual(str(d.rate['state']),'readonly')
                self.assertEqual(str(d.spin['state']),'normal')
                self.assertEqual(d.rate.current(),1);self.assertEqual(d.minutes.get(),'30')
                self.assertFalse(a.shared_read_pending)
            self.assertEqual(query.call_count,2)
            self.assertEqual(a.remap_panel.read.call_count,2)
