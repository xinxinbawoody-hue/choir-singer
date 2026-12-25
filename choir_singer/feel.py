"""让钢琴伴奏更像人弹的：一句里有起伏，强拍重一些，高音清楚、中间的音轻一些，和弦里的音不是分毫不差地一起下去。

办法来自同一位作者的 piano-midi-humanizer，改成适合给合唱伴奏的样子。谱子不改，只改怎么弹：
谱上写的强弱照旧，这里只在它上下浮动；单独写了力度的音不动；快慢最多差百分之一秒多，和合唱还是对齐的。
"""
from bisect import bisect_right
from dataclasses import dataclass

import numpy as np

TOGETHER = .05                               # 相差不到这么多拍，算是同时弹下去的
MOST = 20                                    # 力度最多上下多少
LATE = .012                                  # 一个和弦整个早晚最多多少秒
SPREAD = .014                                # 一个和弦从第一个音到最后一个音最多多少秒


@dataclass(frozen=True)
class Style:
    """用户在“钢琴高级选项”里调的。前四个只在真人感开着时有用，hold 只在踩踏板时有用。"""
    wave: float = 1.0                        # 句子里的起伏有多大，0 是没有
    contrast: float = 0.0                    # 响的段落更响、轻的段落更轻，0 是照谱上写的
    hands: float = 0.0                       # 正数是右手突出，负数是左手突出
    loose: float = 1.0                       # 和弦里的音错开多少、快慢松一点还是紧一点
    hold: float = 1.0                        # 踏板踩多久：1 是踩到该换的时候，越小抬得越早，越干净


def play(line, strengths=None):
    """返回 [(力度加减多少, 晚多少秒按下, 早多少秒松开)]，和 line.notes 一一对应。同一份谱子每次都一样。

    strengths 是照谱子弹时每个音的力度，段落对比要用。
    """
    style = line.style
    notes = line.notes
    if not notes:
        return []
    random = np.random.default_rng(len(notes))
    where = [_place(line.grid, n.start) for n in notes]
    beats = np.array([begin + at for _, begin, at, _ in where])
    order = sorted(range(len(notes)), key=lambda i: (beats[i], notes[i].midi))
    chords = []
    for i in order:
        if chords and beats[i] - beats[chords[-1][0]] <= TOGETHER:
            chords[-1].append(i)
        else:
            chords.append([i])

    change = np.zeros(len(notes))
    for chord in chords:
        bar, _, at, long = where[chord[0]]
        change[chord] += _beat(at, long) + _phrase(bar + at / long)
        _voices(notes, chord, change)
    for hand in {n.hand for n in notes}:     # 每只手里的音型：上行渐强，别的头一个重，后面收
        mine = [own for own in ([i for i in chord if notes[i].hand == hand] for chord in chords) if own]
        for figure in _figures(mine, beats, [max(notes[i].midi for i in own) for own in mine], where):
            for k, chord in enumerate(figure):
                change[chord] += _swell(k, len(figure), notes, figure)
    free = np.array([n.strength is None for n in notes])
    if free.any():                           # 平均下来不比原来响，不会盖过人声
        change -= change[free].mean()
    change = np.clip(change * style.wave + random.normal(0, 1.6, len(notes)) * min(style.loose, 1), -MOST, MOST)
    if style.contrast and strengths:
        strengths = np.array(strengths, float)
        change += style.contrast * (strengths - strengths.mean())
    if style.hands and len({n.hand for n in notes}) > 1:
        change += style.hands * np.where([n.hand == "1" for n in notes], 12, -12)
    change *= free

    late, early, drift = np.zeros(len(notes)), np.zeros(len(notes)), 0.0
    for chord in chords:
        drift = .7 * drift + random.normal(0, .0035)
        whole = float(np.clip(drift, -LATE, LATE)) * style.loose
        gap = min(SPREAD / max(len(chord) - 1, 1), .005) * random.uniform(.5, 1) * style.loose
        for k, i in enumerate(chord):        # 从低到高差一点点；最上面的旋律音不等别人
            late[i] = whole + (gap * k if k < len(chord) - 1 or len(chord) < 3 else 0)
            early[i] = random.uniform(.0, .12) * min(style.loose, 1) * min(notes[i].end - notes[i].start, .4)
    return [(float(c), float(a), float(b)) for c, a, b in zip(change, late, early)]


def _place(grid, at):
    """这一秒在第几个小节、这个小节从第几拍开始、在小节里第几拍、这个小节有几拍。"""
    if not grid:
        return int(at // 2), at // 2 * 4, at % 2 * 2, 4.0
    k = max(bisect_right(grid, at + 1e-6, key=lambda bar: bar[0]) - 1, 0)
    start, begin, long = grid[k]
    until = grid[k + 1][0] if k + 1 < len(grid) else start + (start - grid[k - 1][0] if k else long / 2)
    return k, begin, min(max((at - start) / max(until - start, 1e-6), 0), 1) * long, long


def _beat(at, long):
    """小节第一拍最重，正拍次之，拍子中间的轻。"""
    near = round(at * 4) / 4
    if near == 0 or near >= long:
        return 5
    if near == long / 2:
        return 2.5
    return 0 if near % 1 == 0 else -3.5 if near % 1 == .5 else -6


def _phrase(bar):
    """四个小节一句，往第三小节走，句尾收；两个小节还有一次小的呼吸。"""
    four, two = bar % 4 / 4, bar % 2 / 2
    return 5 * (np.sin(np.pi * four ** 1.3) - .6) + 2.5 * (np.sin(np.pi * two ** 1.2) - .6)


def _voices(notes, chord, change):
    """一起弹下去的音：最高的清楚，最低的托住，中间的轻。八度的旋律两个音差不多重。"""
    if len(chord) < 2:
        return
    top, low = notes[chord[-1]].midi, notes[chord[0]].midi
    for i in chord:
        midi = notes[i].midi
        change[i] += 5 if midi == top else 1.5 if midi == top - 12 else -1 if midi == low else -6


def _figures(chords, beats, tops, where):
    """把一只手弹的切成短短的音型：停顿、小节的一半、旋律转弯的地方断开。"""
    figures = []
    for k, chord in enumerate(chords):
        i = chord[0]
        bar, _, at, long = where[i]
        half = bar, at >= long / 2 - TOGETHER
        if figures and beats[i] - beats[figures[-1][0][-1][0]] <= .8:
            figure, was, rising = figures[-1]
            up = tops[k] > tops[k - 1]
            if was == half and (len(figure) < 2 or up == rising):
                figure.append(chord)
                figures[-1][2] = up
                continue
        figures.append([[chord], half, False])
    return [figure for figure, _, _ in figures if len(figure) > 1]


def _swell(k, count, notes, figure):
    top = lambda chord: max(notes[i].midi for i in chord)
    if top(figure[-1]) > top(figure[0]):
        return -5 + 10 * k / (count - 1)
    return 6 if k == 0 else -2 - 4 * k / (count - 1)
