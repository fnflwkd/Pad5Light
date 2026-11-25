import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch
from ui_viewport import Viewport,fit,watch_popups

class ViewportTests(unittest.TestCase):
    def setUp(self):
        self.root=tk.Tk();self.errors=[]
        self.root.report_callback_exception=lambda *e:self.errors.append(e)
        self.addCleanup(self.root.destroy)
    def test_content_growth_and_scroll_to_end(self):
        r=self.root;r.geometry('640x400');v=Viewport(r)
        panel=ttk.Frame(v.body,width=1000,height=900);panel.pack()
        r.update();self.assertGreater(v.body.winfo_height(),v.canvas.winfo_height())
        panel.configure(height=1300);r.update()
        self.assertGreaterEqual(v.body.winfo_height(),1300)
        v.canvas.yview_moveto(1);v.canvas.xview_moveto(1);r.update()
        self.assertEqual(v.canvas.yview()[1],1);self.assertEqual(v.canvas.xview()[1],1)
        self.assertIsNone(v.pending);self.assertFalse(self.errors)
    def test_popup_wrapping_and_negative_monitor_coordinates(self):
        r=self.root;watch_popups(r)
        with patch('ui_viewport.work_area',return_value=(-800,0,800,600)):
            win=tk.Toplevel(r);ttk.Frame(win,width=1000,height=900).pack();r.update()
            self.assertTrue(hasattr(win,'_viewport'))
            self.assertLessEqual(win.winfo_height(),536);self.assertLess(win.winfo_x(),0)
            self.assertFalse(self.errors)
    def test_fit_does_not_require_large_minimum(self):
        with patch('ui_viewport.work_area',return_value=(0,0,640,480)):
            fit(self.root,1120,1000);self.root.update()
            self.assertLessEqual(self.root.winfo_height(),416)
            self.assertLessEqual(self.root.winfo_width(),616)

if __name__=='__main__':unittest.main()
