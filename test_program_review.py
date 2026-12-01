import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace as N
from app import App
from task_exclusion import device_work_active
class ProgramReviewTests(unittest.TestCase):
 def test_missing_selection_stops_old_shortcut(self):
  app=N(xbox=None,features=N(value={'shortcut':{'enabled':True,'keys':[]}}),studio_window=N(device=N(current=lambda:-1),paths=[]),shortcut=Mock(),closing=False)
  App.sync_shortcut(app);app.shortcut.stop.assert_called_once();app.shortcut.start.assert_not_called()
 def test_management_stops_shortcut(self):
  app=N(xbox=N(busy=True),shortcut=Mock())
  App.sync_shortcut(app);app.shortcut.stop.assert_called_once()
 def test_shortcut_cannot_enable_while_input_preview_cleanup_is_incomplete(self):
  app=N(features=Mock(value={'shortcut':{'enabled':False,'keys':'F13'}}),root=Mock(),
        remap_panel=Mock(),shortcut=Mock(),sync_shortcut=Mock(),status=Mock())
  app.remap_panel.stop_preview.return_value=False
  with patch('app.simpledialog.askstring',return_value='CTRL+F13'):App.configure_shortcut(app)
  app.remap_panel.stop_preview.assert_called_once()
  app.features.save.assert_not_called();app.sync_shortcut.assert_not_called()
  app.status.set.assert_called_once()
 def test_battery_and_preview_prevent_driver_mutation(self):
  self.assertTrue(device_work_active(N(battery=N(busy=True))))
  self.assertTrue(device_work_active(N(remap_panel=N(busy=False,preview_timer='after#1'))))
