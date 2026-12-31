"""混音台：把各声部按力度曲线、音量、静音和独奏混在一起。播放和导出用的是同一套计算，所以听到的就是导出的。"""
import copy
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, fftconvolve, lfilter, oaconvolve, resample_poly, sosfilt, welch

from .i18n import t
from .system import put

SR = 44100
REVERB_SECONDS = 1.8
PEOPLE = 4                                   # 一条线有这么多人时，音量不增不减
FULL = 40                                    # 人声平常听起来有多响，单位和 _even 里算的一样


EASE = .06                                   # 一个人唱和大家唱之间，用多少秒换过去


def alone_at(solos, now):
    """now 这些时刻是不是只有一个人在唱：1 是，0 不是，交界的地方在音开始以前一点点换过去。"""
    points = [(at, level) for a, b in solos for at, level in ((a - .1 - EASE, 0.0), (a - .1, 1.0), (b, 1.0), (b + EASE, 0.0))]
    return np.interp(now, *zip(*sorted(points))).astype(np.float32) if points else np.zeros(len(now), np.float32)


class Track:
    """一个声部合成好的声音。"""

    def __init__(self, line, sound, pan=0.0, balance=None):
        self.line, self.draft = line, False  # draft：还不是真唱，只是简单的音色
        self.volume, self.people, self.muted, self.solo = 1.0, PEOPLE, False, False
        self.back = 1.0                      # 合唱排练时，别的声部放轻多少。只有播放时算，不进导出的音频
        self.share = [(0.0, 1.0)]            # 这一行在每个时刻占这一批人的几分之几：[(秒, 比例)]
        plain = sound
        if line.piano:
            sound = _make_room(sound)
        self.balance = balance or (_balance(sound, .08) if line.piano else _even(sound, _balance(sound, .1)))
        angle = (pan + 1) * np.pi / 4        # 单声道的按站位分到左右：人声，还有简单音色的钢琴
        wide = lambda sound: sound[:, None] * np.array([np.cos(angle), np.sin(angle)], np.float32) if sound.ndim == 1 else sound
        # 只听钢琴时不用给人声让位：音源本来是什么声音就是什么声音，回声也多一些
        self.alone = self.echo = self.alone_echo = None
        self.reverb = 1.0                    # 钢琴的混响调大调小，马上就能听到，所以回声和琴声分开存
        sound = wide(sound) * self.balance
        if line.piano:
            plain = wide(plain) * self.balance
            self.alone, self.alone_echo = self._pack(plain), self._pack(_echo(plain))
            self.echo = self._pack(_echo(sound, True))
        else:
            sound = _reverb(sound)
        # 存成 16 位整数，长曲子能省一半内存
        self.sound, self.scale = self._pack(sound)

    @staticmethod
    def _pack(sound):
        scale = max(float(np.abs(sound).max()), 1e-9) / 32767
        return np.round(sound / scale).astype(np.int16), scale

    @property
    def size(self):
        """占多少内存。"""
        return self.sound.nbytes + sum(x[0].nbytes for x in (self.alone, self.echo, self.alone_echo) if x)

    def with_sound(self, line, sound, moved=None):
        """同样的设置，换上另一份声音。moved 是 (原来在哪里, 现在在哪里)：从那里开始，后面的声音整体移动了。"""
        new = copy.copy(self)
        new.line, new.sound, new.alone = line, sound, None
        if self.echo and moved and moved[0] != moved[1]:
            (echo, scale), (old, now) = self.echo, (x // 2 for x in moved)
            keep = echo[:min(old, now)]
            new.echo = np.concatenate([keep, np.zeros((max(now - len(keep), 0), 2), np.int16), echo[old:]]), scale
        return new

    def block(self, start, count, alone=False):
        """alone 是只有钢琴在响。"""
        alone = alone and self.alone
        sound, scale = self.alone if alone else (self.sound, self.scale)
        part = sound[start:start + count]
        if self.echo and self.reverb:
            part = part + _between(self.alone_echo if alone else self.echo, start, len(part)) * (self.reverb / scale)
        # 人声各唱各的，不会整齐地叠在一起：人数翻倍，音量大约只增加 3 分贝
        crowd = 1 if self.line.piano else (self.people / PEOPLE) ** .5
        gain = np.full(len(part), scale * self.volume * crowd, np.float32)
        if self.line.solos and crowd != 1:   # 写着 Solo 的地方只有一个人唱，和这个声部有几个人无关
            gain /= 1 + (crowd - 1) * alone_at(self.line.solos, (start + np.arange(len(part))) / SR)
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


def _even(sound, balance):
    """人声之间再拉平一点。电平一样，听起来不一定一样响：女声的力气集中在两三个泛音上，男声铺得满，听着更响。

    把声音按三分之一个八度分开，各算有多响再加起来（史蒂文斯的办法：强 10 分贝，响一倍），看离平常的人声差多少。最多改 3 分贝。
    """
    fine, power = welch(sound.reshape(len(sound), -1).mean(1) * balance, SR, nperseg=min(8192, len(sound)))
    total = 0
    for center in 1000 * 2 ** (np.arange(-16, 14) / 3):
        square = center ** 2                 # 耳朵对这个频率有多灵（A 计权）
        ear = 1.2589 * 12194 ** 2 * square ** 2 / ((square + 20.6 ** 2) * np.sqrt((square + 107.7 ** 2) * (square + 737.9 ** 2)) * (square + 12194 ** 2))
        level = 90 + 10 * np.log10(power[abs(np.log2(np.maximum(fine, 1) / center)) < 1 / 6].sum() * fine[1] * ear ** 2 + 1e-12)
        total += 2 ** ((level - 40) / 10) if level > 5 else 0
    return balance * 10 ** (np.clip(10 * np.log2(FULL / total), -3, 3) / 20) if total else balance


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
def _hall():
    """人声的厅堂回声。"""
    count = int(REVERB_SECONDS * SR)
    room = np.random.default_rng(1).normal(size=(count, 2)) * np.exp(-6.9 * np.arange(count) / count)[:, None]
    room = np.stack([np.convolve(room[:, c], np.ones(6) / 6, "same") for c in (0, 1)], 1)
    return (room / np.sqrt((room ** 2).sum(0))).astype(np.float32)


def _reverb(sound):
    """给人声加一点厅堂混响。"""
    out = sound.astype(np.float32).copy()
    for c in (0, 1):
        out[:, c] += .22 * fftconvolve(sound[:, c], _hall()[:, c])[:len(out)]
    return out


# 钢琴的回声：(频率, 有多响, 多少秒以后听不见)。大小、长短、宽窄都照着 MuseScore 自带的混响量出来的
ROOM = ((90, .31, 2.0), (180, .22, 2.0), (350, .155, 1.9), (700, .21, 1.9), (1400, .205, 1.8), (2800, .22, 1.6), (5600, .18, 1.1))
THIN = (0, .35, .7, .7, .7, .7, .35)         # 和人声一起响时，回声里的低音和高音都要少，不然会糊成一片


@lru_cache
def _room(thin=False):
    """左右两边的琴声各自传到左右两只耳朵：[采样, 从哪边来, 到哪边去]。用一半的采样率，回声里没有那么高的音。"""
    rate, spread = SR // 2, np.random.default_rng(1)
    count = int(2.4 * rate)
    now, pitch = np.arange(count) / rate, np.maximum(np.fft.rfftfreq(count, 1 / rate), 1)
    noise = np.fft.rfft(spread.normal(size=(count, 2, 2)), axis=0)
    room = np.zeros((count, 2, 2))
    begin = np.where(now < .022, 0, 1 - np.exp(-(now - .022) / .02))         # 过一小会儿才有回声
    for k, (center, level, seconds) in enumerate(ROOM):
        away = np.log2(pitch / center)
        near = np.clip(1 - np.abs(away), 0, 1)
        if k == 0:
            near = np.where(away < 0, np.clip(1 + away / 1.5, 0, 1), near)
        fade = begin * np.exp(-6.9 * (np.maximum(now - .2, 0) / seconds + np.minimum(now, .2) / 4))
        band = np.fft.irfft(noise * np.sqrt(near)[:, None, None], count, axis=0) * fade[:, None, None]
        room += band * (level * (THIN[k] if thin else 1) / np.sqrt((fade ** 2).sum()))
    return room.astype(np.float32)


def _echo(sound, thin=False):
    """钢琴的回声，不含琴声本身。采样率是琴声的一半。"""
    half = resample_poly(sound, 1, 2, axis=0).astype(np.float32)
    room, out = _room(thin), np.zeros_like(half)
    for side in (0, 1):
        for ear in (0, 1):
            out[:, ear] += oaconvolve(half[:, side], room[:, side, ear])[:len(out)]
    return out


def _between(echo, start, count):
    """从一半采样率的回声里取一段，中间的采样取两边的平均。"""
    sound, scale = echo
    first = start // 2
    part = sound[first:first + count // 2 + 2].astype(np.float32) * scale
    part = np.concatenate([part, np.zeros((count // 2 + 2 - len(part), 2), np.float32)])
    out = np.repeat(part, 2, 0)
    out[1:-1:2] = (part[:-1] + part[1:]) / 2
    return out[start % 2:start % 2 + count]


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
        self.taken = {}                      # 只有 still 出来的才有：原来的音轨 -> 这里的
        self.leaving = None                  # 播放中换了一份声音：下一小段里从这几条旧的淡出

    def still(self):
        """现在这一刻的样子，给导出用：之后再播放、再调音量，都影响不到它。声音本身不复制，不占内存。"""
        new = Mixer()
        new.master, new.taken = self.master, {id(track): copy.copy(track) for track in self.tracks}
        new.tracks = list(new.taken.values())
        return new

    def twin(self, track):
        """still 里和 track 对应的那一条。"""
        return self.taken.get(id(track)) or self.taken.setdefault(id(track), copy.copy(track))

    def still_files(self, files):
        """export 要的 files，里面的音轨都换成 still 里的。"""
        twin = lambda x: Practice([self.twin(track) for track in x.own]) if isinstance(x, Practice) else x and self.twin(x)
        return {path: twin(x) for path, x in files.items()}

    @property
    def length(self):
        return max((len(track.sound) for track in self.tracks), default=0)

    def audible(self, tracks=None):
        tracks = self.tracks if tracks is None else tracks
        solo = any(track.solo for track in tracks)
        return [track for track in tracks if not track.muted and (track.solo or not solo)]

    def block(self, start, count, heard=False):
        """heard 是正在播放给人听的，合唱排练时别的声部轻一些。"""
        gain = (lambda track: track.back) if heard else (lambda track: 1)
        out, (leaving, self.leaving) = self._sum(self.audible(), start, count, gain), (self.leaving, None)
        if leaving:
            out += (self._sum(self.audible(leaving), start, count, gain) - out) * np.linspace(1, 0, count, dtype=np.float32)[:, None]
        return out * self.master

    def part(self, how, start, count):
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
        peak = max((float(np.abs(self.part(how, at, SR)).max()) for at in range(0, self.length, SR)), default=0)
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

    def export(self, files, progress=lambda fraction: None, cancelled=lambda: False):
        """files 是 {文件位置: 音轨}，None 表示总混音，也可以是 Practice。每个文件都一样长，拖进别的软件里能对齐。"""
        self.measure()
        length = self.length

        def going(block):
            if cancelled():
                raise InterruptedError
            return block
        for k, (path, track) in enumerate(files.items()):
            progress(k / len(files))
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(track, Practice):
                self.balance(track)
            _write(path, (lambda at: going(self.block(at, SR))) if track is None else
                   (lambda at, track=track: going(self.part(track, at, SR))) if isinstance(track, Practice) else
                   (lambda at, track=track: going(track.block(at, SR) * self.master)), length)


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
