import unittest
import test_unified_qa_ui as fixture
from unified_app import LABELS


class QuickOutputUI(unittest.TestCase):
    setUp = fixture.GUIQA.setUp
    tearDown = fixture.GUIQA.tearDown
    pump = fixture.GUIQA.pump
    wait = fixture.GUIQA.wait
    select = fixture.GUIQA.select

    def test_shared_row_and_independent_quick_settings_roundtrip(self):
        a = self.app
        self.assertIs(a.output_choice.master, a.actual_label.master)
        for mode, intensity, gain in (('xinputlight', 145, 1.7), ('ds5bridgelight', 85, 1.2)):
            self.select(mode)
            a._quick_changed('intensity', str(intensity))
            a._quick_changed('haptics_gain', str(gain))
        self.select('xinputlight')
        self.assertEqual(a.quick_values['intensity'].get(), 145)
        self.assertEqual(a.quick_values['haptics_gain'].get(), 1.7)
        self.select('ds5bridgelight')
        self.assertEqual(a.quick_values['intensity'].get(), 85)
        self.select('ds5light')
        self.assertFalse(a.quick_card.winfo_ismapped())

    def test_live_change_uses_current_owner_and_transition_blocks_callback(self):
        a = self.app
        self.select('xinputlight');a.start();self.wait('running', 'xinputlight')
        calls=[]
        self.world[-1].request_gains = lambda i,g: calls.append((i,g)) or True
        a._quick_changed('intensity', '155')
        self.assertEqual(calls, [(155, 1.3)])
        self.assertEqual(a.xinput_panel.variables['intensity'].get(), '155')
        self.select('ds5bridgelight')
        a._quick_changed('intensity', '180')
        self.assertEqual(len(calls), 1)
        self.assertEqual(a.bridge_panel.variables['intensity'].get(), '100')
