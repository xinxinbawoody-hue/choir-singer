"""混音台：把各声部按力度曲线、音量、静音和独奏混在一起。播放和导出用的是同一套计算，所以听到的就是导出的。"""
import re
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import fftconvolve

from .i18n import t

SR = 44100
REVERB_SECONDS, REVERB_WET = 1.8, .22


class Track:
    """一个声部合成好的声音。"""

    def __init__(self, line, sound, pan=0.0, balance=None):
        self.line = line
        self.volume, self.muted, self.solo = 1.0, False, False
        self.balance = balance or _balance(sound, .06 if line.piano else .1)
        if sound.ndim == 1:                  # 人声是单声道：按站位分到左右
            angle = (pan + 1) * np.pi / 4
            sound = sound[:, None] * np.array([np.cos(angle), np.sin(angle)], np.float32)
        sound = _reverb(sound * self.balance)
        # 存成 16 位整数，长曲子能省一半内存
        self.scale = max(float(np.abs(sound).max()), 1e-9) / 32767
        self.sound = np.round(sound / self.scale).astype(np.int16)

    def block(self, start, count):
        part = self.sound[start:start + count]
        gain = np.full(len(part), self.scale * self.volume, np.float32)
        if not self.line.piano:              # 钢琴的强弱已经弹在声音里了
            times, levels = zip(*self.line.loudness)
            gain *= np.interp((start + np.arange(len(part))) / SR, times, levels).astype(np.float32)
        return part * gain[:, None]


def _balance(sound, target):
    """不同音源天生响度不同，先拉到差不多，再由音量滑块调整。"""
    loud = np.abs(sound) > .02 * max(np.abs(sound).max(), 1e-9)
    return target / max(float(np.sqrt(np.mean(sound[loud] ** 2))) if loud.any() else 1, 1e-6)


def _reverb(sound):
    """加一点厅堂混响。"""
    count = int(REVERB_SECONDS * SR)
    room = np.random.default_rng(1).normal(size=(count, 2)) * np.exp(-6.9 * np.arange(count) / count)[:, None]
    out = sound.astype(np.float32).copy()
    for c in (0, 1):
        r = np.convolve(room[:, c], np.ones(6) / 6, "same").astype(np.float32)
        out[:, c] += REVERB_WET * fftconvolve(sound[:, c], r / np.sqrt((r ** 2).sum()))[:len(out)]
    return out


class Mixer:
    def __init__(self):
        self.tracks = []
        self.master = 1.0

    @property
    def length(self):
        return max((len(track.sound) for track in self.tracks), default=0)

    def audible(self):
        solo = any(track.solo for track in self.tracks)
        return [track for track in self.tracks if not track.muted and (track.solo or not solo)]

    def block(self, start, count):
        return self._sum(self.audible(), start, count) * self.master

    @staticmethod
    def _sum(tracks, start, count):
        out = np.zeros((count, 2), np.float32)
        for track in tracks:
            part = track.block(start, count)
            out[:len(part)] += part
        return out

    def measure(self):
        """找出整首最响的地方，把总音量调到刚好不破音。静音的声部也算进去，这样切换静音时总音量不变。"""
        peak = max((float(np.abs(self._sum(self.tracks, at, SR)).max()) for at in range(0, self.length, SR)), default=0)
        self.master = .89 / peak if peak else 1.0

    def save(self, out):
        """写出总混音和每个声部单独的文件，返回总混音的位置。"""
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        self.measure()
        length = self.length
        for k, track in enumerate(self.audible(), 1):
            name = re.sub(r'[\\/:*?"<>|\s]+', "_", track.line.name)
            _write(out / f"{k}_{name}.wav", lambda at: track.block(at, SR) * self.master, length)
        target = out / (t("合唱") + ".wav")
        _write(target, lambda at: self.block(at, SR), length)
        return target


def _write(path, block, length):
    with sf.SoundFile(path, "w", SR, 2) as f:
        for at in range(0, length, SR):
            f.write(np.clip(block(at)[:length - at], -1, 1))
