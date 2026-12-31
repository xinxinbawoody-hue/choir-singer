"""简谱：把人声声部排成简谱，存成 PDF 或者图片。

用首调：1 是大调的主音，小调从 6 开始。女声写实际的高度；用低音谱号或者低八度高音谱号的男声，照合唱简谱的习惯写高八度。
每行先算出每个音要占多宽，几个声部同一拍的音上下对齐；一行放得下几小节就放几小节，再拉开到两边一样宽。
大小都按数字的字号算，字号 1 就是一个字那么高。
"""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import skia

from . import heading, marks, playhead
from .document import SEMITONES, STEPS, VALUES, staff_of, voice_of
from .drawing import CHINESE, MUSIC, _draw_words, _lay, _rgb, _split
from .i18n import t
from .theme import blend

EM = 15.5                                    # 数字多大（七十二分之一英寸）
HIGH, HALF = .69, .28                        # 数字有多高，半个数字有多宽
SMALL, WORDS = .62, .8                       # 升降号和小字、歌词多大
ARC, MOVE = .42, .04                         # 弧线最多鼓多高；拖弧线时记的单位，是字高的多少
LINE, DOT = .15, .055                        # 减时线隔多远，高低音的点半径多大
EDGE, MARGIN = 42, 46                        # 左右、上下留多少（七十二分之一英寸）
ACCIDENTALS = {-2: "♭♭", -1: "♭", 0: "♮", 1: "♯", 2: "♯♯"}
TONICS = "Cb Gb Db Ab Eb Bb F C G D A E B F# C#".split()          # 七个降号到七个升号
SIGNS = {"accent": ">", "staccato": "▼", "strong-accent": "∧", "tenuto": "–", "breath-mark": "∨"}

LOUD = dict(zip("pmfrsz", "\ue520\ue521\ue522\ue523\ue524\ue525"))                 # 力度记号的字形


@dataclass(eq=False)
class Sign:
    """占一个位置的东西：一个音（heads 不止一个就是和弦）、一个 0，或者一条增时线。"""
    at: Fraction                             # 这一小节的第几拍
    kind: str                                # note、rest 或 dash
    heads: list = field(default_factory=list)            # [(写什么, 高几个八度, 升降号)]，从低到高
    dots: int = 0
    lines: int = 0                           # 几条减时线
    graces: list = field(default_factory=list)           # 前面的倚音，写法和 heads 里的一样
    words: dict = field(default_factory=dict)            # 第几段 -> (字, 后面是不是同一个词)
    tied: bool = False                       # 和后面的音连着
    tuplet: tuple = ()                       # (开头还是结尾, 几连音)
    above: list = field(default_factory=list)            # 音上面的记号
    bar: int = 0
    row: int = 0
    x: float = 0

    @property
    def tops(self):
        """每个数字的底边比最下面那个高多少；最后一个是整摞的顶。"""
        found, y = [], 0
        for k, (_, octave, _) in enumerate(self.heads):
            y += k and .13 + .15 * max(-octave, 0)
            found.append(y)
            y += HIGH + .16 * max(octave, 0)
        return found + [y + (.42 * len(self.above))]

    @property
    def depth(self):
        return LINE * self.lines + .16 * max(-self.heads[0][1], 0) if self.heads else 0

    @property
    def left(self):
        if self.kind == "dash":
            return .25
        return HALF + max((.3 * len(sign) for *_, sign in self.heads), default=0) + sum(.48 + .2 * len(sign) for *_, sign in self.graces)

    @property
    def right(self):
        return .25 if self.kind == "dash" else HALF + .24 * self.dots


@dataclass
class Row:
    """简谱里的一行：一个声部，或者同一条五线谱上分出来的另一个声部。"""
    part: int
    staff: str
    voice: str
    name: str
    main: bool                               # 是不是这条五线谱上的第一个声部
    up: int                                  # 写高几个八度
    signs: dict = field(default_factory=dict)            # 第几小节 -> [Sign]
    marks: list = field(default_factory=list)            # 力度、渐强渐弱、表情文字

    def sings(self, bars):
        return any(sign.kind == "note" for m in bars for sign in self.signs.get(m, ()))


@dataclass
class Bar:
    beat: Fraction                           # 几个四分音符是一拍，减时线连到哪里用
    time: tuple | None = None                # 从这里换的拍号
    key: str = ""                            # 从这里换的调
    shift: Fraction = Fraction(0)            # 弱起小节少了几拍
    opens: bool = False                      # 从这里开始反复
    style: str = ""                          # 右边的小节线
    closes: bool = False
    ending: tuple = ()                       # (第几遍, 从这里开始, 到这里结束, 右边要不要封口)
    top: list = field(default_factory=list)  # 写在最上面一行上面的：[(第几拍, 文字, 种类)]
    left: float = 0                          # 这一行里从哪里到哪里
    right: float = 0
    columns: dict = field(default_factory=dict)          # 第几拍 -> 离小节开头多远
    width: float = 0


@dataclass
class Song:
    rows: list
    bars: list
    first: str                               # 第一页左上角写的调号、拍号和速度
    slurs: list                              # [(开头的 Sign, 结尾的 Sign)]
    where: dict                              # 音符的编号 -> 写在哪个 Sign 里
    breaks: set
    pages: set
    names: dict = field(default_factory=dict)            # 每一条弧线 -> (tie 或 slur, 开头的音, 结尾的音)
    moved: dict = field(default_factory=dict)            # 用户在简谱上拖过的：names 里的名字 -> 挪了多少，见 moved
    shares: bool = False                     # 有几个声部合写的一行：四行和两行换着用，一行里整条空着的就不印


def tonic(fifths):
    """调号对应的主音：(写给人看的, C0 是 0 时在第几个音名)。"""
    name = TONICS[max(-7, min(7, fifths)) + 7]
    return {"b": "♭", "#": "♯"}.get(name[1:], "") + name[0], 28 + STEPS.index(name[0])


def split(length):
    """几个四分音符长的音怎么写：(增时线几条, 附点几个, 减时线几条)。"""
    if length >= 2:
        return int(length) - 1, int(length % 1 > 0), 0
    base, lines = Fraction(1), 0
    while base > length and lines < 5:
        base, lines = base / 2, lines + 1
    return 0, 2 if length >= base * Fraction(7, 4) else int(length >= base * Fraction(3, 2)), lines


def _written(note, length):
    """音符写着的长短，三连音里的八分音符还是半拍。"""
    base = VALUES.get(note.findtext("type")) or {"breve": Fraction(8), "128th": Fraction(1, 32)}.get(note.findtext("type"))
    if base is None or note.find("rest[@measure='yes']") is not None:
        return length
    return base * (2 - Fraction(1, 2 ** len(note.findall("dot"))))


def _digit(note, home, key, up, known):
    """一个音写成 (数字, 高几个八度, 升降号)。known 记着这一小节前面写过的升降号。"""
    pitch = note.find("pitch")
    if note.findtext("notehead") == "slash":                   # 即兴的地方：写斜杠，不写数字
        return "/", 0, ""
    if pitch is None:
        return "X", 0, ""
    step, octave = pitch.findtext("step"), int(pitch.findtext("octave"))
    alter = round(float(pitch.findtext("alter") or 0)) - key.get(step, 0)
    place = 7 * octave + STEPS.index(step)
    sign = ""
    held = any(x.get("type") == "stop" for x in note.findall("tie"))
    if alter != known.get(place, 0) and not held:
        known[place], sign = alter, ACCIDENTALS.get(alter, "")
    return str((place - home) % 7 + 1), (place - home) // 7 + up, sign


def _words(note):
    found = {}
    for lyric in note.findall("lyric"):
        text = "".join(x.text or "" for x in lyric if x.tag in ("text", "elision")).strip()
        if text:
            found[lyric.get("number", "1")] = text, lyric.findtext("syllabic") in ("begin", "middle")
    return found


def _signs(document, row, m, home, key, bar, length, where):
    """一个声部一小节的内容。where 记下每个音符写在哪个 Sign 里。"""
    measure, unit, known, found = document.measure(row.part, m), document.divisions(row.part, m), {}, []
    now = Fraction(0)

    def rest(at, long, whole=False):
        """空着的地方写 0，一拍一个。"""
        beat = bar.beat if whole else Fraction(1)
        while long > 0:
            one = min(long, beat)
            _, dots, lines = split(one)
            found.append(Sign(at, "rest", [("0", 0, "")], dots, lines))
            at, long = at + one, long - one
    for event in document.events(measure, row.voice) if measure is not None else ():
        note, at, long = event.notes[0], Fraction(event.start, unit), Fraction(event.length, unit)
        if staff_of(note) != row.staff or not long:
            continue
        if at > now:
            rest(now, at - now)
        now = max(now, at + long)
        written = _written(note, long)
        if event.rest:
            if written == long:
                rest(at, long, long == length)
                continue
            _, dots, lines = split(min(written, Fraction(7, 4)))
            sign = Sign(at, "rest", [("0", 0, "")], dots, lines)
            found.append(sign)
        else:
            dashes, dots, lines = split(written)
            graces = [_digit(x, home, key, row.up, known) for x in document.graces(note.get("id"))]
            notes = sorted(event.notes, key=lambda x: (lambda p: 0 if p is None else 12 * int(p.findtext("octave")) + SEMITONES[p.findtext("step")] + float(p.findtext("alter") or 0))(x.find("pitch")))
            sign = Sign(at, "note", [_digit(x, home, key, row.up, known) for x in notes], 0 if dashes else dots, lines, graces, _words(note),
                        any(x.get("type") == "start" for n in event.notes for x in n.findall("tie")))
            sign.above = [SIGNS[x.tag] for x in note.findall("notations/articulations/*") if x.tag in SIGNS]
            sign.above += ["fermata"] * (note.find("notations/fermata") is not None)
            where.update((x.get("id"), sign) for x in event.notes)
            found.append(sign)
            found += [Sign(at + k * long / written, "dash", dots=dots if k == dashes else 0) for k in range(1, dashes + 1)]
        turn = next((x.get("type") for x in note.findall("notations/tuplet")), None)
        if turn in ("start", "stop"):
            sign.tuplet = turn, note.findtext("time-modification/actual-notes") or "3"
    if now < length:
        rest(now, length - now, not now)
    for sign in found:
        sign.bar = m
    return found


def _length(document, p, m, full):
    """这一小节实际有几拍。"""
    measure = document.measure(p, m)
    longest = max((e.end for v in {voice_of(n) for n in measure.findall("note")} for e in document.events(measure, v)), default=0)
    return Fraction(longest, document.divisions(p, m)) or full


def read(document, parts):
    """把谱子里的这几个声部读成简谱：Song。parts 是第几个声部，钢琴不要放进来。"""
    rows = []
    for p in parts:
        notes = [n for n in document.parts[p].iter("note")]
        for s in range(1, document.staves(p) + 1):
            voices = sorted({voice_of(n) for n in notes if staff_of(n) == str(s) and n.find("rest") is None}, key=lambda v: (len(v), v))
            up = int(document.clef(p, 0, str(s)) <= 23)        # 低音谱号、低八度的高音谱号：男声
            for k, voice in enumerate(voices or [voice_of(notes[0]) if notes else "1"]):
                rows.append(Row(p, str(s), voice, document.short(p) if not k and s == 1 else "", not k, up))
    lead, bars, where, last = parts[0], [], {}, (None, None)
    for m in range(len(document.parts[lead].findall("measure"))):
        beats, kind = document.meter(lead, m)
        full = Fraction(4 * beats, kind)
        length = max(_length(document, p, m, full) for p in parts)
        beat = Fraction(3, 2) if kind == 8 and beats % 3 == 0 else Fraction(1)
        bar = Bar(beat, shift=full - length if length < full and m == 0 else Fraction(0))
        fifths = document._attribute(lead, m, "key")
        name, _ = tonic(int(fifths.findtext("fifths") or 0) if fifths is not None else 0)
        bar.time = (beats, kind) if (beats, kind) != last[1] else None
        bar.key = name if name != last[0] else ""
        last = name, (beats, kind)
        for r, row in enumerate(rows):
            own = document._attribute(row.part, m, "key")
            _, home = tonic(int(own.findtext("fifths") or 0) if own is not None else 0)
            row.signs[m] = _signs(document, row, m, home, document.key(row.part, m), bar, length, where)
            for sign in row.signs[m]:
                sign.row = r
        for line in document.measure(lead, m).findall("barline"):
            repeat = line.find("repeat")
            if repeat is not None:
                bar.opens, bar.closes = bar.opens or repeat.get("direction") == "forward", bar.closes or repeat.get("direction") == "backward"
            if line.get("location", "right") == "right":
                bar.style = line.findtext("bar-style") or ""
            for x in line.findall("ending"):
                number, begins, ends, shut = bar.ending or (x.get("number", ""), False, False, False)
                bar.ending = number, begins or x.get("type") == "start", ends or x.get("type") != "start", shut or x.get("type") == "stop"
        bars.append(bar)
    speeds = marks.tempos(document)
    for (m, beat), bpm in speeds.items():
        if m < len(bars) and (m, beat) != (0, 0):
            bars[m].top.append((beat, f"♩={bpm:.0f}", "tempo"))
    for (m, beat), text in marks.rehearsals(document).items():
        bars[m].top.append((beat, text, "rehearsal"))
    for p in parts:
        for mark in marks.marks(document, p):
            if mark.kind == "chord":
                if any(kind == "chord" and at == mark.start[1] for at, _, kind in bars[mark.start[0]].top):
                    continue                     # 几个声部上面都写着和弦：只写最上面那个声部的
                bars[mark.start[0]].top.append((mark.start[1], mark.text, "chord"))
            elif mark.kind in ("dynamics", "wedge", "words") and mark.text and not re.match(r"[♩♪]|\W*=", mark.text):
                row = next((x for x in rows if x.part == p and x.staff == mark.staff and x.main), None)
                if row:
                    row.marks.append(mark)
    slurs, names, ids = [], {}, {}
    for name, sign in where.items():
        ids.setdefault(sign, name)
    for row in rows:
        for (a, _), (b, _) in document._slurs(row.part, row.voice):
            a, b = a.get("id"), b.get("id")
            if a in where and b in where and where[a].row == rows.index(row):
                slurs.append((where[a], where[b]))
                names[slurs[-1]] = "slur", a, b
        signs = [sign for m in range(len(bars)) for sign in row.signs[m] if sign.kind != "dash"]
        for a, b in zip(signs, signs[1:]):
            if a.tied and b.kind == "note" and b.heads[0][0] != "/":         # 后面是休止就没有连到哪里
                slurs.append((a, b))
                names[a, b] = "tie", ids[a], ids[b]
    slurs = [pair for pair in dict.fromkeys(slurs) if pair[0] is not pair[1]]
    kept = document.kept[document.version]
    beats, kind = bars[0].time
    first = f"1={bars[0].key}   {beats}/{kind}" + (f"   ♩={speeds[0, 0]:.0f}" if (0, 0) in speeds else "")
    return Song(rows, bars, first + ("   " + t("男声实际低八度") if any(row.up for row in rows) else ""), slurs, where, kept.breaks(), kept.pages(), names, moved(document.root))


# ---------- 排版：横的 ----------
class Pen:
    """用一种字号写字。"""
    def __init__(self, fonts, em):
        self.fonts, self.em, self.wide = fonts, em, {}

    def lay(self, words, size, bold=False, italic=False):
        return _lay([(a, size * self.em, b, bold, italic) for a, _, b, _, _ in _split(words, size, self.fonts, bold)], self.fonts)

    def width(self, words, size):
        """有多宽，单位是一个数字的字号。"""
        if (words, size) not in self.wide:
            self.wide[words, size] = self.lay(words, size)[1] / self.em
        return self.wide[words, size]


FIELD = "choir-singer-numbers-curves"        # 简谱上拖过的弧线记在 MusicXML 的 miscellaneous 里，和五线谱上的各记各的


def moved(root):
    """用户在简谱上拖过的弧线：{(tie 或 slur, 开头的音, 结尾的音): (头挪了多少 x, y, 尾 x, y, 鼓起来多少)}，往上是正的。"""
    found = {}
    for item in root.findall("identification/miscellaneous/miscellaneous-field"):
        if item.get("name") == FIELD:
            for line in (item.text or "").split(";"):
                words = line.split()
                try:
                    shift = tuple(map(float, words[3:]))
                except ValueError:
                    continue
                if len(shift) == 5 and all(abs(v) < 1000 for v in shift):
                    found[tuple(words[:3])] = shift
    return found


def move(document, key, shift):
    """在简谱上拖了一条弧线。shift 是这一次又挪了多少，None 是放回自动的位置。"""
    found, key = {k: v for k, v in moved(document.root).items() if k[1] in document.notes and k[2] in document.notes}, tuple(key[:3])
    before = found.pop(key, (0,) * 5)
    now = tuple(round(a + b, 1) for a, b in zip(before, shift)) if shift else ()
    if any(now):
        found[key] = now
    about = heading.child(document.root, "identification", ("defaults", "credit", "part-list"))
    more = heading.child(about, "miscellaneous")
    for item in [x for x in more if x.get("name") == FIELD]:
        more.remove(item)
    if found:
        ET.SubElement(more, "miscellaneous-field", name=FIELD).text = "; ".join(" ".join([*k, *(f"{v:g}" for v in shift)]) for k, shift in found.items())
    if not len(more):
        about.remove(more)
    document.write_head()
    return list(key[1:])


def _stack(song, r, bars):
    """这一行里的弧线和三连音的括号各画多高，互相不碰：[(开头, 结尾, 几连音或空的, 离数字底边多高)]。

    延音线最先放，贴着数字；外面的圆滑线整条在里面那些的上面。
    """
    row = song.rows[r]
    signs = [sign for m in bars for sign in row.signs[m]]
    spot = lambda sign: (sign.bar, sign.at)
    lines = [(song.names.get((a, b), ("slur",))[0] != "tie", a, b, "") for a, b in song.slurs if a.row == r and b.bar >= bars[0] and a.bar <= bars[-1]]
    begun = None
    for sign in signs:
        if sign.tuplet and sign.tuplet[0] == "start":
            begun = sign
        elif sign.tuplet and begun:
            lines.append((False, begun, sign, sign.tuplet[1]))
            begun = None
    far = lambda line: sum(spot(line[1]) <= spot(sign) <= spot(line[2]) for sign in signs)
    found, taken = [], []
    for _, a, b, tuplet in sorted(lines, key=lambda line: (line[0], far(line), spot(line[1]))):
        inside = [sign.tops[-1] for sign in signs if sign.heads and spot(a) <= spot(sign) <= spot(b)]
        y = max(inside, default=HIGH) + (.15 if tuplet else .1)
        # 一条结束的地方正好另一条开始，不算碰到
        y = max([y] + [top + .1 for c, d, top in taken if spot(c) < spot(b) and spot(a) < spot(d)])
        found.append((a, b, tuplet, y))
        taken.append((a, b, y + (.55 if tuplet else ARC)))
    return found


def _measure(song, m, pen):
    """一小节里每个位置离开头多远。"""
    bar, start = song.bars[m], .55 + (.35 if song.bars[m].opens else 0) + (.95 if song.bars[m].time and m else 0)
    times = sorted({sign.at for row in song.rows for sign in row.signs[m]})
    after, before = {}, {}                   # 位置 -> [(前一个位置, 至少隔多远)]；离小节开头至少多远
    close = {}
    for row in song.rows:
        signs = row.signs[m]
        for a, b in zip(signs, signs[1:]):
            after.setdefault(b.at, []).append((a.at, a.right + b.left + .12))
        if signs:
            before[signs[0].at] = max(before.get(signs[0].at, 0), start + signs[0].left)
            close[signs[-1].at] = max(close.get(signs[-1].at, 0), signs[-1].right + .45)
        for verse in {v for sign in signs for v in sign.words}:
            sung = [(sign.at, pen.width(sign.words[verse][0], WORDS) / 2, sign.words[verse][1]) for sign in signs if verse in sign.words]
            for (a, half, more), (b, other, _) in zip(sung, sung[1:]):
                after.setdefault(b, []).append((a, half + other + (.42 if more else .2)))
            before[sung[0][0]] = max(before.get(sung[0][0], 0), start - .4 + sung[0][1])
            close[sung[-1][0]] = max(close.get(sung[-1][0], 0), sung[-1][1] + (.35 if sung[-1][2] else .1))
    named = sorted((beat, pen.width(text, .75)) for beat, text, kind in bar.top if kind == "chord" and beat in times)
    for (a, wide), (b, _) in zip(named, named[1:]):              # 和弦的名字长，也要放得下
        after.setdefault(b, []).append((a, wide + .4))
    if named:
        close[named[-1][0]] = max(close.get(named[-1][0], 0), named[-1][1] - HALF + .1)
    bar.columns, last = {}, None
    for at in times:
        x = before.get(at, start + HALF)
        if last is not None:
            x = max(x, bar.columns[last] + 1.5 * float(at - last) ** .45)
        bar.columns[at] = max([x] + [bar.columns[a] + far for a, far in after.get(at, ())])
        last = at
    bar.width = max([start + .6] + [bar.columns[at] + far for at, far in close.items()] + ([bar.columns[last] + .95] if times else []))


def _lines(song, room):
    """哪几小节排在一行：[[第几小节]]。"""
    found, now, used = [], [], 0
    for m, bar in enumerate(song.bars):
        if now and (used + bar.width > room or m in song.breaks):
            found.append(now)
            now, used = [], 0
        now.append(m)
        used += bar.width
    if len(found) > 0 and len(now) == 1 and len(found[-1]) > 2 and now[0] not in song.breaks:        # 最后不要孤零零剩一小节
        now.insert(0, found[-1].pop())
    return found + [now]


def _place(song, bars, left, room, last):
    """把一行里的每个音放到自己的位置上，两边对齐。最后一行太短就不拉开。"""
    wide = sum(song.bars[m].width for m in bars)
    grow = room / wide
    if last and grow > 1.35:
        grow = 1.15
    x = left
    for m in bars:
        bar = song.bars[m]
        bar.left, bar.right = x, x + bar.width * grow
        for row in song.rows:
            for sign in row.signs[m]:
                sign.x = x + bar.columns[sign.at] * grow
        x = bar.right


# ---------- 画 ----------
class Sheet:
    """一页纸。所有的位置都按数字的字号算，画的时候再放大。"""
    def __init__(self, canvas, pen, ink):
        self.canvas, self.pen, self.em, self.ink = canvas, pen, pen.em, skia.Color(*_rgb(ink))

    def paint(self, **more):
        return skia.Paint(AntiAlias=True, Color=self.ink, **more)

    def text(self, words, x, y, size=1, anchor="middle", bold=False, italic=False):
        laid, wide = self.pen.lay(words, size, bold, italic)
        _draw_words(self.canvas, self.paint(), x * self.em - {"middle": wide / 2, "end": wide}.get(anchor, 0), y * self.em, laid, False)
        return wide / self.em

    def glyph(self, letter, x, y, size, anchor="middle"):
        laid, wide = _lay([(letter, size * self.em, MUSIC, False, False)], self.pen.fonts)
        _draw_words(self.canvas, self.paint(), x * self.em - (wide / 2 if anchor == "middle" else 0), y * self.em, laid, False)
        return wide / self.em

    def line(self, x, y, right, low, thick=.055):
        self.canvas.drawLine(x * self.em, y * self.em, right * self.em, low * self.em, self.paint(StrokeWidth=thick * self.em))

    def dot(self, x, y, size=DOT):
        self.canvas.drawCircle(x * self.em, y * self.em, size * self.em, self.paint())

    def arc(self, x, right, y, shift=(0, 0, 0, 0, 0)):
        """连音线：中间粗两头细。shift 是用户拖了多少。返回左头、中间和右头在哪里。"""
        e, high = self.em, min(.22 + .03 * (right - x), ARC)
        sx, sy, ex, ey, bulge = (v * MOVE for v in shift)
        x, left, right, end, high = x + sx, y - sy, right + ex, y - ey, high * 1.25 + bulge * 4 / 3
        near, far = x + .2 * (right - x), right - .2 * (right - x)
        a, b = left + .2 * (end - left) - high, end - .2 * (end - left) - high
        path = skia.Path()
        path.moveTo(x * e, left * e)
        path.cubicTo(near * e, a * e, far * e, b * e, right * e, end * e)
        path.cubicTo(far * e, (b + .07) * e, near * e, (a + .07) * e, x * e, left * e)
        self.canvas.drawPath(path, self.paint())


def _head(sheet, head, x, y, size=1.0, under=0):
    """一个数字和它的升降号、高低音点。under 是下面有几条减时线，低音点要写在它们下面。"""
    digit, octave, sign = head
    sheet.text(digit, x, y, size)
    if sign:
        sheet.text(sign, x - HALF * size, y - .3 * size, SMALL * size, "end")
    for k in range(abs(octave)):
        sheet.dot(x, y - (HIGH + .13 + .16 * k) * size if octave > 0 else y + (.16 + .16 * k) * size + LINE * under, DOT * size ** .5)


def _sign(sheet, sign, y):
    if sign.kind == "dash":
        sheet.line(sign.x - .25, y - HIGH / 2, sign.x + .25, y - HIGH / 2, .07)
        if sign.dots:
            sheet.dot(sign.x + .4, y - HIGH / 2)
        return
    for k, (head, up) in enumerate(zip(sign.heads, sign.tops)):
        _head(sheet, head, sign.x, y - up, under=0 if k else sign.lines)
    for k in range(sign.dots):
        sheet.dot(sign.x + HALF + .12 + .22 * k, y - .28, .06)
    x = sign.x - HALF - max((.3 * len(s) for *_, s in sign.heads), default=0)
    for head in reversed(sign.graces):
        x -= .3
        _head(sheet, head, x, y - .42, .58)
        sheet.line(x - .17, y - .33, x + .17, y - .33, .04)
        x -= .18 + .2 * len(head[2])
    top = y - sign.tops[-1] + .42 * len(sign.above) - .12
    for mark in sign.above:
        if mark == "fermata":
            sheet.glyph("\ue4c0", sign.x, top - .1, .9)
        else:
            sheet.text(mark, sign.x, top, .5)
        top -= .42


def _under(sheet, signs, bar, y):
    """减时线：同一拍里的连在一起。"""
    beat = lambda sign: (sign.at + bar.shift) // bar.beat
    for level in range(1, 6):
        run = []
        for sign in [*signs, None]:
            if run and (sign is None or sign.lines < level or beat(sign) != beat(run[-1])):
                low = y + .02 + LINE * level
                sheet.line(run[0].x - HALF, low, run[-1].x + HALF + .2 * bool(run[-1].dots), low, .05)
                run = []
            if sign is not None and sign.lines >= level:
                run.append(sign)


def _bar_line(sheet, bar, top, low, ending):
    x, middle = bar.right, (top + low) / 2
    if bar.closes or bar.style == "light-heavy" or ending and bar.style in ("", "regular"):
        sheet.line(x - .06, top, x - .06, low, .14)
        sheet.line(x - .28, top, x - .28, low)
        if bar.closes:
            sheet.dot(x - .45, middle - .15, .06)
            sheet.dot(x - .45, middle + .15, .06)
    elif bar.style != "none":
        sheet.line(x, top, x, low)
        if bar.style == "light-light":
            sheet.line(x - .2, top, x - .2, low)
    if bar.opens:
        sheet.line(bar.left + .06, top, bar.left + .06, low, .14)
        sheet.line(bar.left + .28, top, bar.left + .28, low)
        sheet.dot(bar.left + .45, middle - .15, .06)
        sheet.dot(bar.left + .45, middle + .15, .06)


def _where(song, m, beat):
    """第 m 小节第几拍在这一行的哪里：有音就在音上，没有就按比例。"""
    bar = song.bars[m]
    points = [(at, sign.x) for row in song.rows for sign in row.signs[m] for at in (sign.at,)]
    points = sorted(dict(points).items()) or [(Fraction(0), bar.left + .8)]
    if beat <= points[0][0]:
        return points[0][1]
    for (a, x), (b, y) in zip(points, points[1:]):
        if a <= beat < b:
            return x + (y - x) * float((beat - a) / (b - a))
    return points[-1][1] if beat == points[-1][0] else bar.right - .3


@dataclass
class System:
    bars: list
    rows: list                               # [(Row, 每行的上面要多高, 下面要多深, 上面几层)]
    top: float                               # 最上面写速度、排练记号要多高
    verses: list
    page: bool = False                       # 用户让它从新的一页开始

    @property
    def high(self):
        return self.top + sum(up + down for _, up, down, *_ in self.rows)


def _system(song, bars):
    """一行谱要多高。这一行里没有音的第二声部不印。"""
    within, rows = set(bars), []
    verses = sorted({v for row in song.rows for m in bars for sign in row.signs[m] for v in sign.words}, key=lambda v: (len(v), v))
    for row in song.rows:
        if not row.main and not row.sings(bars) or song.shares and not row.sings(bars) and any(other.sings(bars) for other in song.rows):
            continue
        signs = [sign for m in bars for sign in row.signs[m]]
        heads = max([HIGH] + [sign.tops[-1] for sign in signs if sign.heads])
        lines = _stack(song, song.rows.index(row), bars)
        arcs = max([0] + [y + (.55 if tuplet else ARC) - heads for *_, tuplet, y in lines])
        said = 1.05 if any(mark.start[0] in within or mark.end and mark.start[0] <= bars[-1] and mark.end[0] >= bars[0] for mark in row.marks) else 0
        deep = max([0] + [sign.depth for sign in signs])
        words = sum(any(v in sign.words for sign in signs) for v in verses)
        own = [v for v in verses if any(v in sign.words for sign in signs)]
        rows.append((row, heads + arcs + said + .35, deep + .3 + 1 * words + (.1 if words else .15), (heads, arcs, deep), own, lines))
    return System(bars, rows, .3 + 1.0 * any(song.bars[m].top or song.bars[m].key and m for m in bars) + .85 * any(song.bars[m].ending for m in bars), verses, bars[0] in song.pages)


def _draw(sheet, song, system, y, edge, inks=()):
    """画一行谱，y 是最上面。inks 是每个声部用什么颜色，空的就都一样。返回画了哪些弧线：[(名字, 左头、中间、右头的 x 和 y)]。"""
    drawn = []
    bars, em, plain = system.bars, sheet.em, sheet.ink
    songs, base = song.bars, []
    now = y + system.top
    for row, up, down, *_ in system.rows:
        base.append(now + up)
        now += up + down
    top, low = base[0] - .85, base[-1] + .25
    if len(system.rows) > 1:                 # 几个声部括在一起
        sheet.line(edge, top, edge, low)
        sheet.line(edge - .16, top - .08, edge - .16, low + .08, .13)
    if bars[0]:
        sheet.text(str(bars[0] + 1), edge, top - .2, .5, "start")
    over = y + system.top - .25              # 最上面一层字的底边
    for m in bars:
        bar = songs[m]
        taken = bar.left
        named = [(Fraction(0), "1=" + bar.key, "key")] if bar.key and m else []
        for beat, text, kind in sorted(named + bar.top, key=lambda x: (x[0], x[2] != "rehearsal")):
            x = max(_where(song, m, beat) - HALF, taken)
            if kind == "rehearsal":
                wide = sheet.text(text, x, over, .8, "start", bold=True)
                sheet.canvas.drawRect(skia.Rect.MakeLTRB((x - .15) * em, (over - .72) * em, (x + wide + .15) * em, (over + .15) * em),
                                      sheet.paint(Style=skia.Paint.kStroke_Style, StrokeWidth=.05 * em))
            elif kind == "tempo":
                sheet.glyph("\ue1d5", x + .15, over, .55)
                wide = .35 + sheet.text(text[1:], x + .35, over, .72, "start")
            else:
                wide = sheet.text(text, x, over, .75, "start")
            taken = x + wide + .45
        if bar.ending:
            number, begins, ends, shut = bar.ending
            high = over - (.95 if any(songs[k].top or songs[k].key and k for k in bars) else 0) - .6
            sheet.line(bar.left + .1, high, bar.right - .1 * ends, high, .045)
            if begins:
                sheet.line(bar.left + .1, high, bar.left + .1, high + .6, .045)
                sheet.text(number + ".", bar.left + .3, high + .55, .6, "start")
            if shut:
                sheet.line(bar.right - .1, high, bar.right - .1, high + .6, .045)
    for (row, up, _, (heads, arcs, deep), own, lines), y in zip(system.rows, base):
        r = song.rows.index(row)
        sheet.ink = inks[r] if inks else plain
        if row.name:
            sheet.text(row.name, edge - .4, y, .8, "end")
        signs = [sign for m in bars for sign in row.signs[m]]
        for m in bars:
            bar = songs[m]
            if bar.time and m:
                x = bar.left + .55 + .35 * bar.opens
                sheet.text(str(bar.time[0]), x + .2, y - .42, .62)
                sheet.line(x - .05, y - .33, x + .45, y - .33, .05)
                sheet.text(str(bar.time[1]), x + .2, y + .15, .62)
            for sign in row.signs[m]:
                _sign(sheet, sign, y)
            _under(sheet, row.signs[m], bar, y)
            _bar_line(sheet, bar, y - .85, y + .25, m == len(songs) - 1)
        for a, b, tuplet, tall in lines:
            tall = y - tall
            if tuplet:
                middle = (a.x + b.x) / 2
                sheet.text(tuplet, middle, tall, .5, italic=True)
                for x, end, side in (a.x - .2, middle - .25, a.x - .2), (middle + .25, b.x + .2, b.x + .2):
                    sheet.line(x, tall - .16, end, tall - .16, .04)
                    sheet.line(side, tall - .16, side, tall, .04)
                continue
            # 一条接着一条的，两头之间留一点空；换行断开的只挪看得见的那一头
            name, first, last = song.names.get((a, b)), a.bar >= bars[0], b.bar <= bars[-1]
            left, right = a.x + .1 if first else songs[bars[0]].left + .15, b.x - .1 if last else songs[bars[-1]].right - .1
            shift = song.moved.get(name, (0,) * 5)
            shift = (shift[0] * first, shift[1] * first, shift[2] * last, shift[3] * last, shift[4])
            sheet.arc(left, right, tall, shift)
            if name:
                sx, sy, ex, ey, bulge = (v * MOVE for v in shift)
                high = min(.22 + .03 * (right - left), ARC) * .9375 + bulge
                which = "whole" if first and last else "first" if first else "last" if last else "middle"
                drawn.append(((*name, which), left + sx, tall - sy, (left + right + sx + ex) / 2, tall - (sy + ey) / 2 - high, right + ex, tall - ey))
        said, taken = y - heads - arcs - .38, 0
        for mark in sorted(row.marks, key=lambda x: (x.start, x.kind == "wedge")):
            end = mark.end or mark.start
            if end[0] < bars[0] or mark.start[0] > bars[-1]:
                continue
            x = _where(song, *mark.start) if mark.start[0] >= bars[0] else songs[bars[0]].left + .3
            if mark.kind == "wedge":
                right = _where(song, *end) - .2 if end[0] <= bars[-1] else songs[bars[-1]].right - .2
                x = max(x, taken)
                if right - x > .5:
                    small, big = (0, .2) if mark.text == "crescendo" else (.2, 0)
                    for way in -1, 1:
                        sheet.line(x, said - .2 + way * small, right, said - .2 + way * big, .045)
                    taken = right + .2
            else:
                x = max(x - HALF, taken)
                if mark.kind == "dynamics" and set(mark.text) <= set(LOUD):
                    taken = x + sheet.glyph("".join(LOUD[c] for c in mark.text), x, said, 1.25, "start") + .25
                else:
                    taken = x + sheet.text(mark.text, x, said, .7, "start", italic=not CHINESE.search(mark.text)) + .25
        for k, verse in enumerate(own):
            line, sung = y + deep + .3 + 1 * (k + .72), [sign for sign in signs if verse in sign.words]
            if len(system.verses) > 1:
                begins = [sung[0].x - sheet.pen.width(sung[0].words[verse][0], WORDS) / 2 - sheet.pen.width(verse + ".", .6) - .12] if sung else []
                sheet.text(verse + ".", min([edge + .05, *begins]), line, .6, "start")      # 不贴着第一个字
            for sign, after in zip(sung, sung[1:] + [None]):
                text, more = sign.words[verse]
                sheet.text(text, sign.x, line, WORDS)
                if more:
                    a = sign.x + sheet.pen.width(text, WORDS) / 2
                    b = after.x - sheet.pen.width(after.words[verse][0], WORDS) / 2 if after else songs[bars[-1]].right
                    for n in range(count := max(1, int((b - a) / 3))):
                        middle = a + (b - a) * (n + .5) / count
                        sheet.line(middle - .1, line - .22, middle + .1, line - .22, .05)
    sheet.ink = plain
    return drawn


@dataclass
class Box:
    """一行谱在纸上的位置（七十二分之一英寸）。"""
    top: float
    bottom: float
    right: float


@dataclass
class Page:
    """排好的一页。spots 和 systems 的用法同 engraving.Page，播放线按它走。"""
    width: float
    height: float
    em: float                                # 一个字多高
    picture: object = None
    systems: list = field(default_factory=list)
    spots: dict = field(default_factory=dict)            # 音符的编号 -> (x, y, 第几行)
    beats: list = field(default_factory=list)            # 每个写着东西的位置，休止符和延长的横线也算：[(第几小节, 第几拍, x, 第几行)]
    curves: list = field(default_factory=list)           # 弧线：[((tie 或 slur, 开头的音, 结尾的音, 哪一段), 左 x, y, 中间 x, y, 右 x, y)]


def path(pages, score):
    """播放线走的路。没有人唱的小节也照拍子走，不会停在后面第一个音上等。"""
    bars, more = {}, []
    for i, page in enumerate(pages):
        for m, at, x, r in page.beats:
            bars.setdefault(m, []).append((float(at), i, r, x))
    for m, (begin, length, _) in zip(score.order, score.meters):
        more += [(score.seconds(begin + at), i, r, x) for at, i, r, x in bars.get(m, ()) if at < length]
    return playhead.trace(pages, score.times, more)


def of_app(app, ink="#000000", mine=(), paper="#FFFFFF"):
    """正在看的谱子排成简谱：[Page]，没有人声就是空的。mine 是自己唱第几个声部，别的声部印得淡。"""
    parts = sorted({p for row in app.rows if not row.line.piano for p in app._parts_of(row)})
    if not parts:
        return []
    faces = {place: heading.font_of(place, app.fonts) for place in ("title", "people")}
    song = read(app.document, parts)
    song.shares = app._shares
    return pages(song, app.document.root, app.paper, app.fonts, faces, app.spacing.air, ink, blend(ink, paper, .6), mine, app.document.number_size)


SIZES = 1, .94, .88, .82                     # 自动排版时试哪几种大小


def _plan(song, pen, width, height, edge, start):
    """用这个字号排，每一页放得下哪几行：(笔, 左边, 一行多宽, 所有的行, [([第几行], 下面空着多高, 是不是最后一页)])。"""
    em = pen.em
    indent = max([pen.width(row.name, .8) for row in song.rows] + [0]) + .65 if len(song.rows) > 1 else 0
    left, room = edge / em + indent, (width - 2 * edge) / em - indent
    for m in range(len(song.bars)):
        _measure(song, m, pen)
    systems, bottom, y = [_system(song, bars) for bars in _lines(song, room)], (height - MARGIN) / em, max(start, MARGIN) / em + 1.9
    sheets, held = [], []
    for k, system in enumerate(systems):
        if held and (y + system.high > bottom or system.page):
            sheets.append((held, bottom - y + .75, system.page))
            held, y = [], MARGIN / em
        held.append(k)
        y += system.high + .75
    return pen, left, room, systems, sheets + [(held, bottom - y + .75, True)]


def _cost(plan, size):
    """这样排好不好，越小越好：页数少、每一页都排满，字又不太小。"""
    pen, _, _, _, sheets = plan
    whole = [blank * pen.em / 700 for _, blank, last in sheets if not last]
    return len(sheets) - min(sheets[-1][1] * pen.em / 700, 1) * .5 + 2 * sum(b * b for b in whole) / max(len(whole), 1) * 4 + (1 - size) * 4


def _apart(blank, count, last):
    """一页下面空着的，匀到行和行之间，不要全挤在上面。最后一页（或者后面是自己换的页）不拉开。"""
    return 0 if last or count < 2 else min(blank / (count - 1), 2.6)


def pages(song, root, paper, fonts, faces, air=(1, 1), ink="#000000", pale="#999999", mine=(), kept=None):
    """排成一页一页：[Page]，大小是 paper.points。faces 是标题和作者的字体，air 是 (页边距, 标题上下的距离)。

    kept 是上次自动挑好的大小 {(纸, 几小节, ……): 大小}：改音符的时候照旧用它，谱子不会忽大忽小，也不用重新试。"""
    width, height = paper.points
    edge = EDGE * air[0]
    unit = paper.mm[0] * 4.9 * 100 / paper.size                 # 标题按五线谱那一页的单位排
    heads = heading.lines(root, air, unit * height / width)
    spots = heading.spots(heads, unit, air[0], lambda words, size: _lay(_split(words, size, faces["people"], False), faces["people"])[1])
    start = max((line.y + line.size for line in heads), default=0) * width / unit
    sizes = SIZES if getattr(paper, "auto", False) and len(song.bars) < 400 else (1,)
    same = paper, air, len(song.bars), len(song.rows)
    if kept and same in kept:
        sizes = kept[same],
    plans = [_plan(song, Pen(fonts, EM * paper.size / 100 * k), width, height, edge, start) for k in sizes]
    k = min(range(len(sizes)), key=lambda k: _cost(plans[k], sizes[k]))
    if kept is not None:
        kept.clear()
        kept[same] = sizes[k]
    pen, left, room, systems, sheets = plans[k] if k == len(sizes) - 1 else _plan(song, Pen(fonts, EM * paper.size / 100 * sizes[k]), width, height, edge, start)
    em = pen.em
    y = max(start, MARGIN) / em + 1.9
    apart = {first: _apart(blank, len(held), last) for held, blank, last in sheets for first in held[:1]}       # 每一页从第几行开始：行和行之间再松开多少
    found, first, recorder, sheet = [], True, None, None

    def begin():
        nonlocal recorder, sheet
        recorder = skia.PictureRecorder()
        sheet = Sheet(recorder.beginRecording(skia.Rect.MakeWH(width, height)), pen, ink)
        found.append(Page(width, height, em))

    def finish():
        n = len(found)
        if n > 1:                            # 和五线谱一样：双数页写在左上角，单数页写在右上角，第一页不写
            sheet.text(str(n), (EDGE if n % 2 == 0 else width - EDGE) / em, 28 / em, .8, "start" if n % 2 == 0 else "end")
        found[-1].picture = recorder.finishRecordingAsPicture()
    begin()
    for x, middle, high, anchor, words, bold, place in spots:
        laid, wide = _lay(_split(words, high * width / unit, faces[place], bold), faces[place])
        _draw_words(sheet.canvas, sheet.paint(), x * width / unit - {"middle": wide / 2, "end": wide}.get(anchor, 0), (middle + .34 * high) * width / unit, laid, False)
    before, note, after = song.first.partition("♩")
    x = edge / em + sheet.text(before, edge / em, y - .6, .85, "start")
    if note:
        sheet.glyph("\ue1d5", x + .2, y - .64, .82)
        sheet.text(after, x + .5, y - .6, .85, "start")
    names = {}                               # 第几小节 -> 里面的音符
    for name, sign in song.where.items():
        names.setdefault(sign.bar, []).append(name)
    more = 0
    for k, system in enumerate(systems):
        if k in apart:
            more = apart[k]
            if not first:
                finish()
                begin()
                y = MARGIN / em
        _place(song, system.bars, left, room, k == len(systems) - 1)
        curves = _draw(sheet, song, system, y, left, mine and [skia.Color(*_rgb(ink if row.part in mine else pale)) for row in song.rows])
        page = found[-1]
        page.curves += [(name, *(v * em for v in where)) for name, *where in curves]
        for m in system.bars:
            places = {Fraction(0): _where(song, m, Fraction(0)), **{sign.at: sign.x for row in song.rows for sign in row.signs[m]}}
            page.beats += [(m, at, x * em, len(page.systems)) for at, x in sorted(places.items())]
            page.spots.update((name, (song.where[name].x * em, y * em, len(page.systems))) for name in names.get(m, ()))
        page.systems.append(Box((y + system.top) * em, (y + system.high) * em, (left + room) * em))
        y += system.high + .75 + more
        first = False
    finish()
    return found


# ---------- 存 ----------
def save(path, drawn, title=""):
    """按文件名存成 PDF 或者图片；图片一页一张。返回存了哪几个文件。"""
    path = Path(path)
    if path.suffix.lower() != ".png":
        stream = skia.DynamicMemoryWStream()
        document = skia.PDF.MakeDocument(stream, skia.PDF.Metadata(dict(Title=title, Creator="Choir Singer")))
        for page in drawn:
            document.beginPage(page.width, page.height).drawPicture(page.picture)
            document.endPage()
        document.close()
        path.write_bytes(bytes(stream.detachAsData()))
        return [path]
    names = [path if len(drawn) == 1 else path.with_name(f"{path.stem}-{k + 1}.png") for k in range(len(drawn))]
    for name, page in zip(names, drawn):
        name.write_bytes(bytes(picture_of(page).encodeToData()))
    return names


def picture_of(page, scale=200 / 72):
    """一页画成图片，每英寸 200 点。"""
    surface = skia.Surface(round(page.width * scale), round(page.height * scale))
    canvas = surface.getCanvas()
    canvas.clear(skia.ColorWHITE)
    canvas.scale(scale, scale)
    canvas.drawPicture(page.picture)
    return surface.makeImageSnapshot()
