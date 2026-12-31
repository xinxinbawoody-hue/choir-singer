"""用 SF2 音源弹钢琴伴奏。SF2 是通用的采样音源格式，可以换成任何一架钢琴。"""
import ctypes
import sys
from itertools import product
from pathlib import Path

import numpy as np
import tinysoundfont

from . import feel
from .i18n import Text
from .score import DRUMS, velocity

SR = 44100
BLOCK = SR // 4
LOWEST, RING = 21, 1.1                      # 钢琴最低的键；点音符时响多少秒
LAYERS, USUAL = (32, 56, 80, 104), 80       # 点音符时准备好的几种力度，和平常的那种


helper = None                                # 有界面的时候是 pianist.Pianist：在另一个进程里弹


class PianoError(Exception):
    """音源用不了，消息可以直接给用户看。"""


def cannot_open(soundfont):
    return Text("这个音源打不开：{name}", name=soundfont)


def hold_with_pedal(notes, pedal):
    """踩着踏板时松手，声音会延续到抬起踏板；同一个键再弹一次就重新开始。

    换踏板的那一刻正好松开的音不延续，不然前一个和弦会混进后一个。返回每个音真正结束的时间。"""
    ends = []
    for n in notes:
        up = next((b for a, b in pedal if a + .02 < n.end < b), n.end)
        again = min((m.start for m in notes if m.midi == n.midi and n.start < m.start), default=up)
        ends.append(max(min(up, again), n.start + .02))
    return ends


def touch(line, note, more=0):
    """这个音弹多重。谱子里单独写了力度的照着弹，再加上用户在力度曲线上的改动。more 是像真人那样弹时加减的。"""
    level = lambda points: velocity(float(np.interp(note.start, *zip(*points))), note.accent)
    now = level(line.loudness)
    if more:
        return int(np.clip(round(now + more), 1, 127))
    return now if note.strength is None else int(np.clip(round(note.strength) + now - level(line.written), 1, 127))


def pressed(line):
    """踏板实际踩着的时间段。"""
    return [(a, a + (b - a) * line.style.hold) for a, b in line.pedal] if line.pedalled else []


def performed(line, held=True):
    """每个音实际什么时候按下、什么时候松开、力度加减多少：[(音, 开始, 结束, 加减)]。held 是踩着踏板时算不算声音延续。"""
    ends = hold_with_pedal(line.notes, pressed(line)) if held else [n.end for n in line.notes]
    if not line.lively:
        return [(n, n.start, end, 0) for n, end in zip(line.notes, ends)]
    made = []
    for n, end, (more, late, early) in zip(line.notes, ends, feel.play(line, [touch(line, n) for n in line.notes])):
        start = max(n.start + late, 0)
        # 踏板托着的音不受手指早松开的影响
        made.append((n, start, max(end - (early if end <= n.end else 0) - .002, start + .02), more))
    return made


def _openable(path):
    """音源组件在 Windows 上打不开带中文的路径：换成系统提供的英文短路径；没有短路径就先读进内存。"""
    if sys.platform != "win32" or path.isascii():
        return path
    short = ctypes.create_unicode_buffer(1000)
    ctypes.windll.kernel32.GetShortPathNameW(path, short, 1000)
    return short.value if short.value and short.value.isascii() else Path(path).read_bytes()


def play(line, soundfont, length, cancelled=lambda: False):
    """返回立体声波形，长度是 length 个采样。"""
    return next(play_all([line], soundfont, length, cancelled))


def play_all(lines, soundfont, length, cancelled=lambda: False):
    """同一架钢琴弹好几遍：好的音源有 1 GB 多，只打开一次。一遍一遍地给出波形。"""
    if helper:
        yield from helper.play_all(lines, soundfont, length, cancelled)
        return
    opened = open_font(soundfont)
    for line in lines:
        yield perform(*opened, line, length, cancelled)


def open_font(soundfont):
    """打开音源：(合成器, 编号, 文件)。"""
    synth = tinysoundfont.Synth(gain=0, samplerate=SR)
    try:
        return synth, synth.sfload(_openable(str(soundfont))), soundfont
    except Exception as e:
        raise PianoError(cannot_open(soundfont)) from e


def keys(soundfont, tool=None):
    """每个琴键单独弹一下，点音符时马上能响。返回 (LAYERS 里的几种力度, 88, 采样, 2)，88 里第一个是最低的 A。"""
    if helper:
        return helper.keys(soundfont, tool, (len(LAYERS), 88, int(SR * RING), 2))
    return strike(*open_font(soundfont), tool)


class Keys:
    """弹好的每个琴键，见 keys。当成一列用的时候，是平常的力度。"""

    def __init__(self, layers):
        self.layers = layers

    def __len__(self):
        return self.layers.shape[1]

    def __getitem__(self, k):
        return self.layers[LAYERS.index(USUAL)][k]

    def tone(self, midi, strength=USUAL):
        """这个键用这么大的力度弹：用最接近的一种，差的一点用音量补。弹多重就多响，和播放的时候一样。没有这个键是 None。"""
        if not 0 <= midi - LOWEST < len(self):
            return None
        i = min(range(len(LAYERS)), key=lambda i: abs(LAYERS[i] - strength))
        return self.layers[i, midi - LOWEST].astype(np.float32) * (strength ** 2 / (LAYERS[i] * USUAL))      # 换一种力度弹，本来就响了一倍；perform 里还要再来一次


def strike(synth, sound, soundfont, tool):
    """keys 要的声音，音源已经打开了。"""
    count = int(SR * RING)
    try:
        bank, preset = _preset(synth, sound, tool)
        synth.program_select(0, sound, bank, preset)
        synth.control_change(0, 7, 100)      # 这个通道刚弹过别的也一样响
    except Exception as e:
        raise PianoError(cannot_open(soundfont)) from e
    made = np.zeros((len(LAYERS), 88, count, 2), np.float32)
    for (i, strength), k in product(enumerate(LAYERS), range(88)):
        synth.control_change(0, 120, 0)      # 上一个音不要留到这一个
        synth.noteon(0, LOWEST + k, strength)
        made[i, k] = np.frombuffer(bytes(synth.generate(count)), np.float32).reshape(-1, 2)
    fade = int(SR * .35)
    made[:, :, -fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None] ** 2
    return (made * .6 / max(float(np.median(abs(made[LAYERS.index(USUAL)]).max((1, 2)))), 1e-4)).astype(np.float16)       # 各种音源响度差很多，平常的力度拉到一样


def _preset(synth, sound, tool):
    """大多数钢琴音源放在 0 号位置；不是的话用找到的第一个。乐器的声部，音源里正好有它的音色就用上。"""
    order = [tool, *range(128)] if tool and tool != DRUMS else range(128)
    return next(((b, p) for b in ((128,) if tool == DRUMS else (0, 1, 8, 128)) for p in order if synth.sfpreset_name(sound, b, p)), (0, 0))


def perform(synth, sound, soundfont, line, length, cancelled=lambda: False):
    played = performed(line)
    try:
        bank, preset = _preset(synth, sound, line.tool)
        synth.program_select(0, sound, bank, preset)
        # 按音源格式的规定（MuseScore 也是这样），轻的音还要再轻一倍。这个组件少算了一半，
        # 所以每种力度用一个单独的通道，在通道音量上补回来：通道音量是三次方的
        for channel in list(synth.channel):          # 上一遍的余音不要留到这一遍
            synth.control_change(channel, 120, 0)
        for strength in {touch(line, n, more) for n, _, _, more in played}:
            synth.program_select(strength, sound, bank, preset)
            synth.control_change(strength, 7, max(round(127 * (strength / 127) ** (1 / 3)), 1))
    except Exception as e:
        raise PianoError(cannot_open(soundfont)) from e
    events = []
    for n, start, end, more in played:
        strength = touch(line, n, more)
        events.append((int(start * SR), 1, n.midi, strength))
        events.append((int(end * SR), 0, n.midi, strength))
    events.sort()
    out, at, i = np.zeros((length, 2), np.float32), 0, 0
    while at < length:
        if cancelled():
            raise InterruptedError
        while i < len(events) and events[i][0] <= at:
            _, on, key, strength = events[i]
            synth.noteon(strength, key, strength) if on else synth.noteoff(strength, key)
            i += 1
        stop = min(length, at + BLOCK, events[i][0] if i < len(events) else length)
        out[at:stop] = np.frombuffer(bytes(synth.generate(stop - at)), np.float32).reshape(-1, 2)
        at = stop
    return out
