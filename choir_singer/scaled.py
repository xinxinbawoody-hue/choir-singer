"""把复制的音贴成两倍长或者一半长。"""
import copy
from fractions import Fraction

from .document import VALUES, EditError
from .i18n import Text


def lanes(clip, times):
    """clip 是 Document.copy 复制下来的。返回每个音都是 times 倍长的一份，原来的不动。"""
    times, names, made = Fraction(times), list(VALUES), []
    for lane in clip:
        lane = copy.copy(lane)
        lane.items = [(at * times, beats * times, [(b * times, [_note(n, times, names) for n in notes]) for b, notes in inner]) for at, beats, inner in lane.items]
        made.append(lane)
    return made


def _note(note, times, names):
    """三连音里的音要自己写着是几分音符；别的音贴的时候会按长短重新写。"""
    note = copy.deepcopy(note)
    for item in note.findall("type") + note.findall("time-modification/normal-type") if note.find("time-modification") is not None else ():
        beats = VALUES.get(item.text, 0) * times
        item.text = next((name for name in names if VALUES[name] == beats), None)
        if item.text is None:
            raise EditError(Text("这个长短写不出来"))
    return note
