"""几个八分音符连在一起的横杠（符杠）该多高、多斜。音动了，横杠和符干马上跟着换，和排版软件（Verovio）排出来的一样。

这里的高度都从最上面一条线往上数（线下面是负的），两条线之间是 2 * UNIT。
"""
from dataclasses import dataclass

UNIT = 90                                    # 半格
MIDDLE, LOWEST = -4 * UNIT, -8 * UNIT        # 五线谱中间和最下面一条线
LONG = {1: 14, 2: 14, 3: 18, 4: 22, 5: 26, 6: 30, 7: 34, 8: 38}       # 有几条横杠，符干就多长（半个 UNIT 一份）
FLAT = {1: 13, 2: 13, 3: 16, 4: 20, 5: 24, 6: 28, 7: 32, 8: 36}       # 横杠是平的时候


@dataclass
class Stand:
    """连着的一个音或和弦：符干的 x，最高和最低的符头，有几条横杠。"""
    x: int
    top: int
    bottom: int
    bars: int
    y: float = 0
    centered: bool = False


def _int(value):
    return int(value)                        # 和 C++ 一样往零的方向舍


def place(stands):
    """横杠在上面（1）还是下面（-1）。"""
    lines = lambda y: max(_int(y / UNIT / 2), 0)
    above, below = sum(lines(s.top) for s in stands), sum(lines(LOWEST - s.bottom) for s in stands)
    if above != below:
        return 1 if below > above else -1
    return 1 if MIDDLE - min(MIDDLE, *(s.bottom for s in stands)) > max(MIDDLE, *(s.top for s in stands)) - MIDDLE else -1


def _same_again(items):
    """是不是同样的几个音来回重复。"""
    n = len(items)
    if n < 4 or len(set(items)) == 1:
        return False
    return any(n % k == 0 and items == items[:k] * (n // k) for k in range(2, n // 2 + 1))


def _flat(near, up, stands):
    """横杠是不是平的。near 是每个音离横杠最近的符头。"""
    if _same_again([(y, s.bars) for y, s in zip(near, stands)]) or near[0] == near[-1]:
        return True
    if max(s.bars for s in stands) >= 3 and max(near) - min(near) <= UNIT:
        return True
    first, last = near[0] != near[1], near[-1] != near[-2]
    if len(near) > 2 and (first or last):
        if any(up * y >= up * near[0] and up * y >= up * near[-1] for y in near[1:-1]):
            return True
        if 1 + sum(a != b for a, b in zip(near, near[1:])) == 2:
            return first and up * near[0] < up * near[-1] or last and up * near[-1] < up * near[0]
    return False


def _length(y, bars, up, flat, wanted):
    """这个音想要多长的符干（半个 UNIT 一份）。"""
    spot = (y - LOWEST) // UNIT              # 从最下面一条线数起第几个位置
    room = 8 - spot if up > 0 else spot
    short = (21 - (0 if room >= 5 else 5 - room if room >= 0 else 6)) * 2 // 3
    between = spot % 2
    if wanted == 1:
        return short if short != 14 else 14 if between or not flat else 13
    return (LONG if between and short == 14 or not flat else FLAT)[bars]


def _defining(near, stands, up):
    """按哪个音定符干的长短：(它的位置, 它有几条横杠, 按几条横杠算)。"""
    spots = [(y - LOWEST) // UNIT for y in near]
    at = shortest_at = spots[0]
    bars = shortest = stands[0].bars
    for spot, s in list(zip(spots, stands))[1:]:
        if up * spot > up * at:
            at, bars = spot, s.bars
        if s.bars > shortest or s.bars == shortest and up * spot > up * shortest_at:
            shortest, shortest_at = s.bars, spot
    more, away = shortest - bars, abs(at - shortest_at)
    if more > away + 1 or more == away + 1 and up * at > up * 4:
        return shortest_at, shortest, None
    return at, bars, (bars + shortest) // 2 if more == away else None


def line(stands, up, black, white):
    """横杠外面那条边：(在第一根符干那里多高, 每往右一点高多少)。black、white 是一条横杠多粗、两条之间空多少。"""
    near = [s.top if up > 0 else s.bottom for s in stands]
    flat = _flat(near, up, stands)
    at, bars, wanted = _defining(near, stands, up)
    long = 14
    for y, s in zip(near, stands):
        if s.bars >= bars and (y - LOWEST) // UNIT == at:
            long = _length(y, s.bars, up, flat, s.bars if wanted is None else wanted)
    for y, s in zip(near, stands):
        s.y, s.centered = y + up * long * UNIT // 2, bool(long % 2)
        if up * s.y <= up * MIDDLE:          # 至少要够到中间那条线
            s.y, s.centered = MIDDLE, False
    first, last = stands[0], stands[-1]
    slope = [0.0]

    def settle():
        """横杠的边不要刚好压在线上，再把每根符干接到横杠上。"""
        if LOWEST <= first.y <= 0:
            inside, height = abs(first.y) % (2 * UNIT), abs(last.y - first.y)
            if up > 0 and (inside == UNIT and slope[0] > 0 and height != UNIT or inside == UNIT / 2 and slope[0] < 0):
                first.y -= UNIT // 2
            elif up < 0 and (inside == UNIT and slope[0] < 0 and height != UNIT or inside == 1.5 * UNIT and slope[0] > 0):
                first.y += UNIT // 2
        begin = first.y
        for s in stands:
            s.y = _int(begin + slope[0] * (s.x - first.x))

    def tilt():
        slope[0] = (last.y - first.y) / (last.x - first.x)

    if flat:
        first.y = up * max(up * s.y for s in stands)
        settle()
    else:
        tilt()
        slope[0] = slope[0] or (near[-1] - near[0]) / (last.x - first.x)
        step, short = _step(stands, near)
        now = abs(first.y - last.y)
        adjust = False
        if not 0 < now < step:
            high, low = (last, first) if up * slope[0] > 0 else (first, last)            # 符干短的那头定高低
            if now == 0:
                high.y += up * step
            low.centered = high.centered
            if short and not high.centered:
                high.y += up * step
                high.centered = True
            low.y = high.y - up * step
            tilt()
            adjust = len(stands) > 2
        settle()
        while adjust:
            high, low = (last, first) if up * slope[0] > 0 else (first, last)
            least = abs(high.y - near[stands.index(high)]) - UNIT
            lengths = [(abs(s.y - y), s.bars) for s, y in zip(stands, near)]
            if not any(n < least or b > 1 and _int(n - .9 * UNIT) < least for n, b in lengths):
                break
            if step >= 4 * UNIT:
                step = 2 * UNIT
                low.y += up * step
            else:
                low.y, adjust = high.y, False
            tilt()
            settle()
    total, margin = black + (max(s.bars for s in stands) - 1) * (black + white), UNIT if flat else 0
    for s in stands:                         # 横杠不要跑进加线里
        edge = s.y - up * total
        if up < 0 and edge > -margin:
            move = (_int(edge / (2 * UNIT)) + 1) * 2 * UNIT
        elif up > 0 and edge < LOWEST + margin:
            move = (_int((edge - LOWEST) / (2 * UNIT)) - 1) * 2 * UNIT
        else:
            continue
        for other in stands:
            other.y -= move
        break
    return first.y, (last.y - first.y) / (last.x - first.x)


def _step(stands, near):
    """横杠两头最多差多少，是不是只差一点点。"""
    n, wide, apart, small = len(stands), stands[-1].x - stands[0].x, abs(near[0] - near[-1]), False
    step = 4 * UNIT
    if n == 2:
        step, small = (UNIT // 2, True) if wide <= 6 * UNIT else (2 * UNIT, False)
    elif n == 3:
        if wide <= 12 * UNIT or apart <= 4 * UNIT:
            step = 2 * UNIT
    elif apart < 3 * UNIT:
        step, small = UNIT // 2, True
    elif apart <= 4 * UNIT:
        step = 2 * UNIT
    elif n == 4 and stands[1].y == stands[2].y and stands[1].y in (stands[0].y, stands[3].y):
        step = 2 * UNIT
    if small and max(s.bars for s in stands) >= 3:
        step, small = 2 * UNIT, False
    return step, small
