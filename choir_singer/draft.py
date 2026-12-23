"""简单的音色：AI 还没唱的时候，马上就能听到旋律。"""
import numpy as np

from .mixer import SR, Track

LEVEL = .75                                  # 比真唱轻一点，不抢


def tone(midi, seconds, attack=.02, release=.08):
    """一个柔和的长音，像远处的“呜”。"""
    count = max(int((seconds + release) * SR), 1)
    t, f = np.arange(count, dtype=np.float32) / SR, 440 * 2 ** ((midi - 69) / 12)
    wave = sum(level * np.sin(2 * np.pi * f * k * t) for k, level in enumerate((1, .35, .18, .06), 1) if f * k < 12000)
    shape = np.minimum(1, np.minimum(t / attack, (count / SR - t) / release))
    return (wave * shape * (.75 + .25 * np.exp(-3 * t))).astype(np.float32) * .3


def track(line, seconds, pan=0.0):
    """整条旋律线的简单音色。"""
    sound = np.zeros(int((seconds + 3) * SR), np.float32)
    for n in line.notes:
        at, wave = int(n.start * SR), tone(n.midi, n.end - n.start)
        wave = wave[:len(sound) - at]
        sound[at:at + len(wave)] += wave
    made = Track(line, sound, pan)
    made.scale *= LEVEL
    made.draft = True
    return made


def changed_span(old, new):
    """两串音符从哪里到哪里不一样，返回 (开始秒, 结束秒)；全都一样就是 None。"""
    head = 0
    while head < min(len(old), len(new)) and old[head] == new[head]:
        head += 1
    if head == len(old) == len(new):
        return None
    tail = 0
    while tail < min(len(old), len(new)) - head and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    left = old[head:len(old) - tail] + new[head:len(new) - tail]
    return min(n.start for n in left), max(n.end for n in left)


def patch(real, line, span, pan=0.0):
    """改过的那一段先换成简单音色，其他地方还是真唱。"""
    begin, end = max(0, span[0] - .05), span[1] + .3
    piece = track(line, max(line.end, end), pan)
    a, b = int(begin * SR), min(int(end * SR), len(real.sound))
    fresh = piece.sound[a:b] * piece.scale / real.scale
    fade = np.minimum(1, np.minimum(np.arange(b - a), np.arange(b - a)[::-1]) / (.04 * SR))[:len(fresh), None]
    sound = real.sound.copy()
    sound[a:a + len(fresh)] = np.clip(sound[a:a + len(fresh)] * (1 - fade) + fresh * fade, -32767, 32767)
    return real.with_sound(line, sound)
