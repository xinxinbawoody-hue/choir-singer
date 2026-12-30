"""记下改谱子和界面停顿用了多久，查为什么卡的时候看。只存在自己电脑里（speed.txt），不会发到别处。"""
import os
import sys
import threading
import time
from pathlib import Path

from .system import app_folder

SLOW = .25                                   # 界面停了这么久（秒）就记下来


class SpeedLog:
    def __init__(self):
        self.lines, self.edits, self.last = [], {}, None
        self.note(f"start, {os.cpu_count()} cpus")
        self.main, self.during = threading.get_ident(), []
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        """界面停住的时候，看它停在哪一句，查起来才知道是什么在卡。"""
        noted = None
        while True:
            time.sleep(.05)
            began = self.last
            if began and time.monotonic() - began > SLOW and (began != noted or time.monotonic() - looked > 1):
                noted, looked = began, time.monotonic()
                frame, where = sys._current_frames().get(self.main), []
                while frame and len(where) < 4:
                    code = frame.f_code
                    if "tkinter" not in code.co_filename and "threading" not in code.co_filename:
                        where.append(f"{Path(code.co_filename).stem}.{code.co_name}:{frame.f_lineno}")
                    frame = frame.f_back
                self.during.append(" < ".join(where))

    def note(self, words):
        self.lines.append(f"{time.strftime('%m-%d %H:%M:%S')} {words}")

    def tick(self):
        """界面每隔几十毫秒来一次。隔得太久，就是中间停了。"""
        now = time.monotonic()
        if self.last and now - self.last > SLOW:
            during, self.during = self.during, []
            self.note(f"window paused {(now - self.last) * 1000:.0f} ms" + "".join(f"\n    in {where}" for where in dict.fromkeys(during)))
        self.last = now

    def asked(self, number, began):
        """began 开始的修改，要第 number 次排版的结果。时间都是 time.time()，几个进程里是同一个钟。"""
        self.edits[number] = began, time.time()

    def shown(self, number, steps, scale):
        """画出来了。steps 是各个进程做了什么：[(做什么, 开始, 结束)]。"""
        if number not in self.edits:
            return
        began, sent = self.edits.pop(number)
        self.edits = {k: v for k, v in self.edits.items() if k > number}
        since = lambda at: f"{(at - began) * 1000:.0f}"
        parts = ", ".join(f"{what} {since(a)}-{since(b)}" for what, a, b in sorted(steps, key=lambda s: s[1]))
        self.note(f"edit shown {since(time.time())} ms (asked {since(sent)}, {parts}), zoom {scale:.2f}")

    def save(self):
        """接着写在文件后面；太长就从头来。"""
        lines, self.lines = self.lines, []
        if not lines:
            return
        try:
            path = app_folder() / "speed.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w" if path.exists() and path.stat().st_size > 300_000 else "a", encoding="utf-8") as file:
                file.write("\n".join(lines) + "\n")
        except OSError:
            pass
