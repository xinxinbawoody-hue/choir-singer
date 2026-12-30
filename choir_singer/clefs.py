"""换谱号：从某个小节起，换到下一个写着谱号的地方为止。音高不变，只是写在别的线上。"""

from .document import EditError, attribute_place, drop, staff_of, voice_of
from .form import Form, bar_index
from .i18n import Text, t
from .parts import clef_of
from .signatures import _write_attributes

CLEFS = {"高音谱号": ("G", 2, 0), "高音谱号，低八度（男高音）": ("G", 2, -1), "低音谱号": ("F", 4, 0), "中音谱号": ("C", 3, 0), "次中音谱号": ("C", 4, 0),
         "高音谱号，高八度": ("G", 2, 1), "低音谱号，低八度": ("F", 4, -1)}


def _read(clef):
    sign = clef.findtext("sign")
    return sign, int(clef.findtext("line") or {"G": 2, "F": 4, "C": 3}.get(sign, 0)), int(clef.findtext("clef-octave-change") or 0)


def written(document, p, staff):
    """这条五线谱上写着的谱号：[(第几小节, 是不是在小节开头, 哪种, 元素, 装着它的 attributes)]。"""
    found = []
    for m, measure in enumerate(document.parts[p].findall("measure")):
        started = False
        for el in measure:
            started = started or el.tag == "note"
            if el.tag == "attributes":
                found += [(m, not started, _read(clef), clef, el) for clef in el.findall("clef") if (clef.get("number") or "1") == staff]
    return found


def clef_at(document, p, staff, m):
    """第 m 小节开头是什么谱号。"""
    return next((kind for at, opening, kind, *_ in reversed(written(document, p, staff)) if at < m or at == m and opening), ("G", 2, 0))


def set_clef(document, p, staff, m, kind):
    """第 m 小节开头换成 kind，一直管到下一个谱号。和前面一样的就不用写。"""
    now, many = written(document, p, staff), document.staves(p) > 1
    if clef_at(document, p, staff, m) == kind:
        raise EditError(Text("这里已经是这个谱号了"))
    before, measure = clef_at(document, p, staff, m - 1) if m else None, document.measure(p, m)
    inside = [kind for at, _, kind, *_ in now if at == m - 1]        # 前一小节中间换过
    before = inside[-1] if inside else before
    for at, opening, _, clef, holder in now:
        if at == m and opening:
            holder.remove(clef)
            if not len(holder):
                document.measure(p, at).remove(holder)
    if kind != before:
        _write_attributes(measure, [clef_of(kind, staff if many else None)])
        first = measure.find("attributes")
        items = sorted(first, key=attribute_place)
        for item in items:
            first.remove(item)
        first.extend(items)
    after = next(((at, opening, clef, holder, what) for at, opening, what, clef, holder in now if at > m or at == m and not opening), None)
    if after and after[4] == kind:           # 后面本来就要换成这个，不用再写一次
        after[3].remove(after[2])
    last = after[0] if after else len(document.parts[p].findall("measure")) - 1
    for i in range(m, last + 1):             # 符干朝哪边要重新看；一条谱上两个声部的时候，本来就分朝上朝下
        notes = [n for n in document.measure(p, i).findall("note") if staff_of(n) == staff]
        if len({voice_of(n) for n in notes}) < 2:
            for note in notes:
                drop(note, "stem")
    return []


def ask(app, document, p, staff, m):
    """返回 (第几小节, 哪种谱号)；取消就是 None。"""
    index, kinds = bar_index(document), list(CLEFS)
    now = clef_at(document, p, staff, m)
    form = Form(app, t("换谱号"), t("音高不变，只是换一种谱号来写。一直管到这一行下一个换谱号的地方。"))
    many = document.staves(p) > 1
    form.menu(document.title(p) + (t("，第 {number} 行", number=staff) if many else ""), [t(x) for x in kinds],
              next((i for i, x in enumerate(CLEFS.values()) if x == now), 0))
    begin = form.entry(t("从第几小节"), document.measure(p, m).get("number", str(m + 1)), 70)
    form.checks.append(lambda: "" if begin() in index else t("没有这个小节，请看一下小节号"))
    found = form.ask(t("换"))
    return found and (index[found[1]], CLEFS[kinds[found[0]]])


