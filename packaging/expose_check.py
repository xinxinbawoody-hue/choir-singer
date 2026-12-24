"""只在 Windows 上：收展底栏时，有多少个部件要重画。"""
import sys
import time
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]


def main(score):
    from choir_singer import app as A
    A.i18n.load()
    a = A.App()

    def until(done, seconds=30):
        end = time.time() + seconds
        while not done() and time.time() < end:
            a.update()
            time.sleep(.004)
    a.geometry("1500x900+10+10")
    until(lambda: False, 2)
    a.load_score(Path(score))
    until(lambda: getattr(a, "score", None) and hasattr(a, "staff") and a.staff.pages and all(a.staff.pages))
    until(lambda: False, 2)
    seen = Counter()
    a.bind_all("<Expose>", lambda e: seen.update([str(e.widget)]), add="+")
    names = {str(getattr(a, k, None)): k for k in ("drop", "side", "page")} | {str(s): f"strip{i}" for i, s in enumerate(a.strips)} | {str(a.staff.frame): "staff", str(a.headers.canvas): "headers"}

    def kind(w):
        while w and w not in names:
            w = w.rpartition(".")[0]
        return names.get(w, "?")

    def run(name, action):
        seen.clear()
        t = time.time()
        action()
        a.update()
        took = time.time() - t
        until(lambda: False, .7)
        print(name, f"{took * 1000:.0f} ms", len(seen), "widgets", sum(seen.values()), "exposes", dict(Counter(kind(w) for w in seen)), flush=True)
        first = grab()                       # 有没有漏画的：叫 Windows 全部重画一遍，应该一模一样
        user.RedrawWindow(ctypes.c_void_p(user.GetParent(ctypes.c_void_p(a.winfo_id()))), None, None, 0x185)
        until(lambda: False, .7)
        print("   left over", f"{(np.abs(first - grab()).max(2) > 12).mean() * 100:.3f}%", flush=True)
    import ctypes
    import numpy as np
    from PIL import ImageGrab
    user = ctypes.WinDLL("user32")
    user.GetParent.restype = ctypes.c_void_p
    a.lift()

    def grab():
        return np.asarray(ImageGrab.grab((a.winfo_rootx(), a.winfo_rooty(), a.winfo_rootx() + a.winfo_width(), a.winfo_rooty() + a.winfo_height()))).astype(np.int16)
    for k in range(2):
        run("bigger window", lambda: a.geometry("1500x940+10+10"))
        run("smaller window", lambda: a.geometry("1400x860+10+10"))
        run("hide mixer", a.toggle_side)
        run("show mixer", a.toggle_side)
        run("tracks", lambda: a.show_view("tracks"))
        run("smaller tracks", lambda: a.geometry("1300x800+10+10"))
        run("staff", lambda: a.show_view("staff"))
        run("hide bottom", lambda: a.toggle_shown("bottom"))
        run("show bottom", lambda: a.toggle_shown("bottom"))
        run("open notice", a._fold_notice)
        run("close notice", a._fold_notice)
    import os
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main(sys.argv[1])
