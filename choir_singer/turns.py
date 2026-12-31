"""谁先用处理器：界面和放声音的先，后台慢慢算的让一让。只用系统自带的东西，每个进程都能很快地读进来。"""
import ctypes
import gc
import os
import sys
import threading
from contextlib import contextmanager


def hurry(process=False):
    """在 Windows 上，让这个线程（或者整个进程）比后台的演唱优先。别的系统不用管。

    没有窗口的进程，Windows 为了省电会让它跑得慢，笔记本上尤其明显。所以整个进程的时候，还要说明不要省电。
    """
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = kernel.GetCurrentThread.restype = ctypes.c_void_p
        if process:
            this = ctypes.c_void_p(kernel.GetCurrentProcess())
            kernel.SetPriorityClass(this, 0x8000)            # 高于正常
            power = (ctypes.c_uint32 * 3)(1, 1, 0)           # PROCESS_POWER_THROTTLING_STATE：不要为了省电降低速度
            kernel.SetProcessInformation(this, 4, ctypes.byref(power), ctypes.sizeof(power))
        else:
            kernel.SetThreadPriority(ctypes.c_void_p(kernel.GetCurrentThread()), 1)


def give_way(threads=None):
    """让这些线程（没写就是现在这个）排在后面：界面和排版要用处理器的时候先给它们，闲着的时候照样全速。"""
    for thread in threads if threads is not None else [threading.get_native_id()]:
        if sys.platform == "win32":
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32")
            kernel.OpenThread.restype = wintypes.HANDLE
            handle = kernel.OpenThread(0x20, False, wintypes.DWORD(thread))  # THREAD_SET_INFORMATION
            if handle:
                kernel.SetThreadPriority(wintypes.HANDLE(handle), -1)        # 低于正常
                kernel.CloseHandle(wintypes.HANDLE(handle))
        elif sys.platform.startswith("linux"):
            try:
                os.setpriority(os.PRIO_PROCESS, thread, 10)
            except OSError:                  # 刚好结束了
                pass


reading, busy = [0], threading.Lock()


@contextmanager
def keeping():
    """读几十万个会一直留着的小东西（词典）。清理内存要把每样东西看一遍，这时谁都动不了，所以读的时候先不清理，读好以后也不再看它们。"""
    with busy:
        reading[0] += 1
        gc.disable()
    try:
        yield
    finally:
        with busy:
            reading[0] -= 1
            gc.freeze()
            if not reading[0]:
                gc.enable()
