"""同一行谱上的两个声部：各写各的节奏，第一个符干朝上，第二个朝下。"""
import xml.etree.ElementTree as ET
from fractions import Fraction

from .bars import _add_voice, _whole_rest, delete_bars
from .document import VALUES, EditError, drop, midi_of, put, staff_of, voice_of
from .i18n import Text


def _order(voice):
    return len(voice), voice


def voices(document, p, m, staff):
    """这个小节里，这条五线谱上有哪些声部，第一个在前。"""
    measure = document.measure(p, m)
    return sorted({voice_of(n) for n in measure.findall("note") if staff_of(n) == staff}, key=_order) if measure is not None else []


def second(document, p, m, staff, make=True):
    """第二个声部叫什么。还没有就加上（make），或者返回 None。"""
    here = voices(document, p, m, staff)
    if len(here) > 1:
        return here[1]
    if not here or not make:
        return None
    homes = {}                               # 这个声部里，哪个名字在哪条谱上用过
    for note in document.parts[p].iter("note"):
        homes.setdefault(voice_of(note), staff_of(note))
    used = [v for v, home in homes.items() if home == staff and _order(v) > _order(here[0])]
    free = (str(v) for v in range((int(staff) - 1) * 4 + 1, 1000) if str(v) not in homes and _order(str(v)) > _order(here[0]))
    voice = min(used, key=_order) if used else next(free)
    _begin(document, p, m, voice, staff)
    return voice


def _begin(document, p, m, voice, staff):
    """这个小节里从现在起有两个声部。"""
    _add_voice(document, p, m, voice, staff)
    for note in document.measure(p, m).findall("note"):  # 两个声部的符干一上一下，不能照原来的
        if staff_of(note) == staff:
            drop(note, "stem")
    document._index_bar(p, m)


def tidy(document, p, m, staff):
    """第二个声部在这个小节里一个音也没有了，就整个去掉，谱子上不留多余的休止符。"""
    for voice in voices(document, p, m, staff)[1:]:
        measure = document.measure(p, m)
        mine = [n for n in measure.findall("note") if voice_of(n) == voice]
        if any(n.find("rest") is None or n.find("cue") is not None for n in mine):
            continue
        children = list(measure)
        first, last = children.index(mine[0]), children.index(mine[-1])
        if len(mine) != last - first + 1 or not first or children[first - 1].tag != "backup":
            continue                         # 写法特别，或者中间夹着记号
        back, length = children[first - 1], sum(int(n.findtext("duration") or 0) for n in mine)
        after = next((x for x in children[last + 1:] if x.tag in ("backup", "forward", "note", "direction", "harmony")), None)
        if after is not None and after.tag != "backup":
            continue
        size = int(back.findtext("duration"))
        for note in mine:
            measure.remove(note)
        measure.remove(back)
        if after is not None:
            left = size - length + int(after.findtext("duration"))
            if left > 0:
                after.find("duration").text = str(left)
            else:
                measure.remove(after)
        for note in measure.findall("note"):
            if staff_of(note) == staff:
                drop(note, "stem")
        document._index_bar(p, m)


def write(document, p, m, staff, start, place, value, dots=0):
    """在第二个声部里写一个音，和 Document.write_at 一样。"""
    voice = second(document, p, m, staff)
    if voice is None:
        raise EditError(Text("这里写不下"))
    if start + VALUES[value] * (2 - Fraction(1, 2 ** dots)) > document._long(p, m) and document.measure(p, m + 1) is not None:
        _begin(document, p, m + 1, voice, staff)         # 要连到下一小节
    return document.write_at(p, m, staff, start, place, value, dots, voice)


def swap(document, names):
    """选中的音换到同一行谱的另一个声部，时间、长短、歌词都不变。返回换好的音。"""
    events, ties, new, bars = {}, [], {}, set()
    for name in names:
        if name in document.notes and not document.is_grace(name) and document.notes[name].find("pitch") is not None:
            p, m, voice, event = document.event(name)
            if event.tuplet:
                raise EditError(Text("三连音这样的音还不能换声部"))
            events[p, m, voice, event.start] = event
            beside = document.around(event.notes[0].get("id"), 1) if any(t.get("type") == "start" for t in document.notes[name].findall("tie")) else None
            same = [n.get("id") for n in document.event(beside)[3].notes if n.find("pitch") is not None and midi_of(n) == midi_of(document.notes[name])] if beside else []
            ties += [(name, n) for n in same if n in names]
    if not events:
        raise EditError(Text("请先点选一个音符"))
    for (p, m, voice, start), event in events.items():
        going = [n for n in event.notes if n.get("id") in names]
        staff = staff_of(going[0])
        here = voices(document, p, m, staff)
        other = second(document, p, m, staff) if len(here) < 2 or voice == here[0] else here[0]
        moved = [document._copy(n) for n in going]
        for k, note in enumerate(moved):
            drop(note, "chord", "stem", "beam", "tie", "voice")
            for tied in note.findall("notations/tied"):
                document._remove_notation(note, tied)
            if k or len(going) < len(event.notes):       # 分开和弦的时候，歌词留在原来的声部
                drop(note, "lyric")
            if k:
                note.insert(0, ET.Element("chord"))
            put(note, "voice", other)
        document.delete([n.get("id") for n in going])
        document._write(p, m, other, start, event.length, moved)
        document._index_bar(p, m)
        new.update((old.get("id"), note) for old, note in zip(going, moved))
        bars.add((p, m, staff))
    for a, b in ties:
        document._tie(new[a], "start"), document._tie(new[b], "stop")
    for p, m, staff in bars:
        tidy(document, p, m, staff)
        for voice in voices(document, p, m, staff):
            _whole_rest(document, p, m, voice)
        document._index_bar(p, m)
    return [n.get("id") for n in new.values() if n.get("id") in document.notes]


def delete(document, names, block=None):
    """删掉选中的音。第二个声部空了就整个去掉；两个声部的小节里，单独选中休止符再删，就把它藏起来。"""
    places = {(*document.place[n], staff_of(document.notes[n])) for n in names if n in document.notes}
    rests = [document.notes[n] for n in names if n in document.notes]
    if rests and all(n.find("rest") is not None and len(voices(document, *document.place[n.get("id")], staff_of(n))) > 1 for n in rests):
        for note in rests:
            note.set("print-object", "no")
        near = next((x for step in (-1, 1) if (x := document.around(names[0], step)) and document.notes[x].get("print-object") != "no"), None)
        left = [near] if near else []
    else:
        left = delete_bars(document, block) if block else document.delete(names)
    for p, m, staff in places:
        tidy(document, p, m, staff)
    return [n for n in left if n in document.notes]
