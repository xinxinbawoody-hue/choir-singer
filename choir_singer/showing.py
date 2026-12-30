"""只看几个声部：别的声部从屏幕上的五线谱里收起来。只影响看，谱子、声音和导出的都不变。"""
import copy
from fractions import Fraction

from . import extract, shared
from .marks import timed


def keep(root, unseen):
    """把编号在 unseen 里的声部从要排的谱子里拿掉。它们上面写给大家看的速度、排练号、反复和换行，挪到留下的第一个声部上。"""
    parts = root.findall("part")
    gone = [part for part in parts if part.get("id") in unseen]
    if not gone or len(gone) == len(parts):
        return
    first = next(part for part in parts if part not in gone)
    have = {(m, beat, str(extract._same(x))) for m, beat, _, x in timed(first)}
    moved = {}
    for part in gone:
        extract._barlines(part, first)
        for m, beat, _, x in timed(part):
            what = m, beat, str(extract._same(x))
            if x.tag == "direction" and extract._for_all(x) and what not in have:
                have.add(what)
                moved.setdefault(m, []).append((beat, copy.deepcopy(x)))
        root.remove(part)
    bars = first.findall("measure")
    if parts[0] in gone:                     # 自己加的换行换页写在最上面的声部里
        for old, new in zip(parts[0].findall("measure"), bars):
            for item in reversed(old.findall("print")):
                new.insert(0, item)
    unit = 1
    for m, measure in enumerate(bars):
        unit = int(measure.findtext("attributes/divisions") or unit)
        for beat, direction in moved.get(m, ()):
            _put(measure, beat * unit, direction)
    listed = root.find("part-list")
    for item in listed.findall("score-part"):
        if item.get("id") in unseen:
            listed.remove(item)
    extract._groups(listed)


def _put(measure, at, direction):
    """把 direction 放在第一个不早于 at 的音前面。"""
    for tag in ("staff", "voice", "offset"):
        for item in direction.findall(tag):
            direction.remove(item)
    now = Fraction(0)
    for i, el in enumerate(measure):
        if now >= at and el.tag in ("note", "backup", "forward") and el.find("chord") is None:
            measure.insert(i, direction)
            return
        if el.tag == "backup":
            break
        if el.tag == "forward" or el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
            now += int(el.findtext("duration") or 0)
    else:
        i = len(measure)
    measure.insert(i, direction)


def ids(document):
    return [part.get("id") for part in document.parts]


def unseen(app):
    """现在收起来的是第几个声部。全收起来了就等于没收。"""
    if not app.work.unseen or not app.document:
        return set()
    found = {p for p, name in enumerate(ids(app.document)) if name in app.work.unseen}
    return found if len(found) < len(app.document.parts) else set()


def condensed(app):
    """一行谱里整条都空着的谱表收不收起来。没选过的话，SA、TB 另外写在一行的谱子才收：那种谱子总有一半是空的。"""
    if app.work.hide_choice or not app.document:
        return app.work.hide_choice == 2
    titles = [app.document.title(p) for p in range(len(app.document.parts))]
    return len(titles) > 2 and any(shared.members(title) for title in titles) and any(len(shared.parts_of(title)) == 1 for title in titles)


def alone(app):
    """排练时只留自己的声部和钢琴，该收起哪几个。"""
    mine = set().union(*(app._parts_of(row) for row in app.rows if row.line.key in app.work.mine))
    return {app._part_of(row) for row in app.rows if not row.line.piano}.union(*(app._parts_of(row) for row in app.rows)) - mine - {app._part_of(row) for row in app.rows if row.line.piano} if mine else set()


def ask(app):
    """挑要看哪几个声部的窗口。返回 {收起来的是第几个}；取消是 None。"""
    from .i18n import t
    now = unseen(app)
    found = extract.pick(app, extract.names(app.document.root), t("只看几个声部"), t("在五线谱上看哪些声部？"),
                         t("没勾的先从屏幕上收起来，照样会唱、会导出，谱子也不会变。随时可以再打开。"), t("好"),
                         [p not in now for p in range(len(app.document.parts))])
    return {p for p in range(len(app.document.parts)) if p not in found} if found else None
