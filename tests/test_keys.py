"""快捷键：选着音符时，Ctrl+S 是保存，不是 s（画连线）。要有屏幕才能测。"""
import ctypes
import sys
import time
import tkinter as tk
import unittest

import customtkinter as ctk

from choir_singer.system import COMMAND_BIT, CTRL, alone, keep_input_method_out, own_clicks


class Keys(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("no screen")
        self.addCleanup(self.root.destroy)
        self.did = []

    def press(self, widget, keys):
        widget.focus_force()
        self.root.update()
        widget.event_generate(keys)
        self.root.update()

    def test_letters_leave_shortcuts_alone(self):
        canvas = tk.Canvas(self.root)
        canvas.pack()
        self.root.update()
        canvas.bind("<Key-s>", alone(lambda: self.did.append("slur")))
        self.root.bind(f"<{CTRL}-s>", lambda e: self.did.append("save"))
        self.root.bind("<Key-s>", lambda e: self.did.append("passed on"))
        self.press(canvas, "<Key-s>")
        self.assertEqual(self.did, ["slur"])
        self.press(canvas, f"<{CTRL}-s>")
        self.assertEqual(self.did, ["slur", "save"])

    def test_a_box_opened_by_a_click_keeps_the_keyboard(self):
        """customtkinter 会在点击以后把键盘交给被点的画布，歌词的输入框就马上关掉了。"""
        root = ctk.CTk()
        self.addCleanup(root.destroy)
        canvas = tk.Canvas(root)
        canvas.pack()
        own_clicks(canvas)
        field = tk.Entry(canvas)

        def click(event):
            canvas.create_window(50, 50, window=field)
            canvas.update_idletasks()
            field.focus_set()
        canvas.bind("<Button-1>", click)
        root.bind("<Button-1>", lambda e: self.did.append("passed on"), add="+")
        root.focus_force()
        root.update()
        canvas.event_generate("<Button-1>", x=150, y=150)
        root.update()
        self.assertEqual(str(root.tk.call("focus")), str(field))
        self.assertEqual(self.did, ["passed on"])

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_input_method_only_in_text_boxes(self):
        user, method = ctypes.WinDLL("user32"), ctypes.WinDLL("imm32")
        user.GetFocus.restype = method.ImmGetContext.restype = ctypes.c_void_p
        method.ImmGetContext.argtypes, method.ImmReleaseContext.argtypes = (ctypes.c_void_p,), (ctypes.c_void_p, ctypes.c_void_p)
        keep_input_method_out(self.root)
        canvas = tk.Canvas(self.root, takefocus=1)
        field, words = tk.Entry(canvas), tk.Text(self.root, height=2)
        canvas.pack()
        words.pack()
        canvas.create_window(50, 50, window=field)
        self.root.update()
        seen = []
        for widget in canvas, field, canvas, words, canvas, field:
            widget.focus_force()
            for _ in range(5):
                self.root.update()
                time.sleep(.02)
            window = user.GetFocus()
            self.assertTrue(window)
            context = method.ImmGetContext(window)
            seen.append(bool(context))
            if context:
                method.ImmReleaseContext(window, context)
        self.assertEqual(seen, [False, True, False, True, False, True])


class Alone(unittest.TestCase):
    def test_state(self):
        event = type("Event", (), {})()
        did = []
        action = alone(lambda: did.append(1))
        event.state = COMMAND_BIT | 2            # 开着大写锁定按 Ctrl
        self.assertIsNone(action(event))
        event.state = 2 | 0x10
        self.assertEqual(action(event), "break")
        self.assertEqual(did, [1])


if __name__ == "__main__":
    unittest.main()
