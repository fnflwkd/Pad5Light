import unittest
from unittest.mock import Mock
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
 def test_battery_and_preview_prevent_driver_mutation(self):
  self.assertTrue(device_work_active(N(battery=N(busy=True))))
  self.assertTrue(device_work_active(N(remap_panel=N(busy=False,preview_timer='after#1'))))
