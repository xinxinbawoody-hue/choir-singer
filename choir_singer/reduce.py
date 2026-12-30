"""钢琴缩谱：把合唱的各个声部并成两行钢琴谱，排练的时候好弹。"""
import copy
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from fractions import Fraction
from statistics import median

from .blank import HIGH
from .clefs import clef_at, set_clef
from .document import EditError, midi_of, pitch_of, put, staff_of, voice_of
from .i18n import Text
from .parts import arrange
from .score import PIANO


@dataclass
class Beat:
    """一个声部里的一个音、和弦或者休止符，单位是格。"""
    start: int
    length: int
    tones: dict                              # 音高 -> (怎么写, 从前面连过来吗, 连到后面去吗)；空的是休止符
    note: ET.Element                         # 原来的音符，三连音要照着写

    @property
    def end(self):
        return self.start + self.length

    @property
    def tuplet(self):
        return self.note.find("time-modification") is not None


def singers(document):
    """要并进来的是哪几条线：[(第几个声部, 第几条谱, voice)]。钢琴和别的伴奏不算。"""
    found = []
    for p, part in enumerate(document.parts):
        if document.staves(p) > 1 or PIANO.search(document.title(p)):
            continue
        lines = {(staff_of(n), voice_of(n)) for n in part.iterfind("measure/note") if n.find("pitch") is not None}
        found += [(p, *line) for line in sorted(lines, key=lambda x: (x[0], len(x[1]), x[1]))]
    return found


def _hands(document, lines):
    """哪些线写在上面一行，哪些写在下面一行，都从高到低排好。"""
    height = {}
    for p, staff, voice in lines:
        height[p, staff, voice] = median(midi_of(n) for n in document.parts[p].iterfind("measure/note")
                                         if n.find("pitch") is not None and (staff_of(n), voice_of(n)) == (staff, voice))
    lines = sorted(lines, key=lambda x: (-height[x], x))
    low = [x for x in lines if clef_at(document, x[0], x[1], 0) != HIGH]
    high = [x for x in lines if x not in low]
    if len(lines) > 1 and not (low and high):            # 都是女声或者都是男声：上面一半，下面一半
        high, low = lines[:(len(lines) + 1) // 2], lines[(len(lines) + 1) // 2:]
    return high, low, bool(low) and median(height[x] for x in low) >= 60


def _beats(document, line, m, unit):
    p, _, voice = line
    measure = document.measure(p, m)
    if measure is None:
        return []
    scale, found = unit // document.divisions(p, m), []
    for event in document.events(measure, voice):
        tie = lambda n, kind: any(x.get("type") == kind for x in n.findall("tie"))
        tones = {midi_of(n): (pitch_of(n), tie(n, "stop"), tie(n, "start")) for n in event.notes if n.find("pitch") is not None}
        found.append(Beat(event.start * scale, event.length * scale, tones, event.notes[0]))
    return found if any(b.tones for b in found) else []


def _same_steps(a, b):
    return [(x.start, x.length, bool(x.tones), x.tuplet) for x in a] == [(x.start, x.length, bool(x.tones), x.tuplet) for x in b]


def _stack(lines):
    """节奏一样的几条线叠成和弦。"""
    made = []
    for beats in zip(*lines):
        tones = {}
        for beat in beats:
            _add(tones, beat.tones)
        made.append(Beat(beats[0].start, beats[0].length, tones, beats[0].note))
    return made


def _add(tones, more):
    for midi, (pitch, before, after) in more.items():
        old = tones.get(midi)
        tones[midi] = (old[0], old[1] or before, old[2] or after) if old else (pitch, before, after)


def _slice(lines):
    """节奏不一样的几条线并成一条：哪条线换音，就在哪里切开，没换的音用延音线连着。"""
    edges = sorted({t for line in lines for b in line for t in (b.start, b.end)})
    made = []
    for start, end in zip(edges, edges[1:]):
        tones = {}
        for line in lines:
            for beat in line:
                if beat.start <= start < beat.end and beat.tones:
                    _add(tones, {midi: (pitch, before or beat.start < start, after or beat.end > end) for midi, (pitch, before, after) in beat.tones.items()})
        if made and not tones and not made[-1].tones:
            made[-1].length += end - start
        else:
            made.append(Beat(start, end - start, tones, ET.Element("note")))
    return made


def _voices(lines):
    """这一小节、这一行的几条线排成最多两个声部。返回 ([上面的], [下面的], 有几条线放不下)。"""
    if not lines:
        return [], [], 0
    top = [x for x in lines if _same_steps(x, lines[0])]
    rest = [x for x in lines if not _same_steps(x, lines[0])]
    if not rest:
        return _stack(top), [], 0
    if all(_same_steps(x, rest[0]) for x in rest):
        return _stack(top), _stack(rest), 0
    plain = [x for x in rest if not any(b.tuplet for b in x)]
    if len(plain) == len(rest):
        return _stack(top), _slice(rest), 0
    kept = [x for x in rest if _same_steps(x, rest[-1])]     # 三连音切不开：留下最低的
    return _stack(top), _stack(kept), len(rest) - len(kept)


def _write(document, measure, beats, unit, voice, staff, stem):
    for beat in beats:
        notes = []
        for midi, (pitch, before, after) in sorted(beat.tones.items()):
            note = ET.Element("note")
            if notes:
                put(note, "chord")
            written = put(note, "pitch")
            for tag, value in zip(("step", "alter", "octave"), pitch):
                if tag != "alter" or value:
                    ET.SubElement(written, tag).text = str(value)
            put(note, "voice", voice), put(note, "staff", staff)
            for kind, on in (("stop", before), ("start", after)):
                if on:
                    document._tie(note, kind)
            notes.append(note)
        if beat.tuplet:
            for note in notes or [ET.Element("note")]:
                if not notes:
                    document._make_rest(note, voice, staff)
                put(note, "duration", str(beat.length)), put(note, "type", beat.note.findtext("type"))
                for _ in beat.note.findall("dot"):
                    put(note, "dot")
                put(note, "time-modification").extend(copy.deepcopy(list(beat.note.find("time-modification"))))
                if note.find("chord") is None:
                    for item in beat.note.findall("notations/tuplet"):
                        holder = note.find("notations")
                        (holder if holder is not None else put(note, "notations")).append(copy.deepcopy(item))
                measure.append(note)
        else:
            measure.extend(document._spread(notes or None, beat.start, beat.length, unit, voice, staff))
    if stem:
        for note in measure.findall("note"):
            if voice_of(note) == voice and note.find("pitch") is not None and note.findtext("type") != "whole":
                put(note, "stem", stem)


def _full(measure, length, voice, staff):
    note = ET.SubElement(measure, "note")
    put(note, "rest", measure="yes"), put(note, "duration", str(length)), put(note, "voice", voice), put(note, "staff", staff)


def add(document, title):
    """在最下面加一个叫 title 的钢琴声部，把合唱都写进去；已经有了就重新写。返回有几小节放不下。"""
    old = [p for p in range(len(document.parts)) if document.title(p) == title]
    if old:
        arrange(document, [p for p in range(len(document.parts)) if p not in old])
    lines = singers(document)
    if not lines:
        raise EditError(Text("谱子里没有人声，没有可以缩的"))
    high, low, bright = _hands(document, lines)
    arrange(document, [*range(len(document.parts)), (title, None)])
    p = len(document.parts) - 1
    if bright:
        set_clef(document, p, "2", 0, HIGH)
    unit = math.lcm(*(int(x.text) for part in document.parts for x in part.iter("divisions")), 4)
    document._cells(p, 0, Fraction(1, unit))
    full = 0
    for m, measure in enumerate(document.parts[p].findall("measure")):
        unit = document.divisions(p, m)
        length = int(document._long(p, m) * unit)
        for item in [x for x in measure if x.tag in ("note", "backup", "forward")]:
            measure.remove(item)
        ends = [x for x in measure.findall("barline") if x.get("location", "right") == "right"]
        for item in ends:
            measure.remove(item)
        begun = False
        for staff, hand in (("1", high), ("2", low)):
            up, down, lost = _voices([beats for line in hand if (beats := _beats(document, line, m, unit))])
            full += bool(lost)
            first = "1" if staff == "1" else "5"
            for voice, beats, stem in ((first, up, "up"), (str(int(first) + 1), down, "down")):
                if not beats and voice != first:
                    continue
                if begun:
                    ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = str(length)
                begun = True
                if beats:
                    if beats[-1].end < length:
                        beats.append(Beat(beats[-1].end, length - beats[-1].end, {}, ET.Element("note")))
                    _write(document, measure, beats, unit, voice, staff, stem if down else None)
                else:
                    _full(measure, length, voice, staff)
        measure.extend(ends)
    document._index()
    _mend(document, p)
    for m in range(len(document.parts[p].findall("measure"))):
        for voice in {voice_of(n) for n in document.measure(p, m).findall("note")}:
            document._beam(p, m, voice)
        document._write_accidentals(p, m)
    return full


def _mend(document, p):
    """小节之间换了写在哪个声部，连不上的延音线去掉。"""
    many = len(document.parts[p].findall("measure"))
    for voice in "1256":
        events = [e for m in range(many) for e in document.events(document.measure(p, m), voice)]
        for i, event in enumerate(events):
            for kind, other, beside in (("start", "stop", events[i + 1] if i + 1 < len(events) else None), ("stop", "start", events[i - 1] if i else None)):
                there = {midi_of(n) for n in beside.notes if n.find("pitch") is not None and any(t.get("type") == other for t in n.findall("tie"))} if beside else set()
                for note in event.notes:
                    if any(t.get("type") == kind for t in note.findall("tie")) and midi_of(note) not in there:
                        document._tie(note, kind, False)


