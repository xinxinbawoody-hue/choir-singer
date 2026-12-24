"""只在 Windows 上：点一下以后，底栏多久才完全收好或打开。电脑一边在忙，像正在演唱。

python packaging/bar_check.py 谱子 名字；APP 是软件放在哪里。
"""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path[:0] = [os.environ["APP"], str(Path(__file__).resolve().parent)]


def main(score, name):
    import numpy as np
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
    a.geometry("1800x980+5+5")
    until(lambda: False, 2)
    a.load_score(Path(score))
    until(lambda: getattr(a, "score", None) and hasattr(a, "staff") and a.staff.pages and all(a.staff.pages))
    until(lambda: False, 2)
    a.lift()
    screen = Screen(a.winfo_rootx() + 5, a.winfo_rooty() + 100, 1700, 860)
    for busy in 0, 1:
        if busy:
            for _ in range(os.cpu_count()):
                subprocess.Popen([sys.executable, "-c", "import time;t=time.time()\nwhile time.time()-t<60:sum(range(9999))"])

            def work():
                one = np.random.rand(400, 400)
                while True:
                    for _ in range(3):
                        one @ one
                    sum(i % 7 for i in range(3000))
            threading.Thread(target=work, daemon=True).start()
            until(lambda: False, 1)
        took = []
        for turn in range(8):
            shots, stop = [], [0]

            def watch():
                while not stop[0]:
                    shots.append((time.perf_counter(), screen.grab()[::3, ::3]))
                    time.sleep(.01)
            w = threading.Thread(target=watch)
            w.start()
            until(lambda: False, .1)
            began = time.perf_counter()
            a.toggle_shown("bottom")
            until(lambda: False, 1.5)
            stop[0] = 1
            w.join()
            last = shots[-1][1].astype(np.int16)
            wrong = [t for t, s in shots if (np.abs(s.astype(np.int16) - last).max(2) > 12).mean() > .0005]
            took.append(round((max(wrong, default=began) - began) * 1000) if shots else -1)
        print(name, "busy" if busy else "idle", "hide", took[::2], "show", took[1::2], flush=True)
    os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
