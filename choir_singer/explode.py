"""把一行里的和弦拆给几个声部：最高的音给最上面的一行，往下一行一个。写合唱时可以先在一行上把和弦写好，再拆开。"""
import copy
from fractions import Fraction

from .document import EditError, midi_of, put, staff_of
from .i18n import Text
from .score import PIANO


def rows(document, names):
    """选中的音拆到哪几行谱：[(第几个声部, 第几条谱)]。选在人声上就从那一行往下，选在钢琴上就从第一行人声往下。"""
    p, _, _, event = document.event(document.in_order(names)[0])
    voices = [(q, "1") for q in range(len(document.parts)) if document.staves(q) == 1 and not PIANO.search(document.title(q))]
    here = p, staff_of(event.notes[0])
    return voices[voices.index(here):] if here in voices else voices


def split(document, names):
    names = [name for name in names if not document.is_grace(name)]
    if not names or not (clip := document.copy(names)):
        raise EditError(Text("请先选中一段和弦"))
    if len(clip) > 1:
        raise EditError(Text("一次只能拆一行谱上的和弦，请只选一行"))
    lane, targets = clip[0], rows(document, names)
    pitched = lambda notes: sorted((n for n in notes if n.find("pitch") is not None), key=midi_of, reverse=True)
    most = max(len(pitched(notes)) for *_, inner in lane.items for _, notes in inner)
    if most < 2:
        raise EditError(Text("选中的这一段里没有和弦"))
    if most > len(targets):
        raise EditError(Text("和弦有 {most} 个音，可是只有 {count} 行人声可以放", most=most, count=len(targets)))
    p, m, _, event = document.event(document.in_order(names)[0])
    beat, chosen = Fraction(event.start, document.divisions(p, m)), []
    for k, (q, staff) in enumerate(targets[:most]):
        own = copy.copy(lane)
        own.items = [(at, beats, [(b, [_only(notes, pitched(notes), k)]) for b, notes in inner]) for at, beats, inner in lane.items]
        chosen += document._paste_lane(own, q, m, document.voice_on(q, m, staff) or "1", staff, beat, False)
    return [name for name in chosen if name in document.notes]


def _only(notes, tones, k):
    """和弦里从高到低的第 k 个音；没有那么多音，就唱最低的那个。歌词写在和弦的第一个音上，每一行都要有。"""
    if not tones:
        return copy.deepcopy(notes[0])
    note = copy.deepcopy(tones[min(k, len(tones) - 1)])
    for item in note.findall("chord") + note.findall("lyric"):
        note.remove(item)
    for word in notes[0].findall("lyric"):
        note.append(copy.deepcopy(word))
    for kind in ("tuplet", "fermata"):                # 这些也只写在第一个音上
        for item in notes[0].findall(f"notations/{kind}"):
            if note.find(f"notations/{kind}") is None:
                holder = note.find("notations")
                if holder is None:
                    holder = put(note, "notations")
                holder.append(copy.deepcopy(item))
    return note
