"""用 SF2 音源弹钢琴伴奏。SF2 是通用的采样音源格式，可以换成任何一架钢琴。"""
import ctypes
import sys
from pathlib import Path

import numpy as np
import tinysoundfont

from . import feel
from .i18n import Text
from .score import DRUMS, velocity

SR = 44100
BLOCK = SR // 4


class PianoError(Exception):
    """音源用不了，消息可以直接给用户看。"""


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


def performed(line, held=True):
    """每个音实际什么时候按下、什么时候松开、力度加减多少：[(音, 开始, 结束, 加减)]。held 是踩着踏板时算不算声音延续。"""
    ends = hold_with_pedal(line.notes, line.pedal if line.pedalled else []) if held else [n.end for n in line.notes]
    if not line.lively:
        return [(n, n.start, end, 0) for n, end in zip(line.notes, ends)]
    made = []
    for n, end, (more, late, early) in zip(line.notes, ends, feel.play(line)):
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
    synth = tinysoundfont.Synth(gain=0, samplerate=SR)
    try:
        sound = synth.sfload(_openable(str(soundfont)))
        # 大多数钢琴音源放在 0 号位置；不是的话用找到的第一个
        # 乐器的声部，音源里正好有它的音色就用上
        order = [line.tool, *range(128)] if line.tool and line.tool != DRUMS else range(128)
        bank, preset = next(((b, p) for b in ((128,) if line.tool == DRUMS else (0, 1, 8, 128)) for p in order if synth.sfpreset_name(sound, b, p)), (0, 0))
        synth.program_select(0, sound, bank, preset)
    except Exception as e:
        raise PianoError(Text("这个音源打不开：{name}", name=soundfont)) from e
    events = []
    for n, start, end, more in performed(line):
        events.append((int(start * SR), 1, n.midi, touch(line, n, more)))
        events.append((int(end * SR), 0, n.midi, 0))
    events.sort()
    out, at, i = np.zeros((length, 2), np.float32), 0, 0
    while at < length:
        if cancelled():
            raise InterruptedError
        while i < len(events) and events[i][0] <= at:
            _, on, key, strength = events[i]
            synth.noteon(0, key, strength) if on else synth.noteoff(0, key)
            i += 1
        stop = min(length, at + BLOCK, events[i][0] if i < len(events) else length)
        out[at:stop] = np.frombuffer(bytes(synth.generate(stop - at)), np.float32).reshape(-1, 2)
        at = stop
    return out
