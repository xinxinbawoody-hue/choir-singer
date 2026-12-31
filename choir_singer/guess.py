"""谱上没写歌词的音，猜它唱什么：接着唱自己或者别人的 doo，或者借同样节奏的声部的词。猜出来的只用来唱，不改谱子。

在 score.read_tree 里用，那时音的时间单位还是拍。
"""
import re
from bisect import bisect_right
from collections import Counter

# 没有意思的衬字。前一种开头有辅音，每个音唱一遍；后一种只有元音，后面的音可以一直拖着
PULSE = re.compile(r"d(oo|o|oh|ooh|u|uh|a|ah|at|it|ip|m|um|un|ing|ong|oom|oot|ow|ap)|sh?ub|b(ah?|ap|op|um|om|oom|ow|ing|ong|oo)|l(ah?|oo|u|ai)|n(ah?|oo)|w(ah?|ap|op|oo)|p(ah?|um|om|am|oo)|t(um|oo|ah?|ing)|"
                   r"sh(oo|a)|r(um|a)|嘟|啦|哒|嗒|噜|咚|叮|当|砰|嘣|嗵|咿|哩", re.I)
HOLD = re.compile(r"[ou]?[ou]+h*|a+h*|h?mm+|hu?m|[啊呜嗯哦喔噢阿哼]", re.I)
REAL = set("do down own bow pa ma too dip dat dot bing wow".split())
NEAR = 1e-3
on = True                                    # 用户可以关掉：没有歌词的音就接着唱前一个字
LAST = "ooh", "啊"                           # 实在猜不出来的
GRACE = .2                                   # 比这短的是倚音，后面的主音跟着它唱
SHORT = 3                                    # 紧接着一个字、又没有连线的，最多几个音还当作拖着唱


def plain(word):
    return re.sub(r"[^\w']|_", "", (word or "").partition("=")[0]).lower()


def _pulse(word):
    return bool(PULSE.fullmatch(plain(word)))


def _nonsense(words):
    """这一小节写的是不是全是衬字：返回 "pulse"、"hold" 或者 None。只有一个 do、so 这样的真词不算。"""
    words = [plain(w) for w in words]
    if not words or not all(PULSE.fullmatch(w) or HOLD.fullmatch(w) for w in words):
        return None
    pulse = [w for w in words if PULSE.fullmatch(w)]
    if pulse and all(w in REAL for w in pulse) and (len(pulse) < 2 or len(set(pulse)) > 1):
        return None
    return "pulse" if pulse else "hold"


def held(root):
    """(在连线里、接着前一个音的, 歌词后面画着延长线的, 词还没唱完的)：都是音的编号。"""
    slurred, extended, unfinished = set(), set(), set()
    for part in root.findall("part"):
        open_ = {}
        for note in part.iterfind("measure/note"):
            lyrics = note.findall("lyric")
            if lyrics:
                name = note.get("id")
                if any(x.find("extend") is not None for x in lyrics):
                    extended.add(name)
                if any(x.findtext("syllabic") in ("begin", "middle") for x in lyrics):
                    unfinished.add(name)
            key = note.findtext("staff"), note.findtext("voice")
            curves = open_.setdefault(key, set())
            if curves and note.find("rest") is None:
                slurred.add(note.get("id"))
            for slur in note.iterfind("notations/slur"):
                number = slur.get("number", "1")
                if slur.get("type") == "start":
                    curves.add(number)
                elif slur.get("type") == "stop":
                    curves.discard(number)
    return slurred - {None}, extended - {None}, unfinished - {None}


class _Bar:
    def __init__(self):
        self.notes, self.words = [], []      # 这一条线在这一小节的音，其中写着歌词的


def _close(line):
    """{音: 它前面不断地连着几个没有歌词的音}。前面隔着休止、或者根本没有字的，不在里面。"""
    found, count, last = {}, None, None
    for n in line.notes:
        if n.lyric:
            count = 0
        elif count is not None and last is not None and n.start - last.end < NEAR:
            count += 1
            found[id(n)] = count
        else:
            count = None
        last = n
    runs, size = {}, 0
    for n in reversed(line.notes):           # 换成这一串一共有几个
        if id(n) in found:
            size = max(size, found[id(n)])
            runs[id(n)] = size
            if found[id(n)] == 1:
                size = 0
        else:
            size = 0
    return runs


def _agree(mine, other):
    """两条线在同一小节里已经写着的词：(一样的, 不一样的) 有几个。"""
    theirs = {round(n.start, 3): plain(n.lyric) for n in other.words}
    pairs = [(plain(n.lyric), theirs[round(n.start, 3)]) for n in mine.words if round(n.start, 3) in theirs]
    same = sum(a == b for a, b in pairs)
    return same, len(pairs) - same


def fill(lines, starts, root):
    """给没有歌词的音填上猜的歌词，记上 guessed。返回填了几个音（反复的地方只算一次）。"""
    lines = [line for line in lines if any(n.lyric for n in line.notes)]
    if not lines:
        return 0
    latin = sum(bool(re.search("[a-z]", n.lyric, re.I)) for line in lines for n in line.notes if n.lyric) * 2 > sum(bool(n.lyric) for line in lines for n in line.notes)
    slurred, extended, unfinished = held(root)
    bars, close, todo = [], [], []           # 每条线：{第几小节: _Bar}
    for line in lines:
        mine, open_, last, wait = {}, False, None, set()
        for n in line.notes:
            bar = mine.setdefault(bisect_right(starts, n.start + 1e-6), _Bar())
            bar.notes.append(n)
            joins = last is not None and n.start - last.end < NEAR
            if n.lyric:
                bar.words.append(n)
                ends = "word" if n.ref in unfinished else "line" if n.ref in extended else ""
                open_ = ends
            elif joins and (last.end - last.start < GRACE or n.ref is not None and n.ref == last.ref) or open_ == "word" or joins and (open_ == "line" or n.ref in slurred):
                pass                         # 拖着唱
            else:
                wait.add(id(n))
                open_ = False
            last = n
        bars.append(mine)
        close.append(_close(line))
        todo.append(wait)
    beats = set()                            # 填上去的是衬字的音
    printed = {id(n) for line in lines for n in line.notes if n.lyric}
    kinds = [{at: _nonsense([n.lyric for n in bar.words]) for at, bar in mine.items()} for mine in bars]
    before = [{id(b): a for a, b in zip(line.notes, line.notes[1:])} for line in lines]

    def put(k, n, word, joined=False):
        n.lyric, n.joined, n.guessed = word, joined, True
        todo[k].discard(id(n))

    def left(k, at):
        return [n for n in bars[k][at].notes if id(n) in todo[k]]
    tight = lambda k, n: close[k].get(id(n), 99) <= SHORT

    # 自己这一小节写着 doo，或者别人在这一小节只唱 doo
    for k, mine in enumerate(bars):
        for at, bar in mine.items():
            if kinds[k][at]:
                for n in left(k, at):
                    word = next((w.lyric for w in reversed(bar.words) if w.start < n.start), bar.words[0].lyric)
                    beats.add(id(n))
                    if _pulse(word) or n.start - getattr(before[k].get(id(n)), "end", -9) > NEAR:
                        put(k, n, word)
            elif not bar.words:
                heard = Counter(plain(n.lyric) for j, other in enumerate(bars) if j != k and kinds[j].get(at) == "pulse" for n in other[at].words if _pulse(n.lyric))
                for n in left(k, at):
                    if heard and not tight(k, n):
                        beats.add(id(n))
                        put(k, n, heard.most_common(1)[0][0])

    # 同样节奏的声部写着词
    def last_word(line, n):
        return next((x for x in reversed(line.notes[:bisect_right(line.notes, n.start - NEAR, key=lambda x: x.start)]) if x.lyric), None)

    for k, mine in enumerate(bars):
        for at, bar in mine.items():
            for _ in range(3):
                rest = left(k, at)
                if not rest or kinds[k][at]:
                    break
                best = None
                for j, other in enumerate(bars):
                    theirs = other.get(at)
                    words = theirs and [n for n in theirs.words if id(n) in printed]
                    if j == k or not words or _nonsense([n.lyric for n in words]) == "pulse":
                        continue
                    same, differ = _agree(bar, theirs)
                    if differ > same or differ and differ == same:
                        continue
                    own, near = lines[j].part == lines[k].part, {round(n.start, 3): n for n in words}
                    pairs, used = [], {round(n.start, 3) for n in bar.notes}
                    for n in rest:
                        if tight(k, n) and not same and not own:
                            continue
                        hit = near.get(round(n.start, 3))
                        if hit is None and same:             # 别人早一点换字，我在这个音才换
                            earlier = before[k].get(id(n))
                            hit = next((w for w in words if earlier and earlier.start + NEAR < w.start < n.start and w.start > n.start - 1 - NEAR and round(w.start, 3) not in used), None)
                        said = pairs[-1][1] if pairs else last_word(lines[k], n)
                        if hit is not None and not (tight(k, n) and said and plain(said.lyric) == plain(hit.lyric)):       # 刚唱过这个字，就是拖着
                            pairs.append((n, hit))
                    if 2 * len(pairs) >= len(rest) and pairs:
                        score = len(pairs), own, same, -abs(len(theirs.notes) - len(bar.notes)), -j
                        if best is None or score > best[0]:
                            best = score, j, pairs
                if best is None:
                    break
                for n, hit in best[2]:
                    a, b = last_word(lines[k], n), last_word(lines[best[1]], hit)
                    put(k, n, hit.lyric, bool(hit.joined and a and b and plain(a.lyric) == plain(b.lyric)))

    # 剩下的：接着唱前面的 doo；隔着休止的，跟着同时唱的人，都没有就唱 ooh（中文唱啊）
    for k, line in enumerate(lines):
        for n in line.notes:
            if id(n) not in todo[k]:
                continue
            mine, last = last_word(line, n), before[k].get(id(n))
            joins = last is not None and n.start - last.end < NEAR
            if mine is not None and _pulse(mine.lyric) and (id(mine) in beats or kinds[k].get(bisect_right(starts, mine.start + 1e-6)) == "pulse"):
                beats.add(id(n))
                put(k, n, mine.lyric)
            elif not joins:
                others = [x for j, other in enumerate(lines) if j != k for x in other.notes if abs(x.start - n.start) < NEAR and x.lyric and _nonsense([x.lyric])]
                put(k, n, others[0].lyric if others else mine.lyric if mine is not None and mine.guessed and HOLD.fullmatch(plain(mine.lyric)) else LAST[not latin])
    return len({n.ref for line in lines for n in line.notes if n.guessed})


def of_score(score):
    """{音的编号: 猜的歌词}，写在谱子上用。"""
    found = {}
    for line in score.lines:
        if not line.piano:
            for n in line.notes:
                if n.guessed and n.lyric:
                    found.setdefault(n.ref, n.lyric)
    return found


def write(document, found):
    """把猜的歌词写进谱子。found 是 {音的编号: (歌词, 是不是和前一个音节连着)}。返回写了几个字。

    同一条五线谱上别的声部同时唱一样的词，就不重复写：谱上印一遍，两个声部都照着唱。
    """
    sung = lambda: {n.ref: n for line in reversed(document.score(document.look()).lines) if not line.piano for n in reversed(line.notes)}
    before = {name: plain(n.lyric) for name, n in sung().items()}
    shared, count = {}, 0
    for name, (word, joined) in found.items():
        if any(plain(document.lyric(other)[0] or found.get(other, ("",))[0]) == plain(word) and other not in shared for _, other in document.twins(name)):
            shared[name] = word, joined
        else:
            document.set_lyric(name, word, joined)
            count += 1
    for _ in range(4):                       # 写了这些以后，剩下的会不会猜得和刚才不一样；不一样的写清楚
        wrong = [name for name, n in sung().items() if plain(n.lyric) != before.get(name)]
        for name in wrong:
            if name in shared:
                document.set_lyric(name, *shared.pop(name))
                count += 1
            elif name not in found and (owner := document.sung_at(name)):
                document.extend(owner, True)             # 原来是拖着唱的：画上延长线
        if not wrong:
            break
    return count
