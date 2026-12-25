"""只在 Windows 上：用真的鼠标和键盘，在各种地方点过以后按空格，看是不是每次都能播放和暂停。

python packaging/space_check.py 谱子
"""
import ctypes
import os
import sys
import time
import tkinter as tk
import traceback
from pathlib import Path

sys.path[:0] = [os.environ.get("APP", str(Path(__file__).resolve().parent.parent))]
KEYS = {"space": 0x20, "Escape": 0x1B, "Return": 0x0D, **{str(i): 0x30 + i for i in range(10)}}


def main(score):
    import customtkinter as ctk
    from choir_singer import app as A, headers as H
    user = ctypes.windll.user32
    A.i18n.load()
    A.smooth()
    a = A.App()
    a.report_callback_exception = lambda *e: traceback.print_exception(*e)

    def wait(seconds):
        until(lambda: False, seconds)

    def until(done, seconds=30):
        end = time.time() + seconds
        while not done() and time.time() < end:
            a.update()
            time.sleep(.004)
    a.geometry("1000x700+5+5")
    wait(2)
    a.load_score(Path(score))
    until(lambda: getattr(a, "score", None) and hasattr(a, "staff") and a.staff.pages and all(a.staff.pages))
    wait(2)
    calls = []

    def play(lead=None):
        a.player.playing = True
        calls.append("play")

    def pause():
        a.player.playing = False
        calls.append("pause")
    a.player.play, a.player.pause = play, pause
    until(lambda: all(r.track for r in a.rows if r.voice), 30)
    wait(.5)
    for k in a.transport.values():
        k.enable(True)

    def click(x, y):
        user.SetCursorPos(int(x), int(y))
        wait(.05)
        user.mouse_event(2, 0, 0, 0, 0)
        wait(.03)
        user.mouse_event(4, 0, 0, 0, 0)
        wait(.3)

    def on(w):
        click(w.winfo_rootx() + w.winfo_width() // 2, w.winfo_rooty() + w.winfo_height() // 2)

    def key(name="space"):
        user.keybd_event(KEYS[name], 0, 0, 0)
        wait(.03)
        user.keybd_event(KEYS[name], 0, 2, 0)
        wait(.15)

    def check(name):
        a.player.playing, n = False, len(calls)
        key()
        one = len(calls) - n
        key()
        two = len(calls) - n
        try:
            where = a.tk.call("focus")
        except tk.TclError as e:
            where = e
        print(f"{'ok ' if (one, two) == (1, 2) else 'BAD'} {name:36}", "" if (one, two) == (1, 2) else f"{one} {two} focus {str(where)!r}",
              "front", hex(user.GetForegroundWindow()), a.wm_frame(), flush=True)
    s, h = a.staff, a.headers
    c = s.canvas
    page = lambda: click(c.winfo_rootx() + 12, c.winfo_rooty() + c.winfo_height() - 12)
    check("just opened, nothing clicked")
    page()
    check("page")
    for name, w in (("play", a.transport["play"]), ("next", a.transport["next"]), ("click", a.transport["click"]), ("click off", a.transport["click"]),
                    ("slider", a.slider), ("time", a.time), ("half", list(s.keys.values())[1]), ("write", s.write_button), ("write off", s.write_button)):
        on(w)
        check(name)

    def cell(box):
        return click(h.canvas.winfo_rootx() + (box[0] + box[2]) / 2 * h.s, h.canvas.winfo_rooty() + (box[1] + box[3]) / 2 * h.s)
    on(s.force)
    key("5")
    check("typing a velocity")
    page()
    check("velocity, then page")
    for name in "LEVEL", "COUNT":
        cell(getattr(H, name))
        key("5")
        check(f"typing {name}")
        page()
        cell(getattr(H, name))
        key("Return")
        check(f"{name}, Return")
        cell(getattr(H, name))
        key("Escape")
        check(f"{name}, Escape")
        page()
    on(s.mark_button)
    wait(.6)
    check("marks open")
    click(s.panel.winfo_rootx() + 5, s.panel.winfo_rooty() + 5)
    check("marks clicked")
    s.close_marks()
    wait(.4)
    check("marks closed")
    page()
    a.piano_options()
    wait(1.2)
    check("piano options open")
    if a.piano_box:
        on(a.piano_box.play)
        a.player.playing = False
        check("piano options, play")
        page()
        check("piano options, then page")
        a.piano_options()
        wait(.6)
        a.piano_box.destroy()
        wait(.6)
        check("piano options closed")

    def find(w, kind):
        return [w] * isinstance(w, kind) + [x for y in w.winfo_children() for x in find(y, kind)]
    page()
    view = [w for w in find(a, tk.Label) if w.cget("text") in ("View", "视图")][0]
    on(view)
    key("Escape")
    check("menu, Escape")
    on(view)
    page()
    check("menu, then page")
    on(view)
    on(view)
    check("menu, menu again")
    key("Escape")
    a.move_side(True)
    wait(1)
    check("mixer window")
    click(a.side_window.winfo_rootx() + 60, a.side_window.winfo_rooty() + 14)
    check("mixer window clicked")
    a.move_side(False)
    wait(1)
    check("mixer window put back")
    a.toggle_shown("bottom")
    wait(.6)
    check("bottom bar hidden")
    a.toggle_shown("bottom")
    wait(.6)
    check("bottom bar shown")
    a.show_view("tracks")
    wait(1)
    check("tracks")
    a.show_view("staff")
    wait(1)
    check("staff again")
    windows(a, user, wait, page, check)
    os._exit(0)


def windows(a, user, wait, page, check):
    """“钢琴高级选项”最小化、跟着主窗口最小化再回来：是不是还在，是不是黑的。"""
    from PIL import ImageGrab
    user.GetParent.restype = user.GetForegroundWindow.restype = ctypes.c_void_p
    handle = lambda w: ctypes.c_void_p(user.GetParent(ctypes.c_void_p(w.winfo_id())))
    folder = Path("shots" + os.environ.get("RUN", ""))
    folder.mkdir(exist_ok=True)

    def look(name):
        box = a.piano_box
        there = box is not None and box.winfo_exists() and box.winfo_viewable()
        dark = None
        ImageGrab.grab().save(folder / f"{name}.png".replace(" ", "-").replace(",", ""))
        if there:
            x, y = box.winfo_rootx(), box.winfo_rooty()
            shot = ImageGrab.grab((x, y, x + box.winfo_width(), y + box.winfo_height())).convert("L")
            dark = round(sum(shot.histogram()[:12]) / (shot.width * shot.height), 2)
        print("window", name.ljust(34), "there", there, box.state(), "iconic", bool(user.IsIconic(handle(box))), "black part", dark, flush=True)
    page()
    a.piano_options()
    wait(1.2)
    style = user.GetWindowLongW(handle(a.piano_box), -16)
    print("window minimize button", bool(style & 0x20000), "tool window", bool(user.GetWindowLongW(handle(a.piano_box), -20) & 0x80), flush=True)
    look("open")
    if style & 0x20000:
        user.PostMessageW(handle(a.piano_box), 0x112, 0xF020, 0)
        for t in .05, .1, .3, 1, 2:
            wait(t)
            look(f"options minimized, {t}")
        page()
        look("then page clicked")
        a.piano_options()
        wait(1)
        look("asked for again")
    for turn in range(2):
        user.PostMessageW(handle(a), 0x112, 0xF020, 0)
        wait(1)
        look(f"all minimized {turn}")
        user.PostMessageW(handle(a), 0x112, 0xF120, 0)
        for t in .05, .1, .3, 1:
            wait(t)
            look(f"all back {turn}, {t}")
    check("after minimizing all")
    page()
    check("then page")


if __name__ == "__main__":
    main(*sys.argv[1:])
