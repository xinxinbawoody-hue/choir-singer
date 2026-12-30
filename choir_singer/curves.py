"""延音线和连音线的样子：和弦里的几条互相分开；用户自己拖过的照拖的来。

拖过的记在 MusicXML 的 slur 和 tied 里：relative-x/y 是这一头挪了多少，开头那个的 bezier-y 是中间鼓起来多少，
都是十分之一个谱线间，往上是正的，都从自动排好的样子算起。id 以 moved 开头的才是我们写的，别的软件写的位置在这里不准，不用。
"""
import re

SPACE = 180                                  # Verovio 的 SVG 里，两条谱线之间是多少
MINE = "moved"
FIELDS = "relative-x", "relative-y", "bezier-y"
DRAWN = re.compile(r'(<g [^>]*?class="(tie|slur)([^"]*)"[^>]*?data-startid="#([^"]*)" data-endid="#([^"]*)"[^>]*>\s*<path d=")M(-?\d+),(-?\d+) C(-?\d+),(-?\d+) (-?\d+),(-?\d+) (-?\d+),(-?\d+) C(-?\d+),(-?\d+) (-?\d+),(-?\d+) (-?\d+),(-?\d+)(")')
RING = re.compile(r'(<g [^>]*?class="lv"[^>]*>\s*<path d=")M(-?\d+),(-?\d+) C-?\d+,(-?\d+)[^"]*"')


def _key(note, item):
    """头和尾靠什么对上：延音线看音高，连音线看号码。"""
    pitch = tuple(note.findtext(x) or "" for x in ("pitch/step", "pitch/alter", "pitch/octave", "staff"))
    return ("tie", *pitch) if item.tag == "tied" else ("slur", item.get("number", "1"))


def pairs(part):
    """一个声部里所有的线：[(tie 或 slur, 开头的音, 它的元素, 结尾的音, 它的元素)]。"""
    found, opened = [], {}
    for note in part.iter("note"):
        items = [(_key(note, x), x) for kind in ("tied", "slur") for x in note.findall("notations/" + kind)]
        for key, item in items:
            if item.get("type") == "stop" and key in opened:
                found.append((key[0], *opened.pop(key), note, item))
        opened |= {key: (note, item) for key, item in items if item.get("type") == "start"}
    return found


def loose(root):
    """有头没有尾的延音线（例如接到另一行谱上去的）：只画短短的一截。Verovio 会拿它去接很远的、别的声部的音。"""
    for part in root.iter("part"):
        whole = {id(x) for line in pairs(part) for x in (line[2], line[4])}
        for notations in part.iter("notations"):
            for item in [x for x in notations.findall("tied") if id(x) not in whole and x.get("type") in ("start", "stop")]:
                if item.get("type") == "start":
                    item.set("type", "let-ring")
                else:
                    notations.remove(item)


def _shift(item):
    return tuple(float(item.get(name) or 0) if (item.get("id") or "").startswith(MINE) else 0 for name in FIELDS)


def read(root):
    """({(tie 或 slur, 开头的音, 结尾的音): (头挪了多少 x, y, 尾 x, y, 鼓起来多少)}, {音: 同一个和弦里有延音线的音})。"""
    moved, chords = {}, {}
    for part in root.iter("part"):
        for kind, first, a, last, b in pairs(part):
            shift = *_shift(a)[:2], *_shift(b)[:2], _shift(a)[2]
            if any(shift):
                moved[kind, first.get("id"), last.get("id")] = shift
        group = []
        for note in part.iter("note"):
            if note.find("chord") is None:
                group = []
            if any(x.get("type") == "start" for x in note.findall("notations/tied")):
                group.append(note.get("id"))
                chords[note.get("id")] = group
    return moved, {name: group for name, group in chords.items() if len(group) > 1}


def shape(svg, given):
    """照 read 给的，重画一页里的线。"""
    moved, chords = given
    level = {}                               # 和弦里的每条延音线在多高、朝哪边
    for m in DRAWN.finditer(svg) if chords else ():
        if m[2] == "tie" and m[4] in chords:
            level[m[4], "spanning" in m[3]] = int(m[7]), int(m[9]) < int(m[7])

    def draw(m):
        kind, start, end = m[2], m[4], m[5]
        spots = [(int(m[i]), int(m[i + 1])) for i in range(6, 20, 2)]
        (x0, y0), (x1, _) = spots[0], spots[3]
        if kind == "tie":
            up, wide = spots[1][1] < y0, (x1 - x0) / SPACE
            tall = min(max(.62 + .035 * wide, .7), 1.2)                 # 长的线鼓得高一点，不会和谱线混在一起
            beside = [level.get((name, "spanning" in m[3]), (y0, None)) for name in chords.get(start, ())]
            heads = sorted({y0, *(y for y, way in beside if way == up and (y > y0) == up)}, key=lambda y: abs(y - y0))
            tall += .22 * sum(abs(b - a) < .8 * SPACE for a, b in zip(heads, heads[1:]))         # 二度挨得很近：外面这条鼓得更高，中间看得见空
            thick, way = min(.27, .13 + .02 * wide), -SPACE * 4 / 3 if up else SPACE * 4 / 3
            reach = min(.25 * (x1 - x0), 2.4 * SPACE)
            near, far = y0 + way * (tall - thick), y0 + way * tall
            spots = [(x0, y0), (x0 + reach, near), (x1 - reach, near), (x1, y0), (x1 - reach, far), (x0 + reach, far), (x0, y0)]
        if (kind, start, end) in moved:
            sx, sy, ex, ey, bulge = (n * SPACE / 10 for n in moved[kind, start, end])
            which = _which(svg, m[1], m[3], end)
            sx, sy, ex, ey = (sx, sy) * (which != "last") + (0, 0) * (which == "last") + (ex, ey) * (which != "first") + (0, 0) * (which == "first")
            spots = [(x + sx * (1 - k) + ex * k, y - sy * (1 - k) - ey * k - bulge * 4 / 3 * (0 < k < 1)) for (x, y), k in zip(spots, (0, .25, .75, 1, .75, .25, 0))]
        a, b, c, d, e, f, g = (f"{x:.0f},{y:.0f}" for x, y in spots)
        return f"{m[1]}M{a} C{b} {c} {d} C{e} {f} {g}{m[20]}"
    def ring(m):                             # 没有接到别的音的：Verovio 画得只有一点点
        x, y, way = int(m[2]) + 20, int(m[3]), 1 if int(m[4]) > int(m[3]) else -1
        return f"{m[1]}M{x},{y} C{x + 60},{y + way * 85} {x + 180},{y + way * 85} {x + 240},{y} C{x + 180},{y + way * 120} {x + 60},{y + way * 120} {x},{y}\""
    return RING.sub(ring, DRAWN.sub(draw, svg))


def _which(svg, head, more, end):
    """这一段是整条线（whole），还是换行以后的后一段（last）、换行之前的前一段（first）。"""
    if "spanning" in more:
        return "last"
    name = re.search('id="([^"]*)"', head)
    return "first" if name and f"id-{name[1]} spanning" in svg or f'<g id="{end}"' not in svg else "whole"


def find(svg):
    """重画好的一页里的线：{(tie 或 slur, 开头的音, 结尾的音, 哪一段): (左 x, y, 中间 x, y, 右 x, y)}，按画的顺序。"""
    found = {}
    for m in DRAWN.finditer(svg):
        v = [int(x) for x in m.groups()[5:19]]
        middle = [(v[i] + 3 * (v[i + 2] + v[i + 8] + v[i + 4] + v[i + 10]) / 2 + v[i + 6]) / 8 for i in (0, 1)]
        found[m[2], m[4], m[5], _which(svg, m[1], m[3], m[5])] = v[0], v[1], *middle, v[6], v[7]
    return found


def _line(document, key):
    kind, start, end = key[:3]
    part = document.parts[document.place[start][0]]
    return next(x for x in pairs(part) if x[0] == kind and x[1].get("id") == start and x[3].get("id") == end)


def flip(document, key, up):
    """翻到音的上面（up）或下面。"""
    line = _line(document, key)
    line[2].attrib.pop("placement", None)
    line[2].set("orientation", "over" if up else "under")
    if (line[2].get("id") or "").startswith(MINE):
        move(document, key, None)            # 原来挪的是照着另一边挪的
    return list(key[1:3])


def move(document, key, shift):
    """用户拖过一条线。key 是 (tie 或 slur, 开头的音, 结尾的音)，shift 是这一次又挪了多少，None 是放回自动的位置。"""
    kind, start, end = key[:3]
    line = _line(document, key)
    a, b = line[2], line[4]
    before = *_shift(a)[:2], *_shift(b)[:2], _shift(a)[2]
    now = [0] * 5 if shift is None else [round(x + y, 1) for x, y in zip(before, shift)]
    for item, values in (a, (now[0], now[1], now[4])), (b, (now[2], now[3], 0)):
        for name in ("default-x", "default-y", *FIELDS, "bezier-x", *(["id"] if (item.get("id") or "").startswith(MINE) else [])):
            item.attrib.pop(name, None)
        if any(now):
            # id 整份谱子里不能重复
            item.set("id", f"{MINE}-{kind}-{item.get('type')}-{line[1 if item is a else 3].get('id')}" + ("-" + item.get("number") if item.get("number") else ""))
            for name, value in zip(FIELDS, values):
                if value:
                    item.set(name, f"{value:g}")
    return [start, end]


def drop(document, key):
    """去掉一条线。"""
    kind, start, end = key[:3]
    if kind == "tie":
        document._untie(document.notes[start], "start")
        document._write_accidentals(*document.place[end])
    else:
        document._slur(document.place[start][0], document.notes[start].findtext("voice") or "1", document.notes[start], document.notes[end])
    return [start, end]
