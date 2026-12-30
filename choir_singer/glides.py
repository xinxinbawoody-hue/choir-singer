"""滑音：从一个音滑到后面一个音，谱子上是两个音中间的一条斜线。"""
from xml.etree import ElementTree as ET

from .document import EditError, midi_of, put, voice_of
from .i18n import Text

KINDS = ("glissando", "slide")               # 一个画波浪线，一个画直线，唱法一样


def _items(note, kind):
    return [x for tag in KINDS for x in note.findall("notations/" + tag) if x.get("type") == kind]


def _put(note, kind, number="1", tag="slide"):
    notations = note.find("notations")
    ET.SubElement(notations if notations is not None else put(note, "notations"), tag, {"type": kind, "number": number, "line-type": "solid"})


def _last(document, name):
    """延音线连着的最后一个音，滑音从它开始。返回 (它的编号, 它后面那个音)；后面没有音可以滑过去就是 None。"""
    while True:
        event, beside = document.event(name)[3], document.around(name, 1)
        after = document.event(beside)[3] if beside else None
        if after is None or after.rest or event.rest:
            return None
        if not any(x.get("type") == "start" for x in event.notes[0].findall("tie")):
            return event, after
        name = beside


def toggle(document, names):
    """选中了几个音，就一个滑到一个；只选一个音，就滑到它后面那个。都已经有了就去掉。"""
    rows = {}
    for name in document.in_order(names):
        p, _, voice, event = document.event(document.main(name))
        if not event.rest and event.notes[0] not in rows.setdefault((p, voice), []):
            rows[p, voice].append(event.notes[0])
    pairs = []
    for notes in rows.values():
        for note in notes[:-1] if len(notes) > 1 else notes:
            pair = _last(document, note.get("id"))
            if pair and {midi_of(n) for n in pair[0].notes} != {midi_of(n) for n in pair[1].notes} and pair not in pairs:
                pairs.append(pair)
    if not any(rows.values()):
        raise EditError(Text("请先点选一个音符"))
    if not pairs:
        raise EditError(Text("滑音要从一个音滑到后面一个不一样高的音"))
    have = [any(_items(n, "start") for n in a.notes) for a, _ in pairs]
    for (a, b), there in zip(pairs, have):
        if all(have):
            for note, kind in [(n, "start") for n in a.notes] + [(n, "stop") for n in b.notes]:
                for item in _items(note, kind):
                    document._remove_notation(note, item)
        elif not there:
            _put(a.notes[0], "start")
            _put(b.notes[0], "stop")
    return names


def mend(document):
    """谱子改过以后，只剩一头的滑音去掉，或者接到后面的音上。"""
    if not any(True for tag in KINDS for _ in document.root.iter(tag)):
        return
    for part in document.parts:
        measures, voices = part.findall("measure"), {}
        for m, measure in enumerate(measures):
            if next(measure.iter("slide"), None) is None and next(measure.iter("glissando"), None) is None:
                continue
            for note in measure.findall("note"):
                if note.find("notations") is not None and note.find("grace") is None and (_items(note, "start") or _items(note, "stop")):
                    voices.setdefault(voice_of(note), set()).update((m - 1, m, m + 1))
        for voice, near in voices.items():   # 只看有滑音的小节和它们旁边的，谱子长也不慢
            _mend(document, [e for m in sorted(near) if 0 <= m < len(measures) for e in document.events(measures[m], voice)])


def _mend(document, events):
    opened = {}                              # 线的号码 -> (音, 记号)

    def give_up(number):
        for note, item in [opened.pop(number)] if number in opened else ():
            document._remove_notation(note, item)

    for event, after in zip(events, events[1:] + [None]):
        for note in event.notes:
            for item in _items(note, "stop"):
                if opened.pop(item.get("number", "1"), None) is None:
                    document._remove_notation(note, item)
        if event.rest:
            for number in list(opened):
                give_up(number)
        for note in event.notes:
            for item in _items(note, "start"):
                number = item.get("number", "1")
                give_up(number)
                if after is None or after.rest:
                    document._remove_notation(note, item)
                elif any(x.get("type") == "start" for x in note.findall("tie")):            # 音被延长了：从最后一段滑
                    document._remove_notation(note, item)
                    if not _items(after.notes[0], "start"):
                        _put(after.notes[0], "start", number, item.tag)
                else:
                    opened[number] = note, item
                    if not _ends(events, event, number):
                        _put(after.notes[0], "stop", number, item.tag)
    for number in list(opened):
        give_up(number)


def _ends(events, begin, number):
    """后面有没有这条线的结尾：先碰到休止符或者另一条线的开头就没有。"""
    for event in events[next(i for i, e in enumerate(events) if e is begin) + 1:]:
        if any(x.get("number", "1") == number for n in event.notes for x in _items(n, "stop")):
            return True
        if event.rest or any(x.get("number", "1") == number for n in event.notes for x in _items(n, "start")):
            return False
    return False
