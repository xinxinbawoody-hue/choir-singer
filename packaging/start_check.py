"""只在 Windows 上：收展底栏、打开音量控制时连续截屏，数一数中间露出来几种样子。

python packaging/curtain_check.py 谱子 文件夹。APP 是要试的那一份软件在哪里。
"""
import faulthandler
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ACTIONS = ("start", "stop", "words", "start", "stop", "words")


def child(score):
    sys.path.insert(0, os.environ["APP"])
    from choir_singer import app as A
    A.i18n.load()
    a = A.App()
    go = threading.Event()

    def render(jobs, *rest, stop=None, **more):
        go.wait(20)
        go.clear()
        raise A.Cancelled
    A.render, A.sound_file, A.voices.is_installed, a._agree, a._vowel, a._keys = render, lambda *x: "x", lambda k: True, lambda m: True, lambda r: None, lambda r: None
    a._sing_soon = lambda *x: None
    a.report_callback_exception = lambda *e: traceback.print_exception(*e)
    a.geometry(f"{min(1500, a.winfo_screenwidth() - 20)}x{min(900, a.winfo_screenheight() - 90)}+5+5")
    a.after(1200, lambda: a.load_score(Path(score)))
    todo = {"start": lambda: (go.clear(), a.start()), "stop": lambda: (a.start(), go.set()), "words": lambda: a.toggle_shown("words"), "out": lambda: a.move_side(True), "hide bottom": lambda: a.toggle_shown("bottom"), "show bottom": lambda: a.toggle_shown("bottom"), "hide mixer": a.toggle_side,
            "show mixer": a.toggle_side, "tracks": lambda: a.show_view("tracks"), "staff": lambda: a.show_view("staff")}
    asked, wire = [], socket.create_connection(("127.0.0.1", int(os.environ["WIRE"])))   # 不用标准输入：有线程在等它的时候，Windows 开不了新的进程
    faulthandler.dump_traceback_later(60, exit=True)
    threading.Thread(target=lambda: [asked.append(line.strip()) for line in wire.makefile()], daemon=True).start()

    def look():
        while asked:
            began, name = time.time(), asked.pop(0)
            todo[name]()
            print("did", round((time.time() - began) * 1000), flush=True)
        a.after(5, look)

    def ready():
        if not (a.staff.pages and all(a.staff.pages)):
            return a.after(200, ready)
        a.lift()
        a.focus_force()
        a.after(4000, lambda: print("ready", a.winfo_rootx(), a.winfo_rooty(), a.winfo_width(), a.winfo_height(), flush=True))
        look()
    a.after(2500, ready)
    a.mainloop()


def main(score, folder):
    import numpy as np
    from PIL import Image
    from restore_check import Screen
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    ear = socket.create_server(("127.0.0.1", 0))
    os.environ["WIRE"] = str(ear.getsockname()[1])
    app = subprocess.Popen([sys.executable, __file__, "--child", score], stdout=subprocess.PIPE, text=True, encoding="utf-8")
    while not (line := app.stdout.readline()).startswith("ready"):
        if not line:
            sys.exit("no window")
    wire = ear.accept()[0]
    screen = Screen(*map(int, line.split()[1:]))
    if os.environ.get("BUSY"):               # 电脑慢的时候
        for _ in range(os.cpu_count() + 1):
            subprocess.Popen([sys.executable, "-c", "import time\nend=time.time()+30\nwhile time.time()<end: pass"])
        time.sleep(1)
    for turn in range(2):
        for name in ACTIONS:
            before, seen, end = screen.grab(), [], time.time() + 1.4
            wire.sendall((name + "\n").encode())
            while time.time() < end:
                shot = screen.grab()
                if not seen or (shot != seen[-1][1]).any():
                    seen.append((time.time(), shot))
            took, last = app.stdout.readline().strip(), seen[-1][1]
            away = lambda a, b: (np.abs(a.astype(np.int16) - b).max(2) > 40).mean()
            between = [(t, x) for t, x in seen if away(x, before) > .002 and away(x, last) > .002]
            print(f"{name:12} {took:8} pictures between: {len(between)}", f"{(seen[-1][0] - between[0][0]) * 1000:.0f} ms" if between else "",
                  f"changed {away(before, last):.2f}", flush=True)
            for k, (_, x) in enumerate(between[:3] if turn == 0 else ()):
                Image.fromarray(x).resize((750, 450)).save(folder / f"{ACTIONS.index(name)}{len(seen)}-{name.replace(' ', '-')}-{k}.png")
            if turn == 0:
                Image.fromarray(last).save(folder / f"{ACTIONS.index(name)}{len(seen)}-{name.replace(' ', '-')}-end.png")
    wire.sendall(b"out\n")
    time.sleep(2.5)
    from PIL import ImageGrab
    ImageGrab.grab().save(folder / "out.png")
    app.kill()


if __name__ == "__main__":
    child(sys.argv[2]) if sys.argv[1] == "--child" else main(*sys.argv[1:])
