"""长句子自动写换气记号：找歌词的标点、长音的后面、小节的开头这些自然的地方，不在一个词或一条连音线的中间断开。"""
import re
from dataclasses import replace

from .document import voice_of

EASY, LONGEST = 7.0, 10.0                    # 一口气唱几秒最舒服，最好不要超过几秒
ENOUGH = 3.0                                 # 离上一次换气至少几秒


def _phrases(notes, held):
    """按休止符和已经写了的换气分开。"""
    phrases = [[]]
    for n, after in zip(notes, [*notes[1:], None]):
        phrases[-1].append(n)
        if after is None or after.start - n.end > .12 or n.breath or n.ref in held:
            phrases.append([])
    return [x for x in phrases if x]


def _good(n, after, bars, inside):
    """在 n 后面换气有多自然：越大越好，None 是不能在这里。"""
    if not after.lyric or after.joined or n.ref in inside or n.ref == after.ref:
        return None
    if n.glide or n.end - n.start < .2:
        return None
    words = n.lyric or ""
    return (6 if re.search(r"[.!?;:。！？；：—…]\W*$", words) else 4.5 if re.search(r"[,，、]\W*$", words) else 0) + min(n.end - n.start, 1.5) * 2 + (
        1.5 if any(abs(after.start - at) < .02 for at in bars) else 0)


def _cut(notes, bars, inside, last):
    """一句里在哪些音后面换气，让每一口气都差不多长。last 是每个音唱的是哪个字（一字多音时标点写在前面的音上）。"""
    begin, end = notes[0].start, notes[-1].end
    if end - begin <= LONGEST:
        return []
    spots = [(n.end, good, n) for k, (n, after) in enumerate(zip(notes, notes[1:])) if (good := _good(last(k), after, bars, inside)) is not None]
    cost = lambda a, b: ((b - a - EASY) / 2.5) ** 2 + 6 * max(b - a - LONGEST, 0) + (20 if b - a < ENOUGH else 0)
    best = [(0.0, None, begin)]              # (到这里的代价, 前一个是第几个, 时间)
    for at, good, _ in [*spots, (end, 0, None)]:
        best.append(min((c + cost(when, at) - good, i) for i, (c, _, when) in enumerate(best)) + (at,))
    found, i = [], best[-1][1]
    while i:
        found.append(spots[i - 1][2])
        i = best[i][1]
    return found[::-1]


def places(score, document, names=None):
    """要加换气记号的音。names 是只看哪些音，None 是整份谱子。"""
    held = {name for name, note in document.notes.items() if note.find("notations/fermata") is not None}
    inside, found = _slurred(document), []
    bars = [at for at, _ in score.bars]
    for line in score.lines:
        if line.piano or line.tool is not None or not any(n.lyric for n in line.notes):
            continue
        for phrase in _phrases(line.notes, held):
            words = []
            for n in phrase:                 # 一字多音：标点跟着字，写在这个字的第一个音上
                words.append(n.lyric or (words[-1] if words else ""))
            here = lambda k: replace(phrase[k], lyric=words[k])
            for n in _cut(phrase, bars, inside, here):
                if n.ref and (names is None or n.ref in names) and n.ref not in found:
                    found.append(n.ref)
    return found


def _slurred(document):
    """连音线中间的音：后面不能换气。"""
    inside = set()
    for p in range(len(document.parts)):
        for voice in {voice_of(n) for n in document.parts[p].iter("note") if n.find("notations/slur") is not None}:
            for (first, _), (last, _) in document._slurs(p, voice):
                names = document.between(first.get("id"), last.get("id"))
                inside |= set(names[:-1]) - {last.get("id")}
    return inside
