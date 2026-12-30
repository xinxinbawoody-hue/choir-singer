"""提醒升降号：上一小节升过或降过的音，这一小节还原了，在音符前面用括号写上原来的升降号，免得唱错。只画出来，不改谱子。"""
from .document import SIGNS, pitch_of, put, staff_of


def _signs(fifths):
    """调号里哪些音是升的、降的：{音名: 1 或 -1}。"""
    order = "FCGDAEB"
    return {step: 1 for step in order[:max(fifths, 0)]} | {step: -1 for step in order[7 + min(fifths, 0):]}


def add(root):
    """在要排版的谱子里加上。返回加了几个。"""
    count = 0
    for part in root.findall("part"):
        keys, before = {}, {}                # 每条五线谱的调号；上一小节里和调号不一样的音：{(第几条谱, 音名, 八度): 升降}
        for measure in part.findall("measure"):
            changed, seen = {}, set()
            for el in measure:
                if el.tag == "attributes":
                    for key in el.findall("key"):
                        fifths = int(key.findtext("fifths") or 0)
                        if key.get("number"):
                            keys[key.get("number")] = _signs(fifths)
                        else:
                            keys = {None: _signs(fifths)}
                if el.tag != "note" or el.find("pitch") is None:
                    continue
                step, alter, octave = pitch_of(el)
                place = staff_of(el), step, octave
                usual = keys.get(place[0], keys.get(None, {})).get(step, 0)
                held = any(t.get("type") == "stop" for t in el.findall("tie"))
                if place in before and place not in seen and not held and alter == usual and el.find("accidental") is None:
                    put(el, "accidental", SIGNS.get(alter, "natural"), parentheses="yes")
                    count += 1
                if not held:
                    seen.add(place)
                if alter != usual:
                    changed[place] = alter
                elif not held:
                    changed.pop(place, None)
            before = changed
    return count
