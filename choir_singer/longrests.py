"""分谱上连着休止的小节合成一条，上面写着一共几小节。只在印出来的谱子上这样，窗口里还是一小节一小节的，好写音。"""
import xml.etree.ElementTree as ET


def _ends(measure):
    """右边画着双小节线或者终止线，没有反复。"""
    lines = measure.findall("barline")
    return bool(lines) and all(x.get("location", "right") == "right" and {y.tag for y in x} <= {"bar-style"} for x in lines)


def _empty(measure, first=False):
    """整小节休止，也没有别的记号。first 是一条里的第一小节：前面可以换速度、换调号、写排练记号。"""
    sounded = False
    for item in measure:
        if item.tag == "note":
            if item.find("rest") is None or item.find("notations/fermata") is not None:
                return False
            sounded = True
        elif item.tag in ("attributes", "direction", "print"):
            if not first or sounded or item.find("direction-type/wedge") is not None:
                return False
        elif item.tag not in ("backup", "forward") and not (item.tag == "barline" and _ends(measure)):
            return False
    return sounded


def runs(part):
    """[(从第几小节起, 几小节)]，两小节以上才算。"""
    found, begin = [], None
    measures = part.findall("measure")
    for m, measure in enumerate(measures + [None]):
        if begin is not None and (measure is None or not _empty(measure) or _ends(measures[m - 1])):
            if m - begin > 1:
                found.append((begin, m - begin))
            begin = None
        if begin is None and measure is not None and _empty(measure, first=True):
            begin = m
    return found


def join(root):
    """只有一个声部、一行谱的时候才合。返回每一条里第一个休止符的编号。"""
    parts = root.findall("part")
    if len(parts) != 1 or any(int(x.text) > 1 for x in parts[0].iter("staves")):
        return []
    measures, names = parts[0].findall("measure"), []
    for begin, count in runs(parts[0]):
        # 另外写一份 attributes：和谱号写在一起，Verovio 会在后面再画一次谱号
        attributes = ET.Element("attributes")
        ET.SubElement(ET.SubElement(attributes, "measure-style"), "multiple-rest").text = str(count)
        at = next(i for i, x in enumerate(measures[begin]) if x.tag == "note")
        names.append(measures[begin][at].get("id") or "")
        measures[begin].insert(at, attributes)
        for line in measures[begin + count - 1].findall("barline"):          # 合起来以后只看得见第一小节
            measures[begin + count - 1].remove(line)
            measures[begin].append(line)
    return names
