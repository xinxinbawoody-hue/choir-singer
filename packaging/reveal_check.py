"""只在 Windows 上：窗口露出来的那一刻软件停住不动，截屏看里面是不是已经画全了。和电脑快慢没有关系。

python packaging/reveal_check.py 谱子 文件夹 old|new
"""
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]


def main(score, folder, how):
    import tkinter as tk
    import numpy as np
    from PIL import ImageGrab
    from choir_singer import app as A, menus, popup
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    A.i18n.load()
    if how == "old":                         # 上一版的办法
        def veil(window, then=lambda: None):
            window.attributes("-alpha", 0.0)
            window.after(1, lambda: window.after_idle(lambda: (window.attributes("-alpha", 1.0), then())))
        popup.veil = veil
    seen, plain = {}, tk.Wm.wm_attributes

    def grab(w):
        x, y = w.winfo_rootx(), w.winfo_rooty()
        return np.asarray(ImageGrab.grab((x, y, x + w.winfo_width(), y + w.winfo_height()))).astype(np.int16)

    def attributes(self, *args, **kw):
        got = plain(self, *args, **kw)
        if args == ("-alpha", 1.0):
            time.sleep(.25)                  # 这时候软件一下也不能画
            seen[self] = grab(self)
        return got
    tk.Wm.wm_attributes = tk.Wm.attributes = attributes
    a = A.App()
    a.report_callback_exception = lambda *e: traceback.print_exception(*e)

    def until(done, seconds=30):
        end = time.time() + seconds
        while not done() and time.time() < end:
            a.update()
            time.sleep(.004)
    a.geometry("1400x850+20+20")
    until(lambda: False, 2)
    a.load_score(Path(score))
    until(lambda: getattr(a, "score", None) and hasattr(a, "staff") and a.staff.pages and all(a.staff.pages))
    until(lambda: False, 1)
    a.lift()

    def judge(name, w):
        until(lambda: w in seen, 5)
        until(lambda: False, .8)
        first, last = seen.pop(w), grab(w)
        print("   sizes", first.shape, last.shape, flush=True)
        if first.shape != last.shape:
            return
        wrong = (np.abs(first - last).max(2) > 12).mean() * 100
        ink = (np.abs(last - np.median(last, (0, 1))).max(2) > 12).mean() * 100
        print(f"{how} {name}: not drawn yet {wrong:.2f}% (whole picture has {ink:.1f}% ink)", flush=True)
        from PIL import Image
        Image.fromarray(np.hstack([first, last]).astype(np.uint8)).save(folder / f"{how}-{name}.png")
    for turn in range(3):
        for part, items in menus._contents(a)[2:6]:
            w = popup.Popup(a)
            w.rows(items)
            w.show(200, 120)
            judge(f"menu{menus._contents(a).index((part, items)) if False else [p for p, _ in menus._contents(a)].index(part)}-{turn}", w)
        popup.close(a)
    from choir_singer.popup import Dialog
    DIALOGS = [a.set_page, lambda: about.show(a)]
    from choir_singer import about
    a.after(100, a.set_page if False else lambda: DIALOGS.pop(0)())

    def look():
        w = next(w for w in a.winfo_children() if isinstance(w, Dialog))
        judge("dialog", w)
        w.destroy()
    a.after(600, look)
    until(lambda: False, 4)
    a.after(100, lambda: DIALOGS.pop(0)())
    a.after(600, look)
    until(lambda: False, 4)
    a.staff.open_marks()
    judge("marks", a.staff.panel)
    import os
    os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
