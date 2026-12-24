"""快捷键：选着音符时，Ctrl+S 是保存，不是 s（画连线）。要有屏幕才能测。"""
import tkinter as tk
import unittest

from choir_singer.system import COMMAND_BIT, CTRL, alone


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
