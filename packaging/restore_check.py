"""只在 Windows 上：窗口最小化再恢复时连续截屏，数一数有几张是黑的。

python packaging/restore_check.py 谱子 文件夹 [办法 …]
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def child(score, how, busy):
    """打开软件；how 是要试的办法，busy 是假装正在演唱。"""
    sys.path.insert(0, str(ROOT))
    from choir_singer import app as A
    from choir_singer.theme import PAGE, shade
    user, dwm, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi"), ctypes.WinDLL("gdi32")
    user.GetParent.restype = gdi.CreateSolidBrush.restype = ctypes.c_void_p
    A.i18n.load()
    a = A.App()
    a.geometry("1500x900+20+20")
    a.after(1200, lambda: a.load_score(Path(score)))
    top = lambda: ctypes.c_void_p(user.GetParent(ctypes.c_void_p(a.winfo_id())))
    paint = lambda: user.RedrawWindow(top(), None, None, 0x181)
    state = {"down": False}

    def cloak(on):
        dwm.DwmSetWindowAttribute(top(), 13, ctypes.byref(ctypes.c_int(on)), 4)

    def unmap(e):
        if e.widget is a:
            state["down"] = True
            if how == "alpha":
                a.attributes("-alpha", 0.0)
            if how == "cloak":
                cloak(1)

    def mapped(e):
        if e.widget is a and state["down"]:
            state["down"] = False
            if how != "none":
                a.update_idletasks()
                paint()
            if how == "alpha":
                a.attributes("-alpha", 1.0)
            if how == "cloak":
                cloak(0)
    a.bind("<Unmap>", unmap, add="+")
    a.bind("<Map>", mapped, add="+")
    if how == "composited":
        a.after(4000, lambda: user.SetWindowLongW(top(), -20, user.GetWindowLongW(top(), -20) | 0x02000000))
    if how == "brush":
        def brush():
            red, green, blue = (v >> 8 for v in a.winfo_rgb(shade(PAGE)))
            b = ctypes.c_void_p(gdi.CreateSolidBrush(red | green << 8 | blue << 16))
            user.SetClassLongPtrW.argtypes = ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p
            for w in top(), ctypes.c_void_p(a.winfo_id()):
                user.SetClassLongPtrW(w, -10, b)
        a.after(4000, brush)
    if busy:
        def work():
            x = 0
            while True:
                for i in range(2000000):
                    x += i % 7
        for _ in range(3):
            threading.Thread(target=work, daemon=True).start()
    a.mainloop()


class Screen:
    def __init__(self, x, y, w, h):
        import numpy as np
        self.np, self.box = np, (x, y, w, h)
        self.user, self.gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        for f in self.user.GetDC, self.gdi.CreateCompatibleDC, self.gdi.CreateCompatibleBitmap, self.gdi.SelectObject:
            f.restype = ctypes.c_void_p
        self.dc = ctypes.c_void_p(self.user.GetDC(None))
        self.mem = ctypes.c_void_p(self.gdi.CreateCompatibleDC(self.dc))
        self.bmp = ctypes.c_void_p(self.gdi.CreateCompatibleBitmap(self.dc, w, h))
        self.gdi.SelectObject(self.mem, self.bmp)

    def grab(self):
        x, y, w, h = self.box
        self.gdi.BitBlt(self.mem, 0, 0, w, h, self.dc, x, y, 0xCC0020)
        head = (ctypes.c_uint32 * 10)(40, w, ctypes.c_uint32(-h).value, 1 | 32 << 16)
        out = self.np.empty((h, w, 4), self.np.uint8)
        self.gdi.GetDIBits(self.mem, self.bmp, 0, h, out.ctypes.data_as(ctypes.c_void_p), ctypes.byref(head), 0)
        return out[:, :, 2::-1].copy()


def main(score, folder, hows):
    import numpy as np
    from PIL import Image
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    user = ctypes.WinDLL("user32")
    user.FindWindowW.restype = ctypes.c_void_p
    user.SetProcessDPIAware()
    for busy in (0, 1):
        for how in hows:
            p = subprocess.Popen([sys.executable, __file__, "--child", score, how, str(busy)])
            time.sleep(16)
            w = ctypes.c_void_p(user.FindWindowW(None, "合唱谱演唱") or user.FindWindowW(None, "Choir Singer"))
            box = wintypes.RECT()
            user.GetWindowRect(w, ctypes.byref(box))
            screen = Screen(box.left + 12, box.top + 40, min(box.right, 1920) - box.left - 24, min(box.bottom, 1080) - box.top - 60)
            for turn in range(3):
                good = screen.grab()
                user.ShowWindowAsync(w, 6)
                time.sleep(2.5)
                away = screen.grab()
                began, shots = time.perf_counter(), []
                user.ShowWindowAsync(w, 9)
                while time.perf_counter() - began < 1.6:
                    shots.append((time.perf_counter() - began, screen.grab()))
                    time.sleep(.004)
                black = [((s.max(2) < 8).mean() - (good.max(2) < 8).mean()) * 100 for _, s in shots]
                same = [(np.abs(s.astype(np.int16) - good).max(2) > 12).mean() * 100 for _, s in shots]
                gone = [(np.abs(s.astype(np.int16) - away).max(2) > 12).mean() * 100 for _, s in shots]
                dark = [i for i, b in enumerate(black) if b > 1]
                seen = next((shots[i][0] for i, g in enumerate(gone) if g > 5), None)
                whole = next((shots[i][0] for i in range(len(shots)) if max(same[i:]) < 2), None)
                ms = lambda s: "-" if s is None else f"{s * 1000:.0f}"
                print(f"::notice::{how} busy={busy} turn={turn} shots={len(shots)} black={len(dark)} worst={max(black):.0f}% "
                      f"black {ms(shots[dark[0]][0]) if dark else '-'}..{ms(shots[dark[-1]][0]) if dark else '-'} seen {ms(seen)} whole {ms(whole)} end-diff {same[-1]:.1f}%", flush=True)
                if turn == 0:
                    pick = sorted({0, *(dark[:: max(1, len(dark) // 4)][:4]), *range(0, len(shots), max(1, len(shots) // 4))})[:8]
                    strip = [Image.fromarray(shots[i][1]).resize((480, 280)) for i in pick]
                    sheet = Image.new("RGB", (480 * 4, 280 * 2), "red")
                    for k, im in enumerate(strip):
                        sheet.paste(im, (480 * (k % 4), 280 * (k // 4)))
                    sheet.save(folder / f"{how}-{busy}.png")
            p.kill()
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
            time.sleep(1)


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    else:
        main(sys.argv[1], sys.argv[2], sys.argv[3:] or ["now"])
