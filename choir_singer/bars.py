"""整个小节一起选、复制、粘贴和删除。一块地方是 (从第几条五线谱, 到第几条, 从第几小节, 到第几小节)，都从 0 数起，两头都算。"""
import copy
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction

from .document import EditError, put, staff_of, voice_of
from .i18n import Text
from .marks import _in_order, _remove, _scan, make_room, place
from .score import tempo_of

KINDS = "dynamics", "wedge", "pedal", "octave", "words", "chord"            # 跟着小节走的记号
LINES = {"wedge": "wedge", "pedal": "pedal", "octave": "octave-shift"}


@dataclass
class Bars:
    """复制下来的几个小节。"""
    lanes: list
    beats: Fraction                          # 一共几拍
    count: int                               # 几个小节
    marks: list = field(default_factory=list)            # [(往下第几条谱, 种类, [(离开头几拍, direction)])]


def names(document, block):
    """里面所有的音和休止符，按谱、声部、时间排好。"""
    top, bottom, first, last = block
    found = []
    for p, staff in document.table()[top:bottom + 1]:
        bars = [(m, measure) for m in range(first, last + 1) if (measure := document.measure(p, m)) is not None]
        for voice in _voices(measure for _, measure in bars)(staff):
            found += [n.get("id") for _, measure in bars for e in document.events(measure, voice) if staff_of(e.notes[0]) == staff for n in e.notes]
    return found


def _voices(measures):
    """返回一个函数：第几条谱上有哪些声部。"""
    have = {}
    for measure in measures:
        for note in measure.findall("note"):
            have.setdefault(staff_of(note), set()).add(voice_of(note))
    return lambda staff: sorted(have.get(staff, ()), key=lambda v: (len(v), v))


def _begins(document, p, first, last):
    """第 first 到 last 小节，每个小节从第几拍开始，再加上最后结束的地方。"""
    found = [Fraction(0)]
    for m in range(first, last + 1):
        found.append(found[-1] + document._long(p, m))
    return found


def _marks(document, block):
    """从这块地方里开始、也在里面结束的记号：[(第几条谱, Mark, [direction])]。速度不算，它管的是所有声部。"""
    top, bottom, first, last = block
    table = document.table()
    rows = {place: k for k, place in enumerate(table) if top <= k <= bottom}
    return [(rows[p, mark.staff], mark, directions) for p in dict.fromkeys(p for p, _ in rows) for mark, directions in _scan(document, p)
            if (p, mark.staff) in rows and mark.kind in KINDS and first <= mark.start[0] <= last
            and (mark.end is None or mark.end <= (last + 1, 0)) and not any(map(tempo_of, directions))]


def copy_bars(document, block):
    top, _, first, last = block
    chosen = names(document, block)
    if not chosen:
        raise EditError(Text("请先点选一个音符或休止符"))
    begins = _begins(document, document.table()[top][0], first, last)
    at = lambda time: begins[min(time[0] - first, len(begins) - 1)] + time[1]
    marks = [(row - top, mark.kind, [(at(time), copy.deepcopy(d)) for time, d in zip((mark.start, mark.end), directions)])
             for row, mark, directions in _marks(document, block)]
    return Bars(document.copy(chosen), begins[-1], last - first + 1, marks)


def delete_bars(document, block):
    """里面的音都变成休止符，强弱、渐强渐弱和踏板线也去掉。小节还在。"""
    chosen = names(document, block)
    for k, _, directions in _marks(document, block):
        _remove(document, document.table()[k][0], directions)
    document.delete(chosen)
    return chosen


def paste_bars(document, row, first, clip):
    """从第 row 条谱的第 first 小节开头贴，盖住原来的。后面的小节不够就加上。返回贴好的是哪一块地方。"""
    table = document.table()
    below = max(lane.row for lane in clip.lanes) - clip.lanes[0].row
    if row + below >= len(table):
        raise EditError(Text("下面没有这么多行谱，放不下。请从更上面的一行开始粘贴"))
    p = table[row][0]
    last, room = first, Fraction(0)
    while True:
        if document.measure(p, last) is None:
            document.add_measure(document.measure(p, last - 1).find("note").get("id"))
        room += document._long(p, last)
        if room >= clip.beats:
            break
        last += 1
    block = row, row + below, first, last
    for k, mark, directions in _marks(document, block):  # 贴过来的也有这种记号，原来的就换掉
        if any(kind == mark.kind for _, kind, _ in clip.marks) or room == clip.beats:
            _remove(document, table[k][0], directions)
    for k, kind in {(k, kind) for k, kind, _ in clip.marks if kind in LINES}:            # 从外面伸进来的线让开
        make_room(document, *table[row + k], kind, (first, Fraction(0)), (last + 1, Fraction(0)))
    homes = []
    for lane in clip.lanes:
        p, staff = table[row + lane.row - clip.lanes[0].row]
        voices = _voices(document.parts[p].findall("measure"))
        here, others = voices(staff), {v for s in range(1, document.staves(p) + 1) for v in voices(str(s))}
        while len(here) <= lane.voice:       # 那条谱上本来没有第二个声部
            here.append(next(str(v) for v in range(int(here[-1]) + 1 if here and here[-1].isdigit() else 1, 1000) if str(v) not in others))
            others.add(here[-1])
        homes.append((lane, p, here[lane.voice], staff))
        for m in range(first, last + 1):
            _add_voice(document, p, m, here[lane.voice], staff)
    if room == clip.beats:
        for p, staff in table[row:row + below + 1]:
            for m in range(first, last + 1):
                for voice in _voices([document.measure(p, m)])(staff):
                    _clear(document, p, m, voice)
    document._index()
    for lane, p, voice, staff in homes:
        document._paste_lane(lane, p, first, voice, staff, lane.items[0][0], False)
    begins = _begins(document, table[row][0], first, last)

    def where(at, end):
        k = next(k for k in range(len(begins) - 1) if at < begins[k + 1] or end and at == begins[k + 1] or k == len(begins) - 2)
        return first + k, at - begins[k]
    for k, _, directions in clip.marks:
        p, staff = table[row + k]
        for i, (at, direction) in reversed(list(enumerate(directions))):
            place(document, p, staff, where(at, bool(i)), copy.deepcopy(direction))
    for k, kind in {(k, kind) for k, kind, _ in clip.marks if kind in LINES}:
        for m in range(first, last + 1):
            _in_order(document, *table[row + k], m, LINES[kind])
    document._index()
    for p, staff in table[row:row + below + 1]:
        for m in range(first, last + 1):
            for voice in _voices([document.measure(p, m)])(staff):
                _whole_rest(document, p, m, voice)
    document._index()
    return block


def _add_voice(document, p, m, voice, staff):
    """这个小节里没有这个声部，就加上一行休止符。"""
    measure = document.measure(p, m)
    if any(voice_of(n) == voice for n in measure.findall("note")):
        return
    full = int(document._long(p, m) * document.divisions(p, m))
    now = 0
    for el in measure:
        if el.tag in ("backup", "forward"):
            now += int(el.findtext("duration")) * (1 if el.tag == "forward" else -1)
        elif el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
            now += int(el.findtext("duration") or 0)
    rest = ET.Element("note")
    put(rest, "rest", measure="yes"), put(rest, "duration", str(full)), put(rest, "voice", voice), put(rest, "staff", staff)
    new = [rest]
    if now:
        back = ET.Element("backup")
        ET.SubElement(back, "duration").text = str(now)
        new.insert(0, back)
    at = next((i for i, x in enumerate(measure) if x.tag == "barline" and x.get("location", "right") == "right"), len(measure))
    for i, el in enumerate(new):
        measure.insert(at + i, el)


def _clear(document, p, m, voice):
    events = document.events(document.measure(p, m), voice)
    for e in events:
        for note in e.notes:
            document._drop_graces(note)
    document._write(p, m, voice, events[0].start, events[-1].end - events[0].start, None)


def _whole_rest(document, p, m, voice):
    """一个小节全是休止符，就写成一个全小节休止符。"""
    measure, events = document.measure(p, m), document.events(document.measure(p, m), voice)
    if len(events) < 2 or not all(e.rest for e in events) or events[0].start or any(a.end != b.start for a, b in zip(events, events[1:])):
        return
    children = list(measure)
    if any(x.tag in ("backup", "forward") for x in children[children.index(events[0].notes[0]):children.index(events[-1].notes[0])]):
        return
    if any(x.tag in ("direction", "harmony") for x in children[children.index(events[0].notes[0]):children.index(events[-1].notes[0])]):
        return                               # 中间还夹着记号
    first = events[0].notes[0]
    for e in events[1:]:
        measure.remove(e.notes[0])
    for tag in ("type", "dot", "time-modification", "notations"):
        for x in first.findall(tag):
            first.remove(x)
    first.find("rest").set("measure", "yes")
    first.find("duration").text = str(events[-1].end)
