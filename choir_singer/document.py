"""可以修改的谱子：音高、长短、歌词、小节。改的是内存里的 MusicXML，另存之前不碰原文件。

时间都用“格”计算：一拍（四分音符）等于 divisions 格，这是 MusicXML 自己的单位。
"""
import copy
import itertools
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from fractions import Fraction

from .i18n import Text
from .score import PIANO, SAID, Reader, keep_away, said, tempo_of
from .shared import members

STEPS = "CDEFGAB"
SEMITONES = dict(zip(STEPS, (0, 2, 4, 5, 7, 9, 11)))
# 音符时值：名字 -> 几拍
VALUES = {"whole": Fraction(4), "half": Fraction(2), "quarter": Fraction(1), "eighth": Fraction(1, 2),
          "16th": Fraction(1, 4), "32nd": Fraction(1, 8), "64th": Fraction(1, 16)}
FLAGS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4}
SIGNS = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp"}
# 一个音符里各项内容规定的先后顺序
ORDER = ["grace", "cue", "chord", "pitch", "unpitched", "rest", "duration", "tie", "instrument", "footnote", "level", "voice",
         "type", "dot", "accidental", "time-modification", "stem", "notehead", "notehead-text", "staff", "beam", "notations",
         "lyric", "play", "listen"]


ATTRIBUTES = ["divisions", "key", "time", "staves", "part-symbol", "instruments", "clef", "staff-details", "transpose"]


LINE = "line-break-"                         # 用户自己加的换行，写在 <print> 的编号里，和 MuseScore 排版时自动写的分开


OWN_DOWN = re.compile(r"-?\d+\.\d{3}")


def own_break(item):
    """这个 <print> 是不是用户自己加的换行。"""
    return (item.get("id") or "").startswith(LINE)


def word_down(lyric):
    """用户把这个字往下挪了几格（负数是往上）。别的软件也写 relative-y，但那是配着它自己的排版的，不能用；自己写的有三位小数。"""
    value = lyric.get("relative-y") or ""
    return -float(value) / 10 if OWN_DOWN.fullmatch(value) else 0


def set_word_down(lyric, spaces):
    lyric.attrib.pop("relative-y", None)
    if spaces:
        lyric.set("relative-y", f"{-10 * spaces:.3f}")


class EditError(Exception):
    """这一步改不了，消息可以直接给用户看。"""


@dataclass
class Event:
    """一个声部里的一个音、一个和弦或一个休止符。"""
    start: int
    length: int
    notes: list = field(default_factory=list)

    @property
    def end(self):
        return self.start + self.length

    @property
    def rest(self):
        return self.notes[0].find("rest") is not None

    @property
    def tuplet(self):
        return any(n.find("time-modification") is not None for n in self.notes)


@dataclass
class Lane:
    """复制下来的一个声部。"""
    row: int                                 # 在第几条五线谱上，从整份谱子最上面数
    voice: int                               # 是那条五线谱上的第几个声部
    items: list = field(default_factory=list)            # [(离开头几拍, 占几拍, [(几拍, 音符们)])]
    slurs: list = field(default_factory=list)            # 连音线：[(从第几个音, 到第几个音)]
    events: list = field(default_factory=list)           # 复制的时候用


def voice_of(note):
    return note.findtext("voice") or "1"


def staff_of(note):
    return note.findtext("staff") or "1"


def put(note, tag, text=None, **attributes):
    """在音符里放一项内容，位置按规定的顺序来。"""
    item = ET.Element(tag, attributes)
    item.text = text
    place = ORDER.index(tag)
    at = next((i for i, x in enumerate(note) if x.tag in ORDER and ORDER.index(x.tag) > place), len(note))
    note.insert(at, item)
    return item


def attribute_place(item):
    """调号、拍号这些写在小节开头时的先后顺序。"""
    return ATTRIBUTES.index(item.tag) if item.tag in ATTRIBUTES else len(ATTRIBUTES)


def drop(note, *tags):
    for item in [x for x in note if x.tag in tags]:
        note.remove(item)


def delay(mark, cells):
    """让强弱、踏板这类记号比它写着的位置晚（负数是早）几格。"""
    offset = mark.find("offset")
    if offset is None:
        if not cells:
            return
        offset = ET.Element("offset")
        mark.insert(next((i for i, x in enumerate(mark) if x.tag in ("editorial", "footnote", "level", "voice", "staff", "sound", "listening")), len(mark)), offset)
    offset.text = str(int(float(offset.text or 0)) + cells)


def pitch_of(note):
    p = note.find("pitch")
    return p.findtext("step"), round(float(p.findtext("alter") or 0)), int(p.findtext("octave"))


def midi_of(note):
    step, alter, octave = pitch_of(note)
    return 12 * (octave + 1) + SEMITONES[step] + alter


def pitch_name(midi, fifths=0):
    """给人看的音名，例如 60 是 C4。fifths 是调号有几个升号（负数是降号）：降号的调里写 D♭，不写 C♯。"""
    first = max(min(max(min(fifths - 4, -1), -6), fifths - 1), fifths - 6)       # 五度圈上挨着的十二个音，C 是 0：调里的都在，尽量不写重升重降和 C♭、E♯
    place = (7 * midi - first) % 12 + first
    alter = (place + 1) // 7
    return "FCGDAEB"[(place + 1) % 7] + ("♭" * -alter or "♯" * alter) + str((midi - alter) // 12 - 1)


PIECES = re.compile(r"(?P<gap>\s+)|(?P<hold>[-_\u2010-\u2015]+)|"
                    r"(?P<word>[\u3400-\u9fff]|[\u3041-\u30fa\u30fc-\u30ff][ぁぃぅぇぉゃゅょゎっァィゥェォャュョヮッ]*|[^\W_\u3041-\u9fff][^\s\-_\u2010-\u2015\u3041-\u9fff]*)|(?P<mark>.)")


def syllables(text):
    """把一段歌词拆成一个音唱一个的：[(字, 后面是不是同一个词)]。字是空的，表示接着唱前一个字。

    汉字和假名一个一个拆（きゃ 算一个），标点跟着前面的字；字母按空格拆，同一个词的音节之间写减号（eve-ning）。
    多写的减号和下划线，每个多唱一个音：啊--、a--men。
    """
    pieces, result, ahead = [(m.lastgroup, m[0]) for m in PIECES.finditer(text)], [], ""
    for i, (kind, piece) in enumerate(pieces):
        if kind == "word":
            result.append((ahead + piece, False))
            ahead = ""
        elif kind == "mark":                 # 标点跟着前面的字；前引号和空格后面的，跟着后面的字
            if piece[0] in "“‘「『（([《" or ahead or not result or pieces[i - 1][0] == "gap":
                ahead += piece
            else:
                result[-1] = result[-1][0] + piece, False
        elif kind == "hold" and result:
            inside = "-" in piece and i + 1 < len(pieces) and pieces[i + 1][0] == "word" and pieces[i - 1][0] == "word" and all(
                word[-1] < "\u3041" for word in (pieces[i - 1][1], pieces[i + 1][1]))
            if inside:
                result[-1] = result[-1][0], True
            result += [("", False)] * (len(piece) - inside)
    return result


@dataclass(frozen=True)
class Snapshot:
    """谱子某一刻的样子，按小节存成文字。没改过的小节各版共用同一份文字，所以存得快，也占不了多少内存。"""
    ROW = 16                                 # 一行谱最多大概有几个小节
    head: str                                # 声部前面的全部内容
    parts: tuple                             # 每个声部的 (编号, 各小节的文字)

    def text(self):
        return self.head + "".join(f'<part id="{name}">{"".join(bars)}</part>' for name, bars in self.parts) + "</score-partwise>"

    def tree(self):
        """一段一段地读：一口气读完一首歌要 0.1 秒，这期间别的线程（界面）动不了。"""
        text, parser = self.text(), ET.XMLParser()
        for at in range(0, len(text), 50000):
            parser.feed(text[at:at + 50000])
        return parser.close()

    def lines(self, first, last):
        """只留排第 first 到 last 小节用得到的内容：这几小节、前后各一小节，还有前面写过的谱号调号。

        最后一行多宽要看上一行（见 engraving 的 system），所以多留 ROW 小节。"""
        near = first - (self.ROW if last + 1 >= max(len(bars) for _, bars in self.parts) else 1)
        keep = lambda i, bar: bar if near <= i <= last or i < first and re.search("<(attributes|wedge|pedal|octave-shift)", bar) else "<measure />"
        return Snapshot(self.head, tuple((name, tuple(keep(i, bar) for i, bar in enumerate(bars[:last + 2]))) for name, bars in self.parts))

    def breaks(self):
        """用户让哪些小节从新的一行开始。"""
        return {m for m, bar in enumerate(self.parts[0][1]) if f'<print id="{LINE}' in bar} if self.parts else set()

    def pages(self):
        """用户让哪些小节从新的一页开始。"""
        return {m for m, bar in enumerate(self.parts[0][1]) if re.search(f'<print id="{LINE}[^>]*new-page', bar)} if self.parts else set()

    def differs(self, other):
        """和另一版比，哪些小节不一样；小节数或者声部的名字变了就是 None。"""
        if self.head != other.head or [len(bars) for _, bars in self.parts] != [len(bars) for _, bars in other.parts]:
            return None
        return {i for (_, a), (_, b) in zip(self.parts, other.parts) for i, (x, y) in enumerate(zip(a, b)) if x is not y and x != y}

    def grown(self, other):
        """和另一版比，中间多了或者少了几个小节：(从第几小节开始不一样, 另一版到第几小节为止, 多了几个)；看不出来就是 None。

        小节号跟着变不算不一样。"""
        if self.head != other.head or not self.parts:
            return None
        more = {len(a) - len(b) for (_, a), (_, b) in zip(self.parts, other.parts)}
        if len(more) != 1 or not (n := more.pop()) or len({len(a) for _, a in self.parts}) != 1:
            return None
        inside = lambda bar: bar[bar.index(">"):]
        same = lambda x, y: x is y or inside(x) == inside(y)
        count = len(other.parts[0][1])
        most = min(count, count + n)
        first = min(next((i for i in range(most) if not same(a[i], b[i])), most) for (_, a), (_, b) in zip(self.parts, other.parts))
        after = min(next((i for i in range(most - first) if not same(a[-1 - i], b[-1 - i])), most - first) for (_, a), (_, b) in zip(self.parts, other.parts))
        return first, count - after, n


def _close_pedals(part):
    """踏板没松开又踩下一次时，补上“松开”。

    MuseScore 导出时常常漏写它；自己再读回来，就会把前一条踏板线整条丢掉。
    """
    down = {}                                # 每条五线谱上踩着的踏板
    for measure in part.findall("measure"):
        for direction in measure.findall("direction"):
            pedal = direction.find("direction-type/pedal")
            if pedal is None:
                continue
            staff, kind = direction.findtext("staff") or "1", pedal.get("type")
            if kind in ("start", "resume", "sostenuto", "change") and staff in down:
                measure.insert(list(measure).index(direction), _lift_pedal(direction, down[staff]))
            if kind in ("stop", "discontinue"):
                down.pop(staff, None)
            elif kind != "continue":
                if kind in ("resume", "change"):             # 都写成最普通的踩下，后面好改
                    pedal.set("type", "start")
                down[staff] = pedal
    for staff, pedal in down.items():        # 踩到谱子结尾
        end = ET.SubElement(measure, "direction")
        ET.SubElement(ET.SubElement(end, "direction-type"), "pedal", type="stop", line=pedal.get("line", "yes"), sign="no")
        ET.SubElement(end, "staff").text = staff


def _lift_pedal(direction, pedal):
    """在 direction 的位置上松开 pedal。"""
    new = ET.Element("direction", {k: v for k, v in direction.attrib.items() if k != "id"})
    ET.SubElement(ET.SubElement(new, "direction-type"), "pedal", type="stop", line=pedal.get("line", "yes"), sign="no")
    new.extend([copy.deepcopy(item) for item in direction if item.tag in ("offset", "staff")])
    return new


SHORT = [(r"^(piano|pno|钢琴)\b", "Pno."), (r"^mezzo|^女中", "Mz."), (r"^sop|^女高", "S."), (r"^alto?\b|^contralto|^女低", "A."), (r"^ten(or)?\b|^男高", "T."),
         (r"^bari?(tone)?\b|^男中", "Bar."), (r"^bass\b(?! ?(guitar|clar|drum|trom|flute))|^男低", "B."), (r"^org(an)?\b|^管风琴", "Org."),
         (r"\bbass clarinet", "B. Cl."), (r"\bviolins?\b", "Vln."), (r"\bviolas?\b", "Vla."), (r"\b(violon)?cellos?\b", "Vc."), (r"\bdouble bass|\bcontrabass\b", "D.B."), (r"\bflutes?\b", "Fl."),
         (r"\boboes?\b", "Ob."), (r"\bclarinets?\b", "Cl."), (r"\bbassoons?\b", "Bsn."), (r"\bhorns?\b", "Hn."), (r"\btrumpets?\b", "Tpt."),
         (r"\btrombones?\b", "Tbn."), (r"\btuba\b", "Tba."), (r"\btimpani\b", "Timp."), (r"\bharp\b", "Hrp."), (r"\bpercussion\b", "Perc."),
         (r"\bbass guitar\b", "Bass"), (r"\bguitars?\b", "Gtr."), (r"\bdrum ?(set|kit|s)\b", "Dr."), (r"\bkeyboards?\b", "Kbd.")]


def _short(name):
    """声部名字的简称：“Soprano 2”和“女高音 2”是“S. 2”，“Piano”和“钢琴”是“Pno.”。"""
    together = members(name)
    if together and name.isascii() and not any(number for _, number, _ in together):
        return "".join(letter for letter, *_ in together)                # Soprano/Alto 是 SA，不是 S.
    found = re.search(r"[\dⅠ-Ⅻ]+$|\b[IV]+(?=\.?$)", name) or re.match(r"\d+(?=(st|nd|rd|th)\b)", name)           # Violin II、1st Violin
    number = " " + found[0] if found else ""
    known = next((short for rule, short in SHORT if re.search(rule, name, re.I)), None)
    if known:
        return known + number
    words = name.split()
    if not name.isascii():
        return name if len(name) <= 4 else name[:2]
    return " ".join(w if w.isdigit() or len(w) == 1 or found and w == found[0] else w[0].upper() + "." for w in words)


def _stay_piano(about):
    """这个声部只是名字叫“钢琴”，没写用什么乐器。改名以前先写上，不然改完就当成人声了。"""
    number = about.findtext("midi-instrument/midi-program") or ""
    if number.strip() in map(str, range(1, 9)):
        return
    tone = about.find("midi-instrument")
    if tone is None:
        name = about.find("score-instrument")
        if name is None:
            name = ET.SubElement(about, "score-instrument", id=about.get("id") + "-I1")
            ET.SubElement(name, "instrument-name").text = "Piano"
        tone = ET.SubElement(about, "midi-instrument", id=name.get("id"))
    program = tone.find("midi-program")
    if program is None:
        program = ET.Element("midi-program")
        tone.insert(sum(x.tag in ("midi-channel", "midi-name", "midi-bank") for x in tone), program)
    program.text = "1"


class Document:
    def __init__(self, root):
        for item in root.iter():             # 去掉排版用的空白，存每一版都快一些
            if len(item) and not (item.text or "").strip():
                item.text = None
            if not (item.tail or "").strip():
                item.tail = None
        for part in root.findall("part"):
            _close_pedals(part)
            for measure in part.iterfind("measure"):
                keep_away(measure)
        self.root = root
        self.version = 0                     # 每改一次就换一个新号码
        self.saved = 0                       # 上次保存时的号码
        self.kept = {}                       # 号码 -> Snapshot，撤回时用
        self.chosen = {}                     # 号码 -> 那时选着的音
        self.texts = {}                      # 小节内容的指纹 -> 它的文字
        self.number_size = {}                # 简谱自动挑好的大小，见 jianpu.pages
        self.numbers = itertools.count(1)
        self.reader = Reader()
        self._index()
        self.write_head()
        self._keep()

    def write_head(self):
        """声部前面的内容（标题、作者、声部名字）改了以后，重新记下来。"""
        front = ET.Element(self.root.tag, self.root.attrib)
        front.extend([item for item in self.root if item.tag != "part"])
        front.text = "\n"                    # 保证写成有头有尾的样子
        self.head = ET.tostring(front, encoding="unicode").removesuffix(f"</{self.root.tag}>")

    # ---------- 查找 ----------
    def _index(self):
        """给每个音符一个编号，并记下它在哪个声部、哪个小节。"""
        self.parts, self.notes, self.place = self.root.findall("part"), {}, {}
        self.within = {}                     # (声部, 小节) -> 里面的音符
        used = {n.get("id") for n in self.root.iter("note")}
        self.fresh = fresh = (f"n{i}" for i in itertools.count() if f"n{i}" not in used)
        for p, part in enumerate(self.parts):
            for m, measure in enumerate(part.findall("measure")):
                for note in measure.findall("note"):
                    if not note.get("id") or note.get("id") in self.notes:
                        note.set("id", next(fresh))
                    self.notes[note.get("id")], self.place[note.get("id")] = note, (p, m)
                    self.within.setdefault((p, m), {})[note.get("id")] = note

    def _index_bar(self, p, m):
        """只有这一小节变了：重新记它就够了。一次改几百个音时，每改一个都从头记一遍会很慢。"""
        for name in [name for name, note in self.within.pop((p, m), {}).items() if self.notes.get(name) is note]:
            del self.notes[name], self.place[name]
        for note in self.measure(p, m).findall("note"):
            if not note.get("id") or note.get("id") in self.notes:
                note.set("id", next(self.fresh))
            self.notes[note.get("id")], self.place[note.get("id")] = note, (p, m)
            self.within.setdefault((p, m), {})[note.get("id")] = note

    def silent(self):
        """哪些是整小节的休止。"""
        return {name for name, note in self.notes.items()
                if (rest := note.find("rest")) is not None and (rest.get("measure") == "yes" or note.findtext("type", "whole") == "whole")}

    def measure(self, p, m):
        measures = self.parts[p].findall("measure")
        return measures[m] if m < len(measures) else None

    def _attribute(self, p, m, name):
        """到这一小节为止，拍号、调号之类最后一次写的是什么。"""
        found = None
        for measure in self.parts[p].findall("measure")[:m + 1]:
            for a in measure.findall("attributes"):
                found = a.find(name) if a.find(name) is not None else found
        return found

    def divisions(self, p, m):
        found = self._attribute(p, m, "divisions")
        return int(found.text) if found is not None else 1

    def meter(self, p, m):
        time = self._attribute(p, m, "time")
        if time is None or time.find("beats") is None:
            return 4, 4
        return sum(map(int, time.findtext("beats").split("+"))), int(time.findtext("beat-type"))

    def key(self, p, m):
        """调号里升降的音：{音名: 升降}。"""
        found = self._attribute(p, m, "key")
        fifths = int(found.findtext("fifths") or 0) if found is not None else 0
        return {s: 1 for s in "FCGDAEB"[:max(fifths, 0)]} | {s: -1 for s in "BEADGCF"[:max(-fifths, 0)]}

    def _alter(self, p, m, staff, start, letter, octave):
        """在小节里 start 那里写这个音名，该升还是降：同一小节前面这个高度写过升降号就跟着它，和谱子上看到的一样；没写过就看调号。"""
        found, now = (-1, self.key(p, m).get(letter, 0)), 0
        for el in self.measure(p, m):
            if el.tag not in ("note", "backup", "forward"):
                continue
            length = int(el.findtext("duration") or 0) * (-1 if el.tag == "backup" else 1)
            at = now - (length if el.find("chord") is not None else 0)
            now += length if el.find("chord") is None else 0
            if found[0] <= at < start and el.find("pitch") is not None and staff_of(el) == str(staff) and not any(
                    x.get("type") == "stop" for x in el.findall("tie")):
                step, alter, there = pitch_of(el)
                if (step, there) == (letter, octave):
                    found = at, alter
        return found[1]

    def events(self, measure, voice):
        """这个小节里这个声部的所有音，按时间排好。"""
        found, now, last = [], 0, None
        for el in measure:
            if el.tag in ("backup", "forward"):
                now += int(el.findtext("duration")) * (1 if el.tag == "forward" else -1)
            elif el.tag == "note" and el.find("grace") is None:
                if el.find("chord") is not None:
                    if last and voice_of(el) == voice:
                        last.notes.append(el)
                    continue
                last = Event(now, int(el.findtext("duration") or 0), [el])
                now = last.end
                if voice_of(el) == voice:
                    found.append(last)
        return sorted(found, key=lambda e: e.start)

    def event(self, name):
        """编号对应的音：(第几个声部, 第几小节, 声部里的 voice, 音)。"""
        if name not in self.notes:
            raise EditError(Text("请先点选一个音符或休止符"))
        note, (p, m) = self.notes[name], self.place[name]
        if note.find("grace") is not None:
            raise EditError(Text("倚音只能改音高或者删掉，别的请改它后面的主音"))
        voice = voice_of(note)
        found = next((e for e in self.events(self.measure(p, m), voice) if any(n is note for n in e.notes)), None)
        return p, m, voice, found

    # ---------- 倚音 ----------
    def graces(self, name):
        """一个主音前面的倚音，按先后排好，不算倚音和弦里的其他音。"""
        note, found = self.notes[name], []
        children = list(self.measure(*self.place[name]))
        for el in reversed(children[:next(i for i, x in enumerate(children) if x is note)]):
            if el.tag in ("backup", "forward") or el.tag == "note" and el.find("grace") is None and voice_of(el) == voice_of(note):
                break
            if el.tag == "note" and voice_of(el) == voice_of(note):
                found.insert(0, el)
        return [x for x in found if x.find("chord") is None]

    def is_grace(self, name):
        return name in self.notes and self.notes[name].find("grace") is not None

    def main(self, name):
        """倚音后面的主音；本来就不是倚音，就是它自己。"""
        if not self.is_grace(name):
            return name
        note, seen = self.notes[name], False
        for el in self.measure(*self.place[name]):
            seen = seen or el is note
            if seen and el.tag == "note" and el.find("grace") is None and voice_of(el) == voice_of(note):
                return el.get("id")
        raise EditError(Text("这个倚音后面没有主音"))

    def beside(self, name, step):
        """方向键走到的下一个音，倚音也一个一个走。"""
        main = self.event(self.main(name))[3].notes[0].get("id")
        row = [x.get("id") for x in self.graces(main)] + [main]
        i = (row.index(name) if name in row else len(row) - 1) + step
        if 0 <= i < len(row):
            return row[i]
        other = self.around(main, step)
        before = self.graces(other) if other and step > 0 else ()
        return before[0].get("id") if before else other

    def add_grace(self, names, short=True):
        """在选中的音前面加倚音，先写成高一级的音。short 是带斜线的短倚音。"""
        heads = {id(e.notes[0]): e.notes[0] for e in (self.event(n)[3] for n in names) if not e.rest}.values()
        if not heads:
            raise EditError(Text("请先点选一个音符"))
        made = []
        for note in heads:
            p, m = self.place[note.get("id")]
            step, _, octave = pitch_of(note)
            place = STEPS.index(step) + 7 * octave + 1
            new, measure = ET.Element("note"), self.measure(p, m)
            put(new, "grace", None, **({"slash": "yes"} if short else {}))
            put(new, "pitch")
            put(new, "voice", voice_of(note))
            if note.find("staff") is not None:
                put(new, "staff", staff_of(note))
            self._set_pitch(new, STEPS[place % 7], self.key(p, m).get(STEPS[place % 7], 0), place // 7)
            measure.insert(next(i for i, x in enumerate(measure) if x is note), new)
            made.append((new, note))
        self._index()
        for new, note in made:
            self._beam_graces(note)
            self._write_accidentals(*self.place[note.get("id")])
        return [new.get("id") for new, _ in made]

    def _beam_graces(self, main):
        group = self.graces(main.get("id"))
        for i, note in enumerate(group):
            drop(note, "beam", "type", "stem")
            put(note, "type", "16th" if len(group) > 1 else "eighth")
            put(note, "stem", "up")
            for level in "12" if len(group) > 1 else "":
                put(note, "beam", "begin" if not i else "end" if i + 1 == len(group) else "continue", number=level)

    def _delete_grace(self, name):
        note, main, measure = self.notes[name], self.main(name), self.measure(*self.place[name])
        after = list(measure)[list(measure).index(note) + 1]
        if note.find("chord") is None and after.find("chord") is not None:
            drop(after, "chord")
        measure.remove(note)
        self._index()
        self._beam_graces(self.notes[main])
        self._write_accidentals(*self.place[main])
        return main

    def _with_graces(self, note):
        """主音前面所有的倚音，倚音和弦里的音也算。"""
        group, found, taken = self.graces(note.get("id")), [], False
        for el in self.measure(*self.place[note.get("id")]):
            taken = any(el is x for x in group) or taken and el.find("chord") is not None and el.find("grace") is not None
            if taken:
                found.append(el)
        return found

    def _drop_graces(self, note):
        """主音没有了，前面的倚音也去掉。"""
        for x in self._with_graces(note):
            self.measure(*self.place[note.get("id")]).remove(x)

    def around(self, name, step):
        """同一个声部里前一个（-1）或后一个（1）音的编号，可以跨小节。"""
        p, m, voice, event = self.event(name)
        events = self.events(self.measure(p, m), voice)
        i = next(i for i, e in enumerate(events) if e.notes[0] is event.notes[0]) + step
        while not 0 <= i < len(events):
            m += step
            measure = self.measure(p, m) if m >= 0 else None
            if measure is None:
                return None
            events = self.events(measure, voice)
            i = 0 if step > 0 else len(events) - 1
            if events:
                break
        return events[i].notes[0].get("id")

    def after(self, name):
        """接着写的地方：这个音后面的音；这个音用延音线连到了后面，就从连着的最后一个的后面算。"""
        last = name = self.main(name)
        while (name := self.around(name, 1)) and any(t.get("type") == "start" for t in self.notes[last].findall("tie")):
            last = name
        return last, name

    def between(self, first, last):
        """从 first 到 last 之间所有音的编号；不在同一个声部，就是两行谱之间每一行同一段时间里的音。"""
        a, b = (self.event(self.main(x)) for x in (first, last))
        if (a[0], a[2]) != (b[0], b[2]):
            return self._block(a, b)
        if (a[1], a[3].start) > (b[1], b[3].start):
            a, b = b, a
        return [n.get("id") for m in range(a[1], b[1] + 1) for e in self.events(self.measure(a[0], m), a[2])
                if (a[1], a[3].start) <= (m, e.start) <= (b[1], b[3].start) for n in e.notes]

    def table(self):
        """整份谱子从上到下的每一条五线谱：[(第几个声部, 声部里第几条)]。"""
        return [(p, str(k + 1)) for p in range(len(self.parts)) for k in range(self.staves(p))]

    def _block(self, a, b):
        """a、b 是一块地方的两个角，见 event()：中间每一条五线谱、每个声部里的音都算。"""
        table = self.table()
        rows = sorted(table.index((p, staff_of(e.notes[0]))) for p, _, _, e in (a, b))
        rows = table[rows[0]:rows[1] + 1]
        beat = lambda p, m, cells: (m, Fraction(cells, self.divisions(p, m)))
        begin = min(beat(p, m, e.start) for p, m, _, e in (a, b))
        end = max(beat(p, m, e.end) for p, m, _, e in (a, b))
        found = []
        for p in dict.fromkeys(p for p, _ in rows):
            bars = range(begin[0], end[0] + 1)
            for voice in sorted({voice_of(n) for m in bars for n in self.measure(p, m).findall("note")}, key=lambda v: (len(v), v)):
                found += [n.get("id") for m in bars for e in self.events(self.measure(p, m), voice)
                          if begin <= beat(p, m, e.start) < end and (p, staff_of(e.notes[0])) in rows for n in e.notes]
        return found

    def in_order(self, names):
        """按谱子上的先后排好。"""
        def place(name):
            p, m, voice, event = self.event(self.main(name))
            return p, voice, m, event.start
        return sorted((n for n in names if n in self.notes), key=place)

    # ---------- 撤回和保存 ----------
    def _keep(self):
        self.kept[self.version] = self.look()

    def look(self):
        """现在这一刻的样子。"""
        return Snapshot(self.head, tuple((part.get("id"), tuple(self._text(measure) for measure in part.findall("measure"))) for part in self.parts))

    def _text(self, measure):
        """一个小节的文字。写成文字很慢，所以先算指纹，内容没变就用上次的。"""
        items = list(measure.iter())
        mark = hash((tuple([(x.tag, x.text, len(x)) for x in items]), tuple([tuple(x.attrib.items()) for x in items if x.attrib])))
        if mark not in self.texts:
            self.texts[mark] = ET.tostring(measure, encoding="unicode")
        return self.texts[mark]

    def go_to(self, version):
        if version != self.version:
            self._restore(self.kept[self.version], self.kept[version])
            self.version = version

    def _restore(self, now, wanted):
        """只重新读内容不一样的小节。"""
        if now.head != wanted.head:          # 声部改过名字
            for item in [x for x in self.root if x.tag != "part"]:
                self.root.remove(item)
            for i, item in enumerate(ET.fromstring(wanted.head + f"</{self.root.tag}>")):
                self.root.insert(i, item)
            self.head = wanted.head
        have, before = {part.get("id"): part for part in self.root.findall("part")}, dict(now.parts)
        for part in have.values():
            self.root.remove(part)
        for name, new in wanted.parts:       # 声部也可能多了、少了、换了先后
            part, old = have.get(name), before.get(name, ())
            if part is None:
                part = ET.Element("part", id=name)
            self.root.append(part)
            measures = part.findall("measure")
            bars = [measures[i] if i < len(old) and old[i] == text else ET.fromstring(text) for i, text in enumerate(new)]
            for measure in measures:
                part.remove(measure)
            part.extend(bars)
        self._index()

    def forget(self, versions):
        """只留下还能撤回到的那些。"""
        self.kept = {v: x for v, x in self.kept.items() if v in versions or v == self.version}
        self.chosen = {v: x for v, x in self.chosen.items() if v in self.kept}

    @property
    def xml(self):
        """现在的谱子。"""
        return self.kept[self.version]

    def score(self, xml=None):
        """读出旋律，xml 是哪一版，不写就是现在的。没改过的小节不用重新读。"""
        xml = xml or self.xml
        return self.reader.read(xml.head, xml.parts)

    @property
    def unsaved(self):
        return self.version != self.saved

    def text(self):
        """完整的 MusicXML 文字，MuseScore 能打开。"""
        root = copy.deepcopy(self.root)
        if self.xml.breaks():                # 有自己定的换行，原来自动排的那些就不要了，不然两种会混在一起
            for item in root.iter("print"):
                if not own_break(item):
                    item.attrib.pop("new-system", None)
        for notations in root.iter("notations"):         # MuseScore 按先后读：先写开始再写结束，后一条连音线就丢了
            ties = notations.findall("tied")
            if len(ties) > 1:
                for tied in ties:
                    notations.remove(tied)
                notations[:0] = sorted(ties, key=lambda x: x.get("type") != "stop")
        for note in root.iter("note"):       # 谱上没有印的小节，写成标准的样子
            if note.attrib.pop("away", None) and note.find("rest") is not None:
                note.set("print-object", "no")
        ET.indent(root)
        text = ET.tostring(root, encoding="unicode")
        return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 '
                        'Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n' + text)

    def export(self, path):
        """存给别的软件用。名字是 .mxl 就压缩（MusicXML 规定的样子），小十几倍，方便发送。"""
        if path.suffix.lower() != ".mxl":
            path.write_text(self.text(), "utf-8")
            return
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
            file.writestr("mimetype", "application/vnd.recordare.musicxml", zipfile.ZIP_STORED)
            file.writestr("META-INF/container.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<container><rootfiles><rootfile full-path="score.musicxml" '
                                                    'media-type="application/vnd.recordare.musicxml+xml"/></rootfiles></container>')
            file.writestr("score.musicxml", self.text())

    def change(self, action, *args):
        """做一步修改。中途发现改不了，就恢复成原来的样子。返回改完以后应该选中的音。"""
        try:
            chosen = action(*args)
        except Exception:                    # 改不了，或者程序出错：都不能留下改到一半的谱子
            before = self.kept[self.version]
            self._keep()                     # 改到一半的样子
            self._restore(self.kept[self.version], before)
            self.kept[self.version] = before
            raise
        self._index()
        self._mend(chosen)
        from . import glides
        glides.mend(self)
        now = self.look()
        if now != self.kept[self.version]:   # 什么也没变（比如删一个休止符）就不算一步，不然撤回像是没反应
            self.version = next(self.numbers)
            self.kept[self.version] = now
        return chosen

    def _mend(self, names):
        """改过的地方附近，延音线只剩一头的就去掉。"""
        for p, m in {(p, m + d) for p, m in (self.place[n] for n in names if n in self.place) for d in (-1, 0, 1)}:
            measure = self.measure(p, m) if m >= 0 else None
            for note in measure.findall("note") if measure is not None else ():
                for kind, step, other in (("start", 1, "stop"), ("stop", -1, "start")):
                    if note.find("grace") is None and any(x.get("type") == kind for x in note.findall("tie")):
                        beside = self.around(note.get("id"), step)
                        if not beside or not any(
                                n.find("pitch") is not None and midi_of(n) == midi_of(note)
                                and any(x.get("type") == other for x in n.findall("tie")) for n in self.event(beside)[3].notes):
                            self._tie(note, kind, False)

    # ---------- 声部的名字 ----------
    def _about(self, p):
        return next((x for x in self.root.iter("score-part") if x.get("id") == self.parts[p].get("id")), None)

    def title(self, p):
        """第 p 个声部的名字。"""
        about = self._about(p)
        return ((about.findtext("part-name") if about is not None else "") or self.parts[p].get("id")).strip()

    def short(self, p):
        """谱子第二行起左边写的简称。谱子里没写就照名字来；空的是不写。"""
        about = self._about(p)
        written = about.find("part-abbreviation") if about is not None else None
        if written is None or not (written.text or "").strip() and written.get("print-object") != "no":
            return _short(self.title(p))
        return "" if written.get("print-object") == "no" else written.text.strip()

    def set_short(self, p, words):
        about, words = self._about(p), " ".join(words.split())
        drop(about, "part-abbreviation", "part-abbreviation-display")
        item = ET.Element("part-abbreviation")
        item.text = words
        if not words:
            item.set("print-object", "no")
        before = next((i for i, x in enumerate(about) if x.tag not in ("identification", "part-link", "part-name", "part-name-display")), len(about))
        about.insert(before, item)
        self.write_head()
        return []

    def rename(self, p, name):
        """改第 p 个声部的名字；谱子后面几行写的简称也跟着改。"""
        about, name = self._about(p), " ".join(name.split())
        if about is None or not name:
            raise EditError(Text("声部的名字不能空着"))
        if PIANO.search(self.title(p)) and not PIANO.search(name):
            _stay_piano(about)
        words = about.find("part-name")
        if words is None:
            words = ET.Element("part-name")
            about.insert(0, words)
        words.text = name
        words.attrib.pop("print-object", None)
        short = about.find("part-abbreviation")
        if short is not None and (short.text or "").strip():
            short.text = _short(name)
        for tag in ("part-name-display", "part-abbreviation-display"):
            drop(about, tag)
        self.write_head()
        return []

    # ---------- 音高 ----------
    def move(self, names, semitones=0, octaves=0, steps=0, interval=None):
        """整体升降几个半音、几个八度，或者在五线谱上移几格（steps，用调里的音）。连着的延音线上的音一起动。

        interval 是一个音程 (几个音名, 几个半音)，例如大三度是 (2, 4)：C 变成 E，F♯ 变成 A♯。
        """
        for note, p, m in self._tied(names):
            self._set_pitch(note, *self._moved(note, self.key(p, m), semitones, octaves, steps, interval))
        self._respell(names)
        return names

    def add_moved(self, names, **how):
        """原来的音留着，再加上移高或移低以后的音，变成和弦。how 和 move 一样。返回新加的音。"""
        added = []
        for name in self.in_order(n for n in names if not self.is_grace(n)):
            p, m, _, event = self.event(name)
            if event.rest:
                continue
            step, alter, octave = self._moved(self.notes[name], self.key(p, m), **how)
            if not any(midi_of(n) == 12 * (octave + 1) + SEMITONES[step] + alter for n in event.notes):
                added.append(self._add_along(event, step, alter, octave).get("id"))
                self._write_accidentals(p, m)
        if not added:
            raise EditError(Text("请先点选一个音符"))
        self._index()
        return [name for name in added if name in self.notes]

    def _moved(self, note, key, semitones=0, octaves=0, steps=0, interval=None):
        """note 移动以后是什么音：(音名, 升降, 八度)。"""
        step, alter, octave = pitch_of(note)
        if semitones:
            step, alter, octave = self._spell(midi_of(note) + semitones, key, semitones > 0)
        if interval:
            place, target = STEPS.index(step) + 7 * octave + interval[0], midi_of(note) + interval[1]
            step, octave = STEPS[place % 7], place // 7
            alter = target - 12 * (octave + 1) - SEMITONES[step]
            if abs(alter) > 1:               # 不写重升重降
                step, alter, octave = self._spell(target, key, interval[1] > 0)
        if steps:
            place = STEPS.index(step) + 7 * octave + steps
            step, octave = STEPS[place % 7], place // 7
            alter = key.get(step, 0)
        return step, alter, octave + octaves

    def _spell(self, midi, key, up):
        """优先写成调里的音；不在调里的，往上走用升号，往下走用降号。"""
        choices = [(s, key.get(s, 0)) for s in STEPS] + [(s, 0) for s in STEPS] + [(s, 1 if up else -1) for s in STEPS]
        for step, alter in choices:
            if (SEMITONES[step] + alter - midi) % 12 == 0:
                return step, alter, (midi - SEMITONES[step] - alter) // 12 - 1

    def name_pitch(self, names, letter):
        """把选中的音改成某个音名，取离原来最近的八度。"""
        for note, p, m in self._tied(names):
            octave, start = self._nearest(letter, pitch_of(note)), self.event(note.get("id"))[3].start if note.find("grace") is None else 0
            self._set_pitch(note, letter, self._alter(p, m, staff_of(note), start, letter, octave), octave)
        self._respell(names)
        return names

    def respell(self, names):
        """换一种写法，音高不变：C♯ 和 D♭、E♯ 和 F。"""
        changed = False
        for note, p, m in self._tied(names):
            step, alter, octave = pitch_of(note)
            midi = midi_of(note)
            choices = [(s, a, (midi - SEMITONES[s] - a) // 12 - 1) for s in STEPS for a in (-1, 0, 1) if (SEMITONES[s] + a - midi) % 12 == 0]
            if len(choices) > 1:
                now = choices.index((step, alter, octave)) if (step, alter, octave) in choices else -1
                self._set_pitch(note, *choices[(now + 1) % len(choices)])
                changed = True
        if not changed:
            raise EditError(Text("这个音没有别的写法"))
        self._respell(names)
        return names

    @staticmethod
    def _nearest(letter, near):
        place = STEPS.index(near[0]) + 7 * near[2]
        return min(range(near[2] - 1, near[2] + 2), key=lambda o: abs(STEPS.index(letter) + 7 * o - place))

    def _set_pitch(self, note, step, alter, octave):
        if not 12 <= 12 * (octave + 1) + SEMITONES[step] + alter <= 119:
            raise EditError(Text("超出范围了"))
        pitch = note.find("pitch")
        for item in list(pitch):
            pitch.remove(item)
        for tag, value in (("step", step), ("alter", alter), ("octave", octave)):
            if tag != "alter" or value:
                ET.SubElement(pitch, tag).text = str(value)
        drop(note, "stem", "accidental")

    def _tied(self, names):
        """选中的音，加上用延音线和它们连在一起的音：[(音符, 第几个声部, 第几小节)]。"""
        found = {}
        for name in names:
            if self.is_grace(name):
                found[name] = self.notes[name], *self.place[name]
                continue
            p, m, voice, _ = self.event(name)
            note = self.notes[name]
            if note.find("pitch") is None:
                continue
            found[name] = note, p, m
            for step, kind in ((-1, "stop"), (1, "start")):
                now = note
                while now is not None and any(t.get("type") == kind for t in now.findall("tie")):
                    beside = self.around(now.get("id"), step)
                    now = beside and next((n for n in self.event(beside)[3].notes if n.find("pitch") is not None
                                           and pitch_of(n) == pitch_of(note)), None)
                    if now is not None:
                        found[now.get("id")] = now, *self.place[now.get("id")]
        if not found:
            raise EditError(Text("请先点选一个音符"))
        return list(found.values())

    def _respell(self, names):
        """重新算这些小节里哪些音前面要写升降号。"""
        for p, m in {self.place[note.get("id")] for note, *_ in self._tied(names)}:
            self._write_accidentals(p, m)

    def _write_accidentals(self, p, m):
        measure, key = self.measure(p, m), self.key(p, m)
        now, notes = 0, []
        for el in measure:
            if el.tag in ("backup", "forward"):
                now += int(el.findtext("duration")) * (1 if el.tag == "forward" else -1)
            elif el.tag == "note":
                length = int(el.findtext("duration") or 0)       # 倚音没有长短，排在主音前面
                notes.append((now - (length if el.find("chord") is not None else 0), el))
                now += length if el.find("chord") is None else 0
        state = {}
        for _, note in sorted(notes, key=lambda x: x[0]):
            if note.find("pitch") is None:
                continue
            step, alter, octave = pitch_of(note)
            place = staff_of(note), step, octave
            held = any(t.get("type") == "stop" for t in note.findall("tie"))
            drop(note, "accidental")
            if alter != state.get(place, key.get(step, 0)) and not held:
                put(note, "accidental", SIGNS.get(alter, "natural"))
            if not held:
                state[place] = alter

    # ---------- 长短 ----------
    def set_length(self, name, value, dots=0):
        """改长短。变短时后面补休止符；变长时盖住后面的音，超出小节就用延音线连到下一小节。"""
        p, m, voice, event = self.event(name)
        beats = VALUES[value] * (2 - Fraction(1, 2 ** dots))
        if event.tuplet:
            return self._set_in_tuplet(name, beats, value, dots)
        length = self._cells(p, m, beats)
        p, m, voice, event = self.event(name)
        notes = event.notes
        if event.rest:                       # 休止符没有延音线，到小节末尾为止
            length = min(length, self.events(self.measure(p, m), voice)[-1].end - event.start)
        for note in notes:
            self._untie(note, "start")
        self._write(p, m, voice, event.start, length, notes)
        return [name]

    def _cells(self, p, m, beats):
        """几拍是多少格。除不尽时，把整个声部的格子分细。"""
        cells = beats * self.divisions(p, m)
        if cells.denominator > 1:
            for el in self.parts[p].iter():
                if el.tag in ("divisions", "duration", "offset") and el.text:
                    el.text = str(int(float(el.text)) * cells.denominator)
            cells = beats * self.divisions(p, m)
        return int(cells)

    def _pieces(self, start, length, unit, dotted):
        """一段时间拆成能写出来的时值：[(格数, 名字, 附点数)]。休止符不用附点，并且对齐拍子。"""
        found = []
        while length > 0:
            for name, beats in VALUES.items():
                for dots in ((1, 0) if dotted else (0,)):
                    size = beats * unit * (Fraction(3, 2) if dots else 1)
                    if size.denominator == 1 and size <= length and (dotted or start % size == 0):
                        break
                else:
                    continue
                break
            else:
                raise EditError(Text("这个长短写不出来"))
            found.append((int(size), name, dots))
            start, length = start + int(size), length - int(size)
        return found

    def _write(self, p, m, voice, start, length, notes):
        """在一个声部的某个位置写上一个音（notes 是和弦里的各个音符），或者休止符（None），盖住原来的。"""
        measure, unit = self.measure(p, m), self.divisions(p, m)
        if measure is None:
            raise EditError(Text("后面没有小节了，请先加一个小节"))
        events = self.events(measure, voice)
        if not events:                       # 这个小节里还没有这个声部
            if not notes or notes[0].find("rest") is not None:
                return                       # 本来就空着，不用写休止符
            from .bars import _add_voice
            _add_voice(self, p, m, voice, staff_of(notes[0]))
            self._index_bar(p, m)
            events = self.events(measure, voice)
        full = events[-1].end
        rest_of_it = start + length - full
        if rest_of_it > 0:                   # 超出小节：剩下的写到下一小节
            length = full - start
            if notes and notes[0].find("rest") is None:
                if self.measure(p, m + 1) is None:       # 写到了谱子外面：自动加一个小节
                    self.add_measure(measure.find("note").get("id"))
                following = [self._copy(n) for n in notes]
                for a, b in zip(notes, following):
                    self._tie(a, "start"), self._tie(b, "stop")
                    self._continue(b)
                old = self.divisions(p, m + 1) if self.measure(p, m + 1) is not None else unit
                self._write(p, m + 1, voice, 0, int(Fraction(rest_of_it, unit) * old), following)
            events = self.events(measure, voice)
        end = start + length
        covered = [e for e in events if e.start < end and e.end > start]
        edges = [e for e in covered[:1] + covered[-1:] if e.tuplet]
        whole = [x for e in edges for x in self._tuplet_of(p, m, voice, e) or [e]]
        if any(e.tuplet for e in covered) and not all(start <= e.start and e.end <= end for e in covered + whole):
            raise EditError(Text("会盖住三连音的一部分，暂时不能这样改"))
        staff = staff_of((covered or events)[0].notes[0])
        children = list(measure)
        index = lambda note: next(i for i, x in enumerate(children) if x is note)
        if not covered:
            raise EditError(Text("这里写不下"))
        first, last = index(covered[0].notes[0]), index(covered[-1].notes[-1])
        if any(x.tag in ("backup", "forward") for x in children[first:last]):
            raise EditError(Text("这里的写法太复杂，暂时不能改"))

        # 夹在中间的强弱、踏板、和弦这些记号现在在什么时间，要趁音还没改的时候记下来
        now, marked = covered[0].start, []
        for x in children[first:last + 1]:
            if x.tag == "note" and x.find("chord") is None and x.find("grace") is None:
                now += int(x.findtext("duration") or 0)
            elif x.tag in ("direction", "harmony"):
                marked.append((x, now))
        new = []
        before, after = start - covered[0].start, covered[-1].end - end
        if before > 0:                       # 前一个音被切短，不再连着后面
            for n in covered[0].notes:
                self._untie(n, "start")
            new += self._spread(covered[0].notes, covered[0].start, before, unit, voice, staff)
        new += self._spread(notes, start, length, unit, voice, staff, True)
        if after > 0:
            new += self._spread(None, end, after, unit, voice, staff)
        for event in covered:
            for note in event.notes:
                if not any(note is n for n in new):
                    self._untie(note, "stop"), self._untie(note, "start")
                    self._unslur(note)
        lonely = [x for e in covered if not any(e.notes[0] is n for n in new) for x in self._with_graces(e.notes[0])]
        removed = {id(n) for e in covered for n in e.notes}
        for x, now in marked:                # 它们留在原来的时间：现在排到了后面，要往回移
            if now != covered[-1].end:
                delay(x, now - covered[-1].end)
        for x in children[first:last + 1]:
            if id(x) in removed:
                measure.remove(x)
        for i, note in enumerate(new):
            measure.insert(first + i, note)
        for x in lonely:
            measure.remove(x)
        self._index_bar(p, m)
        self._beam(p, m, voice)
        self._write_accidentals(p, m)

    def _spread(self, notes, start, length, unit, voice, staff, given=False):
        """把一个音写成一个或几个用延音线连起来的音符。given：长短是用户指定的，休止符也照着写，可以有附点。"""
        made = []
        pieces = self._pieces(start, length, unit, bool(notes) and (given or notes[0].find("rest") is None))
        onward = [any(t.get("type") == "start" for t in n.findall("tie")) for n in notes or ()]
        for i, (size, name, dots) in enumerate(pieces):
            if notes and notes[0].find("rest") is None:
                chord = notes if not i else [self._copy(n) for n in notes]
                for n, tied in zip(chord, onward) if i else ():
                    self._continue(n)
                    self._tie(n, "stop")
                    self._tie(n, "start", i + 1 < len(pieces) or tied)
                if not i and len(pieces) > 1:
                    # 最后一段才接着原来后面的延音线
                    for n in chord:
                        self._tie(n, "start")
            else:
                chord = [notes[0] if notes and not i else ET.Element("note")]
                self._make_rest(chord[0], voice, staff)
            for n in chord:
                drop(n, "duration", "type", "dot", "beam", "stem")
                put(n, "duration", str(size))
                put(n, "type", name)
                for _ in range(dots):
                    put(n, "dot")
            made += chord
        return made

    @staticmethod
    def _make_rest(note, voice, staff):
        for item in list(note):
            note.remove(item)
        note.attrib.pop("dynamics", None)
        put(note, "rest"), put(note, "voice", voice), put(note, "staff", staff)

    @staticmethod
    def _copy(note):
        new = copy.deepcopy(note)
        new.attrib.pop("id", None)
        for slur in new.findall("notations/slur"):       # 只复制到一头，不要
            Document._remove_notation(new, slur)
        return new

    @staticmethod
    def _continue(note):
        """延音线后面接着的音：不重复写歌词和断音、重音这些。"""
        drop(note, "lyric")
        for item in [x for tag in ("articulations/*", "ornaments/*", "fermata", "arpeggiate") for x in note.findall("notations/" + tag)]:
            Document._remove_notation(note, item)

    @staticmethod
    def _tie(note, kind, on=True):
        """加上或去掉延音线的一头。"""
        for t in [t for t in note.findall("tie") if t.get("type") == kind]:
            note.remove(t)
        notations = note.find("notations")
        if notations is not None:
            for t in [t for t in notations.findall("tied") if t.get("type") == kind]:
                notations.remove(t)
        if on:
            put(note, "tie", type=kind)
            notations = notations if notations is not None else put(note, "notations")
            # 先写结束再写开始：连着好几个音时，反过来写会画成一条很长的线
            notations.insert(0 if kind == "stop" else sum(t.get("type") == "stop" for t in notations.findall("tied")), ET.Element("tied", type=kind))
        elif notations is not None and not len(notations):
            note.remove(notations)

    def _untie(self, note, kind):
        """去掉延音线，连着的另一头也去掉。"""
        if any(t.get("type") == kind for t in note.findall("tie")) and note.get("id") in self.notes:
            beside = self.around(note.get("id"), 1 if kind == "start" else -1)
            for n in self.event(beside)[3].notes if beside else ():
                if n.find("pitch") is not None and pitch_of(n) == pitch_of(note):
                    self._tie(n, "stop" if kind == "start" else "start", False)
        self._tie(note, kind, False)

    def _beam(self, p, m, voice):
        """重新连符尾：一拍之内的八分音符和更短的音连在一起；挨着的两拍都只有八分音符，就四个四个连，和别的打谱软件一样。"""
        beats, kind = self.meter(p, m)
        unit = Fraction(4 * self.divisions(p, m), kind)
        size = unit * (3 if kind == 8 and beats % 3 == 0 else 1 if kind <= 4 else 2)
        # 几拍可以连成一组：四拍子是半个小节，两拍、三拍的是整个小节
        span = {2: 2, 3: 3, 4: 2, 6: 3}.get(beats, 1) if kind == 4 else 1
        groups, last, plain, whole = [], None, None, []                     # plain：上一组是不是只有八分音符，而且正好占满整拍
        for event in self.events(self.measure(p, m), voice):
            for note in event.notes:
                drop(note, "beam")
            flags = 0 if event.rest else FLAGS.get(event.notes[0].findtext("type"), 0)
            beat = event.start // size
            if not flags:
                last = None
            elif last == beat:
                groups[-1].append((event.notes[0], flags))
                plain = plain and event.length * 2 == size
            else:
                even = event.length * 2 == size and event.start % size == 0
                groups.append([(event.notes[0], flags)])
                last, plain = beat, even
            if last is not None and plain and len(groups[-1]) == 2:
                whole.append((beat, groups[-1]))
        for (before, first), (beat, second) in reversed(list(zip(whole, whole[1:]))):
            if beat == before + 1 and beat // span == before // span:
                first.extend(second)
                groups = [g for g in groups if g is not second]
        for group in groups:
            self._draw_beams(group)

    def _draw_beams(self, group):
        """把一组音 [(音, 有几条符尾)] 连起来。只有一个就不连。"""
        if len(group) < 2:
            return
        for level in range(1, max(f for _, f in group) + 1):
            has = [f >= level for _, f in group]
            for i, (note, _) in enumerate(group):
                if has[i]:
                    left, right = i > 0 and has[i - 1], i + 1 < len(group) and has[i + 1]
                    word = {(True, True): "continue", (False, True): "begin", (True, False): "end"}.get(
                        (left, right), "backward hook" if i else "forward hook")
                    put(note, "beam", word, number=str(level))

    def join_beams(self, names):
        """选中几个音：符尾连成一组；本来就是一组，就都分开。只选一个音：和前面的音断开，或者连上。"""
        chosen = {}
        for name in names:
            if name in self.notes and not self.is_grace(name):
                p, m, voice, event = self.event(name)
                chosen.setdefault((p, m, voice), set()).add(event.start)
        done = False
        for (p, m, voice), starts in chosen.items():
            events = self.events(self.measure(p, m), voice)
            flags = [0 if e.rest else FLAGS.get(e.notes[0].findtext("type"), 0) for e in events]
            joined = [e.notes[0].findtext("beam") in ("continue", "end") for e in events]            # 和前面那个连着吗
            picked = [i for i, e in enumerate(events) if e.start in starts and flags[i]]
            if not picked:
                continue
            first, last = picked[0], picked[-1]
            if first == last:                # 只有一个：管的是它和前面那个之间
                if not first or not flags[first - 1]:
                    continue
                joined[first] = not joined[first]
            elif not all(flags[first:last + 1]):
                continue
            else:
                together = all(joined[first + 1:last + 1]) and not joined[first] and not (last + 1 < len(events) and joined[last + 1])
                joined[first:last + 1] = [False] + [not together] * (last - first)
                if last + 1 < len(events):
                    joined[last + 1] = False
            groups = []
            for i, event in enumerate(events):
                for note in event.notes:
                    drop(note, "beam")
                if flags[i]:
                    if joined[i] and i and flags[i - 1]:
                        groups[-1].append((event.notes[0], flags[i]))
                    else:
                        groups.append([(event.notes[0], flags[i])])
            for group in groups:
                self._draw_beams(group)
            for i in range(first, last + 1): # 连起来以后符干要朝一个方向
                for note in events[i].notes:
                    drop(note, "stem")
            done = True
        if not done:
            raise EditError(Text("选中同一小节里挨着的八分音符或更短的音，中间不能有休止符"))
        return names

    # ---------- 增删 ----------
    def delete(self, names):
        """单个音变成休止符；和弦里只去掉选中的那些音。选了好几个，就把连着的休止符合成尽量少的几个。"""
        left, spans = names[0], {}
        for name in names:
            if name in self.notes and not self.is_grace(name):
                p, m, voice, event = self.event(name)
                spans.setdefault((p, m, voice), set()).add((event.start, event.end))
        for name in names:
            if name not in self.notes:
                continue
            if self.is_grace(name):
                left = self._delete_grace(name)
                continue
            p, m, voice, event = self.event(name)
            note = self.notes[name]
            if event.rest:
                continue
            under = sorted((n for n in event.notes if n is not note), key=midi_of)       # 和弦里剩下的音，从低到高
            under = [n for n in under if midi_of(n) < midi_of(note)][-1:] or under[:1]
            for kind in ("stop", "start"):
                self._untie(note, kind)
            if len(event.notes) > 1:
                if note is event.notes[0]:   # 和弦的第一个音带着歌词和符尾，交给下一个音
                    heir = event.notes[1]
                    drop(heir, "chord", "beam", "lyric")
                    for item in note.findall("lyric") + note.findall("beam"):
                        given = put(heir, item.tag, item.text, **item.attrib)
                        given.extend(list(item))
                    if heir.find("duration") is not None:         # 有的文件里和弦音自己写着别的长度，照它小节就变长了
                        heir.find("duration").text = note.findtext("duration")
                    self._bequeath(note, heir)
                self.measure(p, m).remove(note)
                left = under[0].get("id")    # 接着选中下面那个音；去掉的是最低音，就是现在的最低音
                self._index_bar(p, m)
            elif event.tuplet:
                self._quiet(note)
            else:
                self._write(p, m, voice, event.start, event.length, None)
                rest = next(e for e in self.events(self.measure(p, m), voice) if e.start == event.start)
                rest.notes[0].set("id", name)        # 选中的还是它
                self._index_bar(p, m)
        for place, chosen in spans.items():
            if len(chosen) > 1:
                self._join_rests(*place, chosen)
        for name in names:
            if name in self.place:
                self._write_accidentals(*self.place[name])
        return [next((n for n in names if n in self.notes), left)]

    @staticmethod
    def _bequeath(note, heir):
        """和弦的第一个音要去掉了：连音线、断音、装饰音、三连音的括号这些管整个和弦的写法，交给下一个音。"""
        for item in [x for group in note.findall("notations") for x in group if x.tag != "tied"]:
            notations = heir.find("notations")
            notations = notations if notations is not None else put(heir, "notations")
            same = notations.find(item.tag) if item.tag in ("articulations", "ornaments") else None
            if same is None:
                notations.append(item)
            else:
                same.extend(x for x in item if same.find(x.tag) is None)

    def _join_rests(self, p, m, voice, chosen):
        """chosen 是选中的几段时间 {(开始, 结束)}。里面一个挨一个的休止符合起来，例如三拍写成二分加四分。"""
        runs = []
        for event in self.events(self.measure(p, m), voice):
            if event.rest and not event.tuplet and any(a <= event.start and event.end <= b for a, b in chosen):
                if runs and runs[-1][-1].end == event.start:
                    runs[-1].append(event)
                else:
                    runs.append([event])
        for run in runs:
            start, length, name = run[0].start, run[-1].end - run[0].start, run[0].notes[0].get("id")
            if len(self._pieces(start, length, self.divisions(p, m), False)) < len(run):
                self._write(p, m, voice, start, length, None)
                next(e for e in self.events(self.measure(p, m), voice) if e.start == start).notes[0].set("id", name)
                self._index_bar(p, m)

    def _quiet(self, note):
        """三连音里的音：原地变成休止符，长短不动。"""
        self._unslur(note)
        self._drop_graces(note)
        notations = note.find("notations")
        for item in list(notations) if notations is not None else ():
            if item.tag != "tuplet":
                notations.remove(item)
        drop(note, "pitch", "tie", "accidental", "stem", "beam", "lyric")
        put(note, "rest")

    def write_note(self, name, letter, value, dots=0):
        """在选中的休止符上写一个音，返回这个音的编号。letter 是音名，取离前面最近的八度；写成数字就是 MIDI 里的第几个键。"""
        p, m, voice, event = self.event(name)
        near = self._neighbour_pitch(name)
        length = self._cells(p, m, VALUES[value] * (2 - Fraction(1, 2 ** dots)))
        p, m, voice, event = self.event(name)
        if event.tuplet:
            note = event.notes[0]
            drop(note, "rest", "pitch")
        else:
            note, length = ET.Element("note"), length
            put(note, "voice", voice), put(note, "staff", staff_of(event.notes[0]))
        put(note, "pitch")
        if isinstance(letter, int):
            self._set_pitch(note, *self._as_key(letter, p, m))
        else:
            octave = self._nearest(letter, near)
            self._set_pitch(note, letter, self._alter(p, m, staff_of(event.notes[0]), event.start, letter, octave), octave)
        if not event.tuplet:
            self._write(p, m, voice, event.start, length, [note])
        self._index()
        self._write_accidentals(p, m)
        return [note.get("id")]

    def write_rest(self, name, value, dots=0):
        """在选中的地方写一个休止符，盖住原来的音，最多到小节末尾。返回它的编号，接着写就从它后面开始。"""
        p, m, voice, event = self.event(name)
        if event.tuplet:
            return self.delete([n.get("id") for n in event.notes]) if not event.rest else [name]
        length = self._cells(p, m, VALUES[value] * (2 - Fraction(1, 2 ** dots)))
        event = self.event(name)[3]
        end = min(event.start + length, self.events(self.measure(p, m), voice)[-1].end)
        note = ET.Element("note")
        self._make_rest(note, voice, staff_of(event.notes[0]))
        self._write(p, m, voice, event.start, end - event.start, [note])
        self._index()
        return [[e for e in self.events(self.measure(p, m), voice) if e.start < end][-1].notes[0].get("id")]

    def hold(self, name, value, dots=0):
        """刚写的音还要接着唱：后面的休止符上再写一个同样的，用延音线连起来。返回新写的音。"""
        last, following = self.after(name)
        if following is None:
            self.add_measure(last)
            following = self.around(last, 1)
        p, m, voice, event = self.event(following)
        if event.tuplet:
            raise EditError(Text("会盖住三连音的一部分，暂时不能这样改"))
        length, notes = self._cells(p, m, VALUES[value] * (2 - Fraction(1, 2 ** dots))), self.event(last)[3].notes
        new = [self._copy(n) for n in notes]
        for old, note in zip(notes, new):
            self._continue(note)
            self._tie(old, "start"), self._tie(note, "stop"), self._tie(note, "start", False)
        self._write(p, m, voice, self.event(following)[3].start, length, new)
        self._index()
        return [new[0].get("id")]

    # ---------- 用鼠标写音 ----------
    def fifths(self):
        """开头的调号有几个升号，负数是降号。移调乐器的不算。"""
        p = next((p for p in range(len(self.parts)) if self._attribute(p, 0, "transpose") is None), 0)
        key = self._attribute(p, 0, "key")
        return int(key.findtext("fifths") or 0) if key is not None else 0

    def staves(self, p):
        """这个声部有几条五线谱。"""
        return max((int(x.text) for x in self.parts[p].iter("staves")), default=1)

    def clef(self, p, m, staff):
        """这个小节开头，这条五线谱最下面一条线是哪个音：C0 是 0，每高一个音名加 1。"""
        sign, line, octaves = "G", 2, 0
        for i, measure in enumerate(self.parts[p].findall("measure")[:m + 1]):
            started = False
            for el in measure:
                started = started or el.tag == "note"
                if el.tag == "attributes" and not (i == m and started):
                    for found in el.findall("clef"):
                        if (found.get("number") or "1") == staff and found.findtext("sign") in ("G", "F", "C"):
                            sign = found.findtext("sign")
                            line = int(found.findtext("line") or {"G": 2, "F": 4, "C": 3}[sign])
                            octaves = int(found.findtext("clef-octave-change") or 0)
        return {"G": 32, "F": 24, "C": 28}[sign] + 7 * octaves - 2 * (line - 1)

    def voice_on(self, p, m, staff):
        """这条五线谱上的第一个声部。"""
        voices = {voice_of(n) for n in self.measure(p, m).findall("note") if staff_of(n) == staff}
        return min(voices, key=lambda v: (len(v), v), default=None)

    def write_at(self, p, m, staff, start, place, value, dots=0, voice=None):
        """在小节里第 start 拍写一个音，place 是音名和八度（C0 是 0）。那里本来有别的音，就加成和弦，长短跟着原来的；点的就是原来那个音，就改它的长短。"""
        voice = voice or self.voice_on(p, m, staff)
        if voice is None:
            raise EditError(Text("这里写不下"))
        length = self._cells(p, m, VALUES[value] * (2 - Fraction(1, 2 ** dots)))
        at = self._cells(p, m, start)
        length = int(VALUES[value] * (2 - Fraction(1, 2 ** dots)) * self.divisions(p, m))
        letter, octave = STEPS[place % 7], place // 7
        alter = self._alter(p, m, staff, at, letter, octave)
        here = next((e for e in self.events(self.measure(p, m), voice) if e.start <= at < e.end), None)
        if here is None:
            raise EditError(Text("这里写不下"))
        if here.start == at and not here.rest:
            same = lambda n: STEPS.index(pitch_of(n)[0]) + 7 * pitch_of(n)[2] == place
            note = next(filter(same, here.notes), None)
            if note is None:
                note = self._add_along(here, letter, alter, octave)
            elif not here.tuplet and here.length != length:
                for n in here.notes:
                    self._untie(n, "start")
                self._write(p, m, voice, at, length, here.notes)
        elif here.tuplet:
            note = here.notes[0]
            drop(note, "rest")
            put(note, "pitch")
            self._set_pitch(note, letter, alter, octave)
        else:
            note = ET.Element("note")
            put(note, "voice", voice), put(note, "staff", staff), put(note, "pitch")
            self._set_pitch(note, letter, alter, octave)
            self._write(p, m, voice, at, length, [note])
        self._index()
        self._write_accidentals(p, m)
        return [note.get("id")]

    def _add_to_chord(self, event, letter, alter, octave):
        """给这个音加上同时响的另一个音，返回新的音。"""
        first, note = event.notes[0], ET.Element("note")
        ET.SubElement(note, "chord")
        ET.SubElement(note, "pitch")
        for tag in ("duration", "voice", "type", "dot", "time-modification", "staff"):
            note.extend(copy.deepcopy(item) for item in first.findall(tag))
        self._set_pitch(note, letter, alter, octave)
        measure = self.measure(*self.place[first.get("id")])
        measure.insert(list(measure).index(event.notes[-1]) + 1, note)
        return note

    def _add_along(self, event, letter, alter, octave):
        """加一个同时响的音。原来的音用延音线连到后面，新的音也一路连过去。返回第一个新的音。"""
        first = note = self._add_to_chord(event, letter, alter, octave)
        self._index()
        ends = lambda event, kind: any(t.get("type") == kind for n in event.notes for t in n.findall("tie"))
        while ends(event, "start"):
            beside = self.around(event.notes[0].get("id"), 1)
            event = self.event(beside)[3] if beside else None
            if event is None or event.rest or not ends(event, "stop"):
                break
            same = next((n for n in event.notes if midi_of(n) == midi_of(note)), None)
            following = same if same is not None else self._add_to_chord(event, letter, alter, octave)
            self._tie(note, "start"), self._tie(following, "stop")
            self._index()
            self._write_accidentals(*self.place[following.get("id")])
            if same is not None:
                break
            note = following
        return first

    def _as_key(self, midi, p, m):
        """第 midi 个键怎么写：升号调里写升号，降号调里写降号。"""
        key = self.key(p, m)
        return self._spell(midi, key, sum(key.values()) >= 0)

    def add_key(self, name, midi):
        """给选中的音加上同时响的第 midi 个键。已经有了就不加。"""
        p, m, _, event = self.event(name)
        if event.rest:
            raise EditError(Text("请先点选一个音符"))
        note = next((n for n in event.notes if midi_of(n) == midi), None)
        if note is None:
            note = self._add_along(event, *self._as_key(midi, p, m))
            self._index()
            self._write_accidentals(p, m)
        return [note.get("id")]

    def add_above(self, name, letter):
        """在选中的音上面加一个和它同时响的音。"""
        p, m, _, event = self.event(name)
        if event.rest:
            raise EditError(Text("请先点选一个音符"))
        top = max(event.notes, key=midi_of)
        step, _, octave = pitch_of(top)
        octave += STEPS.index(letter) <= STEPS.index(step)
        note = self._add_along(event, letter, self._alter(p, m, staff_of(top), event.start, letter, octave), octave)
        self._index()
        self._write_accidentals(p, m)
        return [note.get("id")]

    def _neighbour_pitch(self, name):
        for step in (-1, 1):
            beside = name
            while beside := self.around(beside, step):
                note = self.notes[beside]
                if note.find("pitch") is not None:
                    return pitch_of(note)
        note, (p, m) = self.notes[name], self.place[name]      # 前后都还没有音：取五线谱中间的，男高音也不会一上来就高八度
        bottom = self.clef(p, m, staff_of(note))
        place = bottom + (3 if bottom < 20 else 2)               # 低音谱号从 C3 附近写起，高音谱号从 G4 附近
        return STEPS[place % 7], 0, place // 7

    def tie(self, names):
        """选中的音里，同样高的邻居连成一个长音；只选了一个音（或一个和弦），就和后面的连。已经连着就断开。"""
        notes = [self.notes[n] for n in names if n in self.notes and self.notes[n].find("pitch") is not None]
        if not notes:
            raise EditError(Text("请先点选一个音符"))
        alone = len({id(self.event(n.get("id"))[3].notes[0]) for n in notes}) == 1
        pairs = []
        for note in notes:
            beside = self.around(note.get("id"), 1)
            other = next((n for n in self.event(beside)[3].notes if n.find("pitch") is not None
                          and midi_of(n) == midi_of(note)), None) if beside else None
            if other is not None and (alone or other.get("id") in names):
                pairs.append((note, other))
        tied = lambda note: any(t.get("type") == "start" for t in note.findall("tie"))
        if not pairs and not any(map(tied, notes)):
            raise EditError(Text("后面的音不一样高，连不起来") if alone else Text("选中的音里，相邻的都不一样高，连不起来"))
        if all(tied(note) for note, _ in pairs):
            for note in [note for note, _ in pairs] or notes:
                self._untie(note, "start")
        else:
            for note, other in pairs:
                self._tie(note, "start"), self._tie(other, "stop")
                drop(other, "lyric")
        for place in {self.place[n.get("id")] for n in notes}:
            self._write_accidentals(*place)
        return names

    # ---------- 连音线 ----------
    def _slurs(self, p, voice):
        """一个声部里所有的连音线：[((开头的音, slur), (结尾的音, slur))]。"""
        found, opened = [], {}
        for m, measure in enumerate(self.parts[p].findall("measure")):
            for event in self.events(measure, voice):
                items = [(note, slur) for note in event.notes for slur in note.findall("notations/slur")]
                for note, slur in sorted(items, key=lambda x: x[1].get("type") != "stop"):
                    number = slur.get("number", "1")
                    if slur.get("type") == "start":
                        opened[number] = note, slur
                    elif slur.get("type") == "stop" and number in opened:
                        found.append((opened.pop(number), (note, slur)))
        return found

    @staticmethod
    def _remove_notation(note, item):
        for notations in note.findall("notations"):
            for group in (notations, *notations.findall("articulations"), *notations.findall("ornaments")):
                if any(x is item for x in group):
                    group.remove(item)
            for group in notations.findall("articulations") + notations.findall("ornaments"):
                if not len(group):
                    notations.remove(group)
            if not len(notations):
                note.remove(notations)

    def _unslur(self, note):
        """音没有了，它身上的连音线两头都去掉。"""
        if note.find("notations/slur") is not None and note.get("id") in self.place:
            for ends in self._slurs(self.place[note.get("id")][0], voice_of(note)):
                if any(x is note for x, _ in ends):
                    for x, slur in ends:
                        self._remove_notation(x, slur)

    def slur(self, names):
        """从选中的第一个音到最后一个音画连音线，每个声部各画各的；只选了一个音，就画到下一个音。同一处已经有了就去掉。"""
        rows = {}
        for name in self.in_order(names):
            p, _, voice, event = self.event(name)
            if not event.rest:
                rows.setdefault((p, voice), []).append(event.notes[0])
        if not rows:
            raise EditError(Text("请先点选一个音符"))
        for (p, voice), notes in rows.items():
            last = notes[-1]
            if last is notes[0]:
                beside = self.around(last.get("id"), 1)
                event = self.event(beside)[3] if beside else None
                if event is None or event.rest:
                    raise EditError(Text("后面没有音，连音线画不过去"))
                last = event.notes[0]
            self._slur(p, voice, notes[0], last)
        return names

    def _slur(self, p, voice, first, last):
        same = [ends for ends in self._slurs(p, voice) if ends[0][0] is first and ends[1][0] is last]
        for ends in same:
            for note, slur in ends:
                self._remove_notation(note, slur)
        if not same:
            used = {x.get("number", "1") for x in self.parts[p].iter("slur")}
            number = next((str(n) for n in range(1, 17) if str(n) not in used), "16")
            for note, kind in ((first, "start"), (last, "stop")):
                notations = note.find("notations")
                notations = notations if notations is not None else put(note, "notations")
                ET.SubElement(notations, "slur", type=kind, number=number)

    # ---------- 断音、重音、换气 ----------
    def articulate(self, names, kind, group="articulations"):
        """给选中的音加上 staccato、accent 或 breath-mark（装饰音记号的 group 是 ornaments）；都已经有了就去掉。和弦写在第一个音上。"""
        heads = {id(e.notes[0]): e.notes[0] for e in (self.event(n)[3] for n in names) if not e.rest}.values()
        if not heads:
            raise EditError(Text("请先点选一个音符"))
        on = not all(n.find(f"notations/{group}/{kind}") is not None for n in heads)
        for note in heads:
            for item in note.findall("notations/ornaments/*" if group == "ornaments" else f"notations/{group}/{kind}"):
                self._remove_notation(note, item)         # 装饰音记号一次只有一个
            if on:
                notations = note.find("notations")
                notations = notations if notations is not None else put(note, "notations")
                box = notations.find(group)
                ET.SubElement(box if box is not None else ET.SubElement(notations, group), kind)
        return names

    def fermata(self, names):
        """给选中的音或休止符加上延长记号，都已经有了就去掉。"""
        return self._sign({id(e.notes[0]): e.notes[0] for e in (self.event(n)[3] for n in names)}.values(), names, "fermata")

    def speak(self, names):
        """选中的音改成念的（符头画成 ×），都已经是了就改回唱的。"""
        notes = {id(n): n for name in names for n in self.event(name)[3].notes if n.find("pitch") is not None}.values()
        if not notes:
            raise EditError(Text("请先点选一个音符"))
        on = not all(n.find("notehead") is not None for n in notes)
        for note in notes:
            drop(note, "notehead")
            if on:
                put(note, "notehead", "x")
        return names

    def roll(self, names):
        """给选中的和弦加上琶音记号，都已经有了就去掉。"""
        chords = [e.notes for e in (self.event(n)[3] for n in names) if len(e.notes) > 1]
        if names and not chords:
            raise EditError(Text("琶音要加在和弦上：几个音叠在一起才能分开弹"))
        return self._sign({id(n): n for chord in chords for n in chord}.values(), names, "arpeggiate")

    def _sign(self, notes, names, tag):
        if not notes:
            raise EditError(Text("请先点选一个音符"))
        on = not all(n.find(f"notations/{tag}") is not None for n in notes)
        for note in notes:
            for item in note.findall(f"notations/{tag}"):
                self._remove_notation(note, item)
            if on:
                notations = note.find("notations")
                ET.SubElement(notations if notations is not None else put(note, "notations"), tag)
        return names

    # ---------- 符干 ----------
    def flip(self, names):
        """符干朝上的改成朝下，朝下的改成朝上。符尾连在一起的几个音一起改。"""
        done, groups, marked = set(), [], {}
        for name in names:
            if self.is_grace(name):
                groups.append((self.place[name], [self.notes[name]]))
                continue
            p, m, voice, event = self.event(name)
            if event.rest or id(event.notes[0]) in done:
                continue
            events = self.events(self.measure(p, m), voice)
            first = last = next(i for i, e in enumerate(events) if e.notes[0] is event.notes[0])
            beam = lambda i: events[i].notes[0].findtext("beam")
            while beam(first) in ("continue", "end") and first:
                first -= 1
            while beam(last) in ("begin", "continue") and last + 1 < len(events):
                last += 1
            notes = [n for e in events[first:last + 1] if not e.rest for n in e.notes]
            done.update(map(id, notes))
            groups.append(((p, m), notes))
        if not groups:
            raise EditError(Text("请先点选一个音符"))
        for (p, m), notes in groups:
            now = next((n.findtext("stem") for n in notes if n.findtext("stem") in ("up", "down")), None)
            if now is None:                  # 没有写明，就是离中间那条线最远的音决定的
                from .marks import marks, octaves_at
                if p not in marked:          # 选了一大片时，每个声部只找一次
                    marked[p] = marks(self, p)
                place = m, Fraction(self.event(notes[0].get("id"))[3].start, self.divisions(p, m))
                middle = self.clef(p, m, staff_of(notes[0])) + 4 + 7 * octaves_at(marked[p], staff_of(notes[0]), place)
                far = [STEPS.index(step) + 7 * octave - middle for step, _, octave in map(pitch_of, notes)]
                now = "up" if -min(far) > max(far) else "down"
            for note in notes:
                drop(note, "stem")
                put(note, "stem", "down" if now == "up" else "up")
        return names

    # ---------- 三连音和别的连音 ----------
    def triplet(self, name, count=3):
        """把选中的音或休止符平分成 count 个，原来的音留在第一个；选中的已经是这种连音，就合回一个音。"""
        p, m, voice, event = self.event(name)
        if event.tuplet:
            old = event.notes[0].findtext("time-modification/actual-notes")
            name = self._join_triplet(p, m, voice, event)[0]
            if old == str(count):
                return [name]
            p, m, voice, event = self.event(name)
        beats = Fraction(event.length, self.divisions(p, m))
        dotted = beats * Fraction(2, 3) in VALUES.values()       # 附点音符是三份的，别的是两份的
        normal = (3 if count < 5 else 6) if dotted else 2 if count < 4 else 4
        if dotted and count % 3 == 0 or not dotted and beats not in VALUES.values() or not dotted and count in (2, 4, 8):
            raise EditError(Text("附点音符能分成二、四、五、七连音，没有附点的音能分成三、五、六、七连音"))
        value = next((v for v, length in VALUES.items() if length == beats / normal), None)
        if value is None:
            raise EditError(Text("这个音太短，不能再分了"))
        size = self._cells(p, m, beats / count)
        p, m, voice, event = self.event(name)
        measure, staff, made = self.measure(p, m), staff_of(event.notes[0]), list(event.notes)
        for note in event.notes:
            self._untie(note, "start")
        if event.rest:
            self._make_rest(event.notes[0], voice, staff)
        place = max(i for i, x in enumerate(measure) if any(x is n for n in event.notes)) + 1
        for k in range(count - 1):
            rest = ET.Element("note")
            self._make_rest(rest, voice, staff)
            measure.insert(place + k, rest)
            made.append(rest)
        for note in made:
            drop(note, "duration", "type", "dot", "beam", "stem")
            put(note, "duration", str(size)), put(note, "type", value)
            change = put(note, "time-modification")
            for tag, number in (("actual-notes", count), ("normal-notes", normal)):
                ET.SubElement(change, tag).text = str(number)
        for note, kind in ((made[0], "start"), (made[-1], "stop")):
            notations = note.find("notations")
            ET.SubElement(notations if notations is not None else put(note, "notations"), "tuplet", type=kind, bracket="yes")
        self._index()
        self._beam(p, m, voice)
        return [name]

    def _set_in_tuplet(self, name, beats, value, dots):
        """改三连音里一个音的长短。整组占的时间不变：变长时盖住组里后面的音，变短时后面补休止符。"""
        p, m, voice, event = self.event(name)
        change = event.notes[0].find("time-modification")
        ratio = Fraction(int(change.findtext("normal-notes")), int(change.findtext("actual-notes")))
        size = self._cells(p, m, beats * ratio)
        with self._steady(p, m):
            return self._resize_inside(name, change, ratio, size, value, dots)

    def _resize_inside(self, name, change, ratio, size, value, dots):
        p, m, voice, event = self.event(name)
        group = self._tuplet_of(p, m, voice, event)
        if not group or any(ET.tostring(e.notes[0].find("time-modification")) != ET.tostring(change) for e in group if e.tuplet) or not all(
                e.tuplet for e in group):
            raise EditError(Text("这组连音太复杂，暂时不能改长短"))
        if event.start + size > group[-1].end:
            raise EditError(Text("放不下了：这个音不能超出这一组三连音"))
        if size == event.length:
            return [name]
        measure, staff, end = self.measure(p, m), staff_of(event.notes[0]), event.start + size
        covered = [e for e in group if event.start < e.start < end]
        after = max([event, *covered], key=lambda e: e.end).end - end
        unit, rests = self.divisions(p, m) * ratio, []
        for length, kind, _ in self._pieces(end - group[0].start, after, unit, False) if after else ():
            rest = ET.Element("note")
            self._make_rest(rest, voice, staff)
            put(rest, "duration", str(length)), put(rest, "type", kind)
            note_change = copy.deepcopy(change)
            rest.insert(list(rest).index(rest.find("type")) + 1, note_change)
            rests.append(rest)
        for note in event.notes:
            self._untie(note, "start")
            drop(note, "duration", "type", "dot")
            put(note, "duration", str(size)), put(note, "type", value)
            for _ in range(dots):
                put(note, "dot")
        brackets = [(n, x) for e in group for n in e.notes for x in n.findall("notations/tuplet")]
        first = next((x for _, x in brackets if x.get("type") == "start"), ET.Element("tuplet", bracket="yes"))
        for note, item in brackets:
            self._remove_notation(note, item)
        for e in covered:
            for note in e.notes:
                if note is e.notes[0]:
                    self._drop_graces(note)
                self._untie(note, "stop"), self._untie(note, "start"), self._unslur(note)
                measure.remove(note)
        place = max(i for i, x in enumerate(measure) if any(x is n for n in event.notes)) + 1
        for k, rest in enumerate(rests):
            measure.insert(place + k, rest)
        kept = [e for e in group if e not in covered]
        last = rests[-1] if rests and kept[-1].start == event.start else kept[-1].notes[0]
        for note, kind in ((kept[0].notes[0], "start"), (last, "stop")):
            notations = note.find("notations")
            item = ET.SubElement(notations if notations is not None else put(note, "notations"), "tuplet", {**first.attrib, "type": kind})
            item.extend(first if kind == "start" else ())
        self._index()
        self._beam(p, m, voice)
        self._write_accidentals(p, m)
        return [name]

    def _tuplet_of(self, p, m, voice, event):
        """这个音在哪一组连音里：组里所有的音；找不到就是 None。"""
        group = []
        for e in self.events(self.measure(p, m), voice):
            kinds = {x.get("type") for n in e.notes for x in n.findall("notations/tuplet")}
            if "start" in kinds:
                group = []
            group.append(e)
            if "stop" in kinds and any(x.start == event.start for x in group):
                return group
        return None

    @contextmanager
    def _steady(self, p, m):
        """里面改这一小节的音；改完以后力度、线这些记号还在原来的拍子上。"""
        from .marks import _inside, place
        now = lambda: [(beat, x) for beat, _, x in _inside(self.measure(p, m), self.divisions(p, m))]
        before = now()
        yield
        times = {id(x): beat for beat, x in now()}
        for beat, item in before:
            if times.get(id(item), beat) != beat:
                self.measure(p, m).remove(item)
                place(self, p, item.findtext("staff") or "1", (m, beat), item)

    def _join_triplet(self, p, m, voice, event):
        with self._steady(p, m):
            return self._joined(p, m, voice, event)

    def _joined(self, p, m, voice, event):
        found = self._tuplet_of(p, m, voice, event)
        total = Fraction(sum(e.length for e in found or ()), self.divisions(p, m))
        value, dots = next(((v, d) for d in (0, 1) for v, size in VALUES.items() if size * (2 - Fraction(1, 2 ** d)) == total), (None, 0))
        if value is None or not all(e.tuplet for e in found):
            raise EditError(Text("这组连音太复杂，暂时不能合起来"))
        first, measure = found[0], self.measure(p, m)
        for e in found:
            for note in e.notes:
                self._untie(note, "start")
                if e is not first:
                    if note is e.notes[0]:
                        self._drop_graces(note)
                    self._untie(note, "stop")
                    self._unslur(note)
                    measure.remove(note)
        for note in first.notes:
            for item in note.findall("notations/tuplet"):
                self._remove_notation(note, item)
            drop(note, "duration", "type", "dot", "beam", "stem", "time-modification")
            put(note, "duration", str(sum(e.length for e in found))), put(note, "type", value)
            for _ in range(dots):
                put(note, "dot")
        self._index()
        self._beam(p, m, voice)
        self._write_accidentals(p, m)
        return [first.notes[0].get("id")]

    # ---------- 复制粘贴 ----------
    def copy(self, names):
        """记下选中的音，每个声部是一个 Lane。三连音整组一起算一项，别的音每项只有自己。"""
        lanes, table, begins = {}, self.table(), {}
        for name in self.in_order(names):
            p, m, voice, event = self.event(name)
            lane = lanes.setdefault((p, voice), Lane(table.index((p, staff_of(event.notes[0]))), self._voices(p, m, event).index(voice)))
            if any(event.notes[0] is e.notes[0] for e in lane.events):
                continue
            group = self._tuplet_of(p, m, voice, event) if event.tuplet else [event]
            if not group or event.tuplet and not all(e.tuplet for e in group):
                raise EditError(Text("这组连音太复杂，暂时不能复制"))
            unit = self.divisions(p, m)
            for k in range(m + 1):           # 每个小节从第几拍开始
                if (p, k) not in begins:
                    begins[p, k] = begins[p, k - 1] + self._long(p, k - 1) if k else Fraction(0)
            lane.items.append((begins[p, m] + Fraction(group[0].start, unit), Fraction(sum(e.length for e in group), unit),
                               [(Fraction(e.length, unit), [self._copy(n) for n in e.notes]) for e in group]))
            lane.events += group
        begin = min((lane.items[0][0] for lane in lanes.values()), default=0)
        for (p, voice), lane in lanes.items():
            lane.items = [(at - begin, *item) for at, *item in lane.items]
            place = {id(n): k for k, e in enumerate(lane.events) for n in e.notes}
            lane.slurs = [(place[id(a)], place[id(b)]) for (a, _), (b, _) in self._slurs(p, voice) if id(a) in place and id(b) in place]
            lane.events = []
        return sorted(lanes.values(), key=lambda lane: (lane.row, lane.voice))

    def _voices(self, p, m, event):
        """和这个音在同一条五线谱上的声部。"""
        staff = staff_of(event.notes[0])
        return sorted({voice_of(n) for n in self.measure(p, m).findall("note") if staff_of(n) == staff}, key=lambda v: (len(v), v))

    def _long(self, p, m):
        """这个小节实际有几拍。"""
        measure = self._need(p, m)
        voices = {voice_of(n) for n in measure.findall("note")}
        return Fraction(max((e.end for v in voices for e in self.events(measure, v)), default=0), self.divisions(p, m))

    def paste(self, name, clip):
        """从选中的位置开始写上复制的音，盖住原来的。可以贴到别的声部；复制了好几行，就从选中的这一行往下贴。"""
        p, m, voice, event = self.event(name)
        return self._paste_at(p, m, voice, event, Fraction(event.start, self.divisions(p, m)), clip) or [name]

    def repeat(self, names):
        """把选中的音紧接着在后面再写一遍，后面没有小节了就加上。"""
        names = self.in_order(names)
        clip = self.copy(names)
        items = [(at, at + beats) for lane in clip for at, beats, _ in lane.items]
        p, m, voice, event = self.event(names[0])
        beat = Fraction(event.start, self.divisions(p, m)) + max(end for _, end in items) - clip[0].items[0][0]
        while beat >= (full := self._long(p, m)):
            if self.measure(p, m + 1) is None:
                self.add_measure(self.measure(p, m).find("note").get("id"))
            beat, m = beat - full, m + 1
        events = self.events(self.measure(p, m), voice)
        if not events:
            from .bars import _add_voice
            _add_voice(self, p, m, voice, staff_of(event.notes[0]))
            self._index_bar(p, m)
            events = self.events(self.measure(p, m), voice)
        event = next(e for e in reversed(events) if e.start <= beat * self.divisions(p, m))
        return self._paste_at(p, m, voice, event, beat, clip)

    def _paste_at(self, p, m, voice, event, beat, clip):
        room, at = beat + (sum(beats for _, beats, _ in clip[0].items) if len(clip) == 1 else max(at + beats for lane in clip for at, beats, _ in lane.items)), m
        while room > (full := self._long(p, at)):            # 后面的小节不够，就在最后加上
            if self.measure(p, at + 1) is None:
                self.add_measure(self.measure(p, at).find("note").get("id"))
            room, at = room - full, at + 1
        table = self.table()
        row, chosen = table.index((p, staff_of(event.notes[0]))), []
        for lane in clip:
            to, own = self._beside_lane(lane, clip[0], p, m, voice, event)
            staff = table[row + lane.row - clip[0].row][1]
            chosen += self._paste_lane(lane, to, m, own, staff, beat, len(clip) == 1)
        chosen = [n for n in chosen if n in self.notes]
        if not chosen:                       # 贴上去的只有休止符：选中那个地方现在的休止符
            now = beat * self.divisions(p, m)
            chosen = [e.notes[0].get("id") for e in self.events(self.measure(p, m), voice) if e.start <= now < e.end]
        return chosen

    def _paste_lane(self, lane, p, m, voice, staff, beat, close):
        """贴一个声部。close：没有连着的音也一个挨一个地贴；不然中间空着的地方留着原来的音。"""
        for _, beats, inner in lane.items:
            for size in (beats, *(b for b, _ in inner)):
                self._cells(p, m, size)
        made, begin, longs, walked = [], beat, {}, (m, Fraction(0))              # walked：上一个音在哪个小节，那个小节离 m 多少拍

        def long(bar):                       # 贴的时候小节的长短不变，每个小节只数一次
            if bar not in longs:
                longs[bar] = self._long(p, bar)
            return longs[bar]
        for at, beats, inner in lane.items:
            if not close:
                beat = begin + at
            bar, start = walked[0], beat - walked[1]
            while start >= (full := long(bar)):
                start, bar = start - full, bar + 1
            walked = bar, beat - start
            inner = [(b, [self._copy(n) for n in notes]) for b, notes in inner]
            for n in [n for _, notes in inner for n in notes]:
                for kind in ("start", "stop"):
                    self._tie(n, kind, False)
                drop(n, "voice", "staff", "beam")
                put(n, "voice", voice), put(n, "staff", staff)
            length, start, first = self._cells(p, bar, beats), self._cells(p, bar, start), inner[0][1]
            if first[0].find("time-modification") is None:
                self._write(p, bar, voice, start, length, None if first[0].find("rest") is not None else first)
            elif start + length > full * self.divisions(p, bar):
                raise EditError(Text("三连音要写在同一个小节里，这里放不下"))
            else:
                self._paste_tuplet(p, bar, voice, start, length, inner)
            made += [notes for _, notes in inner]
            beat += beats
        self._index()
        self._link(lane, made, p, voice, close)
        return [n.get("id") for notes in made for n in notes if n.get("id")]

    def _link(self, lane, made, p, voice, close):
        """贴好以后，把一起复制的延音线和连音线接上。"""
        tied = lambda note, kind: any(t.get("type") == kind for t in note.findall("tie"))
        given = [(i, notes) for i, (_, _, inner) in enumerate(lane.items) for _, notes in inner]
        for k, ((i, before), (j, after)) in enumerate(zip(given, given[1:])):
            if i != j and (lane.items[i][0] + lane.items[i][1] != lane.items[j][0]):
                continue                     # 本来就没有挨着
            for a, x in zip(before, made[k]):
                y = next((y for b, y in zip(after, made[k + 1]) if tied(a, "start") and tied(b, "stop") and midi_of(a) == midi_of(b)), None)
                if y is None:
                    continue
                while tied(x, "start"):      # 贴的时候跨过小节线，写成了连着的两个音：从后一个接
                    x = next(n for n in self.event(self.around(x.get("id"), 1))[3].notes if n.find("pitch") is not None and midi_of(n) == midi_of(x))
                self._tie(x, "start"), self._tie(y, "stop")
                self._write_accidentals(*self.place[y.get("id")])
        for a, b in lane.slurs:
            if made[a][0].get("id") in self.notes and made[b][0].get("id") in self.notes:
                self._slur(p, voice, made[a][0], made[b][0])

    def paste_lyrics(self, names, clip):
        """只贴歌词，音不动。复制了一行、选中了好几行，就每一行都贴。返回 (写上了哪些音, 有几个字没有音可以放)。

        同一个时间上有音就写在那个音上；大半都对不上时，改成一个音一个字往后排。
        """
        begins = {}                          # 每个声部从选中的第一个音开始
        for name in self.in_order(names):
            p, m, voice, event = self.event(self.main(name))
            begins.setdefault((p, voice), (m, event))
        if len(clip) == 1:
            places = [(clip[0], p, voice, m, event) for (p, voice), (m, event) in begins.items()]
        else:                                # 复制了好几行：从选中的这一行往下贴
            (p, voice), (m, event) = next(iter(begins.items()))
            places = [(lane, *self._beside_lane(lane, clip[0], p, m, voice, event), m, event) for lane in clip]
        filled, left = [], 0
        for lane, p, voice, m, event in places:
            source = self.place[event.notes[0].get("id")][0]
            done, missed = self._fit_words(lane, p, voice, m, Fraction(event.start, self.divisions(source, m)))
            filled, left = filled + done, left + missed
        return filled, left

    def _beside_lane(self, lane, first, p, m, voice, event):
        """从 event 往下贴 first 开始的好几行时，lane 该贴到哪里：(第几个声部, voice)。"""
        table = self.table()
        row = table.index((p, staff_of(event.notes[0]))) + lane.row - first.row
        if lane is first:
            return p, voice
        if row >= len(table):
            raise EditError(Text("下面没有这么多行谱，放不下。请从更上面的一行开始粘贴"))
        to, staff = table[row]
        here = sorted({voice_of(n) for n in self.measure(to, m).findall("note") if staff_of(n) == staff}, key=lambda v: (len(v), v))
        if lane.voice >= len(here):
            raise EditError(Text("那里的五线谱上没有第二个声部，放不下"))
        return to, here[lane.voice]

    def _fit_words(self, lane, p, voice, m, beat):
        words, end = [], Fraction(0)         # 每个字离开头几拍
        for at, beats, inner in lane.items:
            for size, notes in inner:
                if notes[0].find("lyric") is not None:
                    words.append((at, notes[0].findall("lyric")))
                at += size
            end = max(end, at)
        spots, start = [], -beat             # 能写歌词的音离开头几拍；后面多看几小节，一个音一个字地排时用
        while (measure := self.measure(p, m)) is not None and (start < end or len(spots) < len(words)):
            for e in self.events(measure, voice):
                at = start + Fraction(e.start, self.divisions(p, m))
                if at >= 0 and not e.rest and not any(t.get("type") == "stop" for t in e.notes[0].findall("tie")):
                    spots.append((at, e.notes[0]))
            start, m = start + self._long(p, m), m + 1
        there = dict(spots)
        pairs = [(there.get(at), items) for at, items in words]
        if 2 * sum(note is not None for note, _ in pairs) < len(pairs):
            pairs = [(spots[k][1] if k < len(spots) else None, items) for k, (_, items) in enumerate(words)]
        used = [note for note, _ in pairs if note is not None]
        verses = {x.get("number", "1") for _, items in words for x in items}
        last = max((at for at, note in spots if any(note is x for x in used)), default=0)
        for at, note in spots:               # 这一段里原来的歌词换掉
            for item in [x for x in note.findall("lyric") if x.get("number", "1") in verses and (at < end or at <= last)]:
                note.remove(item)
        for note, items in pairs:
            for item in items if note is not None else ():
                new = put(note, "lyric", **item.attrib)
                new.extend(copy.deepcopy(list(item)))
                set_word_down(new, 0)        # 挪过的位置是配着原来那一行的
        return [note.get("id") for note in used], len(words) - len(used)

    def _paste_tuplet(self, p, m, voice, start, length, inner):
        """先腾出一段休止符，再换成整组三连音。"""
        self._write(p, m, voice, start, length, None)
        measure = self.measure(p, m)
        gap = [n for e in self.events(measure, voice) if start <= e.start < start + length for n in e.notes]
        at = next(i for i, x in enumerate(measure) if x is gap[0])
        for note in gap:
            measure.remove(note)
        for beats, notes in inner:
            for note in notes:
                drop(note, "duration")
                put(note, "duration", str(self._cells(p, m, beats)))
                measure.insert(at, note)
                at += 1
        self._index_bar(p, m)
        self._beam(p, m, voice)
        self._write_accidentals(p, m)

    def _need(self, p, m):
        measure = self.measure(p, m)
        if measure is None:
            raise EditError(Text("后面没有小节了，请先加一个小节"))
        return measure

    # ---------- 歌词 ----------
    def lyric(self, name, verse=1):
        """第 verse 段的 (歌词, 是否和后一个音节连成一个词)。定了读音的写成 地=de 这样。"""
        found = self._verse(self.event(name)[3].notes[0], verse)
        if found is None:
            return "", False
        text = "".join(x.text or "" for x in found.findall("text"))
        return text + ("=" + said(found) if said(found) else ""), found.findtext("syllabic") in ("begin", "middle")

    @staticmethod
    def _verse(note, verse):
        """第几段歌词。编号写得不是数字的，当作第一段。"""
        number = lambda x: int(x.get("number")) if (x.get("number") or "").isdigit() else 1
        return next((x for x in note.findall("lyric") if number(x) == verse), None)

    def verses(self, name):
        """这个音有哪几段歌词。"""
        return [k for k in range(1, 10) if self._verse(self.event(name)[3].notes[0], k) is not None]

    def extended(self, name, verse=1):
        """歌词后面有没有延长线。"""
        found = self._verse(self.event(name)[3].notes[0], verse)
        return found is not None and found.find("extend") is not None

    def sung_at(self, name):
        """这个音唱的是哪个音上的歌词：自己的，或者前面最近的。"""
        while name and not self.lyric(name)[0]:
            name = self.around(name, -1)
        return name

    def extend(self, name, on):
        """加上或去掉歌词后面的延长线。"""
        found = self._verse(self.event(name)[3].notes[0], 1)
        if found is None:
            raise EditError(Text("这个音没有歌词"))
        for item in found.findall("extend"):
            found.remove(item)
        if on:
            ET.SubElement(found, "extend")
        return [name]

    def set_lyric(self, name, text, joined=False, extend=None, verse=1):
        """写第 verse 段歌词。extend 是要不要延长线；不说就和原来一样。text 可以带上读音：地=de。"""
        text, _, sound = (x.strip() for x in text.replace("＝", "=").partition("="))
        note = self.event(name)[3].notes[0]
        if note.find("pitch") is None:
            raise EditError(Text("休止符上不能写歌词"))
        found = self._verse(note, verse)
        for other in self._followers(name, verse):           # 下面的声部唱一样的词，谱上只写着一遍，跟着一起改
            self.set_lyric(other, text + ("=" + sound if sound else ""), joined, extend, verse)
        if not text:
            if found is not None:
                note.remove(found)
            return [name]
        extend = self.extended(name, verse) if extend is None else extend
        before, inside = name, False
        while before := self.around(before, -1):     # 前一个有歌词的音是不是还没唱完一个词
            last = self._verse(self.event(before)[3].notes[0], verse)
            if last is not None:
                inside = last.findtext("syllabic") in ("begin", "middle")
                break
        if found is None:
            found = put(note, "lyric", number=str(verse))
            later = next((x for x in note.findall("lyric") if x is not found and (x.get("number") or "1") > str(verse)), None)
            if later is not None:            # 第一段排在第二段前面
                note.remove(found)
                note.insert(list(note).index(later), found)
        if said(found):
            del found.attrib["name"]
        if sound:
            found.set("name", SAID + sound)
        for item in [x for x in found if x.tag in ("syllabic", "text", "elision", "extend")]:
            found.remove(item)
        kind = {(False, False): "single", (False, True): "begin", (True, True): "middle", (True, False): "end"}[inside, joined]
        for i, (tag, words) in enumerate((("syllabic", kind), ("text", text))):
            item = ET.Element(tag)
            item.text = words
            found.insert(i, item)
        if extend:
            found.insert(2, ET.Element("extend"))
        return [name]

    def twins(self, name):
        """同一条五线谱上，和这个音同时开始的别的声部的音：[(排在它下面吗, 编号)]。"""
        p, m, voice, event = self.event(name)
        voices = self._voices(p, m, event)
        return [(voices.index(v) > voices.index(voice), e.notes[0].get("id")) for v in voices if v != voice
                for e in self.events(self.measure(p, m), v) if e.start == event.start and e.notes[0].find("pitch") is not None]

    def _followers(self, name, verse):
        """下面的声部里，同时唱着一样的词的音。"""
        old = self.lyric(name, verse)[0]
        return [other for below, other in self.twins(name) if below and self.lyric(other, verse)[0] == old] if old else []

    def shift_words(self, names, by):
        """这些音的歌词往下挪 by 格（负数是往上）。"""
        for name in names:
            for item in self.event(name)[3].notes[0].findall("lyric"):
                set_word_down(item, word_down(item) + by)
        return names[:1]

    def fill_lyrics(self, name, text, verse=1):
        """从这个音开始，一个音一个音节地写上一整段歌词。返回 (写到了哪些音, 剩下几个音节没有音可以放)。"""
        words, filled = syllables(text), []
        while words and name:
            note = self.event(name)[3].notes[0]
            if note.find("pitch") is not None and not any(x.get("type") == "stop" for x in note.findall("tie")):
                word, joined = words.pop(0)
                self.set_lyric(name, word, joined, False, verse)
                filled.append(name)
            name = self.around(name, 1)
        return filled, sum(bool(word) for word, _ in words)

    # ---------- 小节 ----------
    def _lanes(self, p, measure):
        """新加的空小节里，每条谱写一行休止符：[(第几条谱, 哪个 voice)]。

        照旁边的小节 measure 来；左手的音有时候写在右手的谱上，所以看一个 voice 平常在哪条谱上，不会两条谱用同一个。"""
        homes = {}
        for note in self.parts[p].iter("note"):
            homes.setdefault(voice_of(note), Counter())[staff_of(note)] += 1
        here, found = [voice_of(n) for n in measure.findall("note")], []
        for staff in map(str, range(1, self.staves(p) + 1)):
            used = [voice for _, voice in found]
            own = [v for v, count in homes.items() if v not in used and count.most_common(1)[0][0] == staff]
            found.append((staff, min(own, key=lambda v: (v not in here, here.index(v) if v in here else -homes[v][staff])) if own else
                          next(str(v) for v in range(4 * int(staff) - 3, 99) if str(v) not in used and str(v) not in homes)))
        return found

    def add_measure(self, name):
        """在选中的小节后面，给所有声部加一个空小节。"""
        _, at = self.place[name]
        for p, part in enumerate(self.parts):
            measures = part.findall("measure")
            if at >= len(measures):
                continue
            new, (beats, kind) = ET.Element("measure"), self.meter(p, at)
            length = int(Fraction(4 * beats, kind) * self.divisions(p, at))
            old = measures[at]
            for barline in [b for b in old.findall("barline") if b.get("location", "right") == "right"]:
                old.remove(barline)          # 结尾线跟着移到新的最后一小节
                new.append(barline)
            self._untie_edge(old, "start")   # 中间隔了一小节，延音线连不过去了
            for i, (staff, voice) in enumerate(self._lanes(p, old)):
                if i:
                    ET.SubElement(ET.SubElement(new, "backup"), "duration").text = str(length)
                rest = ET.SubElement(new, "note")
                put(rest, "rest", measure="yes"), put(rest, "duration", str(length)), put(rest, "voice", voice)
                put(rest, "staff", staff)
            for barline in new.findall("barline"):
                new.remove(barline)
                new.append(barline)
            part.insert(list(part).index(old) + 1, new)
        self._renumber()
        self._index()
        return [name]

    def toggle_break(self, name, page=False):
        """选中的小节后面换到下一行（page：下一页）；已经是这样了就取消。"""
        _, at = self.place[name]
        after = [measures[at + 1] for part in self.parts if at + 1 < len(measures := part.findall("measure"))]
        if not after:
            raise EditError(Text("后面没有小节了，不用换行"))
        old = [(measure, item) for measure in after for item in measure.findall("print") if own_break(item)]
        same = any((item.get("new-page") == "yes") == page for _, item in old)
        for measure, item in old:
            measure.remove(item)
        for measure in after if not same else ():
            measure.insert(0, ET.Element("print", {"id": LINE + uuid.uuid4().hex[:12], "new-page" if page else "new-system": "yes"}))
        return [name]

    def delete_measure(self, name):
        """删掉选中的小节，所有声部一起删。"""
        p, at = self.place[name]
        if len(self.parts[p].findall("measure")) < 2:
            raise EditError(Text("只剩一个小节了"))
        from .marks import drop_loose, loose
        before = [[item for _, item in loose(self, q)] for q in range(len(self.parts))]
        for part in self.parts:
            measures = part.findall("measure")
            if at >= len(measures):
                continue
            old, beside = measures[at], measures[at + 1] if at + 1 < len(measures) else measures[at - 1]
            if old.find("barline/repeat") is not None or old.find("barline/ending") is not None:
                raise EditError(Text("这个小节有反复记号，请先用“谱子”菜单里的“反复、结尾和 D.C.…”去掉它，再删小节"))
            self._untie_edge(old, "stop"), self._untie_edge(old, "start")
            for note in old.findall("note"):
                self._unslur(note)
            self._keep_lines(old, beside, at + 1 < len(measures))
            if at + 1 < len(measures):       # 拍号、调号和速度交给下一小节
                self._hand_over(old, beside)
            else:
                for barline in old.findall("barline"):
                    beside.append(barline)
            part.remove(old)
        self._renumber()
        self._index()
        for q, known in enumerate(before):           # 线的两头挤到了同一个地方，就没有这条线了
            drop_loose(self, q, known)
        measure = self.measure(p, min(at, len(self.parts[p].findall("measure")) - 1))
        return [n.get("id") for n in measure.findall("note")][:1]

    def _untie_edge(self, measure, kind):
        """去掉小节最后一个音往后连的（start），或者第一个音往前连的（stop）延音线。"""
        for voice in {voice_of(n) for n in measure.findall("note")}:
            events = self.events(measure, voice)
            for note in events[-1 if kind == "start" else 0].notes if events else ():
                self._untie(note, kind)

    @staticmethod
    def _keep_lines(old, beside, following):
        """踏板线和渐强渐弱线从别的小节伸进要删的小节：线的这一头挪到旁边的小节，别的小节里的线不受影响。"""
        opened, kept = {}, []
        for direction in old.findall("direction"):
            for item in direction.findall("direction-type/*"):
                key = item.tag, item.get("number", "1")
                if item.tag not in ("wedge", "pedal", "octave-shift") or item.get("type") in ("change", "continue"):
                    continue
                if item.get("type") != "stop":
                    opened.setdefault(key, []).append((direction, item))
                elif opened.get(key):
                    opened[key].pop()
                else:
                    kept.append((direction, item))
        at = max((i + 1 for i, x in enumerate(beside) if x.tag in ("print", "attributes")), default=0) if following else len(beside)
        for i, (direction, item) in enumerate(kept + [x for found in opened.values() for x in found]):
            new = ET.Element("direction", direction.attrib)
            ET.SubElement(new, "direction-type").append(item)
            new.extend(direction.findall("staff"))
            beside.insert(at + i, new)

    @staticmethod
    def _hand_over(old, new):
        given = ET.Element("attributes")
        for a in old.findall("attributes"):
            for item in a:
                for x in [x for x in given if x.tag == item.tag and x.get("number") == item.get("number")]:
                    given.remove(x)
                given.append(item)
        first = new.find("attributes")
        if first is None:
            first = ET.Element("attributes")
            new.insert(0, first)
        have = {(x.tag, x.get("number")) for x in first}
        items = list(first) + [x for x in given if (x.tag, x.get("number")) not in have]
        for x in list(first):
            first.remove(x)
        first.extend(sorted(items, key=attribute_place))
        at = list(new).index(first) + 1
        for d in old.findall("direction"):
            if tempo_of(d) and not any(map(tempo_of, new.findall("direction"))):
                new.insert(at, d)

    def _renumber(self):
        for part in self.parts:
            measures = part.findall("measure")
            first = measures[0].get("number") or "1"
            begin = int(first) if first.isdigit() else 1
            for i, measure in enumerate(measures):
                measure.set("number", str(begin + i))
