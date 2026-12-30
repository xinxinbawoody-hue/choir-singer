"""插入小节，换小节线。"""
import xml.etree.ElementTree as ET

from . import pickup
from .document import EditError
from .i18n import Text
from .repeats import _all, _bars, _barline, _tidy

LINES = {"普通": "regular", "双线（一段结束）": "light-light", "终止线（全曲结束）": "light-heavy", "虚线": "dashed", "点线": "dotted", "不画": "none"}
MOST = 200


def insert(document, name, count, before=False):
    """在选中的小节前面或后面加 count 个空小节。返回第一个新小节里的音。"""
    at = document.place[name][1]
    if not before:
        for _ in range(count):
            document.add_measure(name)
        return [document.measure(0, at + 1).find("note").get("id")]
    if at:
        beside = document.measure(0, at - 1).find("note").get("id")
        old = [(measure, [b for b in measure.findall("barline") if b.get("location", "right") == "right"]) for measure in _all(document, at - 1)]
        for measure, lines in old:           # 前一小节的反复和双线还是它自己的
            for line in lines:
                measure.remove(line)
        for _ in range(count):
            document.add_measure(beside)
        for measure, lines in old:
            measure.extend(lines)
        return [document.measure(0, at).find("note").get("id")]
    whole = pickup.full(document, 0)
    if document._long(0, 0) < whole:
        raise EditError(Text("最前面是弱起小节，它前面不能再加小节"))
    number = document.measure(0, 0).get("number") or "1"
    for _ in range(count):
        pickup._add_first(document, whole)
        document._index()
        for measure in _all(document, 0):
            measure.set("number", number)
    document._renumber()
    return [document.measure(0, 0).find("note").get("id")]


def line_at(document, m):
    """第 m 小节右边是什么小节线。"""
    line = _barline(document.measure(0, m), "right", False)
    return (line.findtext("bar-style") if line is not None else None) or "regular"


def set_line(document, names, style):
    """换选中的最后一个小节右边的小节线。"""
    m = _bars(document, names)[1]
    for measure in _all(document, m):
        line = _barline(measure, "right")
        if line.find("repeat") is not None:
            raise EditError(Text("这里是反复记号，请先用“谱子”菜单里的“反复、结尾和 D.C.…”去掉它"))
        for old in line.findall("bar-style"):
            line.remove(old)
        if style != "regular":
            line.insert(0, ET.Element("bar-style"))
            line[0].text = style
        _tidy(measure)
    return names
