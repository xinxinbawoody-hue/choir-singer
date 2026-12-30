"""加声部、删声部、换先后。"""
import copy
import xml.etree.ElementTree as ET

from .blank import HIGH, LOW, PIANO, TENOR
from .document import EditError, attribute_place
from .extract import _barlines, _for_all, _groups, _same
from .i18n import Text
from .marks import place, timed

KINDS = {"女高": HIGH, "女中": HIGH, "女低": HIGH, "男高": TENOR, "男中": LOW, "男低": LOW, PIANO: None}      # 能加哪些声部，用什么谱号


def arrange(document, wanted):
    """把声部排成 wanted 的样子。每一项是原来的第几个声部，或者新声部的 (名字, 谱号)；没提到的就删掉。"""
    if not wanted:
        raise EditError(Text("至少要留一个声部"))
    root, old = document.root, list(document.parts)
    listed = root.find("part-list")
    about = {x.get("id"): x for x in listed.findall("score-part")}
    groups, new = _members(listed), []
    for item in wanted:
        if isinstance(item, int):
            new.append((old[item], about[old[item].get("id")]))
        else:
            new.append(_blank(document, *item, name=_unused(document, [part for part, _ in new])))
    first, kept = old[0], [part for part, _ in new]
    gone = [part for part in old if part not in kept]
    # 速度、排练号这些写给大家的记号跟着写到新的第一行
    shared = [(m, beat, x) for part in dict.fromkeys(gone + [first]) if part is not kept[0] for m, beat, _, x in timed(part) if _for_all(x)]
    if first is not kept[0]:
        _lead(first, kept[0])
    for part in gone:
        _barlines(part, kept[0])
    for part in old:
        root.remove(part)
    root.extend(kept)
    _bracket(listed, [x for _, x in new], groups, {x.get("id") for (_, x), item in zip(new, wanted) if not isinstance(item, int) and item[1]})
    document._index()
    have = [(m, beat, _same(x)) for m, beat, _, x in timed(kept[0])]
    for m, beat, direction in shared:
        for measure in first.findall("measure"):         # 原来写在第一行的搬过来，不要写两遍
            if direction in list(measure):
                measure.remove(direction)
        if m < len(kept[0].findall("measure")) and (m, beat, _same(direction)) not in have:
            have.append((m, beat, _same(direction)))
            place(document, 0, "1", (m, beat), copy.deepcopy(direction))
    document.write_head()
    document._index()
    return []


def _unused(document, made):
    """没用过的编号。撤回能回到的那些版本里用过的也不算，不然会认错声部。"""
    used = {part.get("id") for part in made} | {part.get("id") for part in document.parts} | {name for kept in document.kept.values() for name, _ in kept.parts}
    return next(f"P{k}" for k in range(1, 9999) if f"P{k}" not in used)


def _blank(document, title, clef, name):
    """一个全是休止符的声部，小节的长短、调号、拍号和第一个声部一样。"""
    model = next((p for p, part in enumerate(document.parts) if part.find("measure/attributes/transpose") is None), 0)
    about = ET.Element("score-part", id=name)
    ET.SubElement(about, "part-name").text = title
    if clef is None:
        ET.SubElement(ET.SubElement(about, "score-instrument", id=f"{name}-I1"), "instrument-name").text = "Piano"
        ET.SubElement(ET.SubElement(about, "midi-instrument", id=f"{name}-I1"), "midi-program").text = "1"
    part, clefs = ET.Element("part", id=name), [clef] if clef else [HIGH, LOW]
    for m, old in enumerate(document.parts[model].findall("measure")):
        measure = ET.SubElement(part, "measure", {k: v for k, v in old.attrib.items() if k in ("number", "implicit")})
        signs = [copy.deepcopy(x) for a in old.findall("attributes") for x in a if x.tag in ("divisions", "key", "time")]
        signs = [x for x in signs if not x.get("number")]
        if m == 0:
            if len(clefs) > 1:
                signs.append(ET.Element("staves"))
                signs[-1].text = str(len(clefs))
            for staff, sign in enumerate(clefs, 1):
                signs.append(clef_of(sign, str(staff) if len(clefs) > 1 else None))
        if signs:
            ET.SubElement(measure, "attributes").extend(sorted(signs, key=attribute_place))
        length = str(int(document._long(model, m) * document.divisions(model, m)))
        for staff in range(1, len(clefs) + 1):
            if staff > 1:
                ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = length
            note = ET.SubElement(measure, "note")
            ET.SubElement(note, "rest", measure="yes")
            ET.SubElement(note, "duration").text = length
            ET.SubElement(note, "voice").text = str(4 * staff - 3)
            if len(clefs) > 1:
                ET.SubElement(note, "staff").text = str(staff)
        for line in old.findall("barline"):
            line = copy.deepcopy(line)
            for item in line.findall("fermata"):
                line.remove(item)
            measure.insert(0, line) if line.get("location") == "left" else measure.append(line)
    return part, about


def clef_of(sign, staff=None):
    """(谱号, 第几线, 移几个八度) 写成 MusicXML。"""
    letter, line, octaves = sign
    clef = ET.Element("clef", {"number": staff} if staff else {})
    ET.SubElement(clef, "sign").text, ET.SubElement(clef, "line").text = letter, str(line)
    if octaves:
        ET.SubElement(clef, "clef-octave-change").text = str(octaves)
    return clef


def _lead(old, new):
    """分行、分页常常只写在第一个声部上：搬到新的第一个声部。"""
    for a, b in zip(old.findall("measure"), new.findall("measure")):
        if b.find("print") is None:
            for item in reversed(a.findall("print")):
                b.insert(0, copy.deepcopy(item))


def _members(listed):
    """每个括号括着哪些声部：[(开头的记号, 结尾的记号, 声部的编号)]，外面的括号在前。"""
    opened, found = {}, []
    for item in listed:
        if item.tag == "score-part":
            for group in opened.values():
                group[2].add(item.get("id"))
        elif item.get("type") == "start":
            opened[item.get("number", "1")] = [item, None, set()]
            found.append(opened[item.get("number", "1")])
        elif group := opened.pop(item.get("number", "1"), None):
            group[1] = item
    return sorted((g for g in found if g[1] is not None), key=lambda g: -len(g[2]))


def _bracket(listed, abouts, groups, singers):
    """按新的先后重写声部的清单。括号跟着它的声部走：被隔开的各括各的，剩一个就不括了。"""
    for item in list(listed):
        listed.remove(item)
    ids, before, after = [x.get("id") for x in abouts], {}, {}
    for start, stop, members in groups:
        inside = [name in members for name in ids]
        for i, name in enumerate(ids):       # 新的人声加在括号旁边或者中间，也括进去
            if name in singers and (i and inside[i - 1] or any(inside[i + 1:i + 2])):
                inside[i] = True
        i = 0
        while i < len(ids):
            j = i
            while j < len(ids) and inside[j]:
                j += 1
            if j - i > 1:
                before.setdefault(i, []).append(copy.deepcopy(start))
                after.setdefault(j - 1, []).insert(0, copy.deepcopy(stop))
            i = max(j, i + 1)
    for i, item in enumerate(abouts):
        listed.extend(before.get(i, []))
        listed.append(item)
        listed.extend(after.get(i, []))
    _groups(listed)


def free_name(name, taken):
    """已经有同名的声部，就在后面加上 2、3。"""
    return next(x for x in (name, *(f"{name} {k}" for k in range(2, 99))) if x not in taken)


