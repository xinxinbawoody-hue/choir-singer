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


def _tied(document, name):
    """和这个音用延音线直接连着的音，前面的和后面的。"""
    note, found = document.notes[name], []
    for kind, step, other in (("start", 1, "stop"), ("stop", -1, "start")):
        if any(x.get("type") == kind for x in note.findall("tie")) and (beside := document.around(name, step)):
            found += [n.get("id") for n in document.event(beside)[3].notes if n.find("pitch") is not None and midi_of(n) == midi_of(note)
                      and any(x.get("type") == other for x in n.findall("tie"))]
    return found


def _going(document, names):
    """换声部的时候一起走的音：{(声部, 小节, 哪一层, 从什么时候): (这个音, 走的是和弦里的哪几个)}。延音线连着的整个一起走；
    另一层在同样的时候也有音，就两边对换，不能把它盖住。"""
    found, todo = {}, [n for n in names if n in document.notes and not document.is_grace(n) and document.notes[n].find("pitch") is not None]
    done = set()
    while todo:
        name = todo.pop()
        if name in done:
            continue
        done.add(name)
        p, m, voice, event = document.event(name)
        if event.tuplet:
            raise EditError(Text("三连音这样的音还不能换声部"))
        going = found.setdefault((p, m, voice, event.start), (event, []))[1]
        going.append(document.notes[name])
        todo += _tied(document, name)
        if len(going) < len(event.notes):    # 和弦里只走了一部分：另一层有音的时候，见 swap
            continue
        here = voices(document, p, m, staff_of(event.notes[0]))
        if len(here) > 1:
            other = here[1] if voice == here[0] else here[0]
            todo += [n.get("id") for e in document.events(document.measure(p, m), other) if not e.rest and e.start < event.end and e.end > event.start for n in e.notes]
    return found


def layer_of(document, name):
    """这个音写在它那行谱的第几层：0 或 1。"""
    p, m, voice, _ = document.event(name)
    here = voices(document, p, m, staff_of(document.notes[name]))
    return min(here.index(voice), 1) if voice in here else 0


def swap(document, names):
    """选中的音换到同一行谱的另一个声部，时间、长短、歌词都不变。那边同样的时候也有音，就两边对换。返回换好的音。"""
    events = _going(document, names)
    if not events:
        raise EditError(Text("请先点选一个音符"))
    plan, bars, new = [], set(), {}
    chain = {n.get("id") for _, going in events.values() for n in going}
    ties = [(a, b) for a in chain if any(x.get("type") == "start" for x in document.notes[a].findall("tie")) for b in _tied(document, a)
            if b in chain and document.place[b] >= document.place[a] and (document.place[b] > document.place[a] or document.event(b)[3].start > document.event(a)[3].start)]
    slurs = [(p, a.get("id"), b.get("id")) for p, voice in {k[::2][:2] for k in events} for (a, _), (b, _) in document._slurs(p, voice)
             if a.get("id") in chain and b.get("id") in chain]
    for (p, m, voice, start), (event, going) in events.items():
        going = [n for n in event.notes if n in going]
        staff = staff_of(going[0])
        here = voices(document, p, m, staff)
        other = second(document, p, m, staff) if len(here) < 2 or voice == here[0] else here[0]
        beside = [e for e in document.events(document.measure(p, m), other) if not e.rest and e.start < event.end and e.end > start]
        whole = len(going) == len(event.notes)
        if not whole and beside and (len(beside) > 1 or (beside[0].start, beside[0].end) != (start, event.end) or (p, m, other, start) in events
                                     or {midi_of(n) for n in beside[0].notes} & {midi_of(n) for n in going}):
            raise EditError(Text("另一个声部这时候有别的音，请选中整个和弦再换"))
        moved = [document._copy(n) for n in going]
        for k, note in enumerate(moved):
            drop(note, "chord", "stem", "beam", "tie", "voice")
            for tied in note.findall("notations/tied"):
                document._remove_notation(note, tied)
            if k or not whole:               # 分开和弦的时候，歌词留在原来的声部
                drop(note, "lyric")
            put(note, "voice", other)
        joined = beside[0].notes if beside and not whole else []            # 加进那边的和弦
        plan.append((p, m, other, start, event.length, moved, [n.get("id") for n in joined]))
        new.update((old.get("id"), note) for old, note in zip(going, moved))
        bars.add((p, m, staff))
    document.delete(list(new))
    for p, m, other, start, length, moved, joined in plan:
        if joined:                           # 接在那个和弦的后面，从低到高
            measure = document.measure(p, m)
            last = max(list(measure).index(document.notes[n]) for n in joined)
            for k, note in enumerate(moved):
                note.insert(0, ET.Element("chord"))
                measure.insert(last + 1 + k, note)
        else:
            for note in moved[1:]:
                note.insert(0, ET.Element("chord"))
            document._write(p, m, other, start, length, moved)
        document._index_bar(p, m)
    for a, b in ties:
        document._tie(new[a], "start"), document._tie(new[b], "stop")
    for p, a, b in slurs:
        document._slur(p, voice_of(new[a]), new[a], new[b])
    for p, m, staff in bars:
        tidy(document, p, m, staff)
        for voice in voices(document, p, m, staff):
            _whole_rest(document, p, m, voice)
        document._index_bar(p, m)
    return [new[n].get("id") for n in names if n in new and new[n].get("id") in document.notes]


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
