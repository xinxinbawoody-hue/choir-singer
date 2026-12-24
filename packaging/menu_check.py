"""只在 Windows 上：点开菜单时连续截屏，数一数有多少张是画了一半的。

python packaging/menu_check.py 谱子 文件夹 [办法 …]
"""
import ctypes
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]


def child(score, how):
    from choir_singer import app as A, popup
    A.i18n.load()
    if how == "none":
        popup.veil = lambda *args: None
    if how == "longer":
        plain = popup.veil
        popup.veil = lambda window, wait=1: plain(window, max(wait, 30))
    a = A.App()
    a.geometry("1500x900+20+20")
    a.after(1200, lambda: a.load_score(Path(score)))
    a.report_callback_exception = lambda *e: traceback.print_exception(*e)

    def ready():
        if not (a.staff.pages and all(a.staff.pages)):
            return a.after(200, ready)
        found = {}

        def look(w):
            for c in w.winfo_children():
                if c.winfo_class() == "Label" and str(c.cget("text")) in ("谱子", "Score", "视图", "View", "播放", "Play"):
                    found.setdefault(c.cget("text"), (c.winfo_rootx(), c.winfo_rooty(), c.winfo_width(), c.winfo_height()))
                look(c)
        look(a)
        a.lift()
        a.focus_force()
        a.after(1500, lambda: print(repr(list(found.values())), flush=True))
    a.after(2500, ready)
    a.mainloop()


def main(score, folder, hows):
    import numpy as np
    from PIL import Image
    from restore_check import Screen
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    user = ctypes.WinDLL("user32")
    user.SetProcessDPIAware()

    def click(x, y):
        user.SetCursorPos(x, y)
        time.sleep(.15)
        user.mouse_event(2, 0, 0, 0, 0)
        user.mouse_event(4, 0, 0, 0, 0)
    burn = "import time\nt=time.time()\nwhile time.time()-t<70: sum(range(20000))"
    for how in hows:
        for _ in range(3 * os.cpu_count()):      # 像一台又慢又忙的电脑
            subprocess.Popen([sys.executable, "-c", "import time;time.sleep(12);" + "exec(%r)" % burn])
        p = subprocess.Popen([sys.executable, __file__, "--child", score, how], stdout=subprocess.PIPE, text=True)
        menus = eval(p.stdout.readline())
        for turn in range(24):
            x, y, w, h = menus[turn % len(menus)]
            screen = Screen(x, y + h, 300, 400)
            user.SetCursorPos(1200, 1000)
            time.sleep(.5)
            before = screen.grab().astype(np.int16)
            click(x + w // 2, y + h // 2)
            began, shots = time.perf_counter(), []
            while time.perf_counter() - began < .8:
                shots.append((time.perf_counter() - began, screen.grab()))
            far = lambda a, b: (np.abs(a.astype(np.int16) - b).max(2) > 12).mean() * 100
            last = shots[-1][1].astype(np.int16)
            opened = far(last, before)
            half = [i for i, (_, s) in enumerate(shots) if far(s, before) > .1 and far(s, last) > .1]
            looks = len({shots[i][1].tobytes() for i in half})
            full = next((t for i, (t, s) in enumerate(shots) if far(s, last) <= .3), 0)
            print(f"{how} turn={turn} opened={opened:.0f}% shots={len(shots)} half={len(half)} looks={looks} whole={full * 1000:.0f}ms", flush=True)
            if half and not (folder / f"menu-{how}.png").exists():
                pick = (half[:: max(1, len(half) // 5)][:5] or [0]) + [len(shots) - 1]
                sheet = Image.new("RGB", (300 * len(pick), 400), "red")
                for k, i in enumerate(pick):
                    sheet.paste(Image.fromarray(shots[i][1]), (300 * k, 0))
                sheet.save(folder / f"menu-{how}.png")
            click(x + w // 2, y + h // 2)
            time.sleep(.4)
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        time.sleep(60)


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3])
    else:
        main(sys.argv[1], sys.argv[2], sys.argv[3:] or ["none", "veil"])
