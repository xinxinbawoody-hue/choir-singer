"""只在苹果电脑上：一边让电脑忙着，一边用真的鼠标快速点菜单，数一数屏幕上留下几个窗口。

python packaging/mac_menu_check.py 谱子 文件夹 忙不忙(0/1)
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path

sys.path[:0] = [os.environ.get("APP", str(Path(__file__).resolve().parent.parent))]


def main(score, folder, busy, options):
    from choir_singer import app as A, popup, sharp
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    A.i18n.load()
    a = A.App()
    a.report_callback_exception = lambda *e: traceback.print_exception(*e)
    a.geometry("960x640+20+40")
    mac = sharp.Mac()
    P, L, B = ctypes.c_void_p, ctypes.c_long, ctypes.c_bool

    def windows():
        """系统里这个软件看得见的窗口。"""
        every = mac.ask(P, mac.ask(P, mac.objc.objc_getClass(b"NSApplication"), b"sharedApplication"), b"windows")
        pick = ctypes.CFUNCTYPE(P, P, P, L)(mac.send)
        found = []
        for i in range(mac.ask(L, every, b"count")):
            w = pick(every, mac.objc.sel_registerName(b"objectAtIndex:"), i)
            if mac.ask(B, w, b"isVisible"):
                box = mac.ask(sharp.Rect, w, b"frame")
                found.append((round(box.wide), round(box.high), mac.ask(L, w, b"level")))
        return found

    def mouse(*steps):
        return subprocess.Popen(["cliclick", "-w", "15", *steps])

    def hog():
        while a.working:
            sum(i * i for i in range(3000))

    def report(name):
        tops = [w for w in a.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable()]
        seen, more = windows(), a.piano_box is not None and a.piano_box.winfo_exists()
        print(f"{'ok ' if len(seen) - 1 == len(tops) <= 1 + more else 'BAD'} {name:30} on screen {seen} tk {[(type(w).__name__, w.winfo_width(), w.winfo_height()) for w in tops]} open {a.popup is not None if hasattr(a, 'popup') else None}", flush=True)
        subprocess.run(["screencapture", "-x", str(folder / f"{busy}{options}-{name}.png")])

    def play():
        """一步一步做，每一步之间让软件正常转。yield 的是等几秒。"""
        a.load_score(Path(score))
        yield 6
        if busy == "1":
            a.work.singing = True
            a._working_look()
            for _ in range(3):
                threading.Thread(target=hog, daemon=True).start()
            yield 1

        def find(w):
            return [w] * (isinstance(w, tk.Label) and w.cget("text") in ("File", "Edit", "Notes", "Score", "View", "Play", "文件", "编辑", "音符", "谱子", "视图", "播放")) + [
                x for y in w.winfo_children() for x in find(y)]
        spots = [f"{w.winfo_rootx() + w.winfo_width() // 2},{w.winfo_rooty() + w.winfo_height() // 2}" for w in find(a)]
        print("menus", spots, windows(), flush=True)
        yield 1
        if options == "3":                   # 主窗口最小化再回来，小窗口和菜单是不是空的
            a.piano_options()
            yield 1.5
            a.staff.open_marks()
            yield 1.5
            a.piano_box.geometry("+0+120")
            a.staff.panel.geometry("+600+60")
            yield 1
            report("everything open")

            def filled(name):
                """每个小窗口露着的那一块里，和底色不一样的点占多少；空的是 0。"""
                subprocess.run(["screencapture", "-x", "/tmp/all.png"])
                from PIL import Image
                shot = Image.open("/tmp/all.png").convert("L")
                k = shot.width / a.winfo_screenwidth()
                parts = []
                for left, top, right, low in ((30, 170, 480, 600), (640, 110, 1000, 600)):
                    piece = shot.crop([round(v * k) for v in (left, top, right, low)])
                    counts = piece.histogram()
                    parts.append(round(1 - max(counts) / sum(counts), 3))
                print("ok " if min(parts) > .03 else "BAD", name, "filled", parts, flush=True)
            filled("open")
            for turn in range(8):
                a.iconify()
                yield 1.5
                a.deiconify()
                yield 2
                filled(f"main back {turn}")
                report(f"main back {turn}")
            os._exit(0)
        if options == "2":                   # 开着高级选项和菜单，点它里面，再把窗口最小化
            yield from small(spots)
            return
        if options == "1":
            a.piano_options()
            yield 2
            report("piano options")
        mouse(f"c:{spots[4]}")
        yield 2
        report("one menu")
        mouse(f"m:{spots[3]}", f"m:{spots[2]}", f"m:{spots[1]}")
        yield 2
        report("moved over others")
        mouse("kp:esc")
        yield 1.5
        report("escape")
        for turn in range(4):
            mouse(*[f"c:{s}" for s in (spots * 2)[turn:turn + 5]])
            yield 2.5
            report(f"five quick clicks {turn}")
        mouse(*[f"m:{s}" for s in spots * 4])
        yield 3
        report("quick moves")
        mouse("c:500,620")
        yield 1.5
        report("clicked elsewhere")
        mouse(f"c:{spots[4]}", f"m:{spots[3]}")
        yield 2
        subprocess.Popen(["osascript", "-e", 'tell application "Finder" to activate'])
        yield 3
        report("other program in front")
        subprocess.Popen(["osascript", "-e", 'tell application "System Events" to set frontmost of (first process whose unix id is %d) to true' % os.getpid()])
        yield 3
        report("back again")
        if a.piano_box is not None and a.piano_box.winfo_exists():
            mouse(f"c:{spots[4]}")
            yield 1
            a.piano_box.destroy()
            yield 1
            report("options closed under a menu")
            mouse("kp:esc")
            yield 1
            report("escape at the end")
        a.working = False
        os._exit(0)

    def native(w):
        every = mac.ask(P, mac.ask(P, mac.objc.objc_getClass(b"NSApplication"), b"sharedApplication"), b"windows")
        pick = ctypes.CFUNCTYPE(P, P, P, L)(mac.send)
        for i in range(mac.ask(L, every, b"count")):
            one = pick(every, mac.objc.sel_registerName(b"objectAtIndex:"), i)
            if round(mac.ask(sharp.Rect, one, b"frame").wide) == w.winfo_width():
                return one

    def tell(w, what):
        ctypes.CFUNCTYPE(None, P, P, P)(mac.send)(native(w), mac.objc.sel_registerName(what), None)

    def small(spots):
        a.piano_options()
        yield 2
        report("options")
        box = a.piano_box
        style = mac.ask(L, native(box), b"styleMask")
        print("style", style, "can minimize", bool(style & 4), flush=True)
        mouse(f"c:{spots[4]}")
        yield 1.5
        report("menu over options")
        mouse(f"c:{box.winfo_rootx() + 20},{box.winfo_rooty() + box.winfo_height() - 8}")
        yield 1.5
        report("clicked in options")
        mouse(f"c:{spots[1]}")
        yield 1.5
        mouse("kp:esc")
        yield 1
        report("menu then escape")
        if not box.winfo_exists():
            a.piano_options()
            yield 1.5
            box = a.piano_box
        if a.popup is None:
            mouse(f"c:{spots[4]}")
            yield 1.5
        for turn in range(2):
            tell(box, b"performMiniaturize:")
            for k in range(4):
                yield .7
                print("options state", box.state(), flush=True)
                report(f"options minimized {turn}{k}")
            box.deiconify()
            yield 1.5
            report(f"options back {turn}")
        if a.popup is None:
            mouse(f"c:{spots[4]}")
            yield 1.5
        tell(a, b"miniaturize:")
        yield 2.5
        report("all minimized")
        a.deiconify()
        yield 2.5
        report("all back")
        os._exit(0)
    steps = play()

    def step():
        try:
            wait = next(steps)
        except Exception:
            traceback.print_exc()
            os._exit(1)
        a.after(round(wait * 1000), step)
    a.after(2000, step)
    a.mainloop()


if __name__ == "__main__":
    main(*sys.argv[1:])
