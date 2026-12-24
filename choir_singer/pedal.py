"""给钢琴自动写踏板线：和声换了才换踏板，写在谱子上，可以像自己画的一样修改。"""
from bisect import bisect_left, bisect_right
from fractions import Fraction

from .document import EditError, midi_of
from .i18n import Text
from .marks import _remove, _scan, _write_line

CHORDS = ((0, 4, 7), (0, 3, 7), (0, 3, 6), (0, 4, 8), (0, 4, 7, 10), (0, 4, 7, 11), (0, 3, 7, 10), (0, 3, 6, 10), (0, 3, 6, 9),
          (0, 5, 7), (0, 2, 7), (0, 2, 4, 7), (0, 2, 3, 7))
SHAPES = [frozenset((root + x) % 12 for x in chord) for root in range(12) for chord in CHORDS]
CHANGE = .9                                  # 换一次踏板的代价：和声差得不多，就不为它多换一次
OFFBEAT = .6                                 # 不在拍子上换，再加一点


def _notes(document, p, chosen=None):
    """钢琴上所有的音：[(从第几拍, 到第几拍, 音高, 是不是断音, (第几小节, 小节里第几拍), 结束在哪里)]。返回 (音, 每小节从第几拍开始)。"""
    found, bars, now, seen = [], [], Fraction(0), set()
    for m in range(len(document.parts[p].findall("measure"))):
        measure, unit, long = document.measure(p, m), document.divisions(p, m), 0
        for voice in sorted({n.findtext("voice") or "1" for n in measure.findall("note")}):
            for event in document.events(measure, voice):
                long = max(long, event.end)
                if event.rest or id(event.notes[0]) in seen:
                    continue
                begin, end = Fraction(event.start, unit), Fraction(event.end, unit)
                for note in event.notes:
                    if note.find("pitch") is None or chosen is not None and note.get("id") not in chosen:
                        continue
                    held = any(x.get("type") == "stop" for x in note.findall("tie"))
                    found.append((now + begin, now + end, midi_of(note), held,
                                  note.find("notations/articulations/staccato") is not None, (m, begin), (m, end)))
        bars.append(now)
        now += Fraction(long, unit)
    return sorted(found, key=lambda n: (n[0], n[2])), bars


def _cost(notes):
    """这些音连在一起踩有多浑浊：不属于同一个和弦的音越多、越低、越长，就越浑。返回 (代价, 占多少)。"""
    weigh, low = {}, []
    for start, end, midi, *_ in notes:
        size = min(float(end - start), 1.0) * (1.6 if midi < 55 else 1 if midi < 67 else .45)
        weigh[midi % 12] = weigh.get(midi % 12, 0) + size
        if midi < 55 and midi not in low:
            low.append(midi)
    whole = sum(weigh.values()) or 1
    out = min(sum(size for tone, size in weigh.items() if tone not in shape) for shape in SHAPES)
    muddy = sum(1 for i, a in enumerate(sorted(low)) for b in sorted(low)[i + 1:] if b - a in (1, 2))     # 低音区挨着的两个音
    bass = notes[0][2]                       # 按时间、从低到高排好的，第一个就是低音
    moved = any(midi < (62 if end - start >= 1 else 55) and midi < bass + 3 and (midi - bass) % 12 for start, end, midi, *_ in notes)
    return 1.6 * out + .8 * muddy + (1.2 if moved else 0), out / whole


def plan(notes, bars):
    """在哪里踩、在哪里松：[(踩下的音, 松开的位置)]。notes 和 bars 是 _notes 给的。"""
    onsets = {}
    for note in notes:
        if not note[3]:                      # 延音线后半个音不是新弹的
            onsets.setdefault(note[0], note)
    half = Fraction(1, 2)
    bar_of = {at: bars[bisect_right(bars, at) - 1] for at in onsets}
    places = [at for at in sorted(onsets) if (at - bar_of[at]) % half == 0]
    if not places:
        return []
    forced = {at for at in places if at == bar_of[at]}
    played = [n for n in notes if not n[3]]
    starts, end = [n[0] for n in played], max(n[1] for n in notes)
    between = lambda start, stop: played[bisect_left(starts, start):bisect_left(starts, stop)]
    best = {places[0]: (0.0, None)}          # 到这里为止最小的代价，和上一次在哪里换
    for j in range(1, len(places) + 1):
        stop = places[j] if j < len(places) else end + 1
        choices = []
        for i in range(j - 1, -1, -1):
            start = places[i]
            price = _cost(between(start, stop))[0] + CHANGE + (OFFBEAT if (start - bar_of[start]) % 1 else 0)
            choices.append((best[start][0] + price, start))
            if start in forced or stop - start > 8:
                break                        # 每小节第一拍有音就换一次
        best[stop] = min(choices)
    cuts, at = [], end + 1
    while at is not None:
        cuts.append(at)
        at = best[at][1]
    cuts.reverse()
    found, last, k = [], notes[0], 0         # last：到这里为止响得最久的音
    for start, stop in zip(cuts, cuts[1:]):
        inside = between(start, stop)
        while k < len(notes) and notes[k][0] < stop:
            last, k = max(last, notes[k], key=lambda n: n[1]), k + 1
        if sum(n[4] for n in inside) * 2 > len(inside) or _cost(inside)[1] > .3 and len(inside) > 3:
            continue                         # 断音不踩；一串音阶踩了会糊
        if stop > end or stop - last[1] >= half:             # 后面有休止：音停了就松开
            found.append((onsets[start][5], last[6]))
        else:
            found.append((onsets[start][5], onsets[stop][5]))
    return found


def written(document, p, chosen=None):
    """这个声部（或者只看 chosen 这些音的范围）已经有几条踏板线。"""
    notes = _notes(document, p, chosen)[0] if chosen else []
    if chosen and not notes:
        return 0
    start, end = (notes[0][5], max(notes, key=lambda n: n[1])[6]) if notes else ((-1, 0), (10 ** 6, 0))
    return sum(mark.kind == "pedal" and mark.start < end and mark.end > start for mark, _ in _scan(document, p))


def clear(document, p, start=(-1, 0), end=(10 ** 6, 0)):
    """去掉和这一段有重叠的踏板线。"""
    for mark, directions in _scan(document, p):
        if mark.kind == "pedal" and mark.start < end and mark.end > start:
            _remove(document, p, directions)


def add(document, p, chosen=None, replace=False):
    """给第 p 个声部写踏板线，返回写了几条。chosen 是只管哪些音；replace 是换掉原来的，不然有踏板的地方就跳过。"""
    notes, bars = _notes(document, p, chosen)
    if not notes:
        raise EditError(Text("这里没有钢琴的音"))
    spans = plan(notes, bars)
    if replace:
        clear(document, p, notes[0][5], max(notes, key=lambda n: n[1])[6])
    else:
        old = [mark for mark, _ in _scan(document, p) if mark.kind == "pedal"]
        spans = [(a, b) for a, b in spans if not any(mark.start < b and mark.end > a for mark in old)]
    staff = str(document.staves(p))
    for a, b in spans:
        _write_line(document, p, staff, "pedal", "pedal", a, b)
    return len(spans)
