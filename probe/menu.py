"""点开一个菜单，鼠标横着扫过别的菜单，同时不停截图，看收起来的菜单留下多少残影。"""
import ctypes, subprocess, sys, time
from pathlib import Path
import numpy as np
from PIL import Image, ImageGrab
sys.argv = [sys.argv[0]]
from shot import U, find, OUT, w
def grab(box): return ImageGrab.grab(box)
for kind, folder in (("old", "old"), ("new", ".")):
    p = subprocess.Popen([sys.executable, "probe/app.py", "base"], cwd=folder)
    time.sleep(20)
    h = find(p.pid); U.SetForegroundWindow(h); r = w.RECT(); U.GetWindowRect(h, ctypes.byref(r))
    box = r.left + 8, r.top, r.left + 700, r.top + 520
    y = r.top + 62; xs = [r.left + 50 + 54 * k for k in range(6)]
    U.SetCursorPos(xs[0], y); time.sleep(.2); U.mouse_event(2, 0, 0, 0, 0); U.mouse_event(4, 0, 0, 0, 0); time.sleep(.8)
    frames = [(0, 0, grab(box))]
    for turn in range(2):
        for k in (1, 2, 3, 4, 3, 2, 1, 0):
            t = time.time(); U.SetCursorPos(xs[k], y)
            while time.time() - t < .35: frames.append((k, round((time.time() - t) * 1000), grab(box)))
    out, i = [], 0
    ends = {}
    for n, (k, at, im) in enumerate(frames):
        if n + 1 == len(frames) or frames[n + 1][1] < at: ends[k] = np.asarray(im).astype(int)
    for k, at, im in frames[1:]:
        d = int((np.abs(np.asarray(im).astype(int) - ends[k]).max(2) > 24).sum())
        out.append((k, at, d // 100))
    print(kind, "menu/ms/hundreds of different pixels:", *[f"{k}:{at}:{d}" for k, at, d in out if d > 3], "| frames", len(out), flush=True)
    W = Image.new("RGB", (692 * 4, 520 * 3)); some = [f for f, o in zip(frames[1:], out) if o[2] > 3][:12]
    for j, (_, _, im) in enumerate(some): W.paste(im, (692 * (j % 4), 520 * (j // 4)))
    W.save(OUT / f"menu-{kind}.png"); grab(box).save(OUT / f"menu-{kind}-end.png"); p.kill(); time.sleep(1)
