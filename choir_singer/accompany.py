"""自动写简易钢琴伴奏：照和弦在空着的钢琴谱上写，旋律不动，写了东西的小节不动。"""
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction

import customtkinter as ctk

from . import chords, settings
from .document import EditError
from .harmonize import SHAPES, _class, _pitch, _written, choose_chords, forget, harmony, tones, tunes
from .i18n import Text, t
from .marks import _timed, place
from .parts import arrange
from .popup import Dialog
from .reduce import Beat, _full, _write
from .score import PIANO
from .theme import SOFT

STYLES = ("ballad", "broken", "block")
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


def _low(chord, before):
    """左手的低音，离前一个近一点。"""
    root = _class(chord[2] or chord[0])
    return min((m for m in range(35, 49) if m % 12 == root), key=lambda m: (abs(m - (before or 41)) + .3 * abs(m - 41), m))


def _above(chord, low):
    """低音上面的五音；没有五音就用八度。"""
    inside = {_class(x) for x in tones(*chord[:2])}
    return next((low + up for up in (7, 8, 6, 9, 5) if (low + up) % 12 in inside), low + 12)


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


def _play(style, long, compound, low, fifth, grip, rest, end):
    """一段的弹法：(左手, 右手)，每个音是 (从哪里, 多长, [音高])。"""
    high, pool = low + 12, [*grip, grip[0] + 12]
    unit = BEAT if compound else Fraction(1)
    if end or long % unit or long < unit:    # 最后一小节，或者长短很特别：一起按下去，留住
        return [(Fraction(0), long, [low, high])], [(Fraction(0), long, grip)]
    count = int(long / unit)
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


def piano(document):
    """写在哪个钢琴声部：有空小节的那一个。都没有钢琴是 None。"""
    found = [p for p in range(len(document.parts)) if document.staves(p) == 2 and PIANO.search(document.title(p)) and document.title(p) not in (t("钢琴缩谱"), "钢琴缩谱", "Piano reduction")]
    if not found:
        return None
    return max(found, key=lambda p: sum(_empty(x) for x in document.parts[p].findall("measure")))


def _empty(measure):
    return all(n.find("rest") is not None for n in measure.findall("note"))


def write(document, style="ballad", show=True, again=False):
    """在钢琴的空小节里写伴奏。show 是把猜的和弦也写在谱子上；again 是不要谱子上的和弦，重新猜。返回 (写了哪些音, 和弦是不是猜的)。"""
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
    document._cells(p, 0, Fraction(1, math.lcm(*(int(x.text) for part in document.parts for x in part.iter("divisions")), 4)))
    low, grip, made = None, None, []
    for m in sorted(pieces):
        beats, kind = document.meter(0, m)
        compound = kind == 8 and beats % 3 == 0
        hands, final = ([], []), pieces[m][-1].end
        for piece in pieces[m]:
            low, grip = _low(piece.chord, low), _grip(piece.chord, grip)
            for start, long in _split(piece.start, piece.end - piece.start, compound):
                played = _play(style, long, compound, low, _above(piece.chord, low), grip, piece.rest, m == max(pieces) and start + long == final)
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
    names = [n.get("id") for m in made for n in document.measure(p, m).findall("note") if n.find("pitch") is not None]
    return names, guessed


def _bar(document, p, m, hands):
    measure, unit, key = document.measure(p, m), document.divisions(p, m), document.key(p, m)
    length = int(document._long(p, m) * unit)
    kept = [(beat, x) for bar, beat, _, x in _timed(document, p) if bar == m]           # 本来就有的踏板线、力度，还在原来的拍子上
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
            start, long = int(start * unit), int(long * unit)
            if start > now:
                beats.append(Beat(now, start - now, {}, ET.Element("note")))
            beats.append(Beat(start, long, {x: (_pitch(x, chord, key), False, False) for x in midis}, ET.Element("note")))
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
    app._menu(page, [t("流行抒情（左手长音，右手一拍一下）"), t("分解和弦（右手一个一个音弹）"), t("柱式和弦（一起按下去）")], pick[0], 290,
              lambda i: pick.__setitem__(0, i)).grid(row=0, column=1, sticky="w")
    again = choose_chords(app, page, 1)
    app._label(page, t("写在钢琴谱空着的小节里，别的都不动。这是一份简单的草稿，不满意按 Ctrl+Z 撤回。"),
               12, color=SOFT, wraplength=390, justify="left").grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=3, column=0, columnspan=2, sticky="e", pady=(14, 0))

    def go():
        settings.put("accompany", STYLES[pick[0]])
        chosen.append((STYLES[pick[0]], True, bool(again[0])))
        box.destroy()
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="left", padx=(0, 10))
    app._button(buttons, t("写出来"), go, main=True, width=110).pack(side="left")
    box.bind("<Return>", lambda e: go())
    box.bind("<Escape>", lambda e: box.destroy())
    box.grab_set()
    app.wait_window(box)
    return chosen[0] if chosen else None
