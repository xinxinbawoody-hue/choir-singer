"""节拍器和预备拍。只在播放时听得到，不会混进导出的音频里。"""
from bisect import bisect_left

import numpy as np

from .mixer import SR

LENGTH = SR // 20                            # 每一下响 0.05 秒


def _tick(pitch, level):
    now = np.arange(LENGTH) / SR
    wave = level * np.sin(2 * np.pi * pitch * now) * np.exp(-now * 90) * np.minimum(now * 2000, 1)
    return np.repeat(wave[:, None], 2, 1).astype(np.float32)


STRONG, WEAK = _tick(1760, .5), _tick(1175, .32)


def pulse(sign, length):
    """这个拍号一下是几拍（四分音符算一拍）。八六、八九这样的，三个八分音符一下。"""
    count, unit = sign or (length, 4)
    return 12 / unit if unit >= 8 and count > 3 and count % 3 == 0 else 4 / unit


def beats(score):
    """[(第几秒, 是不是小节的第一下)]。弱起的小节从后往前数，第一下不重。"""
    found = []
    for k, (at, length, sign) in enumerate(score.meters):
        step, full = pulse(sign, length), sign[0] * 4 / sign[1] if sign else length
        count = int(np.ceil(length / step - 1e-6))
        if not k and length < full - 1e-6:   # 弱起
            found += [(score.seconds(at + length - i * step), False) for i in range(count, 0, -1) if length - i * step > -1e-6]
        else:
            found += [(score.seconds(at + i * step), not i) for i in range(count)]
    return found


class Clicks:
    def __init__(self, score):
        self.beats = beats(score)
        self.starts = [round(at * SR) for at, _ in self.beats]

    def add(self, out, start, speed=1):
        """out 是从 start 开始的一小段声音，把落在里面的节拍加上去。speed 是放多快。"""
        for i in range(bisect_left(self.starts, start - LENGTH), len(self.starts)):
            at = round((self.starts[i] - start) / speed)
            if at >= len(out):
                break
            if at <= -LENGTH:                # 放慢时，前面的可能已经响完了
                continue
            sound = (STRONG if self.beats[i][1] else WEAK)[max(-at, 0):len(out) - at]
            out[max(at, 0):max(at, 0) + len(sound)] += sound


def count_in(score, seconds, block, speed=1):
    """从 seconds 开始播放以前数的一小节。前面补一点静音，凑成整段，数完正好接上。"""
    beat = score.beat(seconds)
    at, length, sign = next((bar for bar in reversed(score.meters) if bar[0] <= beat + 1e-3), (0, 4, (4, 4)))
    step = pulse(sign, length)
    bar = max(round((sign[0] * 4 / sign[1] if sign else length) / step), 1)
    count = bar if bar > 2 else bar * 2      # 八六拍一小节只有两下，太快就开始了：数两小节
    gap = round((score.seconds(beat + 1e-3) - score.seconds(beat)) * 1000 * step * SR / speed)
    out = np.zeros((-(-gap * count // block) * block, 2), np.float32)
    for i in range(count):
        first = len(out) - (count - i) * gap
        sound = STRONG if i % bar == 0 else WEAK
        out[first:first + LENGTH] += sound[:len(out) - first]
    return out
