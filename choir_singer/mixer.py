"""混音台：把各声部按力度曲线、音量、静音和独奏混在一起。播放和导出用的是同一套计算，所以听到的就是导出的。"""
import copy
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, fftconvolve, lfilter, sosfilt

from .i18n import t
from .system import put

SR = 44100
REVERB_SECONDS = 1.8
PEOPLE = 4                                   # 一条线有这么多人时，音量不增不减


class Track:
    """一个声部合成好的声音。"""

    def __init__(self, line, sound, pan=0.0, balance=None):
        self.line, self.draft = line, False  # draft：还不是真唱，只是简单的音色
        self.volume, self.people, self.muted, self.solo = 1.0, PEOPLE, False, False
        self.share = [(0.0, 1.0)]            # 这一行在每个时刻占这一批人的几分之几：[(秒, 比例)]
        plain = sound
        if line.piano:
            sound = _make_room(sound)
        self.balance = balance or _balance(sound, .08 if line.piano else .1)
        angle = (pan + 1) * np.pi / 4        # 单声道的按站位分到左右：人声，还有简单音色的钢琴
        wide = lambda sound: sound[:, None] * np.array([np.cos(angle), np.sin(angle)], np.float32) if sound.ndim == 1 else sound
        # 只听钢琴时不用给人声让位：音源本来是什么声音就是什么声音，回声也多一些
        self.alone = self._pack(_reverb(wide(plain) * self.balance, True, .22)) if line.piano else None
        sound = _reverb(wide(sound) * self.balance, line.piano)
        # 存成 16 位整数，长曲子能省一半内存
        self.sound, self.scale = self._pack(sound)

    @staticmethod
    def _pack(sound):
        scale = max(float(np.abs(sound).max()), 1e-9) / 32767
        return np.round(sound / scale).astype(np.int16), scale

    def with_sound(self, line, sound):
        """同样的设置，换上另一份声音。"""
        new = copy.copy(self)
        new.line, new.sound, new.alone = line, sound, None
        return new

    def block(self, start, count, alone=False):
        """alone 是只有钢琴在响。"""
        sound, scale = self.alone if alone and self.alone else (self.sound, self.scale)
        part = sound[start:start + count]
        # 人声各唱各的，不会整齐地叠在一起：人数翻倍，音量大约只增加 3 分贝
        crowd = 1 if self.line.piano else (self.people / PEOPLE) ** .5
        gain = np.full(len(part), scale * self.volume * crowd, np.float32)
        if not self.line.piano:              # 钢琴的强弱已经弹在声音里了
            times, levels = zip(*self.line.loudness)
            now = (start + np.arange(len(part))) / SR
            gain *= np.sqrt(np.interp(now, *zip(*self.share))).astype(np.float32)
            gain *= np.interp(now, times, levels).astype(np.float32)
            if self.line.pushes:
                gain *= np.interp(now, *zip(*self.line.pushes)).astype(np.float32)
        return part * gain[:, None]


def _balance(sound, target):
    """不同音源天生响度不同，先拉到差不多，再由音量滑块调整。只看真正有声音的地方，每 0.1 秒量一次。"""
    size = SR // 10
    power = (sound.reshape(len(sound), -1) ** 2).sum(1)
    power = np.add.reduceat(power, np.arange(0, len(power), size)) / size
    loud = power[power > power.max() * .003]
    return target / max(float(np.sqrt(loud.mean())) if len(loud) else 1, 1e-6)


def _make_room(sound):
    """钢琴和人声最挤的是 350 赫兹上下，两边叠在一起就发闷、发糊。

    把钢琴这一段让给人声，再把 3500 赫兹上下的琴槌声提亮一点，不用开很大声也听得清。
    """
    sound = sosfilt(butter(2, 45, "high", fs=SR, output="sos"), sound, axis=0)
    for center, gain, width in ((350, -4, .7), (3500, 4, 1)):
        a, w = 10 ** (gain / 40), 2 * np.pi * center / SR
        side = np.sin(w) / (2 * width)
        sound = lfilter([1 + side * a, -2 * np.cos(w), 1 - side * a], [1 + side / a, -2 * np.cos(w), 1 - side / a], sound, axis=0)
    return sound.astype(np.float32)


@lru_cache
def _hall(piano):
    """厅堂的回声。钢琴的音又密又短，回声里的低音和高音都要少，不然会糊成一片沙沙声。"""
    count = int(REVERB_SECONDS * SR)
    room = np.random.default_rng(1).normal(size=(count, 2)) * np.exp(-6.9 * np.arange(count) / count)[:, None]
    if piano:
        room = sosfilt(butter(2, (250, 3500), "band", fs=SR, output="sos"), room, axis=0)
    else:
        room = np.stack([np.convolve(room[:, c], np.ones(6) / 6, "same") for c in (0, 1)], 1)
    return (room / np.sqrt((room ** 2).sum(0))).astype(np.float32)


def _reverb(sound, piano, amount=None):
    """加一点厅堂混响。"""
    amount = amount or (.14 if piano else .22)
    out = sound.astype(np.float32).copy()
    for c in (0, 1):
        out[:, c] += amount * fftconvolve(sound[:, c], _hall(piano)[:, c])[:len(out)]
    return out


@dataclass
class Practice:
    """练唱用的混音：own 这几条音轨和平时一样响，别的人声和钢琴都轻一些，跟着唱时听得清自己的声部。"""
    own: list
    soft: float = 1                          # 别的再轻多少，由 Mixer.balance 算
    master: float = 1
    others, piano = .3, .5

    def mine(self, track):
        return any(track is x for x in self.own)

    def gain(self, track):
        return 1 if self.mine(track) else self.soft * (self.piano if track.line.piano else self.others)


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

    def _practice(self, how, start, count):
        tracks = [track for track in self.tracks if not track.muted or how.mine(track)]
        return self._sum(tracks, start, count, how.gain) * how.master

    def balance(self, how):
        """自己的声部在唱的时候，至少是别的加起来的两倍（6 分贝）；整份再调到刚好不破音。"""
        others = [track for track in self.tracks if not track.muted and not how.mine(track)]
        how.soft = how.master = 1
        mine = rest = 0.0
        for at in range(0, self.length, SR):
            power = float((self._sum(how.own, at, SR) ** 2).mean())
            if power > 1e-6:
                mine, rest = mine + power, rest + float((self._sum(others, at, SR, how.gain) ** 2).mean())
        if rest:
            how.soft = min(1, (mine / rest) ** .5 / 2)
        peak = max((float(np.abs(self._practice(how, at, SR)).max()) for at in range(0, self.length, SR)), default=0)
        how.master = .89 / peak if peak else 1

    @staticmethod
    def _sum(tracks, start, count, gain=lambda track: 1):
        out = np.zeros((count, 2), np.float32)
        alone = all(track.line.piano for track in tracks)
        for track in tracks:
            part = track.block(start, count, alone) * gain(track)
            out[:len(part)] += part
        return out

    def measure(self):
        """找出整首最响的地方，把总音量调到刚好不破音。静音的声部也算进去，这样切换静音时总音量不变。"""
        peak = max((float(np.abs(self._sum(self.tracks, at, SR)).max()) for at in range(0, self.length, SR)), default=0)
        self.master = .89 / peak if peak else 1.0

    def save(self, folder):
        """写出总混音和每个声部单独的文件，返回总混音的位置。"""
        target = Path(folder) / (t("合唱") + ".wav")
        self.export({target: None, **{Path(folder) / f"{k}_{safe_name(track.line.name)}.wav": track
                                      for k, track in enumerate(self.audible(), 1)}})
        return target

    def export(self, files, progress=lambda fraction: None):
        """files 是 {文件位置: 音轨}，None 表示总混音，也可以是 Practice。每个文件都一样长，拖进别的软件里能对齐。"""
        self.measure()
        length = self.length
        for k, (path, track) in enumerate(files.items()):
            progress(k / len(files))
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(track, Practice):
                self.balance(track)
            _write(path, (lambda at: self.block(at, SR)) if track is None else
                   (lambda at, track=track: self._practice(track, at, SR)) if isinstance(track, Practice) else
                   (lambda at, track=track: track.block(at, SR) * self.master), length)


def safe_name(name):
    """去掉文件名里不能用的字符。"""
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("._")


def _write(path, block, length):
    extra = dict(compression_level=.1) if path.suffix == ".mp3" else {}      # 0 是音质最好，1 是文件最小
    half = path.with_name(f"{path.stem}.part{path.suffix}")          # 写完再改名，中途关掉也不会留下坏文件
    try:
        with sf.SoundFile(half, "w", SR, 2, **extra) as f:
            for at in range(0, length, SR):
                f.write(np.clip(block(at)[:length - at], -1, 1))
        put(half, path)
    finally:
        half.unlink(missing_ok=True)
