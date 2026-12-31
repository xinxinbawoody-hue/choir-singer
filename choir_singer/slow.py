"""放慢播放，音高不变：练唱时跟得上。

相位声码器：声音分成一小片一小片的频率，每一片照它自己的快慢接着转下去，所以长音是平滑的，不会一顿一顿。
每个谱峰带着周围的一起转，音色才不会散。突然响起来的地方（钢琴、咬字）按原来的速度走过去，只响一下，前后的长音再多放慢一点补回来。
练习网页（data/practice.html）里用的是同一个办法，改的时候两边一起改。
"""
import numpy as np

SIZE = 4096                                  # 一次看多长，约 0.09 秒：短了低音不干净，长了起音会糊
HOP = SIZE // 4                              # 隔多远看一次
SHORT = 1024                                 # 听有没有突然响起来的，要看得短
SUDDEN = .13                                 # 高频一下子多出来多少，才算突然响起来
PASS = 3                                     # 起音走过去要几步
WINDOW = np.sin(np.pi * (np.arange(SIZE, dtype=np.float32) + .5) / SIZE)[:, None] ** 2
BRIEF = np.hanning(SHORT).astype(np.float32)
AHEAD = 2048                                 # 一次多要这么多，不用每步都去混音


class Slow:
    def __init__(self, block):
        self.block = block                   # block(从第几个采样开始, 要几个)，开始可以是负的
        self.expect = None                   # 接着该从哪里放
        self._begin()

    def _begin(self):
        self.left = np.zeros((0, 2), np.float32)             # 做好了还没拿走的
        self.at = None                       # 现在看到原来的哪里
        self.turned, self.sudden = None, 0   # 上一次转过以后的样子；起音还要走几步
        self.sum = np.zeros((SIZE, 2), np.float32)           # 几次叠在一起，还没有叠完的
        self.start, self.known = 0, np.zeros((0, 2), np.float32)               # 要来的声音，从第几个采样起

    def _read(self, start, count):
        """原来的声音。开头以前是安静的。"""
        if not len(self.known) or start < self.start:
            self.start, self.known = start, np.zeros((0, 2), np.float32)
        end = self.start + len(self.known)
        if start + count > end:
            more, skip = max(start + count - end, AHEAD), max(-end, 0)
            new = self.block(end + skip, more - skip) if skip < more else np.zeros((0, 2), np.float32)
            keep = max(start - SIZE - self.start, 0)         # 前面用过的不要了
            self.known = np.concatenate([self.known[keep:], np.zeros((min(skip, more), 2), np.float32), new])
            self.start += keep
        return self.known[start - self.start:start - self.start + count]

    def _struck(self, at):
        """at 后面的一步里，有没有突然响起来的音。"""
        near = HOP // 4
        seen = np.lib.stride_tricks.sliding_window_view(self._read(at - SHORT - near, HOP + SHORT + 2 * near).sum(1), SHORT)[::near]
        parts = np.sqrt(np.abs(np.fft.rfft(seen * BRIEF, axis=1))[:, 3:])
        return (np.maximum(parts[2:] - parts[:-2], 0).sum(1) / (parts[2:].sum(1) + parts[:-2].sum(1) + 1e-2)).max() > SUDDEN

    def _look(self, at):
        return np.fft.rfft(self._read(at - SIZE // 2, SIZE) * WINDOW, axis=0)

    def _frame(self):
        """看一次，转到和上一次接得上，叠上去。"""
        at = round(self.at)
        before = None if self.turned is None else self._look(at - HOP)
        now = self._look(at)
        if before is not None:
            loud = np.abs(now.sum(1))
            tops = np.flatnonzero((loud[2:-2] > loud[1:-3]) & (loud[2:-2] >= loud[3:-1]) & (loud[2:-2] > loud[:-4]) & (loud[2:-2] >= loud[4:])) + 2
            if len(tops):
                turn = (self.turned.sum(1) * np.conj(before.sum(1)))[tops]
                size = np.abs(turn)
                turn = np.where(size > 1e-9, turn / np.maximum(size, 1e-9), 1)
                now = now * turn[np.searchsorted((tops[1:] + tops[:-1] + 1) // 2, np.arange(len(loud)), side="right")][:, None]
        self.turned = now
        self.sum = np.concatenate([self.sum[HOP:], np.zeros((HOP, 2), np.float32)])
        self.sum += (np.fft.irfft(now, axis=0) * WINDOW / 1.5).astype(np.float32)

    def _go(self, wanted, speed):
        """走一步。wanted 是现在本来应该到哪里：起音会多走一点，所以平常走在后面一点，起音正好赶上。"""
        pace = speed
        if speed < 1:
            if self._struck(round(self.at + .3 * SIZE)):
                self.sudden = PASS
            pace = 1 if self.sudden else min(max(speed - (self.at - wanted + 1.8 * (1 - speed) * HOP) / (6 * HOP), .35 * speed), 1)
            self.sudden = max(self.sudden - 1, 0)
        self.at += HOP * pace

    def next(self, at, count, speed):
        """从原来的第 at 个采样起，放出 count 个采样。"""
        if at != self.expect:                # 跳到别处去了，重新开始：先把前面的几次叠好
            self._begin()
        while len(self.left) < count:
            wanted = at + (len(self.left) + SIZE / 2) * speed                  # 每次看的是中间
            if self.at is None:
                self.at = wanted - 3 * HOP * speed
                for _ in range(3):
                    self._frame()
                    self.at += HOP * speed
            self._frame()
            self._go(wanted, speed)
            self.left = np.concatenate([self.left, self.sum[:HOP]])
        out, self.left = self.left[:count], self.left[count:]
        self.expect = at + step(count, speed)
        return out.copy()


def step(count, speed):
    """放出 count 个采样，原来的声音走了多少。"""
    return round(count * speed)
