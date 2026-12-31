"""记下改谱子和界面停顿用了多久，查为什么卡的时候看。只存在自己电脑里（speed.txt），不会发到别处。"""
import gc
import os
import sys
import threading
import time
from pathlib import Path

from .system import app_folder

SLOW = .25                                   # 界面停了这么久（秒）就记下来


class SpeedLog:
    def __init__(self):
        self.lines, self.edits, self.last, self.starved = [], {}, None, 0
        self.note(f"start, {os.cpu_count()} cpus")
        self.main, self.during = threading.get_ident(), []
        gc.callbacks.append(self._cleaning)
        threading.Thread(target=self._watch, daemon=True).start()

    def _cleaning(self, phase, info):
        """清理内存的时候别的线程都动不了。清理得久就记下来。"""
        if phase == "start":
            self.cleaning = time.monotonic()
        elif time.monotonic() - self.cleaning > SLOW / 2:
            self.note(f"cleaning memory took {(time.monotonic() - self.cleaning) * 1000:.0f} ms")

    def _watch(self):
        """界面停住的时候，看它停在哪一句，查起来才知道是什么在卡。"""
        noted = None
        while True:
            time.sleep(.05)
            began = self.last
            if began and time.monotonic() - began > SLOW and (began != noted or time.monotonic() - looked > 1):
                noted, looked = began, time.monotonic()
                for thread, frame in sys._current_frames().items():
                    waiting = Path(frame.f_code.co_filename).stem in ("threading", "queue", "selectors", "connection", "player")
                    where = self._where(frame) if thread == self.main or not waiting else ""
                    if thread == self.main:
                        self.during.append(where)
                    elif where and thread != threading.get_ident():          # 后台在忙什么，说不定是它占着
                        self.during.append("(also) " + where)

    @staticmethod
    def _where(frame):
        """停在哪一句。"""
        where = []
        while frame and len(where) < 4:
            code = frame.f_code
            if "tkinter" not in code.co_filename and "threading" not in code.co_filename:
                where.append(f"{Path(code.co_filename).stem}.{code.co_name}:{frame.f_lineno}")
            frame = frame.f_back
        return " < ".join(where)

    def note(self, words):
        self.lines.append(f"{time.strftime('%m-%d %H:%M:%S')} {words}")

    def tick(self, starved=0):
        """界面每隔几十毫秒来一次。隔得太久，就是中间停了。starved 是声音一共断过多少次。"""
        now = time.monotonic()
        if starved > self.starved + 3:       # 刚按下播放时，头一两段还没混好，不算
            self.note(f"sound ran dry {starved - self.starved} times")
        self.starved = starved
        if self.last and now - self.last > SLOW:
            during, self.during = self.during, []
            self.note(f"window paused {(now - self.last) * 1000:.0f} ms" + "".join(f"\n    in {where}" for where in dict.fromkeys(during)))
        self.last = now

    def zoomed(self, waited, started, frames, landed, size):
        """放大或缩小了一次：滚轮转了多久才看见第一帧，其中准备用了多久，每一帧多久，停下来又用了多久。时间都是秒。"""
        ms = lambda seconds: f"{seconds * 1000:.0f}"
        frames = sorted(frames) or [0]
        self.note(f"zoomed: first frame after {ms(waited)} ms (prepared {ms(started)}), {len(frames)} frames, usual {ms(frames[len(frames) // 2])}, "
                  f"longest {ms(frames[-1])}, landing {ms(landed)}, {size[0]}x{size[1]}")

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
