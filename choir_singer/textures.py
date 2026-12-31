"""自动伴奏的几种织体，和每个音多用力。accompany 用的。

每种织体返回 (左手, 右手)，每个音是 (从哪里, 多长, [音高])，单位是四分音符；三连音的长度是 1/3、2/3。
"""
from bisect import bisect_right
from fractions import Fraction

HALF, BEAT, THIRD = Fraction(1, 2), Fraction(3, 2), Fraction(1, 3)
BASE = 44, 52, 62, 73, 85                    # 从安静到有力，五档平均多用力


def _line(steps, start=0, each=HALF):
    """一个接一个的音；None 是空着，写着 (音, 几格) 的长一些。"""
    made, now = [], Fraction(start)
    for step in steps:
        tones, long = step if isinstance(step, tuple) else (step, 1)
        if tones is not None:
            made.append((now, long * each, tones if isinstance(tones, list) else [tones]))
        now += long * each
    return made


def play(style, long, compound, low, fifth, third, grip, rest, turn):
    """long 是几拍（整数拍，或者几个附点四分音符）。turn 是第几小节：一小节一小节轮着换一点。没有这种弹法的长短返回 None。"""
    high, up = low + 12, grip[0] + 12
    a, b, c = grip
    odd = turn % 2
    if compound:
        many = int(long / BEAT)
        beats = lambda one: [x for k in range(many) for x in one(k)]
        at = lambda k, notes: [(k * BEAT + s, l, t) for s, l, t in notes]
        if style == "flow":
            return (beats(lambda k: at(k, _line([low, fifth, high]) if k % 2 == 0 and many > 1 else [(Fraction(0), BEAT, [fifth if k else low])])),
                    beats(lambda k: at(k, [(Fraction(0), BEAT, [b, c])] if k % 2 == 0 and many > 1 else _line([a, c, up] if odd else [up, c, b]))))
        if style == "waltz":
            return beats(lambda k: at(k, [(Fraction(0), HALF, [fifth if k % 2 else low])])), beats(lambda k: at(k, _line([None, grip, grip])))
        if style == "hymn":
            return beats(lambda k: at(k, [(Fraction(0), BEAT, [third, high] if k % 2 else [low, fifth])])), beats(lambda k: at(k, [(Fraction(0), BEAT, [b, c, up] if k % 2 else grip)]))
        if style == "air":
            return [(Fraction(0), long, [low, fifth])], beats(lambda k: at(k, _line([None, b, c]) if k == many - 1 and rest else [(Fraction(0), BEAT, grip)] if k == 0 else [(Fraction(0), BEAT, [c])] if odd else []))
        if style == "pop":
            return beats(lambda k: at(k, _line([(low, 2), fifth if k % 2 else low]))), beats(lambda k: at(k, _line([grip, None, grip] if k % 2 == odd else [(grip, 2), [b, c]])))
        return None
    if style == "flow":                      # 一只手接一只手，从最低一直流到最高再下来
        if long == 4:
            right = [a, b, c, up, c] if not odd else [b, c, up, c, b]
            return _line([low, fifth, (high, 6)]), _line([(None, 3), *right])
        if long == 3:
            return _line([low, fifth, (high, 4)]), _line([(None, 3), *([a, b, c] if not odd else [c, b, a])])
        if long == 2:
            return _line([low, fifth, (high, 2)]), _line([(None, 2), a, c] if not odd else [(None, 2), c, b])
        return _line([low, fifth]), _line([None, c])
    if style == "sway":                      # 三连音
        turns = ([a, b, c], [up, c, b]) if not odd else ([a, c, b], [up, b, c])
        right = [x for k in range(int(long)) for x in _line(turns[k % 2], k, THIRD)]
        left = {4: [(Fraction(0), Fraction(2), [low]), (Fraction(2), Fraction(2), [fifth if not odd else third])],
                3: [(Fraction(0), Fraction(2), [low]), (Fraction(2), Fraction(1), [fifth])]}.get(int(long), [(Fraction(0), long, [low])])
        return left, right
    if style == "pop":
        if long == 4:
            left = _line([(low, 3), low, (fifth, 3), high] if not odd else [(low, 3), (fifth, 3), (high, 2)])
            right = _line([(grip, 2), [b, c], (grip, 3), [b, c], [a]] if not odd else [None, (grip, 2), (grip, 3), ([b, c, up], 2)])
            return left, right
        if long == 3:
            return _line([(low, 3), low, (fifth, 2)]), _line([None, (grip, 2), (grip, 3)] if odd else [(grip, 3), (grip, 3)])
        if long == 2:
            return _line([(low, 3), fifth]), _line([None, (grip, 2), [b, c]] if odd else [(grip, 3), grip])
        return [(Fraction(0), long, [low])], _line([[b, c], grip])
    if style == "waltz":                     # 三拍子嘣嚓嚓，四拍子嘣嚓嘣嚓
        fill = _line([a, b, c, up], long - 2) if rest and odd else None
        if long == 3:
            bass = fifth if odd else low
            return [(Fraction(0), Fraction(1), [bass])], fill or [(Fraction(1), Fraction(1), grip), (Fraction(2), Fraction(1), grip)]
        if long in (4, 2):
            left = [(Fraction(k), Fraction(1), [low if k % 4 == 0 else fifth]) for k in range(0, int(long), 2)]
            chuck = [(Fraction(k), Fraction(1), grip) for k in range(1, int(long), 2)]
            return left, chuck[:1] + fill if fill and long == 4 else chuck
        return [(Fraction(0), long, [low])], [(Fraction(0), long, grip)]
    if style == "hymn":                      # 四个声部一起走，最高和最低的两条线都在动
        ways = [([low, fifth], [b, c]), ([third, high], [a, c]) if not odd else ([fifth, high], [c, up]), ([fifth, high], [c, up]) if not odd else ([third, high], [b, c]), ([low, high], [b, c])]
        if long == 4 and odd:                # 后一小节停下来喘口气
            return [(Fraction(0), Fraction(1), ways[0][0]), (Fraction(1), Fraction(1), ways[1][0]), (Fraction(2), Fraction(2), ways[3][0])], [(Fraction(0), Fraction(1), ways[0][1]), (Fraction(1), Fraction(1), ways[1][1]), (Fraction(2), Fraction(2), grip)]
        return tuple([(Fraction(k), Fraction(1), ways[k % 4][hand]) for k in range(int(long))] for hand in (0, 1))
    if style == "air":                       # 长音留出空，旋律停下来的时候接一句
        left = [(Fraction(0), long, [low, fifth])]
        if rest and long >= 3:
            run = [c, up, b + 12, up] if not odd else [b, c, up, c]
            return left, [(Fraction(0), long - 2, grip), *_line(run, long - 2)]
        if odd and long >= 2:
            return left, [(Fraction(1), long - 1, grip)]
        if long == 4:
            return left, [(Fraction(0), Fraction(3), grip), (Fraction(3), Fraction(1), [up])]
        return left, [(Fraction(0), long, grip)]
    return None


# ---------- 每个音多用力 ----------
def phrases(sounds, begins, first, last):
    """旋律分成几句：[(开头, 最高的地方, 结尾)]。换气的地方断开；一直不停就四小节一句。"""
    edges, end = [begins[first]], None
    for x in sorted(sounds, key=lambda x: x.at):
        if end is not None and x.at - end >= HALF and x.at - edges[-1] >= 4 and x.at > begins[first]:
            edges.append(x.at)
        end = x.end if end is None else max(end, x.end)
    edges.append(begins[last + 1])
    if len(edges) > 2 and edges[-1] - edges[-2] < 4:
        del edges[-2]
    found = []
    for start, stop in zip(edges, edges[1:]):
        cuts = [start]
        for m in range(first, last + 1):
            if (m - bisect_right(begins, start) + 1) % 4 == 0 and begins[m] - cuts[-1] >= 8 and stop - begins[m] >= 8:
                cuts.append(begins[m])
        for a, b in zip(cuts, [*cuts[1:], stop]):
            middle = [x for x in sounds if a + (b - a) * Fraction(1, 3) <= x.at <= a + (b - a) * Fraction(4, 5)]
            top = max(middle, key=lambda x: (x.midi, x.end - x.at)).at if middle else a + (b - a) * Fraction(3, 5)
            found.append((a, top, b))
    return found


def strengths(at, spoken, midis, hand, lines, parts, final):
    """同一时刻、同一只手的几个音各多用力。lines 是 phrases 给的，parts 是 [(从哪里, 到哪里, 第几档)]，spoken 是这时候旋律在不在动。

    一句里先往上走，到最高的地方，再收下来；低音和最上面的音响一点，中间的音让开。"""
    k = max(next((i for i, (a, b, _) in enumerate(parts) if a <= at < b), len(parts) - 1), 0)
    a, b, level = parts[k]
    base = BASE[level]
    if k + 1 < len(parts) and at >= b - 4 and b - a > 8:                 # 快到下一段了：往那边走一半
        base += (BASE[parts[k + 1][2]] - base) * .5 * float((at - b + 4) / 4)
    start, top, stop = next((x for x in lines if x[0] <= at < x[2]), lines[-1])
    if at <= top:
        arc = -9 + 18 * float((at - start) / max(top - start, HALF)) ** .8
    else:
        arc = 9 - 22 * float((at - top) / max(stop - top, HALF)) ** 1.2
    beat = 2 if at.denominator == 1 else -4
    made = {}
    for midi in midis:
        if hand == "5":
            role = 3 if midi == min(midis) else -7
        elif len(midis) > 1:
            role = 0 if midi == max(midis) else -8
        else:
            role = -6 if spoken else 1       # 旋律停下来时，小过门要听得见
        made[midi] = round(min(max(base + arc * (.8 + .1 * level) + beat + role - (8 if final else 0), 24), 110))
    return made
