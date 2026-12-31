"""强弱记号（p、f）、渐强渐弱、踏板线，还有每个音单独的力度：找出来、加上、修改、删掉。"""
import copy
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from fractions import Fraction

from .document import EditError, staff_of
from .harmony import text_of
from .i18n import Text
from .score import TEMPO_WORDS, Rough, bend_of, crew_of, swing_of, tempo_of, words_of

DYNAMICS = ["pp", "p", "mp", "mf", "f", "ff"]
SWINGS = ["Swing", "Light swing", "Straight"]
MORE_DYNAMICS = ["ppp", "fff", "fp", "sf", "sfz"]
OCTAVES = {("down", "8"): "8va", ("up", "8"): "8vb", ("down", "15"): "15ma", ("up", "15"): "15mb"}     # down 是写得比声音低


@dataclass(frozen=True)
class Mark:
    """谱子上的一个记号。时间是 (第几小节, 第几拍)，都从 0 数起。"""
    kind: str                                # dynamics、wedge、pedal、octave、rehearsal、chord 或 words（表情、速度这些字）
    text: str                                # mf 之类；线是 crescendo、diminuendo、pedal 或 8va 之类
    part: int
    staff: str
    start: tuple
    end: tuple | None = None                 # 强弱记号没有结尾


def _timed(document, p):
    return timed(document.parts[p])


def timed(part):
    """一个声部里所有的记号，按时间排好；同一个时间上，线的结尾在前。[(第几小节, 第几拍, direction)]。"""
    unit, found = 1, []
    for m, measure in enumerate(part.findall("measure")):
        unit = int(measure.findtext("attributes/divisions") or unit)
        found += [(m, *x) for x in _inside(measure, unit)]
    return found


def _inside(measure, unit):
    """一小节里的记号，和 timed 一样排好：[(第几拍, 是不是线的开头, direction)]。"""
    now, found = 0, []
    for el in measure:
        if el.tag == "backup":
            now -= int(el.findtext("duration"))
        elif el.tag == "forward" or el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
            now += int(el.findtext("duration") or 0)
        elif el.tag in ("direction", "harmony"):
            ends = any(x.get("type") in ("stop", "discontinue") for x in el.findall("direction-type/*"))
            found.append((Fraction(now + int(float(el.findtext("offset") or 0)), unit), not ends, el))
    return sorted(found, key=lambda x: x[:2])


def _scan(document, p):
    """[(Mark, [它的 direction])]"""
    found, opened = [], {}
    for m, beat, _, direction in _timed(document, p):
        staff, at = direction.findtext("staff") or "1", (m, beat)
        if direction.tag == "harmony":
            found.append((Mark("chord", text_of(direction), p, staff, at), [direction]))
            continue
        if words_of(direction):
            found.append((Mark("words", words_of(direction), p, staff, at), [direction]))
        for item in direction.findall("direction-type/*"):
            if item.tag == "dynamics" and len(item):
                text = "".join(x.text or "" if x.tag == "other-dynamics" else x.tag for x in item)
                found.append((Mark("dynamics", text, p, staff, at), [direction]))
            elif item.tag == "rehearsal":
                found.append((Mark("rehearsal", (item.text or "").strip(), p, staff, at), [direction]))
            elif item.tag in ("wedge", "pedal", "octave-shift"):
                key, kind = (item.tag, staff, item.get("number", "1")), item.get("type")
                if kind in ("stop", "discontinue"):
                    begun = opened.pop(key, None) or next((opened.pop(k) for k in list(opened) if k[0] == item.tag), None)
                    if begun and at > begun[0].start:
                        found.append((replace(begun[0], end=at), [begun[1], direction]))
                elif kind != "continue":
                    text = {"wedge": kind, "pedal": "pedal"}.get(item.tag) or OCTAVES.get((kind, item.get("size", "8")), "8va")
                    opened[key] = Mark("octave" if item.tag == "octave-shift" else item.tag, text, p, staff, at), direction
    return found


def loose(document, p):
    """只剩一头的线：[(direction, 它里面的那一项)]。"""
    paired = {id(direction) for mark, directions in _scan(document, p) if mark.end for direction in directions}
    return [(direction, item) for _, _, _, direction in _timed(document, p) if id(direction) not in paired
            for item in direction.findall("direction-type/*") if item.tag in ("wedge", "pedal", "octave-shift") and item.get("type") not in ("continue", "change")]


def drop_loose(document, p, before):
    """去掉新出现的只剩一头的线。before 是改以前就有的那些项，原来的谱子就那样，不动。"""
    known = {id(item) for item in before}
    for direction, item in loose(document, p):
        if id(item) in known:
            continue
        for box in direction.findall("direction-type"):
            if item in list(box):
                box.remove(item)
                if not len(box):
                    direction.remove(box)
        if direction.find("direction-type") is None:
            _remove(document, p, [direction])


def marks(document, p):
    return [mark for mark, _ in _scan(document, p)]


def _find(document, mark):
    found = next((directions for other, directions in _scan(document, mark.part) if other == mark), None)
    if found is None:
        raise EditError(Text("这个记号已经不在了"))
    return found


def _remove(document, p, directions):
    for direction in directions:
        for measure in document.parts[p].findall("measure"):
            if direction in list(measure):
                measure.remove(direction)


def _put(document, p, staff, at, item, placement):
    """在某个时间写一个新的记号。"""
    direction = ET.Element("direction", {"placement": placement} if placement else {})
    ET.SubElement(direction, "direction-type").append(item)
    return place(document, p, staff, at, direction)


def place(document, p, staff, at, direction):
    """把一个记号放到某个时间。同一个时间上，线的结尾排在别的记号前面。"""
    m, beat = at
    cells = document._cells(p, m, beat)
    measure, now, places = document.measure(p, m), 0, []
    for i, el in enumerate(measure):
        if el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
            if now <= cells:                 # 小节里各条谱是一段一段写的，记号要写在自己那条谱的那一段里
                places.append((staff_of(el) == staff, now, -i))
            now += int(el.findtext("duration") or 0)
            if now <= cells:
                chord = next((k for k in range(i + 1, len(measure)) if measure[k].find("chord") is None), len(measure))
                places.append((staff_of(el) == staff, now, -chord))
        elif el.tag in ("backup", "forward"):
            now += int(el.findtext("duration")) * (-1 if el.tag == "backup" else 1)
    _, last, spot = max(places, default=(True, 0, -len(measure)))
    for item in direction.findall("offset") + direction.findall("staff"):
        direction.remove(item)
    after = next((i for i, x in enumerate(direction) if x.tag in ("sound", "listening")), len(direction))
    if cells != last:                        # 没有音正好在这里开始：从前面的音往后挪
        direction.insert(after, ET.Element("offset"))
        direction[after].text = str(cells - last)
        after += 1
    direction.insert(after, ET.Element("staff"))
    direction[after].text = staff

    def order(x):
        return int(float(x.findtext("offset") or 0)), not any(y.get("type") in ("stop", "discontinue") for y in x.findall("direction-type/*"))
    spot = -spot                             # 同一处的几个记号按时间先后排，排版和 MuseScore 都是按写的先后来配对的
    while spot and measure[spot - 1].tag in ("direction", "harmony"):
        spot -= 1
    while spot < len(measure) and measure[spot].tag in ("direction", "harmony") and order(measure[spot]) <= order(direction):
        spot += 1
    measure.insert(spot, direction)
    return direction


def _beside(document, p):
    """记号写在谱的上面还是下面：有歌词的声部写在上面，不和歌词打架。"""
    return "above" if document.parts[p].find("measure/note/lyric") is not None else "below"


def _write_line(document, p, staff, kind, text, start, end):
    if kind == "pedal":
        begin, stop = ET.Element("pedal", type="start", line="yes", sign="no"), ET.Element("pedal", type="stop", line="yes", sign="no")
    elif kind == "octave":
        way, size = next(key for key, name in OCTAVES.items() if name == text)
        begin, stop = (ET.Element("octave-shift", type=x, size=size, number=staff) for x in (way, "stop"))
    else:
        begin, stop = ET.Element("wedge", type=text), ET.Element("wedge", type="stop")
        if not end[1] and end[0] > start[0]:                 # 停在前一小节的末尾：不然换行的时候，下一行开头会冒出一小截
            end = end[0] - 1, document._long(p, end[0] - 1)
    where = "below" if kind == "pedal" else ("above" if way == "down" else "below") if kind == "octave" else _beside(document, p)
    _put(document, p, staff, end, stop, where)
    _put(document, p, staff, start, begin, where)
    for m in {start[0], end[0]}:
        _in_order(document, p, staff, m, begin.tag)


def _in_order(document, p, staff, m, tag):
    """一小节里同一种线的开头和结尾，写的先后要和时间一样：排版和别的软件都是照写的先后配对的。

    有的谱子把它们单独写在小节最后面，新的写在音符旁边，先后就乱了。
    """
    later, measure = lambda x: x.get("type") not in ("stop", "discontinue"), document.measure(p, m)
    found = [(beat, later(direction.find(f"direction-type/{tag}")), direction) for beat, _, direction in _inside(measure, document.divisions(p, m))
             if (direction.findtext("staff") or "1") == staff and direction.find(f"direction-type/{tag}") is not None]
    right, written = sorted(found, key=lambda x: x[:2]), {id(x): i for i, x in enumerate(measure)}
    if all(written[id(a[2])] < written[id(b[2])] for a, b in zip(right, right[1:])):
        return
    for *_, direction in found:
        measure.remove(direction)
    first = next((i for i, x in enumerate(measure) if x.tag == "note" and staff_of(x) == staff), len(measure))
    now = sum(int(x.findtext("duration")) * (-1 if x.tag == "backup" else 1) for x in measure[:first]
              if x.tag in ("backup", "forward") or x.tag == "note" and x.find("chord") is None and x.find("grace") is None)
    for beat, _, direction in reversed(right):               # 都写在这条谱最前面，再说明往后挪多少
        for item in direction.findall("offset"):
            direction.remove(item)
        cells = document._cells(p, m, beat) - now
        if cells:
            offset = ET.Element("offset")
            offset.text = str(cells)
            direction.insert(next((i for i, x in enumerate(direction) if x.tag in ("footnote", "level", "voice", "staff", "sound", "listening")), len(direction)), offset)
        measure.insert(first, direction)


def _write_dynamic(document, p, staff, at, text):
    item = ET.Element("dynamics")
    ET.SubElement(item, text)
    _put(document, p, staff, at, item, _beside(document, p))


def _span(document, names):
    """选中的音从哪里开始、到哪里结束：(声部, 第几条谱, 开始, 结束)。"""
    names = [n for n in names if n in document.notes]
    if not names:
        raise EditError(Text("请先点选一个音符或休止符"))
    first = document.event(names[0])
    found = [document.event(n) for n in names]
    found = [(m, e, document.divisions(p, m)) for p, m, _, e in found if p == first[0]]
    return (first[0], staff_of(document.notes[names[0]]), min((m, Fraction(e.start, unit)) for m, e, unit in found),
            max((m, Fraction(e.end, unit)) for m, e, unit in found))


# ---------- 强弱记号 ----------
def set_dynamic(document, names, text):
    """在选中的第一个音那里写强弱记号；那里已经有了就换掉。"""
    p, staff, at, _ = _span(document, names)
    for mark, directions in _scan(document, p):
        if mark.kind == "dynamics" and (mark.staff, mark.start) == (staff, at):
            _remove(document, p, directions)
    _write_dynamic(document, p, staff, at, text)
    return names


def change_dynamic(document, mark, text):
    _remove(document, mark.part, _find(document, mark))
    _write_dynamic(document, mark.part, mark.staff, mark.start, text)
    return []


def delete_mark(document, mark):
    _remove(document, mark.part, _find(document, mark))
    return []


# ---------- 渐强渐弱和踏板线 ----------
def add_line(document, names, text):
    """在选中的一段音下面画一条线。压到原来的线就让它们缩短，不会叠在一起。"""
    p, staff, start, end = _span(document, names)
    kind = "pedal" if text == "pedal" else "octave" if text in OCTAVES.values() else "wedge"
    if kind == "pedal":                      # 踏板写在钢琴最下面那条谱
        staff = str(document.staves(p))
    make_room(document, p, staff, kind, start, end)
    _write_line(document, p, staff, kind, text, start, end)
    return names


def make_room(document, p, staff, kind, start, end):
    """这一段里同一种线让开：伸进来的只留下外面的部分。"""
    for mark, directions in _scan(document, p):
        if mark.kind != kind or mark.staff != staff or mark.end <= start or mark.start >= end:
            continue
        _remove(document, p, directions)
        for a, b in ((mark.start, start), (end, mark.end)):
            if a < b:
                _write_line(document, p, staff, kind, mark.text, a, b)


def share(document, names, others):
    """选中的一段里的强弱记号和渐强渐弱，抄给 others 这几个声部；它们那一段原来的换掉。那几个小节都不唱的声部不写。返回写了几个声部。"""
    p, staff, start, end = _span(document, names)
    wanted = [(mark, directions) for mark, directions in _scan(document, p) if mark.kind in ("dynamics", "wedge") and mark.staff == staff and start <= mark.start < end]
    if not wanted:
        raise EditError(Text("选中的这一段没有力度记号"))
    count = 0
    for q in others:
        sings = {m for m in range(start[0], end[0] + 1) if (bar := document.measure(q, m)) is not None and bar.find("note/pitch") is not None}
        mine = [(mark, directions) for mark, directions in wanted if q != p and (mark.start[0] in sings or mark.end and any(mark.start[0] <= m <= mark.end[0] for m in sings))]
        if not mine:
            continue
        for mark, directions in _scan(document, q):          # 从前面伸进来的线也算：两条线不能叠在一起
            if mark.kind in ("dynamics", "wedge") and mark.staff == "1" and mark.start < end and (mark.start >= start or mark.end and mark.end > start):
                _remove(document, q, directions)
        for mark, directions in mine:
            for direction, at in reversed(list(zip(directions, (mark.start, mark.end)))):
                new = copy.deepcopy(direction)
                for box in new.findall("direction-type"):    # 和强弱写在一起的字、排练记号不抄
                    if any(x.tag not in ("dynamics", "wedge") for x in box):
                        new.remove(box)
                for x in new.iter():
                    x.attrib.pop("id", None)
                    x.attrib.pop("tempo", None)
                new.set("placement", _beside(document, q))
                place(document, q, "1", at, new)
        count += 1
    if not count:
        raise EditError(Text("别的声部在这一段都不唱"))
    return count


def octaves_at(found, staff, at):
    """这个时间、这条谱上的音，写的比声音低几个八度。found 是 marks() 找出来的。"""
    way = next((m.text for m in found if m.kind == "octave" and m.staff == staff and m.start <= at < m.end), None)
    return {"8va": 1, "8vb": -1, "15ma": 2, "15mb": -2}.get(way, 0)


def moment(document, p, at):
    """小节最后面和下一小节最前面是同一个时间：都说成下一小节的开头，才好比较。"""
    m, beat = at
    measure = document.measure(p, m)
    ends = [e.end for voice in {n.findtext("voice") or "1" for n in measure.findall("note")} for e in document.events(measure, voice)] if measure is not None else []
    return (m + 1, Fraction(0)) if ends and beat * document.divisions(p, m) >= max(ends) else (m, Fraction(beat))


def neighbours(document, others, mark, start, end):
    """mark 的两头改成 start、end 以后，旁边的线怎么让：[(原来的线, 新的开头, 新的结尾)]，整条被盖住的开头是 None。

    踏板一个接一个，中间那个地方是两条共用的：拖它，挨着的那条跟着走，不用再去改一次。渐强渐弱只在盖住了的时候才让。
    """
    when = lambda at: moment(document, mark.part, at)
    begin, stop, a, b = when(mark.start), when(mark.end), when(start), when(end)
    found = []
    for other in others:
        low, high = when(other.start), when(other.end)
        first, last = low, high
        if high <= begin:
            last = a if mark.kind == "pedal" and high == begin else min(high, a)
        elif low >= stop:
            first = b if mark.kind == "pedal" and low == stop else max(low, b)
        if (first, last) != (low, high):
            found.append((other, *((None, None) if first >= last else (other.start if first == low else start if last != high else end, other.end if last == high else start))))
    return found


def alike(document, mark):
    """同一条谱上，和它同一种的别的线。"""
    return [m for m in marks(document, mark.part) if m.kind == mark.kind and m.staff == mark.staff and m != mark]


def limits(document, mark):
    """这条线最多能拉到哪里。踏板和渐强渐弱哪里都行，旁边的会让开；八度线只能到前一条的结尾和后一条的开头：盖住了，那里的音就要改写。"""
    others = alike(document, mark) if mark.kind == "octave" else []
    return (max((m.end for m in others if m.end <= mark.start), default=(0, Fraction(0))),
            min((m.start for m in others if m.start >= mark.end), default=(10 ** 6, Fraction(0))))


def stretch(document, mark, start, end):
    """把一条线的两头挪到新的位置，挡着的线让开。"""
    low, high = limits(document, mark)
    start, end = max(start, low), min(end, high)
    if start >= end:
        raise EditError(Text("这条线太短了"))
    aside = neighbours(document, alike(document, mark), mark, start, end) if mark.kind != "octave" else []
    for old in mark, *(m for m, _, _ in aside):
        _remove(document, mark.part, _find(document, old))
    for old, a, b in aside + [(mark, start, end)]:
        if a is not None:
            _write_line(document, mark.part, mark.staff, mark.kind, old.text, a, b)
    return []


def step_from(document, p, at, way):
    """从 at 往前（way 是 1）或往后（-1）数一个音是哪里：这个声部里随便哪条谱上有音开始的地方，还有最后一个小节的结尾。"""
    at, count = moment(document, p, at), len(document.parts[p].findall("measure"))
    m = min(at[0], count - 1)
    while 0 <= m < count:
        measure, unit = document.measure(p, m), document.divisions(p, m)
        events = [e for voice in {n.findtext("voice") or "1" for n in measure.findall("note")} for e in document.events(measure, voice)]
        spots = {(m, Fraction(e.start, unit)) for e in events if not e.rest} | {(m, Fraction(0))}
        if m == count - 1 and events:
            spots.add((m, Fraction(max(e.end for e in events), unit)))
        there = [x for x in spots if (x > at if way > 0 else x < at) and moment(document, p, x) != at]
        if there:
            return min(there) if way > 0 else max(there)
        m += way
    return None


# ---------- 速度 ----------
def tempos(document):
    """谱子里写着的速度：{(第几小节, 第几拍): 每分钟多少个四分音符}。"""
    found = {}
    for p in range(len(document.parts)):
        for m, beat, _, direction in _timed(document, p):
            bpm = tempo_of(direction)
            if bpm and ((m, beat) not in found or isinstance(found[m, beat], Rough)):
                found[m, beat] = bpm
    return {at: round(float(bpm), 2) for at, bpm in sorted(found.items())}         # MuseScore 会写成 76.0002


def tempo_at(document, at):
    return next((bpm for when, bpm in reversed(tempos(document).items()) if when <= at), 90.0)


def set_tempo(document, at, bpm):
    """从某个时间起换成新的速度；bpm 是 None 就去掉那里的速度记号。"""
    for p in range(len(document.parts)):
        _remove(document, p, [x for m, beat, _, x in _timed(document, p) if (m, beat) == at and tempo_of(x)])
    if bpm is not None:
        item = ET.Element("metronome")
        ET.SubElement(item, "beat-unit").text = "quarter"
        ET.SubElement(item, "per-minute").text = f"{bpm:g}"
        new = _put(document, 0, "1", at, item, "above")
        new.append(ET.Element("sound", tempo=f"{bpm:g}"))
    return []


def rehearsals(document):
    """排练记号，谱子上带方框的 A、B1 这些：{(第几小节, 第几拍): 文字}。有的谱子每个声部都写了一遍，算一个。"""
    found = {}
    for p in range(len(document.parts)):
        for mark in marks(document, p):
            if mark.kind == "rehearsal":
                found.setdefault(mark.start, mark.text)
    return dict(sorted(found.items()))


def next_rehearsal(document, m):
    """第 m 小节新加的排练记号，猜它叫什么：前面一个是 A 就是 B，是 E1 就是 E2，是 9 就是 10。"""
    before = [text for (bar, _), text in rehearsals(document).items() if bar < m]
    if not before:
        return "A"
    return _after(before[-1])


def _after(text):
    """A 后面是 B，E1 后面是 E2；猜不出来就是空的。"""
    number = re.search(r"\d+$", text)
    if number:
        return text[:number.start()] + str(int(number[0]) + 1)
    return chr(ord(text) + 1) if re.fullmatch("[A-Ya-y]", text) else ""


def pushed_rehearsals(document, at, text):
    """在 at 写上 text 以后，后面同名的和跟着它的要依次往后排：[(在哪里, 改成什么)]。后面没有同名的就是空的。"""
    found = []
    for place, there in rehearsals(document).items():
        if place > tuple(at) and there == text:
            text = _after(there)
            if not text:
                return []                    # 排到 Z 还不够，就都不动
            found.append((place, text))
    return found


def set_rehearsal(document, at, text):
    """某个时间的排练记号换成 text，没有就加上；text 是空的就去掉。"""
    there = False
    for p in range(len(document.parts)):
        for m, beat, _, direction in _timed(document, p):
            for kind in direction.findall("direction-type") if (m, beat) == at else ():
                old = kind.find("rehearsal")
                if old is None:
                    continue
                there, old.text = True, text
                if not text:
                    direction.remove(kind)
                    if direction.find("direction-type") is None:
                        _remove(document, p, [direction])
    if text and not there:
        item = ET.Element("rehearsal", {"font-weight": "bold", "font-size": "14"})
        item.text = text
        _put(document, 0, "1", at, item, "above")
    return []


def set_words(document, mark, text):
    """谱子上的一处文字换成 text；text 是空的就去掉。和它写在一起的速度、强弱记号不动。"""
    direction, = _find(document, mark)
    first = True
    for kind in direction.findall("direction-type"):
        for item in kind.findall("words"):
            if text and first:
                item.text, first = text, False
            else:
                kind.remove(item)
        if not len(kind):
            direction.remove(kind)
    if direction.find("direction-type") is None:
        _remove(document, mark.part, [direction])
    elif direction.find("direction-type/metronome") is None:
        old, new = (re.match(r"[a-z]*", words.lower())[0] for words in (mark.text, text))
        if old in TEMPO_WORDS and new != old:            # Andante 自己带着播放的速度，字换了就不能再照它
            for sound in direction.findall("sound"):
                sound.attrib.pop("tempo", None)
    return []


def add_words(document, names, text):
    """在选中的第一个音那里、它那条谱的上面写一段文字。"""
    p, staff, at, _ = _span(document, names)
    item = ET.Element("words", {"font-style": "italic", "font-weight": "bold"})
    item.text = text
    _put(document, p, staff, at, item, "above")
    return names


def tempo_word(document, names, text):
    """从选中的第一个音起写 rit.、accel.、a tempo 或 Swing，写在最上面那条谱的上面。那里已经写着一样的就去掉。"""
    at = _span(document, names)[2]
    same, kind = False, swing_of if text in SWINGS else bend_of
    for p in range(len(document.parts)):
        for m, beat, _, direction in _timed(document, p):
            if (m, beat) == at and kind(direction):
                same = same or words_of(direction) == text
                _remove(document, p, [direction])
    if not same:
        item = ET.Element("words", {"font-style": "italic", "font-weight": "bold"})
        item.text = text
        _put(document, 0, "1", at, item, "above")
    return names


def crew_word(document, names, text):
    """从选中的第一个音起写 Solo 或 Tutti，写在自己那条谱的上面；已经写着一样的就去掉。选了一段写 Solo，后面就接着写上 Tutti。"""
    p, staff, start, end = _span(document, names)
    if end[1] >= document._long(p, end[0]):
        end = end[0] + 1, Fraction(0)
    after = text == "Solo" and len({document.event(n)[1:3] + (document.event(n)[3].start,) for n in names if n in document.notes}) > 1 \
        and document.measure(p, end[0]) is not None
    same, held = False, False
    for m, beat, _, direction in _timed(document, p):
        if (direction.findtext("staff") or "1") == staff and direction.tag == "direction" and crew_of(words_of(direction)):
            if (m, beat) == start:
                same = same or words_of(direction) == text
                _remove(document, p, [direction])
            elif (m, beat) == end and after:
                held = True
                if same and words_of(direction) == "Tutti":          # 去掉 Solo，它后面那个 Tutti 也不用了
                    _remove(document, p, [direction])
    for at, words in ((start, text), (end, "Tutti")) if after and not held else ((start, text),):
        if not same:
            item = ET.Element("words", {"font-weight": "bold"})
            item.text = words
            _put(document, p, staff, at, item, "above")
    return names


# ---------- 每个音的力度 ----------
def strength(document, names):
    """选中的音单独写的力度（1 到 127）；没写或者不一样就是 None。"""
    found = {document.notes[n].get("dynamics") for n in names if n in document.notes and document.notes[n].find("pitch") is not None}
    only = found.pop() if len(found) == 1 else None
    return round(float(only) * .9) if only else None


def set_strength(document, names, value):
    """value 是 None 就恢复成跟着强弱记号走。MusicXML 里写的是百分比，100 等于力度 90。"""
    notes = {note.get("id"): note for note, *_ in document._tied(names)}
    for note in notes.values():
        note.attrib.pop("dynamics", None)
        if value is not None:
            note.set("dynamics", f"{min(max(value, 1), 127) / .9:.2f}")
    return names
