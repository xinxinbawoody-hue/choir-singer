"""写音的时候，鼠标下面先显示的音符：选了哪种就是哪种，符头、符干、符尾和附点都和写下去以后一样。"""
from .outlines import HEADS, TAILS
from .pieces import HEAD, SPACE, WHOLE, WIDE, Piece, _ledgers, _rule_down, _tip, tails


def note(x, y, staff, value, dots, k=0, down=None):
    """一个单独的音。x 是符头左边，y 是符头中间，staff 是五线谱 (最上面一条线, 最下面一条线)。down 是符干朝不朝下，不写就看高低。返回 [Piece]。"""
    put = lambda kind, x, y, shape: Piece(kind, ("",), k, "glyph", (x, y, HEAD), (shape, "scale(1,-1)"))
    made, down = [put("head", x, y, HEADS.get(value, HEADS["quarter"]))], _rule_down([y], staff) if down is None else down
    if value != "whole":
        tail = tails(value)
        at, tip = x + 9 if down else x + WIDE - 9, _tip(y, down, staff, tail)
        made.append(Piece("stem", ("",), k, "line", (at, y + 30 if down else y - 28, at, tip, 18)))
        if tail:
            made.append(put("flag", at - 9, tip, TAILS["down" if down else "up", value]))
    for n in range(dots):
        right = WIDE + WHOLE if value == "whole" else WIDE + 166 if ("up", value) in TAILS and not down else WIDE
        on_line = (y - staff[0]) % SPACE < 1 or (y - staff[0]) % SPACE > SPACE - 1
        made.append(Piece("dot", ("",), k, "oval", (x + right + 90 + 130 * n, y - (SPACE / 2 if on_line else 0), 36, 36, 1)))
    return made + _ledgers(made[:1], k, staff, {""} if value != "whole" else set())
