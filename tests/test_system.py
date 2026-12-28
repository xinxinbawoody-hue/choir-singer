"""别的线程碰到界面上的东西时，不能卡住。"""
import os
import sys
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


class GiveWayTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32" or sys.platform.startswith("linux"), "Windows and Linux only")
    def test_background_threads_go_last(self):
        """后台唱歌的线程排在界面后面；放声音的 Python 线程不受影响。"""
        def rank(thread):
            if sys.platform != "win32":
                return -os.getpriority(os.PRIO_PROCESS, thread)
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32")
            kernel.OpenThread.restype = wintypes.HANDLE
            handle = wintypes.HANDLE(kernel.OpenThread(0x40, False, wintypes.DWORD(thread)))
            self.addCleanup(kernel.CloseHandle, handle)
            return kernel.GetThreadPriority(handle)
        found, done, mine = {}, threading.Event(), rank(threading.get_native_id())
        self.assertEqual(mine, 0)            # 前面的测试没有把界面的线程也往后排

        def quiet():
            system.give_way()
            found["quiet"] = rank(threading.get_native_id())
        thread = threading.Thread(target=quiet)
        thread.start()
        thread.join()
        with system.giving_way():
            other = threading.Thread(target=done.wait, daemon=True)
            other.start()
        found["sound"] = rank(other.native_id)
        done.set()
        self.assertIn(threading.get_native_id(), system._threads())
        self.assertEqual((found["sound"], rank(threading.get_native_id())), (mine, mine))
        self.assertLess(found["quiet"], mine)


if __name__ == "__main__":
    unittest.main()
