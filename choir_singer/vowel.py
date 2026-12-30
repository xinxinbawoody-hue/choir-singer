"""还没唱好的时候先听什么：每个歌手提前把各个音高的“啊”唱一遍，点音符、改音符的时候马上就能放。

歌手第一次用的时候在后台唱，要十几秒；唱过的记在电脑里，以后打开就有。
"""
import numpy as np

from .lyrics import to_sounds
from .score import Note
from .singer import SR, split_phrases

LONG, REST = 1.4, .4                         # 每个音唱多长、中间停多久（秒）
LOOP = .45, 1.25                             # 更长的音，从这一段来回接着放
RANGES = {("tiger", False): (36, 78), ("qixuan", True): (36, 69)}, (52, 85)          # 每个歌手准备哪些音；没写的都是后面那样
LOUD = .16                                   # 每个音拉到一样响


def is_low(voice, line):
    """女声声库唱男低音时音色要调厚，得另外准备一份。"""
    return voice == "qixuan" and bool(line.notes) and line.middle < 58


def keys(voice, low):
    first, last = RANGES[0].get((voice, low), RANGES[1])
    return list(range(first, last + 1, 1 if voice == "chiaki" else 3))


def sing(bank, voice, low):
    """返回 keys 里每个音的声音：(几个音, 采样)。"""
    # 隔两个音唱一个，中间的把旁边的稍微放快放慢。CHiAKi 的条款不许改音色，就每个都唱
    midis = keys(voice, low)
    notes = [Note(k * (LONG + REST), k * (LONG + REST) + LONG, key, "啊") for k, key in enumerate(midis)]
    sounds, _ = to_sounds(notes, bank, "english")
    shift = dict(shift=12, gender=-.5) if low else {}
    made = np.zeros((len(midis), int(LONG * SR)), np.float32)
    for phrase in split_phrases(notes, sounds):
        begin, wave = bank.sing(*phrase, style=0, steps=8, steady=.8, **shift)
        for note in phrase[0]:
            at = int((note.start - begin) * SR)
            piece = wave[max(at, 0):][:made.shape[1]]
            made[midis.index(note.midi), :len(piece)] = piece
    for wave in made:
        body = wave[int(.2 * SR):int(1.2 * SR)]
        wave *= LOUD / max(float(np.sqrt((body ** 2).mean())), 1e-4)
    return np.clip(made, -1, 1)


class Vowel:
    """一个歌手唱好的“啊”。"""

    def __init__(self, keys, waves):
        self.keys, self.waves = np.array(keys), waves

    def tone(self, midi, seconds, attack=.015, release=.09):
        """长 seconds 秒的一个音。准备好的里面没有这么高或这么低的，返回 None。"""
        k = int(abs(self.keys - midi).argmin())
        away = midi - int(self.keys[k])
        if abs(away) > 2:
            return None
        count, speed, wave = int((seconds + release) * SR), 2 ** (away / 12), self.waves[k]
        begin, end = (int(x * SR) for x in LOOP)
        fade = int(.12 * SR)
        need = int(count * speed) + 2
        if need > end:                       # 比唱好的长：中间一段反复接上去，接头处淡入淡出
            parts, step = [wave[:end - fade]], end - begin - fade
            ramp = np.linspace(0, 1, fade, dtype=np.float32)
            joint = wave[end - fade:end] * np.sqrt(1 - ramp) + wave[begin:begin + fade] * np.sqrt(ramp)
            body = np.concatenate([joint, wave[begin + fade:end - fade]])
            parts += [body] * (max(need - end + fade, 0) // step + 1)
            wave = np.concatenate(parts)
        if away:
            wave = np.interp(np.arange(count) * speed, np.arange(len(wave)), wave)
        wave = wave[:count].astype(np.float32)
        t = np.arange(len(wave), dtype=np.float32) / SR
        return wave * np.minimum(1, np.minimum(t / attack, (count / SR - t) / release))
