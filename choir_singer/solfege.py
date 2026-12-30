"""音符下面写唱名（do re mi），练视唱用。首调：大调的主音是 do，小调的主音是 la。只画在谱子上，不改谱子。"""
from .document import STEPS, pitch_of

SCALE = ("do", "re", "mi", "fa", "sol", "la", "ti")
RAISED, LOWERED = ("di", "ri", "mis", "fi", "si", "li", "tis"), ("du", "ra", "me", "fe", "se", "le", "te")     # 很少见的 do 降半音写成 du，免得和别的弄混


def name(step, alter, fifths):
    """这个音在这个调里唱什么。"""
    k = (STEPS.index(step) - 4 * fifths) % 7             # 每多一个升号，do 高五度，也就是四个音名
    # 这个音名在调号里是升还是降
    order = "FCGDAEB".index(step)
    inside = 1 if order < fifths else -1 if 6 - order < -fifths else 0
    off = alter - inside
    return (SCALE if off == 0 else RAISED if off > 0 else LOWERED)[k]


def of_score(score, document):
    """{音的编号: 唱名}。延音线后面的音不用再写；钢琴不写。"""
    found, keys = {}, {}
    for line in score.lines:
        if line.piano:
            continue
        for n in line.notes:
            note = document.notes.get(n.ref)
            if note is None or n.ref in found or note.find("pitch") is None:
                continue
            place = document.place[n.ref]
            if place not in keys:
                key = document._attribute(*place, "key")
                keys[place] = int(key.findtext("fifths") or 0) if key is not None else 0
            step, alter, _ = pitch_of(note)
            found[n.ref] = name(step, round(alter), keys[place])
    return found
