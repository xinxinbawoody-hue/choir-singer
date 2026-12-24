"""把窗口放大、还原几次，同时不停截图，数一数有多少黑块。"""
import ctypes, os, subprocess, sys, time
from ctypes import wintypes as w
from pathlib import Path
import numpy as np
from PIL import ImageGrab
U = ctypes.windll.user32
U.SetProcessDPIAware()
OUT = Path("shots"); OUT.mkdir(exist_ok=True)

def screen():
    class DM(ctypes.Structure):
        _fields_ = [("n", w.WCHAR * 32), ("a", w.WORD), ("b", w.WORD), ("size", w.WORD), ("extra", w.WORD), ("fields", w.DWORD), ("x", ctypes.c_long), ("y", ctypes.c_long),
                    ("o", w.DWORD), ("fo", w.DWORD), ("c", ctypes.c_short), ("d", ctypes.c_short), ("yr", ctypes.c_short), ("t", ctypes.c_short), ("co", ctypes.c_short),
                    ("form", w.WCHAR * 32), ("log", w.WORD), ("bpp", w.DWORD), ("wide", w.DWORD), ("high", w.DWORD), ("fl", w.DWORD), ("fr", w.DWORD), ("rest", w.DWORD * 8)]
    d = DM(); d.size = ctypes.sizeof(DM); d.fields = 0x180000; d.wide, d.high = 1920, 1080
    print("resolution", U.ChangeDisplaySettingsW(ctypes.byref(d), 0), U.GetSystemMetrics(0), U.GetSystemMetrics(1), flush=True)

def find(pid):
    got = []
    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(h, _):
        p = w.DWORD(); U.GetWindowThreadProcessId(h, ctypes.byref(p)); r = w.RECT(); U.GetWindowRect(h, ctypes.byref(r))
        if p.value == pid and U.IsWindowVisible(h) and r.right - r.left > 600: got.append(h)
        return True
    U.EnumWindows(each, 0)
    return got[0] if got else None

screen()
for kind in sys.argv[1:]:
    p = subprocess.Popen([sys.executable, "probe/app.py", kind])
    time.sleep(16)
    h = find(p.pid)
    if not h: print(kind, "no window", p.poll(), flush=True); continue
    U.SetForegroundWindow(h)
    worst, sums = (0, None), []
    for turn in range(6):
        big = turn % 2 == 0
        U.PostMessageW(h, 0x112, 0xF030 if big else 0xF120, 0)
        t, frames = time.time(), []
        while time.time() - t < 1.3:
            frames.append((time.time() - t, ImageGrab.grab()))
        last = np.asarray(frames[-1][1])
        r = w.RECT(); U.GetWindowRect(h, ctypes.byref(r))
        line = []
        for at, im in frames:
            a = np.asarray(im)[max(r.top, 0) + 40:r.bottom - 10, max(r.left, 0) + 10:r.right - 10]
            l = last[max(r.top, 0) + 40:r.bottom - 10, max(r.left, 0) + 10:r.right - 10]
            black = int((a.max(2) == 0).sum()); other = int((np.abs(a.astype(int) - l).max(2) > 24).sum())
            line.append((round(at * 1000), black // 1000, other // 1000))
            if black > worst[0]: worst = black, im
        shown = [x for x in line if x[1] or x[2]]
        print(kind, "max" if big else "back", len(line), "frames; ms/black k/different k:", *shown[:16], flush=True)
    if worst[1]: worst[1].save(OUT / f"{kind}.png")
    frames[-1][1].save(OUT / f"{kind}-end.png")
    p.kill(); time.sleep(1)
