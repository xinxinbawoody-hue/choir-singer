"""只在 Windows 上：点一下以后，软件每做一件事就截一次屏，数一数做了几件事画面才对。和电脑快慢没有关系。

python packaging/step_check.py 谱子 名字；APP 是软件放在哪里。
"""
import os
import sys
import time
from pathlib import Path

sys.path[:0] = [os.environ["APP"], str(Path(__file__).resolve().parent)]


def main(score, name):
    import numpy as np
    from PIL import Image
    from choir_singer import app as A
    from restore_check import Screen
    A.i18n.load()
    A.smooth()
    a = A.App()

    def until(done, seconds=30):
        end = time.time() + seconds
        while not done() and time.time() < end:
            a.update()
            time.sleep(.004)
    a.geometry("1000x700+5+5")
    until(lambda: False, 2)
    a.load_score(Path(score))
    until(lambda: getattr(a, "score", None) and hasattr(a, "staff") and a.staff.pages and all(a.staff.pages))
    until(lambda: False, 2)
    a.lift()
    screen = Screen(a.winfo_rootx(), a.winfo_rooty(), a.winfo_width(), a.winfo_height())
    folder = Path("shots")
    folder.mkdir(exist_ok=True)
    for turn in range(4):
        shots = [screen.grab().copy()]
        plain = a.update_idletasks
        a.toggle_shown("bottom")
        shots.append(screen.grab().copy())
        quiet = 0
        while quiet < 40 and len(shots) < 900:
            quiet = 0 if a.tk.dooneevent(2) else quiet + 1
            if quiet:
                time.sleep(.01)
            shots.append(screen.grab().copy())
        last = shots[-1].astype(np.int16)
        wrong = [(np.abs(s.astype(np.int16) - last).max(2) > 12).mean() * 100 for s in shots]
        bad = [i for i, w in enumerate(wrong) if w > .05]
        kinds = [i for i in range(1, len(shots)) if (shots[i] != shots[i - 1]).any()]
        print(name, "show" if turn % 2 else "hide", "right after step", max(bad, default=0) + 1, "| changes on screen", len(kinds),
              "|", " ".join(f"{i}:{wrong[i]:.2f}%" for i in kinds[:25]), flush=True)
        if turn < 2:
            for i in kinds[:8]:
                Image.fromarray(shots[i][..., :3].astype(np.uint8)).save(folder / f"{name}-{turn}-{i:03}.png")
    os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
