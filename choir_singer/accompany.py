"""自动写简易钢琴伴奏：照和弦在空着的钢琴谱上写，旋律不动，写了东西的小节不动。"""
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction

import customtkinter as ctk

from . import chords, settings, textures
from .document import EditError, midi_of, put
from .harmonize import SHAPES, _class, _pitch, _spell, _tonic, _written, choose_chords, forget, harmony, singers, tones, tunes
from .i18n import Text, t
from .marks import _inside, _write_dynamic, _write_line, marks, place, rehearsals
from .parts import arrange
from .popup import Dialog
from .reduce import Beat, _full, _write
from .score import PIANO
from .theme import ACCENT, EDGE, INK, PRESSED, SOFT

STYLES = ("varied", "ballad", "flow", "sway", "pop", "waltz", "hymn", "air", "broken", "block")
CALM_TO_STRONG = (("air", "held"), ("flow", "broken"), ("ballad", "sway"), ("pop", "push"), ("full", "hymn"))       # “一段一段变化”用的弹法，从安静到有力；同样有力的第二段换一种
LOUD = ("p", "p", "mp", "mf", "f")
HALF, BEAT = Fraction(1, 2), Fraction(3, 2)
RIGHT = 55, 77                               # 右手最低到最高


@dataclass
class Piece:
    """用同一个和弦的一段，在一小节里面，单位是四分音符。"""
    start: Fraction
    end: Fraction
    chord: tuple
    rest: bool                               # 这一段旋律停着，或者拖着长音：伴奏可以多动一点


def _pieces(document, sounds, begins):
    """每一小节弹哪几段：{第几小节: [Piece]}。从旋律进来或者第一个和弦开始，到最后唱的那一小节。"""
    spans, found = harmony(document, sounds, begins), {}
    first = sounds and min(x.at for x in sounds)
    given = [begins[x.bar] + x.start for x in spans if x.given]
    last = max([x.bar for x in sounds] + [bar for bar, _ in _written(document)], default=-1)
    for span in spans:
        begin, long = begins[span.bar], begins[span.bar + 1] - begins[span.bar]
        beats, kind = document.meter(0, span.bar)
        if span.bar > last or not span.bar and long < Fraction(4 * beats, kind):          # 弱起不弹
            continue
        start = span.start
        if not given or begin + start < min(given):
            step = BEAT if kind == 8 and beats % 3 == 0 else 1
            start = max(start, (first - begin) // step * step)                             # 前奏没写和弦就空着
        if start >= span.end:
            continue
        inside = [x for x in sounds if x.at < begin + span.end and x.end > begin + start]
        still = not any(begin + start < x.at for x in inside)
        pieces = found.setdefault(span.bar, [])
        if pieces and pieces[-1].chord == span.chord and pieces[-1].end == start:
            pieces[-1].end, pieces[-1].rest = span.end, pieces[-1].rest and still
        else:
            pieces.append(Piece(start, span.end, span.chord, still))
    return found


def _name(chord):
    return chord[0][0] + {1: "#", -1: "b"}.get(chord[0][1], "") + chord[1]


def _low(chord, before):
    """左手的低音，离前一个近一点。"""
    root = _class(chord[2] or chord[0])
    return min((m for m in range(35, 49) if m % 12 == root), key=lambda m: (abs(m - (before or 41)) + .3 * abs(m - 41), m))


def _above(chord, low):
    """低音上面的五音；没有五音就用八度。"""
    inside = {_class(x) for x in tones(*chord[:2])}
    return next((low + up for up in (7, 8, 6, 9, 5) if (low + up) % 12 in inside), low + 12)


def _third(chord, low):
    """低音上面的三音，低音走路的时候经过它。"""
    inside = {_class(x) for x in tones(*chord[:2])}
    return next((low + up for up in (4, 3, 5, 2) if (low + up) % 12 in inside), low)


def _grip(chord, before):
    """右手怎么抓这个和弦：三个音，离前一个最近。四个音的和弦，根音交给左手。"""
    names = [_class(x) for x in tones(*chord[:2])]
    names = names[1:] if len(SHAPES[chord[1]]) > 3 and chord[2] is None else names
    ways = []
    for lowest in range(RIGHT[0], RIGHT[1] - 3):
        if lowest % 12 in names:
            grip = [m for m in range(lowest, lowest + 12) if m % 12 in names]
            if grip[-1] <= RIGHT[1]:
                ways.append(grip)
    middle = lambda grip: sum(grip) / len(grip)
    return min(ways, key=lambda grip: .4 * abs(middle(grip) - 65) + (sum(min(abs(a - b) for b in before) for a in grip) if before else 0))


def _split(start, long, round_):
    """太长的一段切成好弹的几段。"""
    whole = 3 if round_ else 4
    while long > whole:
        piece = 3 if long in (5, 6, 9) else whole
        yield start, Fraction(piece)
        start, long = start + piece, long - piece
    yield start, long


def _play(style, long, compound, low, fifth, third, grip, rest, end, turn):
    """一段的弹法：(左手, 右手)，每个音是 (从哪里, 多长, [音高])。turn 是第几小节。"""
    high, pool = low + 12, [*grip, grip[0] + 12]
    unit = BEAT if compound else Fraction(1)
    if end or long % unit or long < unit:    # 最后一小节，或者长短很特别：一起按下去，留住
        return [(Fraction(0), long, [low, high])], [(Fraction(0), long, grip)]
    count = int(long / unit)
    played = textures.play(style, long, compound, low, fifth, third, grip, rest, turn)
    if played:
        return played
    if style == "held":                      # 整个和弦留着；旋律停下来时，最后一拍动两下
        if rest and not compound and long >= 3:
            return [(Fraction(0), long, [low, fifth])], [(Fraction(0), long - 1, grip), (long - 1, HALF, [grip[1]]), (long - HALF, HALF, [pool[-1]])]
        return [(Fraction(0), long, [low, fifth])], [(Fraction(0), long, grip)]
    if style == "push" and long in (2, 4) and not compound:                  # 三、三、二：重音往前赶
        if long == 2:
            return [(Fraction(0), BEAT, [low]), (BEAT, HALF, [high])], [(Fraction(0), BEAT, grip), (BEAT, HALF, grip)]
        return ([(Fraction(0), BEAT, [low]), (BEAT, BEAT, [fifth]), (Fraction(3), Fraction(1), [high])],
                [(Fraction(0), BEAT, grip), (BEAT, BEAT, grip), (Fraction(3), Fraction(1), pool[1:])])
    if style == "full":                      # 左手八度，右手四个音，一拍一下
        pool = [grip[0], *grip[-2:], grip[0] + 12]
        if compound:
            return [(k * unit, unit, [low, high]) for k in range(count)], [x for k in range(count) for x in ((k * unit, Fraction(1), pool), (k * unit + 1, HALF, grip[1:]))]
        left = [(Fraction(0), long, [low, high])] if long < 4 else [(Fraction(0), BEAT, [low, high]), (BEAT, HALF, [fifth]), (Fraction(2), Fraction(2), [low, high])]
        right = [(Fraction(k), Fraction(1), pool) for k in range(count)]
        if turn % 2 and long >= 2:           # 后一小节的最后一拍往下一小节带
            right[-1:] = [(long - 1, HALF, pool[1:]), (long - HALF, HALF, [pool[0], pool[2]])]
        return left, right
    if style == "block":
        left = [(Fraction(0), long, [low])]
        if compound:
            return left, [(k * unit, unit, grip) for k in range(count)]
        if long == 4:
            return [(Fraction(0), Fraction(2), [low]), (Fraction(2), Fraction(2), [fifth])], [(Fraction(k), Fraction(2), grip) for k in (0, 2)]
        if long == 3:                        # 嘣嚓嚓
            return left, [(Fraction(0), Fraction(1), []), (Fraction(1), Fraction(1), grip), (Fraction(2), Fraction(1), grip)]
        return left, [(Fraction(0), long, grip)]
    if style == "broken":
        many = int(long / HALF)
        turn = [0, 1, 2] * (many // 3) if compound and long == BEAT else {8: [0, 1, 2, 3, 2, 1, 2, 1], 6: [0, 1, 2, 3, 2, 1], 4: [0, 1, 2, 1], 2: [0, 2]}[many]
        left = [(Fraction(0), Fraction(2), [low]), (Fraction(2), Fraction(2), [fifth])] if long == 4 else [(Fraction(0), long, [low])]
        return left, [(k * HALF, HALF, [pool[i]]) for k, i in enumerate(turn)]
    # 流行抒情：左手根音拖着走，右手一拍一个和弦，旋律停下来的时候接一小串分解和弦
    if compound:
        left = [x for k in range(count) for x in ((k * unit, Fraction(1), [low]), (k * unit + 1, HALF, [high if k % 2 else fifth]))]
        right = [(k * unit, unit, grip) for k in range(count)]
        if rest:
            right[-1:] = [((count - 1) * unit + k * HALF, HALF, [pool[k + 1]]) for k in range(3)]
        return left, right
    left = {4: [(Fraction(0), BEAT, [low]), (BEAT, HALF, [fifth]), (Fraction(2), Fraction(2), [high])],
            3: [(Fraction(0), Fraction(2), [low]), (Fraction(2), Fraction(1), [fifth])],
            2: [(Fraction(0), BEAT, [low]), (BEAT, HALF, [fifth])], 1: [(Fraction(0), Fraction(1), [low])]}[int(long)]
    right = [(Fraction(k), Fraction(1), grip if k % 2 == 0 else grip[1:]) for k in range(count)]
    if rest and long >= 2:
        fill = [grip[0], grip[1], grip[2], pool[3]]
        right[-2:] = [(long - 2 + k * HALF, HALF, [m]) for k, m in enumerate(fill)]
    return left, right


def sections(document, first, last):
    """从第 first 到 last 小节分成几段：排练记号、换调号、双小节线的地方断开；都没有写就八小节一段。返回每一段的 (开头, 结尾后面)。"""
    part, starts = document.parts[0].findall("measure"), {m for (m, _) in rehearsals(document)}
    for m in range(first + 1, min(last + 1, len(part))):
        changed = part[m].find("attributes/key") is not None and document.key(0, m) != document.key(0, m - 1)
        double = part[m - 1].findtext("barline/bar-style") in ("light-light", "heavy-light", "light-heavy")
        if changed or double:
            starts.add(m)
    ends, found = [first, *sorted(m for m in starts if first < m <= last), last + 1], []
    for a, b in zip(ends, ends[1:]):
        many = max(round((b - a) / 8), 1) if b - a > 12 else 1
        found += [(a + (b - a) * k // many, a + (b - a) * (k + 1) // many) for k in range(many)]
    kept = found[:1]
    for a, b in found[1:]:                   # 一两个小节不算一段
        if b - a < 3 or kept[-1][1] - kept[-1][0] < 3:
            kept[-1] = kept[-1][0], b
        else:
            kept.append((a, b))
    return kept


SOFT_TO_LOUD = {"ppp": 0, "pp": .05, "p": .2, "mp": .4, "mf": .6, "f": .85, "ff": 1, "fff": 1, "sf": .85, "sfz": .85}


def _intro(document, sounds, begins, first):
    """旋律进来以前空着两到八小节：配一个前奏，最后停在属和弦上，把歌引出来。返回 {第几小节: [Piece]}。"""
    if not 2 <= first <= 8 or not sounds:
        return {}
    tonic, minor = _tonic(document, first, sounds[-1].midi)
    ways = {"I": (0, 0, "m" if minor else ""), "VI": (8, 5, "") if minor else (9, 5, "m"), "IV": (5, 3, "m" if minor else ""), "V": (7, 4, "")}
    names = ["I", "V"] if first == 2 else ["I", "IV", "V"] if first == 3 else (["I", "VI", "IV", "V"] * 2)[-first:]
    names[0] = "I"
    return {m: [Piece(Fraction(0), begins[m + 1] - begins[m], (_spell(tonic, *ways[name][:2]), ways[name][2], None), True)] for m, name in enumerate(names)}


def _written_loud(document, begins, parts):
    """人声谱上写的强弱，每一段平均是多少，0 到 1；没写强弱是 None。"""
    end, found = begins[-1], [[] for _ in parts]
    for _, p in singers(document):
        own = [(begins[x.start[0]] + x.start[1], SOFT_TO_LOUD[x.text]) for x in marks(document, p) if x.kind == "dynamics" and x.text in SOFT_TO_LOUD]
        for (at, loud), (until, _) in zip(own, own[1:] + [(end, 0)]):
            for (a, b), values in zip(parts, found):
                long = min(until, begins[b]) - max(at, begins[a])
                if long > 0:
                    values.append((float(long), loud))
    return [sum(a * b for a, b in values) / sum(a for a, _ in values) if values else None for values in found]


def _levels(document, sounds, begins, parts):
    """每一段该多有力，0 到 4：听谱上人声的强弱，唱的人越多、旋律越高也越有力；挨着的两段总不一样。"""
    amount, height = [], []
    for a, b in parts:
        inside = [x for x in sounds if begins[a] <= x.at < begins[b]]
        amount.append(float(sum(x.end - x.at for x in inside) / (begins[b] - begins[a])))
        top = sorted((x.midi for x in inside), reverse=True)
        height.append(sum(top[:len(top) // 4 + 1]) / (len(top) // 4 + 1) if top else 0)
    sung = [x for x in height if x]

    def share(value, among, least):          # 差得不多的几段，不要硬拉成一个最响一个最轻
        return .5 + (value - (min(among) + max(among)) / 2) / max(max(among) - min(among), least) if among else .5
    raw, levels = [], []
    for many, high, loud in zip(amount, height, _written_loud(document, begins, parts)):
        level = .5 * share(many, amount, .5) + .5 * share(high, sung, 7)
        raw.append(level if loud is None else .3 * level + .7 * loud)
    for value, high in zip(raw, height):     # 拉开一点：最安静和最有力的地方要听得出不同
        level = round(4 * (.5 * value + .5 * share(value, raw, .4))) if high else 0
        if levels and level == levels[-1]:
            level += 1 if level < 4 and len(levels) % 2 or not level else -1
        levels.append(level)
    return levels


def _shape(document, p, parts, levels, made):
    """把每一段的强弱写上，两段之间渐强或者渐弱。那里已经写了强弱就不动。"""
    have = [mark for mark in marks(document, p) if mark.kind in ("dynamics", "wedge")]
    now = None
    for k, ((a, b), level) in enumerate(zip(parts, levels)):
        a = next((m for m in made if a <= m < b), None)
        if a is None or any(a <= mark.start[0] < b for mark in have):
            continue
        if LOUD[level] != now:
            _write_dynamic(document, p, "1", (a, Fraction(0)), LOUD[level])
        now = LOUD[level]
        after = levels[k + 1] if k + 1 < len(levels) else level
        if LOUD[after] != LOUD[level] and b - a >= 3 and b - 1 in made and b in made:
            begin = b - 2 if b - a > 3 and b - 2 in made else b - 1
            _write_line(document, p, "1", "wedge", "crescendo" if after > level else "diminuendo", (begin, Fraction(0)), (b - 1, document._long(p, b - 1)))


def piano(document):
    """写在哪个钢琴声部：有空小节的那一个。都没有钢琴是 None。"""
    found = [p for p in range(len(document.parts)) if document.staves(p) == 2 and PIANO.search(document.title(p)) and document.title(p) not in (t("钢琴缩谱"), "钢琴缩谱", "Piano reduction")]
    if not found:
        return None
    return max(found, key=lambda p: sum(_empty(x) for x in document.parts[p].findall("measure")))


def _empty(measure):
    return all(n.find("rest") is not None for n in measure.findall("note"))


def write(document, style="ballad", show=True, again=False, shaped=True):
    """在钢琴的空小节里写伴奏。show 是把猜的和弦也写在谱子上；again 是不要谱子上的和弦，重新猜；shaped 是每个音的轻重也写好。返回 (写了哪些音, 和弦是不是猜的)。"""
    sounds, begins = tunes(document)
    written = _written(document)
    if not sounds and not written:
        raise EditError(Text("先写好旋律或者和弦，再来写伴奏"))
    guessed = again or not written
    if guessed:
        if not sounds:
            raise EditError(Text("还没有旋律，猜不出和弦"))
        forget(document)
        chords.write_all(document)
    p = piano(document)
    if p is None:
        english = document.title(0).isascii()
        arrange(document, [*range(len(document.parts)), ("Piano" if english else "钢琴", None)])
        p = len(document.parts) - 1
    pieces = _pieces(document, sounds, begins)
    if guessed and not show:
        forget(document)
    measures = document.parts[p].findall("measure")
    wanted = [m for m in pieces if m < len(measures) and _empty(measures[m])]
    if not wanted:
        raise EditError(Text("钢琴每一小节都写了东西，没有空着的地方可以写伴奏"))
    document._cells(p, 0, Fraction(1, math.lcm(*(int(x.text) for part in document.parts for x in part.iter("divisions")), 12 if style in ("sway", "varied") else 4)))
    low, grip, before, made, styles = None, None, None, [], {}
    parts = sections(document, min(pieces), max(pieces))
    levels = _levels(document, sounds, begins, parts)
    if style == "varied":
        intro = _intro(document, sounds, begins, min(pieces))
        if intro and all(_empty(measures[m]) for m in intro):
            if show:
                for m, (piece,) in intro.items():
                    chords.place(document, 0, "1", (m, Fraction(0)), chords.parse(_name(piece.chord)))
            pieces, parts, levels = intro | pieces, [(0, min(pieces)), *parts], [int(levels[0] != 1), *levels]
            wanted = sorted({*wanted, *intro})
        styles, used = {}, {}
        for (a, b), level in zip(parts, levels):
            ways = CALM_TO_STRONG[level]
            styles.update(dict.fromkeys(range(a, b), ways[used.get(level, 0) % len(ways)]))
            used[level] = used.get(level, 0) + 1
    for m in sorted(pieces):
        beats, kind = document.meter(0, m)
        compound = kind == 8 and beats % 3 == 0
        hands, final = ([], []), pieces[m][-1].end
        for piece in pieces[m]:
            low, grip, moved = _low(piece.chord, low), _grip(piece.chord, grip), piece.chord[:2] != before
            before = piece.chord[:2]
            for start, long in _split(piece.start, piece.end - piece.start, compound):
                played = _play(styles.get(m, style), long, compound, low, low if moved and long == 3 and styles.get(m, style) == "waltz" else _above(piece.chord, low), _third(piece.chord, low), grip, piece.rest, m == max(pieces) and start + long == final, m)
                for hand, notes in zip(hands, played):
                    hand += [(start + a, b, tones_, piece.chord) for a, b, tones_ in notes]
        if m in wanted:
            _bar(document, p, m, hands)
            made.append(m)
    document._index()
    for m in made:
        for voice in "15":
            document._beam(p, m, voice)
        document._write_accidentals(p, m)
    if shaped:
        _weigh(document, p, sounds, begins, parts, levels, made)
    if styles:
        _shape(document, p, parts, levels, made)
        document._index()
    names = [n.get("id") for m in made for n in document.measure(p, m).findall("note") if n.find("pitch") is not None]
    return names, guessed


def _weigh(document, p, sounds, begins, parts, levels, made):
    """写好每个音的轻重。"""
    first, last = parts[0][0], parts[-1][1] - 1
    lines, spans, held = textures.phrases(sounds, begins, first, last), [(begins[a], begins[b], level) for (a, b), level in zip(parts, levels)], {}
    for m in made:
        unit = document.divisions(p, m)
        for voice in "15":
            for event in document.events(document.measure(p, m), voice):
                notes = {midi_of(n): n for n in event.notes if n.find("pitch") is not None}
                at = begins[m] + Fraction(event.start, unit)
                moving = any(at - HALF < x.at <= at + HALF for x in sounds)
                for midi, value in textures.strengths(at, moving, list(notes), voice, lines, spans, m == last).items():
                    if any(x.get("type") == "stop" for x in notes[midi].findall("tie")):
                        value = held.get((voice, midi), value)             # 连着的音和前面一样
                    held[voice, midi] = value
                    notes[midi].set("dynamics", f"{value / .9:.2f}")


def _triplet(start, long):
    """三连音照着写的样子：长度是 1/3 或 2/3 拍。"""
    note = ET.Element("note")
    put(note, "type", "eighth" if long < HALF else "quarter")
    change = put(note, "time-modification")
    ET.SubElement(change, "actual-notes").text, ET.SubElement(change, "normal-notes").text = "3", "2"
    for kind, on in (("start", start.denominator == 1), ("stop", (start + long).denominator == 1)):
        if on:
            holder = note.find("notations")
            ET.SubElement(holder if holder is not None else ET.SubElement(note, "notations"), "tuplet", type=kind, bracket="no")
    return note


def _bar(document, p, m, hands):
    measure, unit, key = document.measure(p, m), document.divisions(p, m), document.key(p, m)
    length = int(document._long(p, m) * unit)
    kept = [(beat, x) for beat, _, x in _inside(measure, unit)]           # 本来就有的踏板线、力度，还在原来的拍子上
    for item in [x for x in measure if x.tag in ("note", "backup", "forward", "direction", "harmony")]:
        measure.remove(item)
    ends = [x for x in measure.findall("barline") if x.get("location", "right") == "right"]
    for item in ends:
        measure.remove(item)
    for staff, voice, hand in (("1", "1", hands[1]), ("2", "5", hands[0])):
        if staff == "2":
            ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = str(length)
        beats, now = [], 0
        for start, long, midis, chord in hand:
            shape = _triplet(start, long) if 3 in (start.denominator, long.denominator) else ET.Element("note")
            start, long = int(start * unit), int(long * unit)
            if start > now:
                beats.append(Beat(now, start - now, {}, ET.Element("note")))
            beats.append(Beat(start, long, {x: (_pitch(x, chord, key), False, False) for x in midis}, shape))
            now = start + long
        if now < length:
            beats.append(Beat(now, length - now, {}, ET.Element("note")))
        if any(b.tones for b in beats):
            _write(document, measure, beats, unit, voice, staff, None)
        else:
            _full(measure, length, voice, staff)
    for beat, item in kept:
        place(document, p, item.findtext("staff") or "1", (m, beat), item)
    measure.extend(ends)


def ask(app):
    """选弹法。返回 (弹法, 要不要写和弦, 是不是重新猜和弦)；取消是 None。"""
    chosen = []
    box = Dialog(app)
    box.title(t("自动写钢琴伴奏"))
    box.transient(app)
    box.resizable(False, False)
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=26, pady=20)
    style = settings.get("accompany")
    pick = [STYLES.index(style) if style in STYLES else 0]
    app._label(page, t("弹法"), 14, True).grid(row=0, column=0, sticky="e", padx=(0, 12), pady=7)
    app._menu(page, [t("一段一段变化（安静的地方简单，高潮饱满）"), t("流行抒情（左手长音，右手一拍一下）"), t("流动的大琶音（两只手接着弹）"), t("三连音摇晃（慢歌）"), t("切分节奏（流行，往前赶）"), t("圆舞曲（嘣嚓嚓）"),
                     t("赞美诗（四个声部一起走）"), t("长音留空（停下来时接一句）"), t("分解和弦（右手一个一个音弹）"), t("柱式和弦（一起按下去）")], pick[0], 340,
              lambda i: pick.__setitem__(0, i)).grid(row=0, column=1, sticky="w")
    again = choose_chords(app, page, 1)
    app._label(page, t("写在钢琴谱空着的小节里，别的都不动。这是一份简单的草稿，不满意按 Ctrl+Z 撤回。"),
               12, color=SOFT, wraplength=390, justify="left").grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
    shaped = ctk.BooleanVar(box, settings.get("accompany_shaped") is not False)
    ctk.CTkCheckBox(page, text=t("每个音的轻重也写好（以后改强弱记号，这些音不跟着变）"), variable=shaped, font=app._font(), text_color=INK, border_color=EDGE, fg_color=ACCENT, hover_color=PRESSED,
                    checkbox_width=20, checkbox_height=20, corner_radius=5, border_width=2).grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(14, 0))

    def go():
        settings.put("accompany", STYLES[pick[0]])
        settings.put("accompany_shaped", bool(shaped.get()))
        chosen.append((STYLES[pick[0]], True, bool(again[0]), bool(shaped.get())))
        box.destroy()
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="left", padx=(0, 10))
    app._button(buttons, t("写出来"), go, main=True, width=110).pack(side="left")
    box.bind("<Return>", lambda e: go())
    box.bind("<Escape>", lambda e: box.destroy())
    box.ask()
    return chosen[0] if chosen else None
