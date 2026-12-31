"""换调号和拍号。音高和唱的时间都不变，变的是写法：升降号重新标，小节线重新划。"""
import copy
import math
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction

from .document import SEMITONES, Document, EditError, attribute_place, delay, drop, midi_of, pitch_of, put, staff_of, voice_of
from .i18n import Text

METERS = [(2, 4), (3, 4), (4, 4), (5, 4), (2, 2), (3, 8), (6, 8), (7, 8), (9, 8), (12, 8)]
# 调号里升号（正数）或降号（负数）的个数 -> (大调, 小调)
KEY_NAMES = {0: ("C", "a"), 1: ("G", "e"), 2: ("D", "b"), 3: ("A", "f♯"), 4: ("E", "c♯"), 5: ("B", "g♯"), 6: ("F♯", "d♯"), 7: ("C♯", "a♯"),
        -1: ("F", "d"), -2: ("B♭", "g"), -3: ("E♭", "c"), -4: ("A♭", "f"), -5: ("D♭", "b♭"), -6: ("G♭", "e♭"), -7: ("C♭", "a♭")}


def _write_attributes(measure, items):
    """在小节开头写上调号、拍号之类，换掉同样的旧的。"""
    first = measure.find("attributes")
    if first is None:
        first = ET.Element("attributes")
        measure.insert(0, first)
    new = {(x.tag, x.get("number")) for x in items}
    kept = [x for x in first if (x.tag, x.get("number")) not in new]
    for x in list(first):
        first.remove(x)
    first.extend(sorted(kept + items, key=attribute_place))


def _remove_attribute(measure, tag):
    for a in measure.findall("attributes"):
        for item in a.findall(tag):
            a.remove(item)
        if not len(a):
            measure.remove(a)


def _next_with(document, at, tag):
    """at 之后第一个写了调号（或拍号）的小节；没有就是总小节数。"""
    counts = []
    for part in document.parts:
        measures = part.findall("measure")
        counts.append(next((m for m in range(at + 1, len(measures)) if measures[m].find(f"attributes/{tag}") is not None), len(measures)))
    return min(counts)


# ---------- 调号 ----------
def fifths_at(document, p, m):
    found = document._attribute(p, m, "key") if m >= 0 else None
    return int(found.findtext("fifths") or 0) if found is not None else 0


def _only_until(document, at, last, tag, change):
    """只改第 at 到 last 小节：先在 last 后面写上那里原来的记号，去掉中间的，再改。"""
    after = last + 1
    if after < len(document.parts[0].findall("measure")):
        for p in range(len(document.parts)):
            measure, now = document.measure(p, after), document._attribute(p, after, tag)
            if measure is not None and now is not None and measure.find(f"attributes/{tag}") is None:
                _write_attributes(measure, [copy.deepcopy(now)])
    for part in document.parts:
        for measure in part.findall("measure")[at + 1:after]:
            _remove_attribute(measure, tag)
    ends = [document.measure(p, after) for p in range(len(document.parts))]
    chosen = change()
    for p, (part, measure) in enumerate(zip(document.parts, ends)):          # 和后面一样的话，那里就不用再写一次
        if measure is not None:
            m = part.findall("measure").index(measure)
            same = fifths_at if tag == "key" else Document.meter
            if same(document, p, m) == same(document, p, m - 1):
                _remove_attribute(measure, tag)
    return chosen


def signs(document, tag):
    """谱子里写了哪些调号（key）或拍号（time）：[(第几小节, 是什么)]。"""
    p = next((p for p in range(len(document.parts)) if document._attribute(p, 0, "transpose") is None), 0)
    found = []
    for m, measure in enumerate(document.parts[p].findall("measure")):
        if not m or measure.find(f"attributes/{tag}") is not None:
            now = fifths_at(document, p, m) if tag == "key" else document.meter(p, m)
            if not found or found[-1][1] != now:
                found.append((m, now))
    return found


def set_key(document, name, fifths, last=None):
    """从选中的小节开始换调号，到第 last 小节为止；没说就到下一个调号为止。"""
    _, at = document.place[name]
    if last is not None:
        return _only_until(document, at, last, "key", lambda: set_key(document, name, fifths))
    stop = _next_with(document, at, "key")
    concert = next((p for p in range(len(document.parts)) if document._attribute(p, at, "transpose") is None), 0)
    change = fifths - fifths_at(document, concert, at)
    for p, part in enumerate(document.parts):
        measure = document.measure(p, at)
        if measure is None:
            continue
        # 移调乐器的调号和别人不一样，跟着一起变
        new = fifths_at(document, p, at) + change
        new += -12 if new > 7 else 12 if new < -7 else 0          # 用户自己选的七个升号照写
        _remove_attribute(measure, "key")
        if not at or fifths_at(document, p, at) != new:
            key = ET.Element("key")
            ET.SubElement(key, "fifths").text = str(new)
            _write_attributes(measure, [key])
        for m in range(at, min(stop, len(part.findall("measure")))):
            document._write_accidentals(p, m)
    return [name]


# ---------- 拍号 ----------
# ---------- 整首移调 ----------
FIFTHS = "FCGDAEB"                           # 五度圈上的顺序，每往右一个多一个升号


def shift(document, semitones):
    """整首升高（降低是负数）几个半音，调号要多几个升号（负数是降号）。同一个高度有两种写法，选升降号少的。"""
    keys = [fifths_at(document, p, m) for p in range(len(document.parts))
            if document._attribute(p, 0, "transpose") is None for m, _ in signs(document, "key")] or [0]
    more = 7 * semitones % 12
    return min((more, more - 12), key=lambda d: (max(abs(plain(k + d)) for k in keys), sum(abs(plain(k + d)) for k in keys), abs(d)))


def plain(fifths):
    """同样的调有两种写法的，用升降号少的：七个升号写成五个降号。"""
    return fifths - 12 if fifths > 6 else fifths + 12 if fifths < -6 else fifths


def _turn(step, alter, more):
    """音名在五度圈上挪 more 格。"""
    place = FIFTHS.index(step) + 7 * alter + more
    place += -12 if place > 20 else 12 if place < -14 else 0           # 三重升降号没人认得，换一种写法
    return FIFTHS[place % 7], place // 7


def transpose(document, semitones):
    """整首移高或移低，调号一起换。每个音在调里的位置不变。"""
    more = shift(document, semitones)
    for p, part in enumerate(document.parts):
        fifths = 0
        for m, measure in enumerate(part.findall("measure")):
            local = more
            for item in measure.findall("attributes/key/fifths"):
                fifths = int(item.text or 0)
                item.text = str(plain(fifths + more))
            local = plain(fifths + more) - fifths
            for note in measure.findall("note"):
                if note.find("pitch") is not None:
                    midi = midi_of(note) + semitones
                    step, alter = _turn(*pitch_of(note)[:2], local)
                    document._set_pitch(note, step, alter, (midi - SEMITONES[step] - alter) // 12 - 1)
            for chord in measure.iter("harmony"):
                for kind in ("root", "bass"):
                    for box in chord.findall(kind):
                        step, alter = _turn(box.findtext(f"{kind}-step"), round(float(box.findtext(f"{kind}-alter") or 0)), local)
                        box.find(f"{kind}-step").text = step
                        for old in box.findall(f"{kind}-alter"):
                            box.remove(old)
                        if alter:
                            ET.SubElement(box, f"{kind}-alter").text = str(alter)
        if part.find("measure/attributes/key") is None:      # 没写调号就是 C 大调
            key = ET.Element("key")
            ET.SubElement(key, "fifths").text = str(plain(more))
            _write_attributes(part.find("measure"), [key])
    document._index()
    for p, part in enumerate(document.parts):
        for m in range(len(part.findall("measure"))):
            document._write_accidentals(p, m)
    return [next(iter(document.notes))]


@dataclass
class Sound:
    """一个音或和弦，时间从重新划小节的地方算起。"""
    start: int
    length: int
    notes: list
    graces: list = field(default_factory=list)           # 前面的装饰音
    rewrite: bool = False                                # 长短变了，要重写时值

    @property
    def end(self):
        return self.start + self.length

    @property
    def tuplet(self):
        return any(n.find("time-modification") is not None for n in self.notes)


def _length(document, m):
    """第 m 小节有几拍，取最长的声部。"""
    longest = Fraction(0)
    for p in range(len(document.parts)):
        now, measure = 0, document.measure(p, m)
        for el in measure if measure is not None else ():
            if el.tag in ("backup", "forward"):
                now += int(el.findtext("duration")) * (1 if el.tag == "forward" else -1)
            elif el.tag == "note" and el.find("chord") is None:
                now += int(el.findtext("duration") or 0)
            longest = max(longest, Fraction(now, document.divisions(p, m)))
    return longest


def set_time(document, name, beats, kind, last=None):
    """从选中的小节开始换拍号，到第 last 小节为止；没说就到下一个拍号为止。这一段的小节线全部重新划。"""
    chosen, at = document.place[name]
    if last is not None:
        return _only_until(document, at, last, "time", lambda: set_time(document, name, beats, kind))
    stop = _next_with(document, at, "time")
    if document.meter(chosen, at) == (beats, kind) and all(
            _length(document, m) == Fraction(4 * beats, kind) for m in range(at + 1, stop)):
        return [name]
    lengths = [_length(document, m) for m in range(at, stop)]
    size, old = Fraction(4 * beats, kind), Fraction(4 * document.meter(chosen, at)[0], document.meter(chosen, at)[1])
    begin = at
    if not at and stop > 1 and lengths[0] < old and lengths[0] <= size:
        begin, lengths = 1, lengths[1:]      # 开头的弱起小节保持原样
    for part in document.parts:
        if any(b.find("repeat") is not None or b.find("ending") is not None
               for measure in part.findall("measure")[begin:stop] for b in measure.findall("barline")):
            raise EditError(Text("这一段有反复记号，暂时不能换拍号"))
    count = math.ceil(sum(lengths) / size)
    for p, part in enumerate(document.parts):
        _rebar(document, p, part, begin, stop, lengths, size, count)
        time = ET.Element("time")
        ET.SubElement(time, "beats").text, ET.SubElement(time, "beat-type").text = str(beats), str(kind)
        first = document.measure(p, at)
        _remove_attribute(first, "time")
        _write_attributes(first, [time])
    document._renumber()
    document._index()
    for p in range(len(document.parts)):
        for m in range(begin, begin + count):
            for voice in {voice_of(n) for n in document.measure(p, m).findall("note")}:
                document._beam(p, m, voice)
            document._write_accidentals(p, m)
        _loosen(document, p, begin + count)
    return [name if name in document.notes else document.measure(chosen, at).find("note").get("id")]


def _loosen(document, p, m):
    """第 m 小节开头的音，前面要是补了休止符，就不再和原来的音连着延音线。"""
    if not m or document.measure(p, m) is None:
        return
    for voice in {voice_of(n) for n in document.measure(p, m).findall("note")}:
        before, after = document.events(document.measure(p, m - 1), voice), document.events(document.measure(p, m), voice)
        held = {pitch_of(n) for n in before[-1].notes if _tied(n, "start")} if before else set()
        for note in after[0].notes if after else ():
            if _tied(note, "stop") and pitch_of(note) not in held:
                document._tie(note, "stop", False)
                beside = document.around(note.get("id"), -1)
                while beside and document.notes[beside].find("rest") is not None:      # 休止符前面那个音的那一头也去掉
                    beside = document.around(beside, -1)
                for other in document.event(beside)[3].notes if beside else ():
                    if _tied(other, "start") and pitch_of(other) == pitch_of(note):
                        document._tie(other, "start", False)


def _rebar(document, p, part, begin, stop, lengths, size, count, move=None, whole=True):
    """move：只有一个小节，它变长或变短，里面的音往后挪几拍，见 pickup.resize。whole：空的小节写成全小节休止符。"""
    measures = part.findall("measure")
    olds = measures[begin:stop]
    units = [document.divisions(p, begin + i) for i in range(len(olds))]
    unit = math.lcm(*units, size.denominator, move.denominator if move else 1)
    after = document.divisions(p, stop) if stop < len(measures) else None
    full, whole = int(size * unit), int(sum(lengths) * unit)
    voices, marks, attributes, barlines, starts = _flatten(olds, units, lengths, unit)
    if move is not None:
        later = lambda t: min(max(t + int(move * unit), 0), full)
        for _, sounds in voices.values():
            for s in sounds:                 # 最后的长音缩短到新的结尾
                if s.start + int(move * unit) < full < s.end + int(move * unit) and not s.tuplet:
                    s.length, s.rewrite = full - s.start - int(move * unit), True
            sounds[:] = [s for s in sounds if s.start + int(move * unit) >= 0 and s.end + int(move * unit) <= full]      # 掉出去的只有休止符
            for s in sounds:
                s.start += int(move * unit)
        marks, attributes = [(later(t), x) for t, x in marks], [(t and later(t), x) for t, x in attributes]
    if after is not None and measures[stop].find("attributes/divisions") is None:
        divisions = ET.Element("divisions")
        divisions.text = str(after)
        _write_attributes(measures[stop], [divisions])

    pieces = {voice: _cut(document, _join(sounds, starts), full, unit) for voice, (_, sounds) in voices.items()}
    order = sorted(voices, key=lambda v: (voices[v][0], len(v), v))
    leaders = {staff: next(v for v in order if voices[v][0] == staff) for staff in {s for s, _ in voices.values()}}
    place = list(part).index(olds[0])
    for old in olds:
        part.remove(old)
    for k in range(count):
        a, b, new = k * full, (k + 1) * full, ET.Element("measure", number="0")
        front = [x for t, x in attributes if t == a or x.tag == "key" and a - full < t < a]
        if not k:
            divisions = ET.Element("divisions")
            divisions.text = str(unit)
            front.append(divisions)
        if front:
            _write_attributes(new, front)
        lead = None
        for voice in order:
            staff, here = voices[voice][0], pieces[voice].get(k, [])
            if not here and leaders[staff] != voice:
                continue
            if lead is not None:
                ET.SubElement(ET.SubElement(new, "backup"), "duration").text = str(full)
            stream = _fill(document, here, full, unit, voice, staff, whole)
            if lead is None:
                lead = stream
                for t, mark in [x for x in marks if a <= x[0] < b or k == count - 1 and x[0] >= b]:
                    beside = max((e for e in stream if e[0] <= t - a), key=lambda e: e[0])
                    delay(mark, t - a - beside[0])
                    beside[1].append(mark)
                for t, item in [x for x in attributes if x[1].tag != "key" and a < x[0] < b]:
                    beside = min((e for e in stream if e[0] >= t - a), key=lambda e: e[0], default=stream[-1])
                    given = ET.Element("attributes")
                    given.append(item)
                    beside[1].insert(0, given)
            for _, before, notes in stream:
                new.extend(before + notes)
        for t, barline in barlines:
            left = barline.get("location") == "left"
            if left and t == a:
                new.insert(1 if new.find("attributes") is not None else 0, barline)
            elif not left and (t == b or t == whole and k == count - 1):
                new.append(barline)
        part.insert(place + k, new)


def _flatten(olds, units, lengths, unit):
    """拆掉小节线：每个 voice 的音、各种记号、调号谱号、特别的小节线，还有原来小节线的位置。"""
    found, marks, attributes, barlines, starts, begin = {}, [], [], [], {0}, 0
    staves = {}
    for measure, old, length in zip(olds, units, lengths):
        factor, now, last, graces = unit // old, 0, None, []
        end = begin + int(length * unit)
        for el in measure:
            if el.tag in ("backup", "forward"):
                now += int(el.findtext("duration")) * factor * (1 if el.tag == "forward" else -1)
            elif el.tag == "attributes":
                attributes += [(begin + now, x) for x in el if x.tag not in ("divisions", "time")]
            elif el.tag == "barline":
                barlines.append((begin if el.get("location") == "left" else end, el))
            elif el.tag == "note" and el.find("grace") is not None:
                graces.append(el)
            elif el.tag == "note":
                duration = el.find("duration")
                duration.text = str(int(duration.text) * factor)
                if el.find("chord") is not None:
                    last.notes.append(el)
                    continue
                last, graces = Sound(begin + now, int(duration.text), [el], graces), []
                now += last.length
                staves.setdefault(voice_of(el), Counter())[staff_of(el)] += 1
                found.setdefault(voice_of(el), [])
                if el.find("rest") is None or last.tuplet:           # 普通的休止符以后重新填
                    found[voice_of(el)].append(last)
            elif el.tag != "print":
                offset = el.find("offset")
                if offset is not None:
                    offset.text = str(int(float(offset.text or 0)) * factor)
                marks.append((begin + now, el))
        begin = end
        starts.add(begin)
    voices = {v: (staves[v].most_common(1)[0][0], sorted(sounds, key=lambda s: s.start)) for v, sounds in found.items()}
    return voices or {"1": ("1", [])}, marks, attributes, barlines, starts


def _tied(note, kind):
    return any(t.get("type") == kind for t in note.findall("tie"))


def _join(sounds, starts):
    """只因为原来的小节线才分成两段的长音，先接回一个。"""
    joined = []
    for s in sounds:
        before = joined[-1] if joined else None
        if (before and s.start in starts and before.end == s.start and not s.tuplet and not before.tuplet and not s.graces
                and all(_tied(n, "stop") and n.find("lyric") is None
                        and all(x.tag == "tied" for x in n.findall("notations/*")) for n in s.notes)
                and all(_tied(n, "start") for n in before.notes)
                and sorted(map(pitch_of, s.notes)) == sorted(map(pitch_of, before.notes))):
            on = _tied(s.notes[0], "start")
            joined[-1] = Sound(before.start, before.length + s.length, before.notes, before.graces, True)
            for n in before.notes:
                Document._tie(n, "start", on)
        else:
            joined.append(s)
    return joined


def _cut(document, sounds, full, unit):
    """按新的小节线切开。返回 {第几小节: [(开始, 长度, 音符们)]}，开始从小节头算起。"""
    bars, reached, group = {}, 0, None       # group 是还没结束的三连音在第几小节
    for s in sounds:
        if s.start < reached:
            raise EditError(Text("这里的写法太复杂，暂时不能改"))
        reached = s.end
        k, inside = divmod(s.start, full)
        kinds = {x.get("type") for n in s.notes for x in n.findall("notations/tuplet")}
        if "start" in kinds:
            group = k
        if group is not None and group != k:
            raise EditError(Text("有三连音会跨过新的小节线，暂时不能换成这个拍号"))
        if "stop" in kinds:
            group = None
        if inside + s.length <= full and not s.rewrite:
            bars.setdefault(k, []).append((inside, s.length, s.graces + s.notes))
            continue
        if s.tuplet:
            raise EditError(Text("有三连音会跨过新的小节线，暂时不能换成这个拍号"))
        parts, at = [], s.start
        while at < s.end:                    # 每个小节里再拆成写得出来的时值
            k, inside = divmod(at, full)
            for size, kind, dots in document._pieces(inside, min(s.end - at, full - inside), unit, True):
                parts.append((k, at - k * full, size, kind, dots))
                at += size
        goes_on = [_tied(n, "start") for n in s.notes]
        for i, (k, inside, size, kind, dots) in enumerate(parts):
            chord = s.notes if not i else [document._copy(n) for n in s.notes]
            for n, on in zip(chord, goes_on):
                if i:
                    drop(n, "lyric", "notations")
                    document._tie(n, "stop")
                document._tie(n, "start", on or i + 1 < len(parts))
                drop(n, "duration", "type", "dot", "beam", "stem")
                put(n, "duration", str(size)), put(n, "type", kind)
                for _ in range(dots):
                    put(n, "dot")
            bars.setdefault(k, []).append((inside, size, (s.graces if not i else []) + chord))
    return bars


def _fill(document, here, full, unit, voice, staff, whole=True):
    """一个小节里一个 voice 的全部内容，空的地方填休止符：[(开始, 前面的记号, 音符们)]。"""
    if not here and whole:
        rest = ET.Element("note")
        put(rest, "rest", measure="yes"), put(rest, "duration", str(full)), put(rest, "voice", voice), put(rest, "staff", staff)
        return [(0, [], [rest])]
    stream, now = [], 0

    def silence(until):
        at = now
        for rest in document._spread(None, now, until - now, unit, voice, staff):
            stream.append((at, [], [rest]))
            at += int(rest.findtext("duration"))

    for start, length, notes in here:
        if start > now:
            silence(start)
        stream.append((start, [], notes))
        now = start + length
    if now < full:
        silence(full)
    return stream
