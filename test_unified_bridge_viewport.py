"""Real Tk, synthetic three-output UI at minimum size and simulated font DPI.

This does not change Windows monitor DPI, enumerate devices or capture audio.
APPDATA/LOCALAPPDATA must be isolated before import by the QA runner. Individual
fixtures also isolate their settings. Optional screenshots cover this window
only, when XINPUTLIGHT_VIEWPORT_EVIDENCE_DIR is supplied by the test caller.
"""
import json
import os
from pathlib import Path
import subprocess
import tkinter as tk
import unittest
from unittest.mock import patch

import test_unified_qa_ui as fixture
from unified_app import LABELS, AUTO


class _ViewportCases:
    pump = fixture.GUIQA.pump
    wait = fixture.GUIQA.wait
    select = fixture.GUIQA.select
    tearDown = fixture.GUIQA.tearDown

    def setUp(self):
        original = tk.Tk

        def scaled_root():
            root = original()
            root.tk.call('tk', 'scaling', self.dpi / 72)
            return root

        # Set font scaling before constructing widgets, unlike merely changing
        # an already laid-out root. This catches stop-button clipping.
        with patch.object(fixture.tk, 'Tk', side_effect=scaled_root):
            fixture.GUIQA.setUp(self)
        self.root.deiconify()
        self.root.geometry('640x400+20+20')
        self.pump(.03)

    def bounds(self, widget):
        return (widget.winfo_rootx(), widget.winfo_rooty(),
                widget.winfo_rootx() + widget.winfo_width(),
                widget.winfo_rooty() + widget.winfo_height())

    def assert_inside(self, widget, container):
        left, top, right, bottom = self.bounds(widget)
        c_left, c_top, c_right, c_bottom = self.bounds(container)
        self.assertTrue(widget.winfo_ismapped(), str(widget))
        self.assertGreaterEqual(left, c_left - 1)
        self.assertGreaterEqual(top, c_top - 1)
        self.assertLessEqual(right, c_right + 1)
        self.assertLessEqual(bottom, c_bottom + 1)

    def assert_transport_access(self):
        for widget in (self.app.output_choice, self.app.start_button,
                       self.app.stop_button, self.app.actual_label, self.app.transport_status):
            self.assert_inside(widget, self.root)
        for button in (self.app.start_button, self.app.stop_button):
            self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
            self.assertGreaterEqual(button.winfo_height(), button.winfo_reqheight())
        first, second = self.bounds(self.app.start_button), self.bounds(self.app.stop_button)
        self.assertTrue(first[2] <= second[0] or second[2] <= first[0]
                        or first[3] <= second[1] or second[3] <= first[1])
        self.assertGreater(self.app.viewport.canvas.winfo_height(), 1)

    def evidence(self, name):
        directory = os.environ.get('XINPUTLIGHT_VIEWPORT_EVIDENCE_DIR')
        if not directory:
            return
        output = Path(directory)
        output.mkdir(parents=True, exist_ok=True)
        prefix = output / f'{name}-640x400-tk{self.dpi}'
        self.root.lift()
        self.root.update()
        left, top, right, bottom = self.bounds(self.root)
        image_path = str(prefix.with_suffix('.png')).replace("'", "''")
        # Use the built-in Windows drawing library; Pillow is not a dependency.
        script = ("Add-Type -AssemblyName System.Drawing; "
                  f"$bitmap=[System.Drawing.Bitmap]::new({right-left},{bottom-top}); "
                  "$graphics=[System.Drawing.Graphics]::FromImage($bitmap); "
                  f"try {{$graphics.CopyFromScreen({left},{top},0,0,$bitmap.Size); "
                  f"$bitmap.Save('{image_path}',[System.Drawing.Imaging.ImageFormat]::Png)}} "
                  "finally {$graphics.Dispose();$bitmap.Dispose()}")
        subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script],
                       check=True, capture_output=True, creationflags=0x08000000)
        prefix.with_suffix('.json').write_text(json.dumps({
            'scope': 'real Tk with synthetic backend and simulated font DPI; no physical monitor/DPI or controller check',
            'dpi': self.dpi, 'tk_scaling': float(self.root.tk.call('tk', 'scaling')),
            'root': self.bounds(self.root),
            'start': self.bounds(self.app.start_button), 'stop': self.bounds(self.app.stop_button),
            'canvas': self.bounds(self.app.viewport.canvas),
            'selected': self.session.snapshot().selected, 'active': self.session.snapshot().active,
            'actual': self.app.actual.get(), 'status': self.app.status.get(),
        }, ensure_ascii=False, indent=2), encoding='utf-8')

    def test_all_three_minimum_transport_and_long_transition_label(self):
        modes = tuple(LABELS)
        for index, mode in enumerate(modes):
            with self.subTest(mode=mode):
                self.select(mode)
                self.app.start()
                self.wait('running', mode)
                selected = modes[(index + 1) % len(modes)]
                self.select(selected)
                self.pump(.02)
                self.assertEqual(self.app.start_button['text'], '선택 방식으로 전환')
                self.assertEqual(self.session.snapshot().active, mode)
                self.assertIn(LABELS[mode], self.app.actual.get())
                self.assertEqual(self.app.output_choice.get(), LABELS[selected])
                self.assert_transport_access()
                self.app.stop()
                self.wait('stopped')
        self.assertEqual(self.root.winfo_width(), 640)
        self.assertEqual(self.root.winfo_height(), 400)

    def test_bridge_panel_keyboard_access_and_truthful_support_text(self):
        self.select('ds5bridgelight')
        self.app.tabs.select(self.app.bridge_panel)
        self.pump(.02)
        self.assertIn('미구현', self.app.xinput_note['text'])
        self.assertIn('차단', self.app.bridge_panel.status.get())
        for widget, _normal_state in self.app.bridge_panel.editable:
            with self.subTest(widget=widget.winfo_class()):
                widget.focus_force()
                self.pump(.01)
                self.assert_inside(widget, self.app.viewport.canvas)
        self.assertEqual(self.world, [])
        self.evidence('bridge-settings')

    def test_bridge_error_status_keeps_stop_visible_and_full_message_available(self):
        self.select('ds5bridgelight')
        self.app.start()
        self.wait('running', 'ds5bridgelight')
        error = '모의 연결 상태 변경 · 원래 출력 정리 확인 필요\n' * 35
        self.world[-1].error = error
        self.wait('error')
        self.pump(.02)  # coordinator state may settle just after a UI poll.
        self.assertIn('없음', self.app.actual.get())
        self.assertIn('오류', self.app.actual.get())
        self.assertIn(error, self.app.status.get())
        self.assertIn('상세', self.app.transport_message.get())
        self.assert_transport_access()
        self.evidence('bridge-error')

    def test_popup_small_work_area_and_bridge_cleanup_lock(self):
        self.app.device_channel_cache[AUTO] = 2
        self.select('ds5bridgelight')
        with patch('ui_viewport.work_area', return_value=(0, 0, 640, 480)):
            self.app.open_connection()
            self.pump(.04)
        popup = self.app.connection
        self.assertTrue(hasattr(popup, '_viewport'))
        self.assertLessEqual(popup.winfo_width(), 616)
        self.assertLessEqual(popup.winfo_height(), 416)
        self.assertEqual(str(self.app.conn_widgets['source']['state']), 'readonly')
        self.assertEqual(str(self.app.conn_widgets['output']['state']), 'disabled')
        self.app.conn_widgets['source'].focus_force()
        self.pump(.02)
        # At enlarged font DPI a whole fill-width field can exceed the work
        # area. Both ends remain reachable using the existing popup viewport.
        viewport = popup._viewport
        field = self.app.conn_widgets['source']
        viewport.canvas.xview_moveto(1)
        self.pump(.01)
        self.assertLessEqual(self.bounds(field)[2], self.bounds(viewport.canvas)[2] + 1)
        viewport.canvas.xview_moveto(0)
        self.pump(.01)
        self.assertGreaterEqual(self.bounds(field)[0], self.bounds(viewport.canvas)[0] - 1)
        self.assertGreaterEqual(self.bounds(field)[1], self.bounds(viewport.canvas)[1] - 1)
        self.assertLessEqual(self.bounds(field)[3], self.bounds(viewport.canvas)[3] + 1)
        self.app.start()
        self.wait('running', 'ds5bridgelight')
        self.assertTrue(all(str(widget['state']) == 'disabled' for widget in self.app.conn_widgets.values()))
        self.world[-1].complete = False
        self.app.stop()
        self.wait('cleanup_failed')
        self.assertTrue(all(str(widget['state']) == 'disabled' for widget in self.app.conn_widgets.values()))
        self.world[-1].complete = True
        self.app.stop()
        self.wait('error')
        self.assertEqual(str(self.app.conn_widgets['source']['state']), 'readonly')
        self.assertEqual(str(self.app.conn_widgets['output']['state']), 'disabled')


class Tk96Dpi(_ViewportCases, unittest.TestCase):
    dpi = 96


class Tk144Dpi(_ViewportCases, unittest.TestCase):
    dpi = 144


class Tk192Dpi(_ViewportCases, unittest.TestCase):
    dpi = 192


if __name__ == '__main__':
    unittest.main()
