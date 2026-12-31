"""反复记号、一二结尾，和 D.C.、D.S.、Fine、Coda 这些跳转记号。"""
import re
import xml.etree.ElementTree as ET

from .document import EditError
from .i18n import Text
from .score import signposts

# 写在谱上的字（或者画的记号），和写给播放用的说明
SIGNS = {"dacapo": ("D.C.", {"dacapo": "yes"}), "dalsegno": ("D.S.", {"dalsegno": "segno"}), "fine": ("Fine", {"fine": "yes"}),
         "tocoda": ("To Coda", {"tocoda": "coda"}), "segno": (None, {"segno": "segno"}), "coda": (None, {"coda": "coda"})}


def _bars(document, names):
    """选中的音从第几小节到第几小节。"""
    found = [document.place[n][1] for n in names if n in document.place]
    if not found:
        raise EditError(Text("请先点选一个音符或休止符"))
    return min(found), max(found)


def _barline(measure, side, make=True):
    """小节左边或右边的小节线。"""
    found = next((b for b in measure.findall("barline") if b.get("location", "right") == side), None)
    if found is None and make:
        found = ET.Element("barline", location=side)
        before = [i for i, x in enumerate(measure) if x.tag == "print"]
        measure.insert(before[-1] + 1 if side == "left" and before else 0 if side == "left" else len(measure), found)
    return found


def _tidy(measure):
    """去掉什么也没写的小节线。"""
    for barline in measure.findall("barline"):
        if not len(barline):
            measure.remove(barline)


def _all(document, m):
    """每个声部的第 m 小节。"""
    return [measures[m] for part in document.parts if m < len(measures := part.findall("measure"))]


def _set_repeat(measure, side, on):
    barline = _barline(measure, side, on)
    if barline is None:
        return
    for old in barline.findall("repeat") + barline.findall("bar-style"):
        barline.remove(old)
    if on:
        style = ET.Element("bar-style")
        style.text = "heavy-light" if side == "left" else "light-heavy"
        barline.insert(0, style)
        ET.SubElement(barline, "repeat", direction="forward" if side == "left" else "backward")      # 按规定写在最后


def _has_repeat(measure, side):
    barline = _barline(measure, side, False)
    return barline is not None and barline.find("repeat") is not None


def repeat(document, names):
    """选中的几个小节唱两遍；两头已经是反复记号，就去掉。"""
    first, last = _bars(document, names)
    on = not (_has_repeat(document.measure(0, first), "left") and _has_repeat(document.measure(0, last), "right"))
    for m, side in ((first, "left"), (last, "right")):
        for measure in _all(document, m):
            _set_repeat(measure, side, on)
            _tidy(measure)
    return names


def _ending_at(document, m):
    """第 m 小节在哪个结尾里：(从第几小节, 到第几小节, 号码)。不在结尾里就是 None。"""
    start = number = None
    for i in range(len(document.parts[0].findall("measure"))):
        ends = list(document.measure(0, i).iter("ending"))
        for e in ends:
            if e.get("type") == "start":
                start, number = i, e.get("number", "1")
        if start is not None and any(e.get("type") != "start" for e in ends):
            if start <= m <= i:
                return start, i, number
            start = None
    return None


def _clear_ending(document, found):
    for m in {found[0], found[1]}:
        for measure in _all(document, m):
            for barline in measure.findall("barline"):
                for old in barline.findall("ending"):
                    barline.remove(old)
            _tidy(measure)


def ending(document, names, number):
    """选中的几个小节是第 number 遍的结尾；已经是了就去掉。第一结尾后面自动加上反复。"""
    first, last = _bars(document, names)
    old = [found for m in range(first, last + 1) if (found := _ending_at(document, m))]
    for found in dict.fromkeys(old):
        _clear_ending(document, found)
    if old and old[0] == (first, last, str(number)):
        return names
    for measure in _all(document, first):
        _put_ending(_barline(measure, "left"), number, "start")
    before, after = _ending_at(document, first - 1) if first else None, _ending_at(document, last + 1)
    back = number == 1 or after is not None and after[2] == str(number + 1)          # 唱完这个结尾还要回去
    for measure in _all(document, last):
        if back:
            _set_repeat(measure, "right", True)
        _put_ending(_barline(measure, "right"), number, "stop" if back else "discontinue")
    if before and before[2] == str(number - 1):          # 前面那个结尾不再是最后一个，唱完也要回去
        for measure in _all(document, first - 1):
            _set_repeat(measure, "right", True)
            for item in _barline(measure, "right").findall("ending"):
                item.set("type", "stop")
    return names


def _put_ending(barline, number, kind):
    item = ET.Element("ending", number=str(number), type=kind)
    if kind == "start":
        item.text = f"{number}."
    after = [i for i, x in enumerate(barline) if x.tag == "repeat"]
    barline.insert(after[0] if after else len(barline), item)


def jump(document, names, kind):
    """在选中的小节加一个跳转记号；已经有了就去掉。segno 和 coda 写在小节开头，别的写在小节末尾。"""
    first, last = _bars(document, names)
    opening = kind in ("segno", "coda")
    m = first if opening else last
    old = [(measure, el) for measure in _all(document, m) for el in measure if el.tag in ("direction", "sound") and _says(el, kind)]
    for measure, el in old:
        measure.remove(el)
    if old:
        _name_ends(document)
        return names
    words, sound = SIGNS[kind]
    new = ET.Element("direction", placement="above")
    what = ET.SubElement(new, "direction-type")
    if words:
        ET.SubElement(what, "words", {"font-style": "italic"}).text = words
    else:
        ET.SubElement(what, kind)
    ET.SubElement(new, "staff").text = "1"
    ET.SubElement(new, "sound", sound)
    measure = document.measure(0, m)
    if opening:
        heads = [i for i, x in enumerate(measure) if x.tag in ("print", "attributes") or x.tag == "barline" and x.get("location") == "left"]
        measure.insert(heads[-1] + 1 if heads and heads[-1] < len(heads) else 0, new)
    else:
        ends = [i for i, x in enumerate(measure) if x.tag == "barline" and x.get("location", "right") == "right"]
        measure.insert(ends[0] if ends else len(measure), new)
    _name_ends(document)
    return names


def _name_ends(document):
    """有 Coda 或者 Fine，D.C. 和 D.S. 就写清楚停在哪里；先写哪个后写哪个都一样。"""
    everywhere = {k for i in range(len(document.parts[0].findall("measure"))) for x in _all(document, i) for k in signposts(x)}
    end = " al Coda" if "coda" in everywhere else " al Fine" if "fine" in everywhere else ""
    for item in document.root.iter("words"):
        if re.fullmatch(r"D\. ?[CS]\.( al (Coda|Fine))?", item.text or ""):
            item.text = item.text[:item.text.rindex(".", 0, 6) + 1] + end


def _says(el, kind):
    box = ET.Element("measure")
    box.append(el)
    return kind in signposts(box)


def clear(document, names):
    """去掉选中的几个小节里所有的反复、结尾和跳转记号。"""
    first, last = _bars(document, names)
    for found in dict.fromkeys(found for m in range(first, last + 1) if (found := _ending_at(document, m))):
        _clear_ending(document, found)
    for m in range(first, last + 1):
        for measure in _all(document, m):
            for barline in measure.findall("barline"):
                if barline.find("repeat") is not None:
                    for old in barline.findall("repeat") + barline.findall("bar-style"):
                        barline.remove(old)
            _tidy(measure)
            for el in [x for x in measure if x.tag in ("direction", "sound") and any(_says(x, kind) for kind in SIGNS)]:
                measure.remove(el)
    _name_ends(document)
    return names
