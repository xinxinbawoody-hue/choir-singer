"""在 Windows 上反复滚动声部列表，检查有没有留下重影：和彻底重画之后的画面比较。"""
import base64
import ctypes
import io
import sys
import threading
import time

import numpy as np
from PIL import ImageGrab

sys.path.insert(0, ".")
from choir_singer import app as A
from choir_singer.score import Line, Note, Score

FIX = "--no-fix" not in sys.argv
if not FIX:
    A.clean_after_scrolling = lambda table: None
lines = [Line(f"男高音 1-1-{i}", [Note(k, k + .8, 55 + (k * 7 + i) % 12, "a") for k in range(150)]) for i in range(12)]
app = A.App()
app.geometry("1000x700+0+0")
app.lift()
app.messages.put(("score", (A.Path("a.musicxml"), Score(lines, [], [(i * 4, str(i)) for i in range(38)]))))


def pause(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(.005)


pause(2)
app._busy(True)
busy = [1]


def work():
    x = np.random.rand(300, 300)
    while busy:
        x @ x
        sum(range(20000))


for _ in range(4):
    threading.Thread(target=work, daemon=True).start()
canvas = app.table._parent_canvas


def grab():
    x, y = canvas.winfo_rootx(), canvas.winfo_rooty()
    return ImageGrab.grab((x, y, x + min(canvas.winfo_width(), 980 - x), min(y + canvas.winfo_height(), 700)))


worst = 0
for round_, steps in enumerate([[20] * 12, [-20] * 7, [60, 60, -40, 60], [-20] * 14, [7] * 30, [-33] * 8]):
    for n in steps:
        canvas.yview("scroll", n, "units")
        app.update()
        time.sleep(.02)
    pause(.6)
    before = grab()
    ctypes.windll.user32.RedrawWindow(ctypes.c_void_p(app.winfo_id()), None, None, 0x185)
    pause(.6)
    after = grab()
    diff = (np.abs(np.asarray(before, int) - np.asarray(after, int)).max(2) > 24).mean()
    print(f"fix={FIX} round={round_} wrong pixels={diff:.2%}", flush=True)
    if diff > worst:
        worst, shown = diff, before
if "--show" in sys.argv:
    shown = shown if worst else before
    out = io.BytesIO()
    shown.convert("P", palette=1, colors=32).save(out, "PNG", optimize=True)
    data = base64.b64encode(out.getvalue()).decode()
    print("IMG " + "\nIMG ".join(data[i:i + 4000] for i in range(0, len(data), 4000)), flush=True)
busy.clear()
app.destroy()
sys.exit(worst > .002 and FIX)
