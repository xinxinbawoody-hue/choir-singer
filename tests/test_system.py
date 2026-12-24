"""别的线程碰到界面上的东西时，不能卡住。"""
import threading
import tkinter as tk
import tkinter.font
import unittest

from PIL import Image, ImageTk

from choir_singer import system


class ThreadTest(unittest.TestCase):
    def setUp(self):
        try:
            self.window = tk.Tk()
        except tk.TclError:
            self.skipTest("没有屏幕")
        self.addCleanup(self.window.destroy)

    def test_things_thrown_away_by_another_thread(self):
        system.sweep()
        names = self.window.tk.call("image", "names")
        things = [tkinter.font.Font(self.window, size=9), tk.StringVar(self.window), ImageTk.PhotoImage(Image.new("RGB", (4, 4)), master=self.window)]
        font = things[0].name
        other = threading.Thread(target=things.clear, daemon=True)
        other.start()
        other.join(5)
        self.assertFalse(other.is_alive())
        self.assertIn(font, tkinter.font.names(self.window))
        system.sweep()
        self.assertNotIn(font, tkinter.font.names(self.window))
        self.assertEqual(self.window.tk.call("image", "names"), names)

    def test_every_callback_has_its_own_name(self):
        names = [self.window.register(lambda: None) for _ in range(50)]
        for name in names[:25]:
            self.window.deletecommand(name)
        names += [self.window.register(lambda: None) for _ in range(50)]
        self.assertEqual(len(set(names)), 100)


if __name__ == "__main__":
    unittest.main()
