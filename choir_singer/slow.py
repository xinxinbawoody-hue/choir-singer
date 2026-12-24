"""放慢播放，音高不变：练唱时跟得上。

一小段一小段地拼：每一段从原来的声音里该到的地方附近，找和刚放完的那段接得最顺的位置，再淡入淡出接起来。
"""
import numpy as np
from scipy.signal import fftconvolve

HOP = 2048                                   # 一段多长，约 0.05 秒
NEAR = 1024                                  # 可以往前后找多远。比男低音最低的音的一个周期长就行


class Slow:
    def __init__(self, block):
        self.block = block                   # block(从第几个采样开始, 要几个)，开始可以是负的
        self.after = None                    # 刚放完的那一段，原来后面接着的是什么
        self.expect, self.left = None, None  # 接着该从哪里放；做好了还没拿走的

    def _read(self, start, count):
        skip = max(-start, 0)
        if skip >= count:
            return np.zeros((count, 2), np.float32)
        found = self.block(start + skip, count - skip)
        return np.concatenate([np.zeros((skip, 2), np.float32), found]) if skip else found

    def _piece(self, at):
        if self.after is None:
            whole = self._read(at, 2 * HOP)
            self.after = whole[HOP:]
            return whole[:HOP]
        near = self._read(at - NEAR, 2 * NEAR + 2 * HOP)
        mono, want = near.sum(1).astype(np.float64), self.after.sum(1).astype(np.float64)
        alike = fftconvolve(mono[:2 * NEAR + HOP], want[::-1], "valid")
        power = np.concatenate([[0], np.cumsum(mono[:2 * NEAR + HOP] ** 2)])
        k = int(np.argmax(alike / np.sqrt(np.maximum(power[HOP:] - power[:-HOP], 0) + 1e-6)))
        fade = np.sin(np.linspace(0, np.pi / 2, HOP, endpoint=False, dtype=np.float32))[:, None] ** 2
        out = self.after * (1 - fade) + near[k:k + HOP] * fade
        self.after = near[k + HOP:k + 2 * HOP]
        return out

    def next(self, at, count, speed):
        """从原来的第 at 个采样起，放出 count 个采样。count 最多是 HOP，整除 HOP。"""
        if at != self.expect:                # 跳到别处去了，重新开始
            self.after = self.left = None
        if self.left is None or not len(self.left):
            self.left = self._piece(at)
        out, self.left = self.left[:count], self.left[count:]
        self.expect = at + step(count, speed)
        return out.copy()


def step(count, speed):
    """放出 count 个采样，原来的声音走了多少。"""
    return round(count * speed)
