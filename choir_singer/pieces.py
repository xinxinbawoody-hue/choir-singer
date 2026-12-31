"""一行谱里可以单独动的东西：符头、符干、加线、升降号、延音线、力度记号。

改了一个音，排版软件要零点几秒才排得好。这期间先在这里把它们挪到新的地方，和别的东西一起重画，画出来的和排好以后一模一样，
旧的样子一点也不会留下。规则（符干多长、加线多宽、升降号离多远）都和排版软件的一样。
"""
import re
from dataclasses import dataclass, replace

from . import beams
from .outlines import SIGNS, TAILS

SPACE = 180                                  # 五线谱两条线之间的距离，下面的数都是这个单位
HEAD = .72                                   # 平常的音符放大多少；倚音要小一些
STEM = 3.5 * SPACE                           # 符干多长
LEDGER = -48, 282, 22                        # 加线从符头左边多远到多远，多粗
WHOLE = 34                                   # 全音符的符头宽一些，加线也长一些
WIDE = 234                                   # 符头连符干有多宽
ASIDE, ASIDE_WHOLE = 216, 250                # 和弦里相差二度的两个符头，左右错开多远；没有符干的更远
UP, DOWN = 225, 9                            # 符干在一般的符头左边再往右多远：朝上、朝下
APART, FAR = 45, 71                          # 升降号和符头隔多远；符头有加线时隔多远


@dataclass(frozen=True)
class Piece:
    """一样东西。numbers 是它的坐标：

    glyph（符号）：x, y, 放大多少；line（直线）：x0, y0, x1, y1, 多粗；oval（附点）：x, y, 横竖半径, 边多粗；path（延音线）和 poly（符杠）：一串 x, y。
    """
    kind: str                                # head、rest、stem、flag、sign、dot、ledger、tie、bar（符杠）或 dynam
    owners: tuple                            # 属于哪些音；和弦的符干属于好几个
    staff: int                               # 第几条五线谱；不知道是 -1
    shape: str                               # glyph、line、oval、path 或 poly
    numbers: tuple
    glyph: tuple = ()                        # (轮廓, 变换)；path 是 (写法, 多粗)，坐标的地方是 {}
    beam: int = 0                            # 符干和横杠属于第几组连着的音；0 是没有连着
    color: str = ""                          # 平常是空的，跟别的一样黑

    def moved(self, dy):
        n = self.numbers
        n = {"glyph": lambda: (n[0], n[1] + dy, *n[2:]), "oval": lambda: (n[0], n[1] + dy, *n[2:]), "line": lambda: (n[0], n[1] + dy, n[2], n[3] + dy, n[4]),
             "path": lambda: tuple(v + dy if i % 2 else v for i, v in enumerate(n))}["path" if self.shape == "poly" else self.shape]()
        return replace(self, numbers=n)


def _tail(flag):
    """这个符尾是哪一种：(up 或 down, 多长的音)。"""
    plain = re.sub(r" ?([A-Z]) ?", r"\1", flag.glyph[0])
    return next((kind for kind, shape in TAILS.items() if shape == plain), None)


def tails(value):
    """给 _tip 用：0 没有符尾，1 有，2 很多。"""
    return 0 if ("up", value) not in TAILS else 2 if value in ("32nd", "64th") else 1


def _outside(y, staff):
    """符头要不要加线。staff 是 (最上面一条线, 最下面一条线)。"""
    return y <= staff[0] - SPACE + 1 or y >= staff[1] + SPACE - 1


def _rule_down(ys, staff):
    """没有写明方向的符干朝不朝下：看离中间那条线最远的音；上下一样远就看平均。"""
    middle, far = sum(staff) / 2, (min(ys) + max(ys)) / 2
    return far < middle - 1 or far <= middle + 1 and sum(ys) / len(ys) <= middle + 1


def _tip(y, down, staff, tail=0):
    """符干另一头在哪里：平常三格半，加线多的音要够到中间那条线。tail：有符尾；2 是朝下而且符尾多的，要更长。"""
    middle = sum(staff) / 2
    over = round((y - middle if down else middle - y) / SPACE * 2)
    if over >= 0 and tail < 2:               # 从中间那条线往外伸：越往外越短
        return y + (1 if down else -1) * max(STEM - 30 * (over + 1), 450 if not tail else 540 if down else 510)
    if not over and down:
        return y + STEM - 30 + SPACE / 2
    past = SPACE / 2 if tail else 0
    return max(y + STEM + (past if tail > 1 else 0), middle + past) if down else min(y - STEM, middle - past)


def _ledgers(heads, k, staff, stemmed):
    """这些符头要的加线。stemmed：哪些音有符干。"""
    lines = {}
    for head in heads:
        x, y = head.numbers[:2]
        ends = x + LEDGER[0], x + LEDGER[1] + (0 if head.owners[0] in stemmed else WHOLE)
        at = staff[0] - SPACE
        while at >= y - 1:
            lines.setdefault(round(at), []).append(ends)
            at -= SPACE
        at = staff[1] + SPACE
        while at <= y + 1:
            lines.setdefault(round(at), []).append(ends)
            at += SPACE
    return [Piece("ledger", (), k, "line", (min(ends)[0], y, max(e[1] for e in ends), y, LEDGER[2])) for y, ends in lines.items()]


def _sides(ys, down):
    """和弦里哪些符头要错到另一边：相差二度的一串，朝上从最下面数、朝下从最上面数，第二、第四个。ys 是 {音: 高度}。"""
    aside, before = {}, None
    for name in sorted(ys, key=ys.get, reverse=not down):
        near = before is not None and abs(ys[name] - ys[before]) < .75 * SPACE
        aside[name], before = near and not aside[before], name
    return aside


def _dots(ys, staff):
    """和弦里的附点写在哪几间：在间上的写在自己那间，在线上的写上面一间；有别的附点了就换。"""
    lines, taken = [], set()
    for y in sorted(ys, reverse=True):
        past = (y - staff[0]) % SPACE
        lines.append(y) if min(past, SPACE - past) < 1 else taken.add(round(y))
    free = lambda y, way: round(y + way * SPACE / 2) not in taken
    for easy in (True, False):
        for y in list(lines):
            way = next((way for way in ((-1,) if easy else (-1, 1, -3, 3, -5, 5)) if free(y, way)), None)
            if way:
                taken.add(round(y + way * SPACE / 2))
                lines.remove(y)
    return sorted(taken)


# 上下两个升降号隔 1、2、3……个半格时，可以比并排放再靠近多少；隔得更远就能在同一列
CLOSER = {(False, False): (0, 0, 0, 31, 63), (True, True): (0, 0, 114, 114, 114), (True, False): (0, 0, 0, 31), (False, True): (0, 0, 0, 32, 114)}


def _signs(signs, heads, rules):
    """和弦里的升降号从右往左排：最上面的、最下面的，再到中间的。rules 是加线。"""
    placed, waiting, up = [], sorted(signs, key=lambda p: p.numbers[1]), True
    while waiting:
        p, up = waiting.pop(0 if up else -1), not up
        _, y, size = p.numbers
        plain = re.sub(r" ?([A-Z]) ?", r"\1", p.glyph[0])
        kind = next((kind for kind, (shape, _) in SIGNS.items() if shape == plain), "sharp")
        flat, wide = kind.startswith("flat"), int(SIGNS[kind][1] * size)
        top, bottom = (y - 453 * size, y + 176 * size) if flat else (y - 334 * size, y + 334 * size)
        right = min([h.numbers[0] - APART for h in heads if h.numbers[1] + SPACE / 2 > top and h.numbers[1] - SPACE / 2 < bottom]
                    + [line.numbers[0] - LEDGER[0] - FAR for line in rules if top < line.numbers[1] < bottom])
        for other, x, soft in placed:
            far, closer = round(abs(other - y) / SPACE * 2), CLOSER[(soft, flat) if other < y else (flat, soft)]
            if far <= len(closer):
                right = min(right, x - 28 + closer[max(far, 1) - 1])
        placed.append((y, right - wide, flat))
        yield replace(p, numbers=(right - wide, y, size))


def _columns(origin, pieces, staves, events):
    """和弦里的音变成二度，或者不再是二度：符头左右错开的样子，还有升降号、附点跟着在哪里。返回 (新的一组, {音: 往右挪了多少})。"""
    done, extra, slid, seen, stemmed = {}, [], {}, set(), {name for p in pieces if p.kind == "stem" for name in p.owners}
    for names in events:
        heads = {p.owners[0]: p for p in pieces if p.kind == "head" and p.owners[0] in names}
        stem = next((p for p in pieces if p.kind == "stem" and set(p.owners) & set(names)), None)
        if len(heads) == 1 and not stem:     # 全音符的和弦没有符干把它们连在一起：同一列的就是
            (one,) = heads.values()
            heads = {p.owners[0]: p for p in pieces if p.kind == "head" and p.staff == one.staff and p.owners[0] not in stemmed and abs(p.numbers[0] - one.numbers[0]) <= ASIDE_WHOLE + 1}
            if tuple(heads) in seen:
                continue
            seen.add(tuple(heads))
        if len(heads) < 2 or len({p.staff for p in heads.values()}) > 1 or next(iter(heads.values())).numbers[2] < HEAD - .01:
            continue
        staff = staves[next(iter(heads.values())).staff]
        old = {p.owners[0]: p for p in origin if p.kind == "head" and p.owners[0] in heads}
        ys = {name: p.numbers[1] for name, p in heads.items()}
        if stem:
            down, apart = stem.numbers[3] > stem.numbers[1], ASIDE
            base = stem.numbers[0] - (DOWN if down else UP)
        else:
            was = [p.numbers[1] for p in old.values()]
            base, apart = (max if _rule_down(was, staff) else min)(p.numbers[0] for p in old.values()), ASIDE_WHOLE
            down = _rule_down(ys.values(), staff)
        sides = _sides(ys, down)
        for name, p in heads.items():
            x = base + (0 if not sides[name] else -apart if down else apart)
            if abs(x - p.numbers[0]) > 1:
                done[id(p)] = replace(p, numbers=(x, *p.numbers[1:]))
            slid[name] = x - old[name].numbers[0]
        placed = [done.get(id(p), p) for p in heads.values()]
        xs, rules = [p.numbers[0] for p in placed], _ledgers(placed, 0, staff, ())
        signs = [p for p in pieces if p.kind == "sign" and p.owners[0] in heads]
        done.update((id(p), None) for p in signs)
        extra += _signs(signs, placed, rules)
        dots = [p for p in pieces if p.kind == "dot" and set(p.owners) & set(names)]
        if dots:
            move = max(xs) - max(p.numbers[0] for p in old.values())
            done.update((id(p), None) for p in dots)
            first = {round(p.numbers[0]): p for p in dots}
            extra += [replace(p, numbers=(p.numbers[0] + move, y, *p.numbers[2:])) for p in first.values() for y in _dots(ys.values(), staff)]
    return [q for p in pieces for q in (done.get(id(p), p),) if q is not None] + extra, slid


def shift(pieces, staves, changes, stems={}):
    """把一些音挪到新的高度。changes 是 {音: (往下几个半格, 新的升降号)}，staves 是每条五线谱的 (最上面一条线, 最下面一条线)，
    stems 是谱子里写明了符干方向的音：{音: "up" 或 "down"}。返回新的一组。"""
    was = [p.numbers[:2] for p in pieces if p.kind == "head"]
    pieces = origin = list(pieces)
    events = {}                              # 和弦里的音一起管：(音, ...) -> 里面改了的
    for name in changes:
        mine = [p.owners for p in pieces if name in p.owners]
        if mine:
            events.setdefault(max(mine, key=len), []).append(name)
    crossed = {}                             # 第几条谱 -> 动过的符头左边在哪里
    moves = []                               # (符头的 x, 原来的 y, 往下多少, 符干翻过去了没有)
    for names in events:
        own = [p for p in pieces if set(p.owners) & set(names)]
        heads = [p for p in own if p.kind == "head"]
        if not heads:
            continue
        k, small, staff = heads[0].staff, heads[0].numbers[2] < HEAD - .01, staves[heads[0].staff]
        before = {p.owners[0]: p.numbers[1] for p in heads}
        dy = {name: changes[name][0] * SPACE / 2 if name in changes else 0 for name in before}
        made = []
        for p in own:
            name = p.owners[0]
            if p.kind == "head":
                made.append(p.moved(dy[name]))
            elif p.kind == "sign":           # 下面重新写
                if name not in changes:
                    made.append(p)
            elif p.kind == "dot":            # 和弦里的附点跟着离它最近的音
                name = min(before, key=lambda n: abs(before[n] - p.numbers[1]))
                if not dy[name]:
                    made.append(p)
                    continue
                y, on_line = before[name] + dy[name], (before[name] + dy[name] - staff[0]) % SPACE
                made.append(p.moved(y - (SPACE / 2 if min(on_line, SPACE - on_line) < 1 else 0) - p.numbers[1]))
        now = [p for p in made if p.kind == "head"]
        for p in now:
            name, (x, y, size) = p.owners[0], p.numbers
            sign = changes[name][1] if name in changes else ""
            if sign in SIGNS:
                shape, wide = SIGNS[sign]
                gap = FAR if _outside(y, staff) and not small else APART
                made.append(Piece("sign", (name,), k, "glyph", (x - int(wide * size + gap * size / HEAD), y, size), (shape, "scale(1,-1)")))
        old, new = sorted(before.values()), sorted(p.numbers[1] for p in now)
        stem, flags = next((p for p in own if p.kind == "stem"), None), [p for p in own if p.kind == "flag"]
        flipped = False
        if stem:
            x0, y0, x1, y1, thick = stem.numbers
            down = y1 > y0
            root = (new[0] - old[0]) if down else (new[-1] - old[-1])        # 从离另一头最远的那个音画起
            if small:
                stem, flags = stem.moved(root), [p.moved(root) for p in flags]
            elif stem.beam:                  # 另一头等横杠定了再说，见 _beams
                stem = replace(stem, numbers=(x0, y0 + root, x1, y1, thick))
            else:
                kind = _tail(flags[0]) if flags else None
                turn = (kind or not flags) and down == _rule_down(old, staff) and not any(n in stems for n in names)
                base = y0 + root
                if turn and _rule_down(new, staff) != down:
                    over = base - (new[0] if down else new[-1])
                    flipped, down = True, not down
                    x0 = x1 = x0 + (DOWN - UP if down else UP - DOWN)
                    base = (new[0] if down else new[-1]) - over
                tail = tails(kind[1]) if kind else len(flags)
                tip = _tip(new[-1] if down else new[0], down, staff, tail)
                stem = replace(stem, numbers=(x0, base, x1, tip, thick))
                flags = [replace(p, numbers=(x0 - 9, tip, *p.numbers[2:]), glyph=(TAILS["down" if down else "up", kind[1]], *p.glyph[1:])) if flipped else p.moved(tip - y1) for p in flags]
        gone = {id(p) for p in own}
        pieces = [p for p in pieces if id(p) not in gone] + made + ([stem] if stem else []) + flags
        moves += [(p.numbers[0], before[p.owners[0]], dy[p.owners[0]], flipped) for p in heads if dy[p.owners[0]] or flipped]
        if not small:
            crossed.setdefault(k, set()).update(p.numbers[0] for p in heads)
    pieces, moves = _beams(origin, pieces, staves, moves, stems)
    pieces, slid = _columns(origin, pieces, staves, events)
    slid = {p.numbers[:2]: slid[p.owners[0]] for p in origin if p.kind == "head" and slid.get(p.owners[0])}
    stemmed = {name for p in pieces if p.kind == "stem" for name in p.owners}
    for k, xs in crossed.items():
        near = lambda left, right: any(left < x + LEDGER[1] and right > x + LEDGER[0] for x in xs)
        pieces = [p for p in pieces if not (p.kind == "ledger" and p.staff == k and near(p.numbers[0], p.numbers[2]))]
        beside = [p for p in pieces if p.kind == "head" and p.staff == k and p.numbers[2] > HEAD - .01 and near(p.numbers[0] + LEDGER[0], p.numbers[0] + LEDGER[1])]
        columns = []                         # 一上一下叠在一起的符头共用加线
        for p in sorted(beside, key=lambda p: p.numbers[0]):
            if columns and p.numbers[0] < columns[-1][0].numbers[0] + 260:
                columns[-1].append(p)
            else:
                columns.append([p])
        pieces += [line for column in columns for line in _ledgers(column, k, staves[k], stemmed)]
    return [_tied(p, was, moves, slid) if p.kind == "tie" else p for p in pieces]


def _beams(origin, pieces, staves, moves, stems):
    """动过的音要是连着横杠，把横杠和这一组的符干都换到新的地方。origin 是动以前的。"""
    places = lambda some: {p.owners: p for p in some if p.kind == "stem" and p.beam}
    before, after = places(origin), places(pieces)
    heads = [{p.owners[0]: p for p in some if p.kind == "head"} for some in (origin, pieces)]
    done = {}
    for beam in {p.beam for owners, p in before.items() if any(heads[0][n] != heads[1][n] for n in owners if n in heads[0])}:
        group = sorted((p for p in before.values() if p.beam == beam), key=lambda p: p.numbers[0])
        bars = [p for p in origin if p.kind == "bar" and p.beam == beam]
        own = [[found[n] for n in p.owners if n in found] for found in heads for p in group]
        downs = {p.numbers[3] > p.numbers[1] for p in group}
        if len(group) < 2 or not bars or not all(own) or len(downs) > 1 or own[0][0].numbers[2] < HEAD - .01 or len({p.staff for p in group}) > 1:
            continue
        up, top, main = -1 if downs.pop() else 1, staves[group[0].staff][0], bars[0].numbers
        slope = (main[3] - main[1]) / (main[2] - main[0])
        edge = lambda x: main[1] + slope * (x - main[0])                     # 横杠外面那条边，y 朝下
        black = round(abs(main[5] - main[3]))
        away = lambda p: round(abs(p.numbers[1] - edge(p.numbers[0])))       # 这一条离最外面那条多远
        white = min((away(p) for p in bars if away(p) > black), default=black * 1.5) - black
        covers = lambda p, x: min(p.numbers[::2]) - 15 <= x <= max(p.numbers[::2]) + 15
        xs = [round(p.numbers[0]) for p in group]
        many = [len({round(away(p) / 20) for p in bars if covers(p, x)}) for x in xs]
        if not all(1 <= n <= 8 for n in many):
            continue
        old, new = ([beams.Stand(x, *(round(top - f(h.numbers[1] for h in hs)) for f in (min, max)), n) for x, hs, n in zip(xs, some, many)]
                    for some in (own[:len(group)], own[len(group):]))
        told = {stems[n] for p in group for n in p.owners if n in stems}
        turned = up if len(told) > 1 or not told and beams.place(old) != up else beams.place(new) if not told else 1 if "up" in told else -1
        drawn = [top - edge(x) for x in (xs[0], xs[-1])]
        y, tilt = beams.line(old, up, black, white)
        extra = [d - v for d, v in zip(drawn, (y, y + tilt * (xs[-1] - xs[0])))]             # 平常是零；让开了别的东西就不是
        aside = 0
        if turned != up:
            aside, extra = (UP - DOWN) * turned, (0, 0)
            for s in new:
                s.x += aside
        y, tilt = beams.line(new, turned, black, white)
        y, tilt = y + extra[0], tilt + (extra[1] - extra[0]) / (xs[-1] - xs[0])
        fresh = lambda x: top - (y + tilt * (x - xs[0]))                     # 新的那条边
        change = lambda x, v: fresh(x) + (v - edge(x)) * (1 if turned == up else -1)
        for p in bars:
            done[id(p)] = replace(p, numbers=tuple(round(change(p.numbers[i - 1], v)) if i % 2 else v + aside for i, v in enumerate(p.numbers)))
        for p in group:
            now = after[p.owners]
            x0, y0, x1, y1, thick = now.numbers
            if turned != up:                 # 从和弦另一头的音画起
                was, here = ([found[n].numbers[1] for n in p.owners] for found in heads)
                root = (max if up > 0 else min)(was) - p.numbers[1]
                y0 = (min if up > 0 else max)(here) + root
            done[id(now)] = replace(now, numbers=(x0 + aside, y0, x1 + aside, round(change(x0, p.numbers[3])), thick))
        if turned != up:
            names = [n for p in group for n in p.owners]
            spots = {heads[0][n].numbers[:2] for n in names}
            moves = [m for m in moves if m[:2] not in spots] + [
                (*heads[0][n].numbers[:2], heads[1][n].numbers[1] - heads[0][n].numbers[1], True) for n in names]
    return [done.get(id(p), p) for p in pieces], moves


TIES = ((271, 45), (108, 140), (271, 200), (271, 110), (361, 45), (600, 45))              # 延音线从符头右边、上下多远开始：平常、很短、让开别的、有附点


def _tied(tie, heads, moves, slid):
    """延音线跟着它两头的音走。heads 是动以前的符头，slid 是往旁边错开了的：{动以前在哪里: 往右多少}。"""
    n = tie.numbers
    if not any(n[0] - 1000 < move[0] < n[6] + 1000 for move in (*moves, *slid)):       # 动过的音离得远，不用细看
        return tie
    heads = [head for head in heads if n[0] - 1000 < head[0] < n[6] + 1000]
    aside = []
    for x, y, side in ((n[0], n[1], 1), (n[6], n[7], -1)):
        def far(head):                       # 结尾的地方和开头左右对称
            dx, dy = (x - head[0]) if side > 0 else (head[0] + WIDE - x), abs(y - head[1])
            return min(abs(dx - a) + 3 * abs(dy - b) for a, b in TIES)
        nearest = min(heads, key=far, default=None)
        aside.append((slid.get(nearest, 0) if nearest and far(nearest) < 120 else 0, nearest if nearest and far(nearest) < 120 else None))
    if any(dx for dx, _ in aside):
        (left, _), (right, _) = aside
        tie = replace(tie, numbers=tuple(v if i % 2 else v + left + (right - left) * (v - n[0]) / (n[6] - n[0]) for i, v in enumerate(n)))
    for _, nearest in aside:
        found = next((move for move in moves if move[:2] == nearest), None)
        if found:
            _, middle, dy, flipped = found
            if flipped:
                tie = replace(tie, numbers=tuple(2 * middle - v if i % 2 else v for i, v in enumerate(tie.numbers)))
            return tie.moved(dy)
    return tie


def tint(pieces, chosen, color):
    """把 chosen 说是的那些换个颜色。"""
    return [replace(p, color=color) if chosen(p) else p for p in pieces]
