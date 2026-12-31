"""和弦记号的写法：C、F♯m7、G/B 和 MusicXML 里的 <harmony> 互相换。"""
import re
import xml.etree.ElementTree as ET

# 写法 -> (MusicXML 里的种类, [(加的或改的是几度, 升降, add 或 alter)])。写法里都是英文字母、数字和 #、b
KINDS = {
    "": ("major", ()), "m": ("minor", ()), "7": ("dominant", ()), "maj7": ("major-seventh", ()), "m7": ("minor-seventh", ()),
    "dim": ("diminished", ()), "dim7": ("diminished-seventh", ()), "m7b5": ("half-diminished", ()), "aug": ("augmented", ()), "aug7": ("augmented-seventh", ()),
    "m(maj7)": ("major-minor", ()), "6": ("major-sixth", ()), "m6": ("minor-sixth", ()), "9": ("dominant-ninth", ()), "maj9": ("major-ninth", ()),
    "m9": ("minor-ninth", ()), "11": ("dominant-11th", ()), "maj11": ("major-11th", ()), "m11": ("minor-11th", ()), "13": ("dominant-13th", ()),
    "maj13": ("major-13th", ()), "m13": ("minor-13th", ()), "sus4": ("suspended-fourth", ()), "sus2": ("suspended-second", ()), "5": ("power", ()),
    "add9": ("major", ((9, 0, "add"),)), "m(add9)": ("minor", ((9, 0, "add"),)), "6/9": ("major-sixth", ((9, 0, "add"),)),
    "7sus4": ("suspended-fourth", ((7, 0, "add"),)), "9sus4": ("suspended-fourth", ((7, 0, "add"), (9, 0, "add"))),
    "7b5": ("dominant", ((5, -1, "alter"),)), "7#5": ("dominant", ((5, 1, "alter"),)), "7b9": ("dominant", ((9, -1, "add"),)), "7#9": ("dominant", ((9, 1, "add"),)),
    "7#11": ("dominant", ((11, 1, "add"),)), "7b13": ("dominant", ((13, -1, "add"),)), "maj7#11": ("major-seventh", ((11, 1, "add"),)),
}
SAME = {"M": "", "maj": "", "min": "m", "mi": "m", "-": "m", "M7": "maj7", "ma7": "maj7", "Maj7": "maj7", "Δ": "maj7", "Δ7": "maj7", "min7": "m7", "mi7": "m7", "-7": "m7",
        "°": "dim", "o": "dim", "°7": "dim7", "o7": "dim7", "ø": "m7b5", "ø7": "m7b5", "-7b5": "m7b5", "min7b5": "m7b5", "+": "aug", "+7": "aug7", "7+": "aug7",
        "mM7": "m(maj7)", "mmaj7": "m(maj7)", "min(maj7)": "m(maj7)", "min6": "m6", "-6": "m6", "M9": "maj9", "min9": "m9", "-9": "m9", "min11": "m11",
        "sus": "sus4", "madd9": "m(add9)", "(add9)": "add9", "69": "6/9", "7sus": "7sus4", "9sus": "9sus4"}
CHORD = re.compile(r"([A-Ga-g])([#b]?)(.*?)(?:/([A-Ga-g])([#b]?))?")
NONE = "N.C."


def _plain(text):
    return "".join(text.split()).replace("♯", "#").replace("♭", "b").replace("＃", "#")


def _pretty(text):
    return text.replace("#", "♯").replace("b", "♭")


def parse(text):
    """“F#m7b5/A”变成 <harmony>；看不懂就是 None。"""
    text = _plain(text)
    harmony = ET.Element("harmony")
    if text.upper().replace(".", "") == "NC":
        root = ET.SubElement(harmony, "root")
        ET.SubElement(root, "root-step", text="").text = "C"
        ET.SubElement(harmony, "kind", text=NONE).text = "none"
        return harmony
    found = CHORD.fullmatch(text)
    if not found:
        return None
    letter, sign, rest, bass, low = found.groups()
    if letter.islower() and letter + sign + rest != text.split("/")[0]:
        return None
    rest = SAME.get(rest, rest)
    if rest not in KINDS and not re.fullmatch(r"[0-9a-zA-Z#()+°øΔ,-]{1,16}", rest):
        return None
    kind, degrees = KINDS.get(rest, ("other", ()))
    _tone(harmony, "root", letter.upper(), sign)
    ET.SubElement(harmony, "kind", text=_pretty(rest)).text = kind
    if bass:
        _tone(harmony, "bass", bass.upper(), low)
    for value, alter, what in degrees:
        degree = ET.SubElement(harmony, "degree", {"print-object": "no"})
        for tag, x in (("value", value), ("alter", alter), ("type", what)):
            ET.SubElement(degree, f"degree-{tag}").text = str(x)
    return harmony


def _tone(harmony, tag, letter, sign):
    item = ET.SubElement(harmony, tag)
    ET.SubElement(item, f"{tag}-step").text = letter
    if sign:
        ET.SubElement(item, f"{tag}-alter").text = "1" if sign == "#" else "-1"


def _name(item, tag):
    alter = round(float(item.findtext(f"{tag}-alter") or 0))
    return (item.findtext(f"{tag}-step") or "") + ("♯" * alter if alter > 0 else "♭" * -alter)


def suffix(harmony):
    """根音后面写的字。文件里没写怎么显示，就按种类来。"""
    kind = harmony.find("kind")
    if kind is None:
        return ""
    if kind.get("text") and all(d.get("print-object") == "no" for d in harmony.findall("degree")):
        return _pretty(kind.get("text")) if kind.text != "none" else kind.get("text")
    plain = tuple((int(d.findtext("degree-value") or 0), round(float(d.findtext("degree-alter") or 0)), d.findtext("degree-type")) for d in harmony.findall("degree"))
    for words, (name, degrees) in KINDS.items():
        if name == kind.text and degrees == plain:
            return _pretty(words)
    base = next((words for words, (name, degrees) in KINDS.items() if name == kind.text and not degrees), "")
    more = [("add" if what == "add" and not alter else "no" if what == "subtract" else "") + {1: "#", -1: "b"}.get(alter, "") + str(value) for value, alter, what in plain
            if str(value) not in re.findall(r"\d+", kind.get("text") or "")]          # MuseScore 写的 add4、2 里已经有这个数了，不再说一遍
    return _pretty(kind.get("text") or base) + (_pretty(f"({','.join(more)})") if more else "")


def text_of(harmony):
    """谱子上显示成什么，例如 F♯m7/A。"""
    kind, root, bass = harmony.find("kind"), harmony.find("root"), harmony.find("bass")
    if kind is not None and kind.text == "none":
        return NONE
    return (_name(root, "root") if root is not None else "") + suffix(harmony) + ("/" + _name(bass, "bass") if bass is not None else "")
