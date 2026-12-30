"""简单的音色：AI 还没唱的时候，马上就能听到旋律。"""
import numpy as np

from .mixer import SR, Track
from .score import DRUMS

BALANCE = .42                                # 和真唱差不多响，再轻一点


def tone(midi, seconds, attack=.02, release=.08):
    """一个柔和的长音，像远处的“呜”。"""
    count = max(int((seconds + release) * SR), 1)
    t, f = np.arange(count, dtype=np.float32) / SR, 440 * 2 ** ((midi - 69) / 12)
    wave = sum(level * np.sin(2 * np.pi * f * k * t) for k, level in enumerate((1, .35, .18, .06), 1) if f * k < 12000)
    shape = np.minimum(1, np.minimum(t / attack, (count / SR - t) / release))
    return (wave * shape * (.6 + .4 * np.exp(-3 * t))).astype(np.float32) * .3


def _voice(note, vowel):
    found = vowel.tone(note.midi, note.end - note.start) if vowel else None
    return tone(note.midi, note.end - note.start) if found is None else found


def track(line, seconds, pan=0.0, begin=0.0, vowel=None):
    """从 begin 秒开始、长 seconds 秒的简单音色。vowel 是这个歌手唱好的“啊”，有的话就用它。"""
    sound = np.zeros(int(seconds * SR), np.float32)
    for n in line.notes if line.tool != DRUMS else ():         # 打击乐没有音高，等真的声音
        at = int((n.start - begin) * SR)
        if n.end > begin and at < len(sound):
            wave = _voice(n, vowel)[max(0, -at):]
            at = max(at, 0)
            sound[at:at + len(wave)] += wave[:len(sound) - at]
    made = Track(line, sound, pan, balance=BALANCE * (.6 if line.piano else 1))
    made.draft = True
    return made


def compare(old, new):
    """两串音符哪里不一样。返回 (开始, 旧的结束, 新的结束, 后面整体推迟了几秒)；全都一样就是 None。

    加了或删了小节以后，后面的音只是整体前后移动，声音搬过去就行，不算改过。
    """
    if old == new:
        return None
    head = 0
    while head < min(len(old), len(new)) and old[head] == new[head]:
        head += 1

    def same(a, b, late):
        return (abs(b.start - a.start - late) < 1e-3 and abs(b.end - a.end - late) < 1e-3
                and (a.midi, a.lyric, a.joined, a.breath, a.glide, a.accent, a.strength, a.solo, a.spoken) == (b.midi, b.lyric, b.joined, b.breath, b.glide, b.accent, b.strength, b.solo, b.spoken))

    tail, shift = 0, 0.0
    for late in {0.0, new[-1].start - old[-1].start if old and new else 0.0}:
        count = 0
        while count < min(len(old), len(new)) - head and same(old[-1 - count], new[-1 - count], late):
            count += 1
        if count > tail:
            tail, shift = count, late
    left, right = old[head:len(old) - tail], new[head:len(new) - tail]
    begin = min((n.start for n in left[:1] + right[:1]), default=None)
    if begin is None:                        # 没有改音，只是后面移动了
        begin = min(old[head].start, new[head].start)
    old_end, new_end = max((n.end for n in left), default=begin), max((n.end for n in right), default=begin)
    end = max(old_end, new_end - shift, begin - min(shift, 0))
    return begin, end, end + shift, shift


def roomy(base):
    """复制一份音轨，好把唱好的句子一句一句放进去。真唱的峰比简单音色高，先留出余地，不会破音。"""
    new = base.with_sound(base.line, base.sound >> 2 if base.draft else base.sound.copy())
    new.scale = base.scale * (4 if base.draft else 1)
    return new


def fill(track, start, end, begin, piece):
    """把唱好的一句（音符从 start 到 end 秒，声音从 begin 秒开始）放进 roomy 给的音轨里，头尾淡入淡出。"""
    a, fade = int(max(min(begin, start - .05), 0) * SR), int(.12 * SR)
    skip = a - int(begin * SR)
    fresh = piece.sound[skip:] if skip > 0 else np.concatenate([np.zeros((-skip, 2), np.int16), piece.sound])
    part = track.sound[a:int(end * SR) + fade]
    fresh = fresh[:len(part)] * (piece.scale / track.scale)
    weight = np.ones(len(part), np.float32)
    head = min(int(.02 * SR), len(part))
    weight[:head] = np.linspace(0, 1, head)
    weight[-fade:] *= np.linspace(1, 0, len(weight[-fade:]))
    new = part * (1 - weight[:, None])
    new[:len(fresh)] += fresh * weight[:len(fresh), None]
    part[:] = np.clip(new, -32767, 32767)


def patch(base, line, changed, pan=0.0, vowel=None):
    """改过的那一段先换成简单音色，其他地方还是真唱。base 是改之前的音轨。"""
    begin, old_end, new_end, shift = changed
    a, old_b, new_b = (max(int(x * SR), 0) for x in (begin - .04, old_end, new_end))
    late, tail = new_b - old_b, int(.25 * SR)
    sound = np.zeros((max(len(base.sound) + late, new_b + tail), 2), np.int16)
    head = base.sound[:a]                    # 接着往后写时，原来的声音可能还没有这么长
    sound[:len(head)] = head
    rest = base.sound[old_b:]
    sound[new_b:new_b + len(rest)] = rest[:len(sound) - new_b]
    piece = track(line, (new_b + tail - a) / SR, pan, a / SR, vowel)
    fresh = piece.sound * (piece.scale / base.scale)
    fade = np.ones(len(fresh), np.float32)   # 简单音色在头尾淡入淡出，真唱反过来
    fade[-tail:] = np.linspace(1, 0, tail)
    part = sound[a:a + len(fresh)]
    old = part * (1 - fade[:len(part), None])
    ramp = min(int(.03 * SR), len(base.sound) - a, len(part))
    if ramp > 0:                             # 前面的真唱不要突然断掉
        old[:ramp] += base.sound[a:a + ramp] * np.linspace(1, 0, ramp)[:, None]
    sound[a:a + len(fresh)] = np.clip(old + (fresh * fade[:, None])[:len(part)], -32767, 32767)
    return base.with_sound(line, sound, (old_b, new_b))
