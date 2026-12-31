"""在另一个进程里弹钢琴。

好的钢琴音源有 1 GB 多，打开要好几秒，音源组件打开它的时候不让别的线程动，放在一起整个软件都会停住，声音也断。
分开以后界面和播放都不受影响；弹完了音源先不关，接着调真人感、踏板就不用再打开一次。
"""
import multiprocessing
import threading
import time

import numpy as np

IDLE = 120                                   # 这么久没有要弹的就结束，把内存让出来
PIECE = 1 << 20                              # 声音一次送多少字节：一大块地送，复制的时候界面会停一下


class Pianist:
    def __init__(self):
        self.process = self.line = None
        self.lock = threading.Lock()         # 一次只弹一份
        self.closed = False

    def play_all(self, lines, soundfont, length, cancelled=lambda: False):
        for line in lines:
            out = np.zeros((length, 2), np.float32)
            self._ask(("play", str(soundfont), line, length), out, cancelled)
            yield out

    def keys(self, soundfont, tool, shape):
        out = np.zeros(shape, np.float16)
        self._ask(("keys", str(soundfont), tool), out)
        return out

    def _ask(self, request, out, cancelled=lambda: False):
        from .piano import PianoError, cannot_open
        while not self.lock.acquire(timeout=.05):
            if cancelled():
                raise InterruptedError
        try:
            if cancelled():
                raise InterruptedError
            for again in (True, False):
                try:
                    if self.process is None or not self.process.is_alive():
                        self._start()
                    self.stop.clear()
                    self.line.send(request)
                    answer = self._answer(cancelled)
                    if answer == "ready":
                        into = memoryview(out).cast("B")
                        for at in range(0, len(into), PIECE):
                            self._wait()
                            self.line.recv_bytes_into(into[at:at + PIECE])
                    break
                except (EOFError, OSError):  # 正好闲够了，自己结束了：再开一个。又不行就是真的弹不了
                    self._end()
                    if self.closed:
                        raise InterruptedError from None
                    if not again:
                        raise PianoError(cannot_open(request[1])) from None
        finally:
            self.lock.release()
        if answer == "stopped":
            raise InterruptedError
        if answer == "failed":
            raise PianoError(cannot_open(request[1]))

    def _wait(self):
        while not self.line.poll(.1):
            if not self.process.is_alive() and not self.line.poll():
                raise EOFError

    def _answer(self, cancelled):
        while not self.line.poll(.05):
            if cancelled():
                self.stop.set()
            if not self.process.is_alive() and not self.line.poll():
                raise EOFError
        return self.line.recv()

    def _start(self):
        self._end()
        context = multiprocessing.get_context("spawn")
        self.line, far = context.Pipe()
        self.stop = context.Event()
        self.process = context.Process(target=_work, args=(far, self.stop), daemon=True)
        self.process.start()
        far.close()

    def _end(self):
        if self.line is not None:
            self.line.close()
        if self.process is not None:
            self.process.terminate()
        self.process = self.line = None

    def close(self):
        """软件要关了。正在弹的那个线程会看到进程没了，自己停下来。"""
        self.closed = True
        if self.process is not None:
            self.process.terminate()


def _work(line, stop):
    from . import piano
    from .turns import give_way, hurry
    hurry(process=True)
    give_way()                               # 排在界面和放声音的后面
    opened, synth = None, None
    while True:
        try:
            if not line.poll(IDLE):
                return
            kind, soundfont, *rest = line.recv()
        except (EOFError, OSError):          # 软件关了
            return
        try:
            if opened != soundfont:
                synth = opened = None        # 先把上一个关掉，内存里不同时放两个
                synth = piano.open_font(soundfont)
                opened = soundfont
            sound = piano.perform(*synth, *rest, stop.is_set) if kind == "play" else piano.strike(*synth, *rest)
            answer = "ready"
        except InterruptedError:
            answer = "stopped"
        except piano.PianoError:
            answer = "failed"
        try:
            line.send(answer)
            if answer == "ready":
                data = memoryview(np.ascontiguousarray(sound)).cast("B")
                for at in range(0, len(data), PIECE):
                    line.send_bytes(data[at:at + PIECE])
        except OSError:
            return
        sound = data = None
