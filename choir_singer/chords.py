"""和弦记号：C、F♯m7、G/B 这些，写在谱子上面。也可以听着谱子里的音自动写。"""
from bisect import bisect_left, bisect_right
from fractions import Fraction

import numpy as np

from . import harmonize
from .document import SEMITONES, STEPS, EditError
from .form import Form
from .harmony import parse, text_of
from .i18n import Text, t
from .marks import _find, _remove, _scan, _span, place
from .pedal import _notes

def set_chord(document, names, text, mark=None):
    """在选中的第一个音那里写一个和弦，写在最上面一行谱上面；那里已经有了就换掉。mark 是点中的那个和弦。text 空着就是去掉。"""
    new = parse(text) if text else None
    if text and new is None:
        raise EditError(Text("看不懂这个和弦。要写成 C、F#m7、Bbmaj7、G/B 这样"))
    if mark:
        p, staff, at = mark.part, mark.staff, mark.start
        _remove(document, p, _find(document, mark))
    else:
        p, staff, at, _ = _span(document, names)
    _clear(document, at, p, staff)
    if new is not None:
        place(document, p, staff, at, new)
    return [n for n in names if n in document.notes]


def _clear(document, at, p, staff):
    _remove(document, p, [x for mark, directions in _scan(document, p) if mark.kind == "chord" and mark.start == at and mark.staff == staff for x in directions])


def clear(document):
    """去掉谱子上所有的和弦。"""
    if not harmonize.forget(document):
        raise EditError(Text("谱子上没有和弦记号"))
    return []


# ---------- 自动写和弦 ----------
SHAPES = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10), "dim": (0, 3, 6), "m7b5": (0, 3, 6, 10), "dim7": (0, 3, 6, 9),
          "sus4": (0, 5, 7), "aug": (0, 4, 8)}
PRICE = {"": 0, "m": 0, "7": .12, "maj7": .2, "m7": .2, "dim": .25, "m7b5": .3, "dim7": .3, "sus4": .3, "aug": .4}      # 越少见的，要越像才算
STATES = [(root, kind) for root in range(12) for kind in SHAPES]
INSIDE = np.array([[(tone - root) % 12 in SHAPES[kind] for tone in range(12)] for root, kind in STATES], float)
ROOT = np.array([[tone == root for tone in range(12)] for root, _ in STATES], float)
THIRD = np.array([[(tone - root) % 12 == SHAPES[kind][1] for tone in range(12)] for root, kind in STATES], float)
COST = np.array([PRICE[kind] for _, kind in STATES])


def guess(document):
    """每个地方是什么和弦：[((第几小节, 第几拍), 根音, 种类, 低音)]。音符听不出和弦的地方没有。"""
    notes, bars = [], []
    for p in range(len(document.parts)):
        found, begins = _notes(document, p)
        notes += found
        bars = max(bars, begins, key=len)
    if not notes:
        return []
    spots = []                               # 一拍一拍地看：[(从第几拍, 到第几拍, (第几小节, 小节里第几拍), 换和弦的代价)]
    ends = [*bars[1:], max(n[1] for n in notes)]
    for m, (begin, end) in enumerate(zip(bars, ends)):
        beats, kind = document.meter(0, m)
        step = Fraction(3, 2) if kind == 8 and beats % 3 == 0 else Fraction(4, kind) if kind < 8 else Fraction(1)
        at = begin
        while at < end:
            strong = at == begin or beats == 4 and kind == 4 and at - begin == 2
            spots.append((at, min(at + step, end), (m, at - begin), .35 if at == begin else .5 if strong else .8))
            at += step
    weigh, low = np.zeros((len(spots), 12)), [None] * len(spots)
    begins = [float(a) for a, *_ in spots]
    for start, end, midi, *_ in notes:
        start, end = float(start), float(end)
        for i in range(max(bisect_right(begins, start) - 1, 0), bisect_left(begins, end)):
            a, b = begins[i], float(spots[i][1])
            both = min(end, b) - max(start, a)
            if both > 0:
                weigh[i, midi % 12] += both * (1.3 if start <= a else .7) * (1.2 if midi < 55 else 1)
                if start <= a and (low[i] is None or midi < low[i]):
                    low[i] = midi
    whole = weigh.sum(1)
    share = weigh / np.maximum(whole, .01)[:, None]
    bass = np.zeros_like(share)
    for i, midi in enumerate(low):
        if midi is not None:
            bass[i, midi % 12] = 1
    fit = 2.2 * share @ INSIDE.T + .55 * bass @ ROOT.T + .15 * bass @ THIRD.T + .25 * (share @ THIRD.T > .02) + .2 * (share @ ROOT.T > .02) - COST
    for i, (_, _, (m, _), _) in enumerate(spots):            # 和弦里有调外的音，要更像才算
        key = document.key(0, m)
        fit[i] -= .12 * (INSIDE @ np.isin(np.arange(12), [(SEMITONES[s] + key.get(s, 0)) % 12 for s in STEPS], invert=True))
    fit[whole < .3] = 0
    best, back = fit[0].copy(), []
    for i in range(1, len(spots)):           # 换和弦有代价：经过音、倚音不会每一拍都换出一个新和弦来
        stay, move = best, best.max() - spots[i][3]
        back.append(np.where(stay >= move, np.arange(len(STATES)), best.argmax()))
        best = np.maximum(stay, move) + fit[i]
    path = [int(best.argmax())]
    for step in reversed(back):
        path.append(int(step[path[-1]]))
    path.reverse()
    found, last = [], None
    for i, state in enumerate(path):
        if whole[i] < .3:                    # 没有音的地方不写
            continue
        if state != last:
            root, kind = STATES[state]
            under = low[i] % 12 if low[i] is not None else root
            if kind == "sus4" and (under - root) % 12 == 5:      # Dsus4/G 就是 Gsus2
                root, kind = under, "sus2"
            found.append((spots[i][2], root, kind, under if kind in SHAPES and under != root and (under - root) % 12 in SHAPES[kind] else root))
        last = state
    return found


def write_all(document):
    """听着谱子里所有的音，把和弦写在最上面一行谱的上面。原来写着的换掉。"""
    found = guess(document)
    if not found:
        raise EditError(Text("谱子里还没有音，听不出和弦"))
    harmonize.forget(document)
    if _thin(document):                      # 只有一条旋律：听不出和弦，按常见的进行来配
        sounds, begins = harmonize.tunes(document)
        last = None
        for span in harmonize.harmony(document, sounds, begins):
            begin, (root, kind, _) = begins[span.bar], span.chord
            if span.chord != last and any(x.at < begin + span.end and x.end > begin + span.start for x in sounds):
                place(document, 0, "1", (span.bar, span.start), parse(root[0] + {1: "#", -1: "b"}.get(root[1], "") + kind))
                last = span.chord
        return []
    for at, root, kind, bass in found:
        key = document.key(0, at[0])
        up = not any(alter < 0 for alter in key.values())
        # 小调里升高的七音、六音写成升号，别的不在调里的跟着调号走
        spelled = lambda tone: next(f"{s}{'#' if a > 0 else 'b' if a < 0 else ''}" for s, a in [(s, key.get(s, 0)) for s in STEPS] + [(s, 0) for s in STEPS] + [(s, 1 if up else -1) for s in STEPS]
                                    if (SEMITONES[s] + a - tone) % 12 == 0)
        name = spelled(root)
        place(document, 0, "1", at, parse(name + kind + (f"/{_under(name, root, bass, kind) or spelled(bass)}" if bass != root else "")))
    return []


def _thin(document):
    """谱子里多半只有一两个不同的音一起响。"""
    notes = [x for p in range(len(document.parts)) for x in _notes(document, p)[0]]
    begins = sorted({x[0] for x in notes})
    many, sounding, notes = [], [], sorted(notes, key=lambda x: x[0], reverse=True)
    for at in begins:
        sounding = [x for x in sounding if x[1] > at]
        while notes and notes[-1][0] <= at:
            sounding.append(notes.pop())
        many.append(len({x[2] % 12 for x in sounding}))
    return float(np.median(many)) < 2.5


def _under(name, root, bass, kind):
    """低音跟着根音来拼：D/F♯，不是 D/G♭。"""
    steps = {1: 2, 2: 4, 3: 6}[SHAPES[kind].index((bass - root) % 12)] if (bass - root) % 12 in SHAPES[kind] else None
    if steps is None or kind == "sus4":
        return None
    letter = STEPS[(STEPS.index(name[0]) + steps) % 7]
    alter = (bass - SEMITONES[letter] + 6) % 12 - 6
    return letter + {-1: "b", 0: "", 1: "#"}[alter] if abs(alter) < 2 else None


def ask(app, now=""):
    """写和弦的窗口。返回新的写法，"" 是去掉，None 是不改。"""
    form = Form(app, t("和弦记号"), t("例如 C、Am、F#m7、Bbmaj7、Dsus4、G/B、C7b9。升号写 #，降号写 b。只写在谱子上，不会响。") + (t("空着就是去掉。") if now else ""))
    words = form.entry(t("和弦"), now.replace("♯", "#").replace("♭", "b"), 220)
    shown = form.note(" ")

    def wrong():
        chord = parse(words()) if words() else None
        shown.configure(text=t("谱子上写成：{text}", text=text_of(chord)) if chord is not None else " ")
        return "" if chord is not None or now and not words() else t("看不懂这个和弦。要写成 C、F#m7、Bbmaj7、G/B 这样") if words() else " "
    form.checks.append(wrong)
    found = form.ask()
    return found and found[0]


