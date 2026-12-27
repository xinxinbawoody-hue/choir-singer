"""一行谱里可以单独动的东西：符头、符干、加线、升降号、延音线、力度记号。

改了一个音，排版软件要零点几秒才排得好。这期间先在这里把它们挪到新的地方，和别的东西一起重画，画出来的和排好以后一模一样，
旧的样子一点也不会留下。规则（符干多长、加线多宽、升降号离多远）都和排版软件的一样。
"""
import re
from dataclasses import dataclass, replace

SPACE = 180                                  # 五线谱两条线之间的距离，下面的数都是这个单位
HEAD = .72                                   # 平常的音符放大多少；倚音要小一些
STEM = 3.5 * SPACE                           # 符干多长
LEDGER = -53, 269, 22                        # 加线从符头左边多远到多远，多粗
APART, FAR = 44, 70                          # 升降号和符头隔多远；符头有加线时隔多远

# 升降号的样子（Leipzig 字体，SIL 开放字体许可）：MusicXML 里的名字 -> (轮廓, 多宽)；y 朝上
_FLAT = ("M20 110Q74 137 113 137Q142 137 167 124Q190 112 194 86L198 61Q198 22 153 -28Q104 -81 88 -96L0 -175L0 469L20 469L20 110Z"
         "M90 106Q54 106 20 77L20 -117Q63 -74 91 -33Q123 16 123 51Q124 60 124 71Q124 89 113 101L105 104L90 106Z")
SIGNS = {
    "sharp": ("M136 186L136 355L153 355L153 191L197 205L197 114L153 100L153 -65L197 -53L197 -144L153 -157L153 -312L136 -312L136 -162"
              "L60 -184L60 -339L43 -339L43 -190L0 -203L0 -113L43 -99L43 68L0 54L0 146L43 159L43 328L60 328L60 165L136 186Z"
              "M60 73L60 -94L136 -72L136 96L60 73Z", 197),
    "flat": (_FLAT, 198),
    "natural": ("M0 -188L0 351L18 351L18 160L157 182Q157 182 157 -351L140 -351L140 -165L0 -188ZM18 -100L140 -83L140 93L18 74L18 -100Z", 157),
    "double-sharp": ("M0 120L74 120L74 66L89 49L168 49L183 65L183 120L257 120L257 48L198 48L173 20L173 -18L198 -50L257 -50L257 -120L182 -120"
                     "L182 -65L168 -50L88 -50L74 -65L74 -120L0 -120L0 -48L60 -48L86 -18L86 20L58 49L0 49L0 120Z", 257),
    "flat-flat": (_FLAT + re.sub(r"(-?\d+) (-?\d+)", lambda m: f"{int(m[1]) + 190} {m[2]}", _FLAT), 388)}


@dataclass(frozen=True)
class Piece:
    """一样东西。numbers 是它的坐标：

    glyph（符号）：x, y, 放大多少；line（直线）：x0, y0, x1, y1, 多粗；oval（附点）：x, y, 横竖半径, 边多粗；path（延音线）：一串 x, y。
    """
    kind: str                                # head、rest、stem、flag、sign、dot、ledger、tie 或 dynam
    owners: tuple                            # 属于哪些音；和弦的符干属于好几个
    staff: int                               # 第几条五线谱；不知道是 -1
    shape: str                               # glyph、line、oval 或 path
    numbers: tuple
    glyph: tuple = ()                        # (轮廓, 变换)；path 是 (写法, 多粗)，坐标的地方是 {}
    beamed: bool = False
    color: str = ""                          # 平常是空的，跟别的一样黑

    def moved(self, dy):
        n = self.numbers
        n = {"glyph": lambda: (n[0], n[1] + dy, *n[2:]), "oval": lambda: (n[0], n[1] + dy, *n[2:]), "line": lambda: (n[0], n[1] + dy, n[2], n[3] + dy, n[4]),
             "path": lambda: tuple(v + dy if i % 2 else v for i, v in enumerate(n))}[self.shape]()
        return replace(self, numbers=n)


def _outside(y, staff):
    """符头要不要加线。staff 是 (最上面一条线, 最下面一条线)。"""
    return y <= staff[0] - SPACE + 1 or y >= staff[1] + SPACE - 1


def _rule_down(y, staff):
    """没有写明方向的符干朝不朝下。"""
    return y <= sum(staff) / 2 + 1


def _tip(y, down, staff):
    """符干另一头在哪里：平常三格半，加线多的音要够到中间那条线。"""
    middle = sum(staff) / 2
    if abs(y - middle) < 1 and down:
        return y + STEM - 30
    return max(y + STEM, middle) if down else min(y - STEM, middle)


def _ledgers(heads, k, staff):
    """这些符头要的加线。"""
    lines = {}
    for head in heads:
        x, y = head.numbers[:2]
        at = staff[0] - SPACE
        while at >= y - 1:
            lines.setdefault(round(at), []).append(x)
            at -= SPACE
        at = staff[1] + SPACE
        while at <= y + 1:
            lines.setdefault(round(at), []).append(x)
            at += SPACE
    return [Piece("ledger", (), k, "line", (min(xs) + LEDGER[0], y, max(xs) + LEDGER[1], y, LEDGER[2])) for y, xs in lines.items()]


def shift(pieces, staves, changes):
    """把一些音挪到新的高度。changes 是 {音: (往下几个半格, 新的升降号)}，staves 是每条五线谱的 (最上面一条线, 最下面一条线)。返回新的一组。"""
    was = [p.numbers[:2] for p in pieces if p.kind == "head"]
    pieces = list(pieces)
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
                made.append(Piece("sign", (name,), k, "glyph", (x - (wide * size + gap * size / HEAD), y, size), (shape, "scale(1,-1)")))
        old, new = sorted(before.values()), sorted(p.numbers[1] for p in now)
        stem, flags = next((p for p in own if p.kind == "stem"), None), [p for p in own if p.kind == "flag"]
        flipped = False
        if stem:
            x0, y0, x1, y1, thick = stem.numbers
            down = y1 > y0
            root = (new[0] - old[0]) if down else (new[-1] - old[-1])        # 从离另一头最远的那个音画起
            if small:
                stem, flags = stem.moved(root), [p.moved(root) for p in flags]
            elif stem.beamed:                # 连着的横杠还没有动
                stem = replace(stem, numbers=(x0, y0 + root, x1, y1, thick))
            else:
                turn = len(heads) == 1 and not flags and down == _rule_down(old[0], staff)
                base = y0 + root
                if turn and _rule_down(new[0], staff) != down:
                    flipped, down = True, not down
                    x0 = x1 = 2 * heads[0].numbers[0] + 226 - x0
                    base = 2 * new[0] - base
                tip = _tip(new[-1] if down else new[0], down, staff)
                stem, flags = replace(stem, numbers=(x0, base, x1, tip, thick)), [p.moved(tip - y1) for p in flags]
        gone = {id(p) for p in own}
        pieces = [p for p in pieces if id(p) not in gone] + made + ([stem] if stem else []) + flags
        moves += [(p.numbers[0], before[p.owners[0]], dy[p.owners[0]], flipped) for p in heads if dy[p.owners[0]] or flipped]
        if not small:
            crossed.setdefault(k, set()).update(p.numbers[0] for p in heads)
    for k, xs in crossed.items():
        near = lambda left, right: any(left < x + LEDGER[1] and right > x + LEDGER[0] for x in xs)
        pieces = [p for p in pieces if not (p.kind == "ledger" and p.staff == k and near(p.numbers[0], p.numbers[2]))]
        beside = [p for p in pieces if p.kind == "head" and p.staff == k and p.numbers[2] > HEAD - .01 and near(p.numbers[0] + LEDGER[0], p.numbers[0] + LEDGER[1])]
        columns = []                         # 一上一下叠在一起的符头共用加线
        for p in sorted(beside, key=lambda p: p.numbers[0]):
            if columns and p.numbers[0] < columns[-1][-1].numbers[0] + 250:
                columns[-1].append(p)
            else:
                columns.append([p])
        pieces += [line for column in columns for line in _ledgers(column, k, staves[k])]
    return [_tied(p, was, moves) if p.kind == "tie" else p for p in pieces]


TIES = ((271, 45), (108, 140), (271, 200), (271, 110), (361, 45), (600, 45))              # 延音线从符头右边、上下多远开始：平常、很短、让开别的、有附点


def _tied(tie, heads, moves):
    """延音线跟着它两头的音走。heads 是动以前的符头。"""
    n = tie.numbers
    for x, y, side in ((n[0], n[1], 1), (n[6], n[7], -1)):
        def far(head):                       # 结尾的地方和开头左右对称
            dx, dy = (x - head[0]) if side > 0 else (head[0] + 226 - x), abs(y - head[1])
            return min(abs(dx - a) + 3 * abs(dy - b) for a, b in TIES)
        nearest = min(heads, key=far, default=None)
        found = next((move for move in moves if move[:2] == nearest), None) if nearest and far(nearest) < 120 else None
        if found:
            _, middle, dy, flipped = found
            if flipped:
                tie = replace(tie, numbers=tuple(2 * middle - v if i % 2 else v for i, v in enumerate(n)))
            return tie.moved(dy)
    return tie


def tint(pieces, chosen, color):
    """把 chosen 说是的那些换个颜色。"""
    return [replace(p, color=color) if chosen(p) else p for p in pieces]
