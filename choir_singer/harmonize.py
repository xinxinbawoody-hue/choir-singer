"""自动配和声：旋律在哪个声部都行，写出另外三个，得到一份四部合唱的草稿。

先定和弦：谱子上写了和弦记号就照着写；没有就看旋律里的音，按常见的和弦进行挑最合适的一串（动态规划）。
再给每个声部挑音：都在好唱的音域里，尽量少跳，和弦的三音不缺，外声部和旋律之间不出现平行五度、八度。
"""
import copy
import itertools
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction

import customtkinter as ctk
import numpy as np

from . import settings
from .blank import HIGH, LOW, TENOR
from .document import SEMITONES, STEPS, EditError, midi_of, put
from .harmony import parse
from .i18n import Text, t
from .marks import place, timed
from .parts import arrange, free_name
from .popup import Dialog
from .reduce import Beat, _full, _write
from .score import HANZI, PIANO
from .theme import ACCENT, EDGE, INK, PRESSED, SOFT

VOICES = (("女高", "Soprano", HIGH), ("女低", "Alto", HIGH), ("男高", "Tenor", TENOR), ("男低", "Bass", LOW))
RANGES = (60, 79), (55, 74), (48, 67), (41, 62)          # 四个声部最低到最高
EASY = (62, 74), (59, 70), (52, 64), (45, 57)            # 唱着舒服的地方
MARKS = {"S.": 0, "A.": 1, "T.": 2, "B.": 3}
HOLD = 4                                     # 谱子上写的和弦最多管几小节，再后面没写就要猜
# 和弦：根音比主音高几个半音、种类、平常有多少见
MAJOR = [(0, "", 0), (2, "m", .3), (4, "m", .85), (5, "", .05), (7, "", .05), (7, "7", .3), (9, "m", .15)]
MINOR = [(0, "m", 0), (2, "dim", .8), (3, "", .3), (5, "m", .1), (7, "", .15), (7, "7", .35), (8, "", .15), (10, "", .3), (7, "m", .6)]
SHAPES = {"": (0, 4, 7), "m": (0, 3, 7), "dim": (0, 3, 6), "aug": (0, 4, 8), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10), "m7b5": (0, 3, 6, 10),
          "dim7": (0, 3, 6, 9), "sus4": (0, 5, 7), "sus2": (0, 2, 7)}
# 从一个和弦走到另一个的代价，按上面的次序
WALK_MAJOR = [[.2, .1, .4, 0, 0, .1, 0], [.8, .3, .8, .5, 0, 0, .6], [.8, .5, .4, .1, .6, .8, 0], [.1, .2, .7, .3, 0, 0, .5],
              [0, .9, .7, .8, .3, .1, .15], [0, 1.5, 1.5, 1.5, 1, .3, .3], [.5, 0, .4, 0, .15, .2, .3]]
WALK_MINOR = [[.2, .3, .2, 0, .05, .1, 0, .1, .4], [.8, .4, 1, .8, 0, 0, .8, .8, .8], [.4, .8, .3, .3, .5, .6, .1, .2, .6], [.1, .4, .5, .3, 0, 0, .4, .1, .4],
              [0, 1, .9, .9, .3, .1, .2, 1, 1], [0, 1.5, 1.5, 1.5, 1, .3, .4, 1.5, 1.5], [.4, .3, .1, .2, .1, .2, .3, 0, .5], [.2, .9, 0, .5, .6, .8, .2, .3, .7],
              [.2, .9, .4, .2, .6, .7, .1, .5, .3]]
# 副属和弦：(根音比主音高几个半音, 高几个音名, 后面该去的几个和弦)。旋律里有调外的音，而且它在这个和弦里，才用得上
TURNS_MAJOR = [(2, 1, (4, 5)), (4, 2, (6,)), (9, 5, (1,)), (0, 0, (3,)), (11, 6, (2,))]
TURNS_MINOR = [(2, 1, (4, 5)), (0, 0, (3,)), (3, 2, (6,))]
TURN = .5                                     # 副属和弦有多少见


@dataclass
class Sound:
    """旋律里的一个音，时间从整首开头算，单位是四分音符。"""
    at: Fraction
    end: Fraction
    midi: int
    bar: int
    start: Fraction                          # 小节里第几拍
    note: ET.Element = field(repr=False, default=None)


@dataclass
class Span:
    """用同一个和弦的一段。"""
    bar: int
    start: Fraction
    end: Fraction
    chord: tuple = None                      # (根音的写法, 种类, 低音的写法或 None)
    given: bool = False                      # 是谱子上写着的，不是猜的


def melody(document, p):
    """第 p 个声部最上面的一条线：([Sound], [每小节从哪里开始])。"""
    found, begins, now = [], [], Fraction(0)
    for m, measure in enumerate(document.parts[p].findall("measure")):
        begins.append(now)
        unit, voice = document.divisions(p, m), document.voice_on(p, m, "1")
        for event in document.events(measure, voice):
            pitched = [n for n in event.notes if n.find("pitch") is not None]
            if pitched and event.length:
                start = Fraction(event.start, unit)
                note = max(pitched, key=midi_of)
                found.append(Sound(now + start, now + start + Fraction(event.length, unit), midi_of(note), m, start, note))
        now += document._long(p, m)
    return found, begins + [now]


# ---------- 定和弦 ----------
def _tonic(document, m, last):
    """主音的写法和是不是小调。last 是最后一个音，小调多半停在 6 上。"""
    key = document.key(0, m)
    fifths = sum(key.values())
    letter = STEPS[(fifths * 4) % 7]
    minor = last is not None and (last - (SEMITONES[letter] + key.get(letter, 0))) % 12 == 9
    if minor:
        letter = STEPS[(STEPS.index(letter) + 5) % 7]
    return (letter, key.get(letter, 0)), minor


def _spell(tonic, up, letters):
    """比 tonic 高 up 个半音、高 letters 个音名的那个音：(音名, 升降)。"""
    letter = STEPS[(STEPS.index(tonic[0]) + letters) % 7]
    alter = (SEMITONES[tonic[0]] + tonic[1] + up - SEMITONES[letter] + 6) % 12 - 6
    return letter, alter


def tones(root, kind):
    """和弦里每个音的写法。"""
    steps = {"sus4": (0, 3, 4), "sus2": (0, 1, 4)}.get(kind, (0, 2, 4, 6))
    return [_spell(root, up, letters) for up, letters in zip(SHAPES[kind], steps)]


def _class(tone):
    return (SEMITONES[tone[0]] + tone[1]) % 12


def _cuts(document, m, long):
    """一小节里可以在第几拍换和弦。"""
    beats, kind = document.meter(0, m)
    half = {(4, 4): [2], (2, 2): [2], (6, 8): [Fraction(3, 2)], (12, 8): [3], (5, 4): [3], (6, 4): [3], (9, 8): [Fraction(3, 2), 3]}.get((beats, kind), [])
    return [Fraction(0)] + [Fraction(x) for x in half if x < long]


def _written(document):
    """谱子上写着的和弦：{(第几小节, 第几拍): (根音, 种类, 低音)}。"""
    found = {}
    for p in range(len(document.parts)):
        for m, beat, _, item in timed(document.parts[p]):
            if item.tag != "harmony" or item.find("root/root-step") is None or item.findtext("kind") == "none":
                continue
            name = item.findtext("kind") or ""
            kind = ("sus4" if "fourth" in name else "sus2" if "second" in name else "m7b5" if name == "half-diminished" else "dim7" if name == "diminished-seventh" else "dim" if "dim" in name
                    else "aug" if "aug" in name else "maj7" if name.startswith("major-") and "sixth" not in name and name != "major-minor" else "m7" if name.startswith("minor-") and "sixth" not in name
                    else "m" if "minor" in name else "7" if name.startswith("dominant") else "")
            read = lambda tag: (item.findtext(f"{tag}/{tag}-step"), round(float(item.findtext(f"{tag}/{tag}-alter") or 0)))
            found.setdefault((m, beat), (read("root"), kind, read("bass") if item.find("bass") is not None else None))
    return found


def forget(document):
    """去掉谱子上所有的和弦，返回去掉了几个。"""
    found = [(measure, item) for part in document.parts for measure in part.findall("measure") for item in measure.findall("harmony")]
    for measure, item in found:
        measure.remove(item)
    return len(found)


def harmony(document, sounds, begins):
    """每一段用什么和弦：[Span]。谱子上写了就照着写，没写的地方猜。"""
    written, guessed = _written(document), _guess(document, sounds, begins)
    if not written:
        return guessed
    spans, now, since = [], None, 0
    for m, (begin, end) in enumerate(zip(begins, begins[1:])):
        here = sorted(beat for bar, beat in written if bar == m and beat < end - begin)
        if now and m - since >= HOLD:
            now = None
        until = here[0] if here else end - begin             # 这一小节里第一个写着的和弦以前
        if until and now:
            spans.append(Span(m, Fraction(0), until, now, True))
        elif until:
            spans += [Span(m, x.start, min(x.end, until), x.chord) for x in guessed if x.bar == m and x.start < until]
        for a, b in zip(here, here[1:] + [end - begin]):
            now, since = written[m, a], m
            spans.append(Span(m, a, b, now, True))
    return spans


def _walks(minor):
    """从每个和弦走到每个和弦的代价，副属和弦也算进去：它们要走到该去的地方。"""
    plain, turns = np.array(WALK_MINOR if minor else WALK_MAJOR), TURNS_MINOR if minor else TURNS_MAJOR
    size = len(plain)
    walk = np.full((size + len(turns),) * 2, .3)
    walk[:size, :size] = plain
    for k, (_, _, targets) in enumerate(turns, size):
        walk[k] = 1.5
        walk[k, list(targets)] = 0
    return walk


def _guess(document, sounds, begins):
    """从旋律猜每一段用什么和弦：[Span]。"""
    spans = []
    for m, (begin, end) in enumerate(zip(begins, begins[1:])):
        cuts = _cuts(document, m, end - begin)
        spans += [Span(m, a, b) for a, b in zip(cuts, cuts[1:] + [end - begin]) if b > a]
    last, costs, states = sounds[-1].midi if sounds else None, [], []
    for span in spans:
        tonic, minor = _tonic(document, span.bar, last)
        table, begin, length = MINOR if minor else MAJOR, begins[span.bar], float(span.end - span.start)
        letters = [0, 1, 2, 3, 4, 4, 5, 6, 4] if minor else [0, 1, 2, 3, 4, 4, 5]
        chords = [(_spell(tonic, up, steps), kind) for (up, kind, _), steps in zip(table, letters)]
        cost = [rare for *_, rare in table]
        inside = [x for x in sounds if x.at < begin + span.end and x.end > begin + span.start]
        scale = {(_class(tonic) + up) % 12 for up in ((0, 2, 3, 5, 7, 8, 10, 11) if minor else (0, 2, 4, 5, 7, 9, 11))}
        foreign = {x.midi % 12 for x in inside} - scale
        for up, steps, _ in TURNS_MINOR if minor else TURNS_MAJOR:
            chords.append((_spell(tonic, up, steps), "7"))
            cost.append(TURN if foreign & {(_class(tonic) + up + x) % 12 for x in SHAPES["7"]} else 9)
        cost = np.array(cost, float)
        for sound in inside:
            both = float(min(sound.end, begin + span.end) - max(sound.at, begin + span.start))
            strong = sound.at <= begin + span.start
            weight = both / length * (1.5 if strong else 1 if both >= 1 else .7)
            for i, (root, kind) in enumerate(chords):
                place_in = (sound.midi - _class(root)) % 12
                shape = SHAPES[kind]
                cost[i] += weight * (2.4 if place_in not in shape else -.5 if place_in == shape[1] else -.45 if not place_in else .3 if place_in == 10 else -.3)
        costs.append(cost)
        states.append((chords, minor, bool(inside)))
    if not spans:
        return []
    first = np.array([0] + [.6] * (len(costs[0]) - 1))
    best, back = costs[0] + first, []
    sung = [i for i, (*_, inside) in enumerate(states) if inside]
    close = sung[-1] if sung else len(spans) - 1             # 旋律停下来的那一段，要落在主和弦上
    for i in range(1, len(spans)):
        walk = _walks(states[i][1])
        if states[i][1] != states[i - 1][1]:                 # 换了调式：不管怎么走
            walk = np.full((len(best), len(costs[i])), .3)
        else:
            walk = .7 * walk * (1 - np.eye(len(walk)))       # 0.7 是拿几首写好的合唱比着调出来的
        same = spans[i].bar != spans[i - 1].bar
        steps = best[:, None] + walk + (.25 * np.eye(len(best), walk.shape[1]) if same else 0)
        back.append(steps.argmin(0))
        best = steps.min(0) + costs[i]
        if same and spans[i].bar == 1 and begins[1] - begins[0] < begins[2] - begins[1]:                 # 弱起后面的第一拍才是真正的开头
            best = best + np.array([0] + [.6] * (len(best) - 1))
        if i >= close:
            best = best + np.array([0] + [2.5] * (len(best) - 1))
    state = int(best.argmin())
    chosen = [state]
    for step in reversed(back):
        state = int(step[state])
        chosen.append(state)
    for span, (chords, *_), state in zip(spans, states, reversed(chosen)):
        span.chord = (*chords[state], None)
    return spans


# ---------- 给每个声部挑音 ----------
def _voicings(tune, lead, chord, tonic, given=False):
    """旋律在第 lead 个声部，唱 tune，四个声部有哪些唱法：[(女高, 女低, 男高, 男低)] 和各有多不好。given 是和弦写在谱子上：低音要唱根音。"""
    root, kind, bass = chord
    shape = [_class(x) for x in tones(root, kind)]
    low = _class(bass) if bass else None
    inside = [[m for m in range(a, b + 1) if m % 12 in shape or k == 3 and m % 12 == low] for k, (a, b) in enumerate(RANGES)]
    inside = [[tune] if k == lead else [m for m in line if (m >= tune if k < lead else m <= tune)] for k, line in enumerate(inside)]
    turned = 5 if kind.startswith("sus") else 3 if given else 1.4            # 低音唱三音
    leading = (_class(tonic) - 1) % 12
    found, costs = [], []
    for b, tenor, alto, top in itertools.product(*reversed(inside)):
        if not b <= tenor <= alto <= top:
            continue
        cost = 0.0
        have = {alto % 12, tenor % 12, b % 12}
        whole = have | {top % 12}
        if low is not None:
            cost += 0 if b % 12 == low else 6
        elif lead != 3 and b % 12 != shape[0]:
            cost += turned if b % 12 == shape[1] else 5 if b % 12 == shape[2] else 3
        cost += (0 if shape[0] in whole else 4) + (0 if shape[1] in whole else 4) + (0 if shape[2] in whole else .5) + (0 if len(shape) < 4 or shape[3] in whole else 1.5)
        voices = [top % 12, alto % 12, tenor % 12, b % 12]
        cost += .9 * (voices.count(shape[1]) > 1) + 2.5 * (voices.count(leading) > 1) + 2 * (len(shape) > 3 and voices.count(shape[3]) > 1)
        cost += 1.5 * (top - alto > 12) + 1.5 * (alto - tenor > 12) + .8 * (tenor - b > 19)
        cost += 1.2 * (alto == top) + 1.2 * (alto == tenor) + 1.2 * (tenor == b) + 1.5 * any(0 < x - y < 2 for x, y in ((top, alto), (alto, tenor), (tenor, b)))
        cost += .4 * any((tune - x) % 12 in (1, 11) for x in ((alto, tenor) if not lead else (top, alto, tenor)) if x != tune)
        cost += sum(.12 * max(lo - x, x - hi, 0) for k, (x, (lo, hi)) in enumerate(zip((top, alto, tenor, b), EASY)) if k != lead)
        found.append((top, alto, tenor, b))
        costs.append(cost)
    return np.array(found, int).reshape(-1, 4), np.array(costs, float)


def _between(a, b, same):
    """从唱法 a 走到唱法 b 的代价，a 和 b 都是 _voicings 给的一整张表。same 是和弦没有换。"""
    move = np.abs(b[None] - a[:, None])                      # 前面几种 × 后面几种 × 四个声部
    cost = (move * np.array([.1, .1, .1, .05])).sum(2) + (np.maximum(move - np.array([4, 4, 4, 7]), 0) * .35).sum(2) + 1.5 * (move == 6).sum(2)
    if same:
        cost += .25 * (move > 0).sum(2)
    for i in range(4):
        for j in range(i + 1, 4):
            old, new = (a[:, i] - a[:, j])[:, None], (b[:, i] - b[:, j])[None]
            moved = b[None, :, i] - a[:, None, i], b[None, :, j] - a[:, None, j]
            both = (moved[0] != 0) & (moved[1] != 0)
            for perfect in 0, 7:             # 平行八度、平行五度
                cost += 3.0 * (both & (old % 12 == perfect) & (new % 12 == perfect))
    return cost


def voices(sounds, spans, begins, tonics, lead=0):
    """旋律在第 lead 个声部，它的每个音那里四个声部各唱什么：[(女高, 女低, 男高, 男低)]，还有各用哪个和弦。"""
    starts = [begins[s.bar] + s.start for s in spans]
    tables, chords = [], []
    for sound in sounds:
        both = [min(sound.end, begins[s.bar] + s.end) - max(sound.at, at) for s, at in zip(spans, starts)]
        span = spans[max(range(len(spans)), key=lambda i: (both[i], i))]                 # 跨过换和弦的地方：占得多的那个，一样多就用后面的
        found, costs = _voicings(sound.midi, lead, span.chord, tonics[sound.bar], span.given)
        if not len(found):                   # 旋律太低或者太高，放不下：那几个音跟着旋律唱，够得着就差一个八度
            line = [sound.midi] * 4
            for k in range(lead + 1, 4):
                line[k] = next((x for x in (line[k - 1] - 12, line[k - 1]) if x >= (45, 45, 45, 38)[k]), line[k - 1])
            for k in range(lead - 1, -1, -1):
                line[k] = next((x for x in (line[k + 1] + 12, line[k + 1]) if x <= RANGES[k][1]), line[k + 1])
            found, costs = np.array([line]), np.zeros(1)
        tables.append((found, costs))
        chords.append(span.chord)
    best, back = tables[0][1].copy() if tables else None, []
    for i in range(1, len(sounds)):
        steps = best[:, None] + _between(tables[i - 1][0], tables[i][0], chords[i] == chords[i - 1])
        back.append(steps.argmin(0))
        best = steps.min(0) + tables[i][1]
    if not tables:
        return [], []
    state, chosen = int(best.argmin()), []
    for i in range(len(sounds) - 1, -1, -1):
        chosen.append(tuple(int(x) for x in tables[i][0][state]))
        state = int(back[i - 1][state]) if i else 0
    return chosen[::-1], chords


# ---------- 写到谱子上 ----------
def _pitch(midi, chord, key):
    """一个音怎么写：先按和弦里的写法，不在和弦里的按调号。返回 (音名, 升降, 八度)。"""
    names = tones(*chord[:2]) + ([chord[2]] if chord[2] else []) + [(s, key.get(s, 0)) for s in STEPS] + [(s, a) for a in (0, 1, -1) for s in STEPS]
    letter, alter = next(x for x in names if _class(x) == midi % 12)
    return letter, alter, (midi - SEMITONES[letter] - alter) // 12 - 1


def role(document, p):
    """第 p 个声部是四部里的第几个。名字看不出来就看唱得多高。"""
    named = re.match(r"([SATB])\.? ?\d*$", document.short(p))
    if named and re.match(r"([satb](\W|\d|$)|sop|alt|ten|bas|bari|contr|treb|[^\x00-\x7f])", document.title(p), re.I):        # Trumpet 的简称有时也写成 T.
        return "SATB".index(named[1])
    height = _height(document, p)
    return 0 if height >= 64 else 1 if height >= 60 else 2 if height >= 50 else 3


def _targets(document, p, lead):
    """四个声部写在哪里：第几个声部，或者 None（要新加）。旋律是第 lead 个。只用整条都空着的声部，写了东西的不动。"""
    found = [None] * 4
    found[lead] = p
    for q in range(len(document.parts)):
        k = MARKS.get(document.short(q))
        if k is not None and q != p and found[k] is None and document.staves(q) == 1 and all(n.find("pitch") is None for n in document.parts[q].iter("note")):
            found[k] = q
    return found


def singers(document):
    """可以当旋律的声部：[(名字, 第几个)]。"""
    return [(document.title(p), p) for p in range(len(document.parts)) if document.staves(p) == 1 and not PIANO.search(document.title(p))
            and any(n.find("pitch") is not None for n in document.parts[p].iter("note"))]


def too_low(document, p):
    """旋律在女高，低得下面三个声部放不开。"""
    return not role(document, p) and _height(document, p) < 64


def _height(document, p):
    return float(np.median([x.midi for x in melody(document, p)[0]] or [72]))


def tunes(document):
    """所有人声的音放在一起，猜和弦用；最后面是最低的那条线，它停在哪里最说明是什么调。没有人声就是别的乐器。"""
    lines = [x for p in ([p for _, p in singers(document)] or range(len(document.parts))) if (x := melody(document, p)[0])]
    lines.sort(key=lambda line: -np.median([x.midi for x in line]))
    return [x for line in lines for x in line], melody(document, 0)[1]


def _long_notes(sounds, spans, begins):
    """铺底：每换一个和弦唱一个长音。每段拿那里最重要的旋律音来配。旋律停了一整段的地方也停。"""
    made = []
    for span in spans:
        begin, end = begins[span.bar] + span.start, begins[span.bar] + span.end
        inside = [x for x in sounds if x.at < end and x.end > begin]
        if inside:
            main = max(inside, key=lambda x: (min(x.end, end) - max(x.at, begin), -x.at))
            made.append(Sound(begin, end, main.midi, span.bar, span.start))
    return made


def write(document, p, held=False, chords=True, again=False):
    """给第 p 个声部的旋律配上另外三个声部。held 是唱长音铺底，不然每个字都一起唱；chords 是把猜的和弦也写上；again 是去掉谱子上的和弦重新猜。返回写了哪些音。"""
    sounds, begins = melody(document, p)
    if not sounds:
        raise EditError(Text("这个声部还没有音，先写好旋律再配和声"))
    if again:
        forget(document)
    spans = harmony(document, sounds, begins)
    tonics = [_tonic(document, m, sounds[-1].midi)[0] for m in range(len(begins) - 1)]
    lines = _long_notes(sounds, spans, begins) if held else sounds
    leading = role(document, p)
    chosen, used = voices(lines, spans, begins, tonics, leading)
    english, targets = document.title(p).isascii(), _targets(document, p, leading)
    lead, taken = document.parts[p], [document.title(q) for q in range(len(document.parts))]
    wanted = [q for q in range(len(document.parts)) if q not in targets]
    at = sum(q < p for q in wanted)          # 四个声部从高到低排在旋律原来的地方
    wanted[at:at] = [q if q is not None else (free_name(en if english else zh, taken), clef) for (zh, en, clef), q in zip(VOICES, targets)]
    arrange(document, wanted)
    p = document.parts.index(lead)
    order = [(k, at + k) for k in range(4) if k != leading]
    unit = math.lcm(*(int(x.text) for part in document.parts for x in part.iter("divisions")), 4)
    chinese = any(HANZI.search(x.text or "") for x in lead.iter("text"))
    for k, q in order:
        _line(document, p, q, k, lines, chosen, used, unit, None if not held else "呜" if chinese or not english else "ooh")
        for m, beat, _, item in timed(lead):                 # 力度和渐强渐弱跟着旋律
            if item.tag == "direction" and (item.find("direction-type/dynamics") is not None or item.find("direction-type/wedge") is not None):
                new = copy.deepcopy(item)
                new.attrib.pop("id", None)
                place(document, q, "1", (m, beat), new)
    if chords:
        last = None
        for span in spans:
            if span.given:
                last = span.chord
                continue
            root, kind, _ = span.chord
            begin = begins[span.bar]
            if not any(x.at < begin + span.end and x.end > begin + span.start for x in sounds):
                continue                     # 旋律停着，别的声部也停着
            if span.chord != last:
                place(document, 0, "1", (span.bar, span.start), parse(root[0] + {1: "#", -1: "b"}.get(root[1], "") + kind))
            last = span.chord
    document._index()
    return [n.get("id") for _, q in order for n in document.parts[q].iter("note") if n.find("pitch") is not None]


def _line(document, p, q, k, lines, chosen, used, unit, vowel):
    """写第 q 个声部，它是四个声部里的第 k 个。"""
    by_bar = {}
    for i, sound in enumerate(lines):
        by_bar.setdefault(sound.bar, []).append(i)
    document._cells(q, 0, Fraction(1, unit))                 # 时间分得够细，旋律有的节奏都写得下
    pairs = []                                               # [(第几个音, 写好的音符)]
    kept = {}                                                # 这个声部本来就有的力度、线，音换掉以后还在原来的拍子上
    for bar, beat, _, item in timed(document.parts[q]):
        kept.setdefault(bar, []).append((beat, item))
    for m, measure in enumerate(document.parts[q].findall("measure")):
        inside, own = by_bar.get(m, ()), document.divisions(q, m)
        for item in [x for x in measure if x.tag in ("note", "backup", "forward", "direction", "harmony")]:
            measure.remove(item)
        ends = [x for x in measure.findall("barline") if x.get("location", "right") == "right"]
        for item in ends:
            measure.remove(item)
        length, key, beats, now = int(document._long(p, m) * own), document.key(q, m), [], 0
        # 旋律的三连音里有休止符，就照着写，不然剩下的那一格写不出来
        times = own // document.divisions(p, m)
        thirds = [Beat(e.start * times, e.length * times, {}, e.notes[0]) for e in document.events(document.measure(p, m), document.voice_on(p, m, "1"))
                  if not vowel and e.rest and e.tuplet]

        def pause(begin, end):
            for beat in [x for x in thirds if begin <= x.start and x.end <= end] + [None]:
                until = beat.start if beat else end
                if until > begin:
                    beats.append(Beat(begin, until - begin, {}, ET.Element("note")))
                if beat:
                    beats.append(beat)
                    begin = beat.end
        for i in inside:
            sound = lines[i]
            start, long = int(sound.start * own), int((sound.end - sound.at) * own)
            pause(now, start)
            midi = chosen[i][k]
            beats.append(Beat(start, long, {midi: (_pitch(midi, used[i], key), False, False)}, sound.note if sound.note is not None else ET.Element("note")))
            now = start + long
        if not inside:
            _full(measure, length, "1", "1")
        else:
            pause(now, length)
            _write(document, measure, beats, own, "1", "1", None)
            at = {event.start: event.notes[0] for event in document.events(measure, "1") if not event.rest}
            pairs += [(i, at[int(lines[i].start * own)]) for i in inside]
        for beat, item in kept.get(m, ()):
            place(document, q, item.findtext("staff") or "1", (m, beat), item)
        measure.extend(ends)
    document._index()
    notes = dict(pairs)
    _words(document, q, lines, notes, vowel)
    for m in range(len(document.parts[q].findall("measure"))):
        document._beam(q, m, "1")
        document._write_accidentals(q, m)


def _words(document, q, lines, notes, vowel):
    """歌词跟着旋律写。一个字唱几个音：高低不变的用延音线连成一个音，变的画连音线。"""
    groups = []
    for i, sound in enumerate(lines):
        if vowel:                            # 铺底：接着唱同一个长音，最多两小节换一口气
            new = not i or lines[i - 1].end != sound.at or sound.bar % 2 == 0 and sound.start == 0
            if new:
                lyric = put(notes[i], "lyric", number="1")
                ET.SubElement(lyric, "syllabic").text = "single"
                ET.SubElement(lyric, "text").text = vowel
        else:
            words = sound.note.findall("lyric")
            new = bool(words) or not i or lines[i - 1].end != sound.at
            for lyric in words:
                copied = copy.deepcopy(lyric)
                copied.attrib.pop("relative-y", None)
                notes[i].insert(len(notes[i]), copied)
        if new or not groups:
            groups.append([])
        groups[-1].append(i)
    if not vowel and not any(s.note.find("lyric") is not None for s in lines):
        return                               # 旋律没有歌词：不用连
    for group in groups:
        pitches = [midi_of(notes[i]) for i in group]
        for a, b in zip(group, group[1:]):
            if midi_of(notes[a]) == midi_of(notes[b]):
                document._tie(_last(document, q, notes[a], notes[b]), "start")
                document._tie(notes[b], "stop")
        if len(set(pitches)) > 1:
            end = _tail(document, q, notes[group[-1]])
            document._slur(q, "1", notes[group[0]], end)


def _last(document, q, note, after):
    """note 写成了几个连着的音符时，after 前面的那一个。"""
    beside = document.around(after.get("id"), -1)
    return document.notes[beside] if beside else note


def _tail(document, q, note):
    """note 写成了几个连着的音符时，最后一个。"""
    while any(x.get("type") == "start" for x in note.findall("tie")):
        beside = document.around(note.get("id"), 1)
        if not beside or document.notes[beside].find("rest") is not None:
            break
        note = document.notes[beside]
    return note


def choose_chords(app, page, row):
    """选照谱子上的和弦写，还是重新猜。谱子上没有和弦就只说一声是猜的。返回 [是不是重新猜]。"""
    again = [0]
    app._label(page, t("和弦")).grid(row=row, column=0, sticky="e", padx=(0, 12), pady=7)
    if _written(app.document):
        app._menu(page, [t("照谱子上写的"), t("不要谱子上的，重新猜")], 0, 250, lambda i: again.__setitem__(0, i)).grid(row=row, column=1, sticky="w")
    else:
        app._label(page, t("谱子上没写，会从旋律猜")).grid(row=row, column=1, sticky="w")
    return again


def ask(app):
    """选旋律在哪个声部、怎么配。返回 (第几个声部, 是不是长音铺底, 要不要写和弦, 是不是重新猜和弦)；取消是 None。"""
    found, chosen = singers(app.document), []
    box = Dialog(app)
    box.title(t("自动配和声"))
    box.transient(app)
    box.resizable(False, False)
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=26, pady=20)
    pick = [next((i for i, (_, p) in enumerate(found) if any(app.document.place.get(n, (None,))[0] == p for n in app.staff.selected)), 0), settings.get("harmonize") == "held"]
    app._label(page, t("旋律在"), 14, True).grid(row=0, column=0, sticky="e", padx=(0, 12), pady=7)
    app._menu(page, [name for name, _ in found], pick[0], 250, lambda i: pick.__setitem__(0, i)).grid(row=0, column=1, sticky="w")
    ways = [t("和旋律一起唱歌词（四部合唱）"), t("唱长音铺在下面（呜——）")]
    app._label(page, t("别的声部")).grid(row=1, column=0, sticky="e", padx=(0, 12), pady=7)
    app._menu(page, ways, int(pick[1]), 250, lambda i: pick.__setitem__(1, bool(i))).grid(row=1, column=1, sticky="w")
    again = choose_chords(app, page, 2)
    tick = ctk.CTkCheckBox(page, text=t("把猜的和弦也写在谱子上"), font=app._font(), text_color=INK, border_color=EDGE, fg_color=ACCENT, hover_color=PRESSED,
                           checkbox_width=20, checkbox_height=20, corner_radius=5, border_width=2)
    tick.select()
    tick.grid(row=3, column=1, sticky="w", pady=7)
    app._label(page, t("旋律不动，写出另外三个声部，只写在空着的声部里。这是一份草稿，不满意按 Ctrl+Z 撤回。"),
               12, color=SOFT, wraplength=390, justify="left").grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=5, column=0, columnspan=2, sticky="e", pady=(14, 0))

    def go():
        settings.put("harmonize", "held" if pick[1] else "words")
        chosen.append((found[pick[0]][1], bool(pick[1]), bool(tick.get()), bool(again[0])))
        box.destroy()
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="left", padx=(0, 10))
    app._button(buttons, t("写出来"), go, main=True, width=110).pack(side="left")
    box.bind("<Return>", lambda e: go())
    box.bind("<Escape>", lambda e: box.destroy())
    box.ask()
    return chosen[0] if chosen else None
