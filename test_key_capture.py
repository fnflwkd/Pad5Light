import unittest
from types import SimpleNamespace
from key_capture import KeyCapture,event_key
from remapping import parse_keys,keys_text

class CaptureTests(unittest.TestCase):
    def test_repeat_and_sequential_keys_replace(self):
        c=KeyCapture()
        for _ in range(30):c.press('Q')
        self.assertEqual(c.release('Q'),'Q')
        c.press('W');self.assertEqual(c.release('W'),'W')
    def test_combo_waits_for_all_releases(self):
        c=KeyCapture()
        for k in ('CTRL','SHIFT','A'):c.press(k)
        self.assertIsNone(c.release('A'));self.assertIsNone(c.release('CTRL'))
        self.assertEqual(c.release('SHIFT'),'CTRL+SHIFT+A')
    def test_limit_rejects_whole_combo(self):
        c=KeyCapture()
        for k in ('CTRL','SHIFT','ALT','A','B'):c.press(k)
        for k in ('CTRL','SHIFT','ALT','A','B'):self.assertIsNone(c.release(k))
    def test_backspace_and_num_keys_are_distinct_hid_usages(self):
        cases=[('BackSpace',8,'BACKSPACE',42),('1',49,'1',30),('KP_1',97,'NUM1',89),
               ('KP_End',35,'NUM1',89),('Return',13,'ENTER',40),('KP_Enter',13,'NUMENTER',88),
               ('KP_Add',107,'NUMADD',87),('KP_Decimal',110,'NUMDECIMAL',99)]
        for symbol,vk,name,usage in cases:
            with self.subTest(name=name):
                self.assertEqual(event_key(SimpleNamespace(keysym=symbol,keycode=vk)),name)
                self.assertEqual(parse_keys(name)[0],usage)
                self.assertEqual(keys_text(parse_keys(name)),name)
    def test_focus_reset_cannot_commit_partial_combo(self):
        c=KeyCapture();c.press('CTRL');c.reset();self.assertIsNone(c.release('CTRL'))
