"""读谱：把 MuseScore 的乐谱整理成一条条可以唱的旋律线。"""
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from fractions import Fraction
from functools import cache, cached_property
from pathlib import Path

from . import guess, shared
from .feel import Style
from .i18n import Text

STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
DYNAMICS = {"ppp": .30, "pp": .40, "p": .55, "mp": .70, "mf": .85, "f": 1.0, "ff": 1.15, "fff": 1.3}
PIANO = re.compile(r"piano|\bpno\b|accomp|reduction|klavier|cembalo|harpsichord|钢琴|鋼琴|伴奏", re.I)
VOICE = re.compile(r"sopran|mezzo|\balto?s?\b|contralto|tenor|bariton|\bbass(us|o)?\b|voice|vocal|choir|chorus|cantus|\blead\b|^(s|a|t|b)\.? ?\d?$|[女男童]|合唱|独唱|领唱|主唱|人声|[高中低]音部", re.I)
TOOL = re.compile(r"violin|viola|cello|(contra|double|string|electric|acoustic) ?bass\b|guitar|flute|piccolo|oboe|clarinet|bassoon|\bhorn|trumpet|trombone|tuba|sax|"
                  r"\bharp|organ\b|continuo|\bstrings?\b|recorder|ukulele|banjo|mandolin|\blute|accordion|celesta|vibraphone|marimba|xylophone|glockenspiel|"
                  r"timpani|keyboard|synth|[提月板]琴|小提|大提|吉他|贝斯|笛|箫|单簧|双簧|管$|圆号|小号|长号|竖琴|风琴|弦乐|二胡|古筝|琵琶|键盘|合成器|定音鼓", re.I)
AFTER_STAFF = ("beam", "notations", "lyric", "play", "listen")
AFTER_VOICE = ("type", "dot", "accidental", "time-modification", "stem", "notehead", "notehead-text", "staff") + AFTER_STAFF
HANZI = re.compile(r"[\u3400-\u9fff]")
SINGLE = re.compile(r"[\u3041-\u30fa\u30fc-\u30ff\u3400-\u9fff]")          # 一个字就是一个音节的：汉字和假名
SAID = "read as "                            # 用户定的读音写在 <lyric name="read as de"> 里，别的软件会当作没看见


class ScoreError(Exception):
    """谱子读不了，消息可以直接给用户看。"""


@dataclass
class Note:
    start: float               # 读谱时单位是拍，最后换算成秒
    end: float
    midi: int
    lyric: str | None = None   # None 表示延续上一个字（一字多音）
    joined: bool = False       # 英文：和前一个音节属于同一个单词
    breath: bool = False       # 音符后面有换气记号
    accent: bool = False
    glide: bool = False        # 滑到后面一个音
    staccato: bool = field(default=False, compare=False)          # 断音；结束时间已经算进去了
    stressed: bool = field(default=False, compare=False)          # 人声里的重音：只影响音量，不用重新唱
    ref: str | None = field(default=None, compare=False)           # 在 MusicXML 里的编号
    strength: float | None = None              # 钢琴：谱子里给这个音单独写的按键力度（1 到 127）
    hand: str = field(default="1", compare=False)                  # 钢琴：写在第几行谱上，也就是哪只手
    push: float | None = field(default=None, compare=False)        # 人声：单独写的力度。只影响音量，不用重新唱
    solo: bool = False                         # 谱上写着 Solo：只有一个人唱
    spoken: bool = False                       # 符头是 ×：念出来，不唱
    guessed: bool = field(default=False, compare=False)            # 歌词不是谱上写的，是猜的，见 guess.py


@dataclass
class Line:
    """一条旋律线；钢琴伴奏是一条同时有很多音的线。"""
    name: str
    notes: list
    loudness: list = field(default_factory=lambda: [(0.0, .85)])  # (秒, 音量)
    piano: bool = False
    pedal: list = field(default_factory=list)                     # 踩下踏板的时间段 (开始, 结束)
    pedalled: bool = True                                         # 用户可以关掉踏板
    guessed: bool = False                                         # 谱子上没写踏板，pedal 是按和声猜的
    own: list = field(default_factory=list)                       # 谱子上写的踏板
    auto: list = field(default_factory=list)                      # 按和声自动踩的踏板
    over: bool = False                                            # 谱子上写了踏板，用户还是要用自动的
    written: list = field(default_factory=list)                   # 谱子原来的 loudness，用户改了力度也留着
    part: object = None                                           # 同一个声部拆成几条线时，它们的这个值相同
    tool: int | None = None                                       # 不是钢琴的乐器：MIDI 音色从 0 数起是第几号
    key: str = ""                                                 # 声部编号加上是第几条线：改了名字也不变
    named: str = ""                                               # 从“SA”这样写在一起的一行里分出来的：它自己叫什么
    also: list = field(default_factory=list)                      # 有一些音写在别的行上（SA 那一行）：那几行的声部编号
    lively: bool = False                                          # 钢琴：弹得更像真人，怎么弹在 feel.py
    style: Style = Style()                                        # 钢琴：真人感和踏板的高级选项
    grid: list = field(default_factory=list)                      # 钢琴：每个小节 (开始的秒数, 第几拍开始, 几拍长)
    away: list = field(default_factory=list)                      # 谱上没有印这一行的时间段 (开始, 结束)：人去唱同一批的别的行了

    solos: list = field(default_factory=list)                     # 只有一个人唱的时间段 (开始, 结束)

    @property
    def whole(self):
        """所在声部的名字：去掉拆成几条线时加的编号。"""
        return self.named or (self.name.rsplit(" ", 1)[0] if " " in self.key else self.name)

    def use_auto(self, over):
        """谱子上写了踏板时，用写的还是用自动的。没写的只有自动的。"""
        self.over = bool(over and self.own)
        self.pedal = list(self.own if self.own and not self.over else self.auto)

    @property
    def drawn(self):
        """要不要把自动踏板画在谱子上。"""
        return self.piano and self.pedalled and bool(self.pedal) and (self.guessed or self.over)

    @property
    def end(self):
        return max(n.end for n in self.notes)

    @cached_property
    def pushes(self):
        """人声里单独写了力度的音让音量变多少：[(秒, 倍数)]，没有就是空的。"""
        if all(n.push is None and not n.stressed for n in self.notes):
            return []
        points, times = [(0.0, 1.0)], [n.start for n in self.notes]
        for n, after in zip(self.notes, times[1:] + [self.end + 9]):
            level = 1.0
            if n.push is not None:           # 力度每差 4，响或轻 1 分贝
                level = 10 ** (min(max((n.push - _expected(self, n)) / 4, -18), 9) / 20)
            if n.stressed:
                level *= 1.35
            until = max(min(after, n.end + .4) - .03, n.start + .04)
            points += [(max(n.start - .02, points[-1][0]), points[-1][1]), (n.start + .02, level), (until, level)]
        return points + [(points[-1][0] + .1, 1.0)]

    @property
    def middle(self):
        midis = sorted(n.midi for n in self.notes)
        return midis[len(midis) // 2]


@dataclass
class Score:
    lines: list
    warnings: list
    bars: list                 # [(开始的秒数, 小节号)]
    times: dict = field(default_factory=dict)                     # 音符和休止符的编号 -> 每一遍开始的秒数
    tempos: list = field(default_factory=lambda: [(0.0, 90.0)])   # [(第几拍, 每分钟几拍)]
    meters: list = field(default_factory=list)                    # 每个小节 (第几拍开始, 几拍长, 谱上的拍号或 None)
    hides: bool = False                                           # 谱子里写明了哪些小节没有印某个声部
    straight: list | None = None                                  # 不算摇摆的速度，导出 MIDI 时用
    order: list = field(default_factory=list)                     # 一路唱过去，是写着的第几个小节：[从 0 数起]，和 bars 一一对应

    def beat(self, seconds):
        """第几秒是第几拍。"""
        now = 0.0
        for (at, bpm), (after, _) in zip(self.tempos, self.tempos[1:] + [(float("inf"), 0)]):
            if seconds <= now + (after - at) * 60 / bpm:
                break
            now += (after - at) * 60 / bpm
        return at + (seconds - now) * bpm / 60

    def seconds(self, beat):
        """第几拍是第几秒。"""
        return _tempo_map(self.tempos)(beat)

    @cached_property                         # 界面每画一个音符都要用到，不能每次都从头数一遍
    def end(self):
        return max((line.end for line in self.lines), default=self.bars[-1][0] + 4 if self.bars else 4)       # 还没写音的空白谱子


def seats(lines, team={}):
    """每条线是同一批人里的第几条：唱同样的音时，声音才不会一模一样。team 是 {声部: 属于哪一批}。没有标明声部的线，各自算一个声部。"""
    group = [team.get("/".join(line.part), line.part) if line.part else None for line in lines]
    return [group[:i].count(group[i]) if line.part else 0 for i, line in enumerate(lines)]


def read_score(path):
    return read_tree(load_tree(path))


MUSESCORE = ".mscz", ".mscx"
# 别的软件的谱子，MuseScore 认得的，也请它转
MIDIS = ".mid", ".midi", ".kar"
OTHERS = (".gp", ".gp3", ".gp4", ".gp5", ".gpx", ".gtp", ".ove", ".cap", ".capx", ".ptb", ".mei")


def load_tree(path):
    """读出 MusicXML 的内容；MuseScore 自己的文件先请 MuseScore 转一下。"""
    path = Path(path)
    if not path.is_file():
        raise ScoreError(Text("找不到这个文件，可能已经移走或者删掉了。"))
    if path.suffix.lower() == ".pdf":
        raise ScoreError(Text("PDF 不能直接打开。请先把它转成 MusicXML，再拖进来"))
    if path.suffix.lower() in MIDIS:
        from . import midiin                 # 它也要用这里的东西，不能写在最上面
        try:
            return midiin.convert(path.read_bytes(), path.stem)
        except midiin.NotMidi:
            raise ScoreError(Text("这个 MIDI 文件里没有音符，或者已经损坏。")) from None
    if path.suffix.lower() in MUSESCORE + OTHERS:
        with tempfile.TemporaryDirectory() as folder:
            return _load_xml(_convert(path, Path(folder) / "score.musicxml"))
    root = _load_xml(path)
    for lyric in root.iter("lyric"):         # Finale 把第二段写成 part1verse2 这样
        verse = re.fullmatch(r"part\d+verse(\d)", lyric.get("number", ""))
        if verse:
            lyric.set("number", verse[1])
    for part in root.findall("part"):
        _whole_numbers(part)
    for measure in root.iter("measure"):
        _name_chord_voices(measure)
        _within(measure)
    for signs in root.iter("attributes"):    # 写坏了的拍号，当作没写
        for time in signs.findall("time"):
            if time.find("senza-misura") is None and not (re.fullmatch(r"[1-9]\d?(\s*\+\s*\d+)*", (time.findtext("beats") or "").strip()) and (time.findtext("beat-type") or "").strip() in ("1", "2", "4", "8", "16", "32", "64")):
                signs.remove(time)
    fill_empty(root)
    return root


def _whole_numbers(part):
    """时值可以写成 1.5，可是改谱子要用整数：整个声部的单位分细一点。"""
    sizes = [x for name in ("divisions", "duration", "offset") for x in part.iter(name)]
    if all((x.text or "").strip().lstrip("-").isdigit() for x in sizes):
        return
    try:
        values = [Fraction(float(x.text)).limit_denominator(960) for x in sizes]
    except (TypeError, ValueError, OverflowError):
        return
    times = math.lcm(*(v.denominator for v in values))
    if times > 960 * 64:
        return
    if part.find("measure/attributes/divisions") is None and times > 1:
        return
    for x, v in zip(sizes, values):
        x.text = str(int(v * times))


def _within(measure):
    """有的文件往回退得太多，退到小节开头以前去了：只退到开头。时值写成 2.0 这样的，写成整数。"""
    now = 0
    for el in measure:
        if el.tag in ("note", "forward", "backup") and el.find("duration") is not None:
            try:
                size = max(0., float(el.findtext("duration") or 0))
            except ValueError:
                continue
            if el.tag == "backup":
                size = min(size, now)
                now -= size
            elif el.find("chord") is None and el.find("grace") is None:
                now += size
            if size.is_integer() and el.findtext("duration") != str(int(size)):
                el.find("duration").text = str(int(size))


def _reaches(measure):
    """一个小节里写到了哪里，走完又停在哪里（文件里的单位）。"""
    now = most = 0
    for el in measure:
        if el.tag in ("note", "forward", "backup") and el.find("chord") is None and el.find("grace") is None:
            now += int(float(el.findtext("duration") or 0)) * (-1 if el.tag == "backup" else 1)
            most = max(most, now)
    return most, now


def fill_empty(root):
    """有的软件（比如 Finale）空小节里什么也不写，有的声部小节少几个：补上整小节的休止符，这样才点得到、写得进去。"""
    parts = [(part, part.findall("measure")) for part in root.findall("part")]
    longest = max((measures for _, measures in parts), key=len, default=[])
    if not any(len(measures) < len(longest) or any(m.find("note") is None for m in measures) for _, measures in parts):
        return
    for part, measures in parts:
        for model in longest[len(measures):] if measures else ():
            measures.append(ET.SubElement(part, "measure", number=model.get("number", "")))
    units, lasts, full = [1] * len(parts), {}, Fraction(4)
    empty = []
    for m in range(len(longest)):
        here = 0
        for p, (part, measures) in enumerate(parts):
            if not measures:
                continue
            units[p] = int(measures[m].findtext("attributes/divisions") or units[p])
            time = measures[m].find("attributes/time")
            if time is not None and (time.findtext("beats") or "").isdigit() and (time.findtext("beat-type") or "").isdigit():
                full = Fraction(int(time.findtext("beats")) * 4, int(time.findtext("beat-type")))
            here = max(here, Fraction(_reaches(measures[m])[0], units[p]))
            if measures[m].find("note") is None:
                empty.append((p, measures[m], units[p], m))
        lasts[m] = here or full
    for p, measure, unit, m in empty:
        part = parts[p][0]
        at = next((i for i, x in enumerate(measure) if x.tag == "barline" and x.get("location", "right") == "right"), len(measure))
        while at and measure[at - 1].tag in ("forward", "backup"):
            at -= 1
            measure.remove(measure[at])
        now, size, used = _reaches(measure)[1], int(lasts[m] * unit), set()
        for staff in range(1, int(part.findtext("measure/attributes/staves") or 1) + 1):
            voice = next((v for n in part.iter("note") if (n.findtext("staff") or "1") == str(staff) and (v := n.findtext("voice") or "1") not in used),
                         str(4 * staff - 3))
            used.add(voice)
            if now > 0:
                back = ET.Element("backup")
                ET.SubElement(back, "duration").text = str(now)
                measure.insert(at, back)
                at += 1
            rest = ET.Element("note")
            ET.SubElement(rest, "rest", measure="yes")
            ET.SubElement(rest, "duration").text = str(size)
            ET.SubElement(rest, "voice").text = voice
            if part.find("measure/attributes/staves") is not None:
                ET.SubElement(rest, "staff").text = str(staff)
            measure.insert(at, rest)
            at, now = at + 1, size


def keep_away(measure):
    """一整个小节都是看不见的休止符：这一行谱上没有印这个声部。在软件里照样画出来，不然没有地方点、写不了音；另外记下来。"""
    notes = measure.findall("note")
    if notes and all(n.find("rest") is not None and n.get("print-object") == "no" for n in notes):
        for n in notes:
            del n.attrib["print-object"]
            n.set("away", "yes")


def silent(note):
    """看得见但不唱的音：提示音，和即兴、伴奏用的斜杠。"""
    return note.find("cue") is not None or note.findtext("notehead") == "slash"


def _printed(measure):
    """这个小节里哪些声音印在谱上，哪些写明了没有印。"""
    shown, hidden = set(), set()
    for n in measure.iterfind("note"):
        if n.find("grace") is None and not silent(n):
            gone = n.find("rest") is not None and "no" in (n.get("print-object"), "no" if n.get("away") else None)
            (hidden if gone else shown).add(voice_key(n))
    return shown, hidden - shown


def _name_chord_voices(measure):
    """有些软件只给和弦的第一个音写声部和谱表，别的音跟它一样。"""
    first = None
    for note in measure.findall("note"):
        if note.find("chord") is None or first is None:
            first = note
            continue
        for tag, later in (("staff", AFTER_STAFF), ("voice", AFTER_VOICE)):
            if note.find(tag) is None and first.find(tag) is not None:
                item = ET.Element(tag)
                item.text = first.findtext(tag)
                note.insert(next((i for i, x in enumerate(note) if x.tag in later), len(note)), item)


def _find_musescore():
    for name in ("MuseScore4", "mscore4", "mscore", "MuseScore3", "mscore3", "musescore3"):
        if shutil.which(name):
            return shutil.which(name)
    for folder in (Path("/Applications"), Path.home() / "Applications") if sys.platform == "darwin" else ():
        found = sorted(folder.glob("MuseScore*.app/Contents/MacOS/mscore"), reverse=True)
        if found:
            return str(found[0])
    for base in filter(None, (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"))):
        found = sorted(Path(base).glob("MuseScore*/bin/MuseScore*.exe"), reverse=True)
        if found:
            return str(found[0])
    return None


@cache
def band():
    """MuseScore 自带的乐器音源在哪里，各种乐器都有。没装 MuseScore 就是 None。"""
    program = _find_musescore()
    home = Path(program).resolve().parent.parent if program else Path("/usr")
    for folder in (home / "sound", home / "Resources" / "sound", *home.glob("share/mscore*/sound"), home / "share" / "sounds" / "sf3"):
        found = sorted(folder.glob("*.sf3"))
        if found:
            return str(found[0])
    return None


def _convert(source, target):
    program = _find_musescore()
    hint = Text("请在 MuseScore 里选“文件 → 导出 → MusicXML”，再打开导出的文件。")
    if not program:
        raise ScoreError(Text("没有找到 MuseScore。{hint}", hint=hint))
    try:
        subprocess.run([program, "-o", str(target), str(source)], capture_output=True, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        pass
    if not target.exists():
        raise ScoreError(Text("自动导出没有成功。{hint}", hint=hint))
    return target


def _load_xml(path):
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                box = ET.fromstring(z.read("META-INF/container.xml"))
                inside = next(e for e in box.iter() if e.tag.endswith("rootfile"))
                root = ET.fromstring(z.read(inside.get("full-path")))
        else:
            root = ET.parse(path).getroot()
        if root.tag == "score-timewise":
            root = _partwise(root)
        if root.tag != "score-partwise":
            raise KeyError(root.tag)
        return root
    except (ET.ParseError, zipfile.BadZipFile, zlib.error, EOFError, KeyError, StopIteration, OSError) as e:
        raise ScoreError(Text("这个文件打不开。请在打谱软件里导出成 MusicXML，再打开导出的文件。")) from e


def _partwise(root):
    """MusicXML 还有一种写法，先分小节、再分声部。换成常见的先分声部、再分小节。"""
    new, parts = ET.Element("score-partwise", root.attrib), {}
    new.extend(x for x in root if x.tag != "measure")
    for measure in root.findall("measure"):
        for part in measure.findall("part"):
            name = part.get("id")
            if name not in parts:
                parts[name] = ET.SubElement(new, "part", id=name)
            part.tag, part.attrib = "measure", dict(measure.attrib)
            parts[name].append(part)
    return new


WORDS = (("dacapo", r"(d\.?\s?c\.?|da capo)(\s|$)"), ("dalsegno", r"(d\.?\s?s\.?|dal segno)(\s|$)"), ("tocoda", r"(to|al) (the )?coda"),
         ("fine", r"fine\.?$"), ("coda", r"coda\.?$"), ("segno", r"segno\.?$"))


def signposts(measure):
    """这一小节里有哪些跳转记号：dacapo（D.C.）、dalsegno（D.S.）、segno、tocoda、coda、fine。"""
    found = set()
    for el in measure:
        if el.tag not in ("direction", "sound"):
            continue
        told = {k for s in ([el] if el.tag == "sound" else el.findall("sound")) for k, _ in WORDS if s.get(k)}
        if not told and el.tag == "direction":           # 有的软件只写字、画记号，没有写给播放用的说明
            text = " ".join("".join(w.itertext()) for w in el.iter("words")).strip().lower()
            told = {next((k for k, words in WORDS if re.match(words, text)), None)} - {None}
            if not told:
                told = {k for k in ("segno", "coda") if el.find(f"direction-type/{k}") is not None}
        found |= told
    return found - {"coda"} if "tocoda" in found else found


def _numbers(ending):
    """这个结尾是第几遍唱的：1、2；“1-3”是 1、2、3。"""
    found = set()
    for first, last in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", ending.get("number", "1")):
        found |= set(range(int(first), min(int(last or first), int(first) + 98) + 1))
    return found


def _passes(measures, i):
    """第 i 小节后面紧接着还有几个结尾，最后一个是第几遍唱的；后面没有结尾就是 0。"""
    most = 0
    while i + 1 < len(measures) and (starts := [e for e in measures[i + 1].iter("ending") if e.get("type") == "start"]):
        most = max(most, *(max(_numbers(e), default=0) for e in starts))
        i = next((k for k in range(i + 1, len(measures)) if any(e.get("type") != "start" for e in measures[k].iter("ending"))), len(measures))
    return most


def _play_order(parts, warnings):
    """展开反复和跳转记号，返回 [(第几小节, 唱第几段歌词)]。parts 是每个声部的各小节。"""
    measures = max(parts, key=lambda ms: sum(1 for m in ms for _ in m.iter("repeat")))
    signs = [set() for _ in range(max(map(len, parts)))]
    for ms in parts:                       # 跳转记号可能只写在一个声部上
        for i, m in enumerate(ms):
            signs[i] |= signposts(m)
    where = lambda kind: [i for i, found in enumerate(signs) if kind in found]
    codas = where("coda")
    if len(codas) > 1 and not where("tocoda"):           # 两个一样的记号：从第一个跳到第二个
        signs[codas[0]] = signs[codas[0]] - {"coda"} | {"tocoda"}
        codas = codas[1:]
    if where("dalsegno") and not where("segno"):
        warnings.append(Text("谱子里写了 D.S.，但是没有找到 Segno 记号，所以没有跳回去唱。"))

    order, i, start, turn, played = [], 0, 0, 1, set()
    ending = None                          # 正在经过的“跳房子”
    jumped, sung = False, {}               # 跳回去以后不再反复；每个小节唱过几遍
    while i < len(measures):
        m = measures[i]
        if any(r.get("direction") == "forward" for r in m.iter("repeat")) and start != i:
            start, turn = i, 1
        for e in m.iter("ending"):
            if e.get("type") == "start":
                ending = _numbers(e)
                if jumped:                 # 只走最后一个结尾
                    stop = next((k for k in range(i, len(measures)) if any(x.get("type") != "start" for x in measures[k].iter("ending"))), i)
                    more = any(x.get("type") == "start" for n in measures[stop + 1:stop + 2] for x in n.iter("ending"))
                    ending = {0} if more else {turn}
        closing = any(e.get("type") in ("stop", "discontinue") for e in m.iter("ending"))
        skipped = ending is not None and turn not in ending
        if not skipped:
            sung[i] = sung.get(i, 0) + 1
            order.append((i, sung[i] if jumped else turn))
        back = next((r for r in m.iter("repeat") if r.get("direction") == "backward"), None)
        if closing:
            ending = None
        if back is not None and not skipped and not jumped and turn < max(int(back.get("times") or 2), _passes(measures, i)) and (i, turn) not in played:
            played.add((i, turn))
            i, turn = start, turn + 1
            continue
        if back is not None and not skipped:
            start = i + 1
            if not any(True for x in measures[i + 1:i + 2] for _ in x.iter("ending")):
                turn = 1
        if not skipped and jumped and "fine" in signs[i]:
            break
        if not skipped and jumped and "tocoda" in signs[i] and codas and codas[0] > i:
            i, ending, turn = codas[0], None, 1
            continue
        if not skipped and not jumped and signs[i] & {"dacapo", "dalsegno"}:
            back_to = [0] if "dacapo" in signs[i] else [k for k in where("segno") if k <= i][-1:]
            if back_to:
                i, start, ending, turn, jumped = back_to[0], back_to[0], None, 1, True
                continue
        i += 1
    return order


def said(lyric):
    """用户给这个字定的读音，没有就是空的。"""
    name = lyric.get("name", "")
    return name.removeprefix(SAID) if name.startswith(SAID) else ""


def _lyric(note, verse):
    """返回 (歌词（定了读音的写成 地=de 这样）, 是否接着前一个音节, 后面是否还有音节)。没有这一段歌词时用第一段。"""
    lyrics = {l.get("number", "1"): l for l in note.findall("lyric")}
    if not lyrics:
        return None, False, False
    chosen = lyrics[str(verse) if str(verse) in lyrics else min(lyrics)]
    text = "".join(t.text or "" for t in chosen.findall("text")).strip()
    kind = chosen.findtext("syllabic")
    if text and said(chosen):
        text += "=" + said(chosen)
    return text or None, kind in ("middle", "end"), kind in ("begin", "middle")


class Reader:
    """改一个音就要重新读一遍旋律。没改过的小节上次怎么读的都记着，长谱子也很快。"""

    def __init__(self):
        self.known = {}                      # 小节的文字 -> (读好的小节, {怎么读: 读出了什么})

    def read(self, head, parts):
        """head 和 parts 是 document.Snapshot 里的。"""
        old, new = self.known, {}
        root = ET.fromstring(head + "</score-partwise>")
        for name, bars in parts:
            part = ET.SubElement(root, "part", id=name)
            for text in bars:
                if text not in new:
                    new[text] = old.get(text) or (ET.fromstring(text), {})
                part.append(new[text][0])
        self.known = new                     # 不再用到的就忘掉
        return read_tree(root, {id(measure): seen for measure, seen in new.values()})


def read_tree(root, known=None):
    """known 是 Reader 记着的：{id(小节): {怎么读: 读出了什么}}。"""
    if root.tag != "score-partwise":
        raise ScoreError(Text("这种 MusicXML 格式不支持，请用 MuseScore 重新导出。"))
    names = {p.get("id"): (p.findtext("part-name") or p.get("id")).strip() for p in root.iter("score-part")}
    tools = {p.get("id"): _tool(names[p.get("id")], (p.findtext("midi-instrument/midi-program") or "").strip()) for p in root.iter("score-part")}
    warnings, tempos, lines, bars, times, meters, hides = [], [], [], [], {}, [], False
    parts = root.findall("part")
    if not parts:
        raise ScoreError(Text("谱子里没有声部。"))
    order = _play_order([p.findall("measure") for p in parts], warnings)

    words = [part for part in parts if part.find("measure/note/lyric") is not None]
    for part in parts:                       # 别的声部写着歌词，这个两行的没写，名字也不像人声：是伴奏
        if tools.get(part.get("id")) is None and words and part not in words and not VOICE.search(names.get(part.get("id")) or "") \
                and int(part.findtext("measure/attributes/staves") or 1) > 1:
            tools[part.get("id")] = 0
    for part in parts:
        if shared.members(names.get(part.get("id")) or ""):              # “SA”是两个声部，不管写的是什么音色
            tools[part.get("id")] = None
    whole = _lengths([p.findall("measure") for p in parts], known)
    read = []
    keys = {x.get("id"): int(x.findtext("midi-unpitched") or 0) - 1 for x in root.iterfind("part-list/score-part/midi-instrument")}
    for part in parts:
        drums = [n for n in part.iterfind("measure/note") if n.find("unpitched") is not None]
        if drums and band():
            tools[part.get("id")] = DRUMS
            for n in drums:                  # 哪一件打击乐：MIDI 里用音高表示，不知道的当作小军鼓
                own = n.find("instrument")
                key = keys.get(own.get("id"), -1) if own is not None else -1
                n.set("drum", str(key if key >= 0 else 38))
        name = " ".join(names.get(part.get("id"), part.get("id")).split()) or part.get("id")      # 有的软件把名字分成几行写
        measures = part.findall("measure")
        units, d, fifths, shift, signs, sign = [], 1, 0, 0, [], None   # 每个小节里一拍分成几份、是几个升降号、移调乐器差几个半音、什么拍号
        for m in measures:
            d, fifths = int(m.findtext("attributes/divisions") or d), int(m.findtext("attributes/key/fifths") or fifths)
            change = m.find("attributes/transpose")
            if change is not None:
                shift = round(float(change.findtext("chromatic") or 0)) + 12 * int(change.findtext("octave-change") or 0)
            units.append((d, fifths, shift))
            sign = _time_sign(m.find("attributes/time")) or sign
            signs.append(sign)
        voices, dyn, wedges, pedal, clock, starts, lengths, printed, rests = {}, {}, {}, [], 0.0, [], [], [], {}
        for index, verse in order:
            if index < len(measures):
                starts.append((clock, measures[index].get("number", str(index + 1))))
                _read_again(measures[index], known, *units[index], clock, verse,
                            voices, dyn, wedges, pedal, tempos, times)
                clock += whole[index]
                seen = {} if known is None else known[id(measures[index])]
                if "printed" not in seen:
                    seen["printed"] = _printed(measures[index])
                printed.append((starts[-1][0], clock, *seen["printed"]))
                if ("rests", units[index][0]) not in seen:
                    seen["rests", units[index][0]] = _rests(measures[index], units[index][0])
                for key, spans in seen["rests", units[index][0]].items():
                    rests.setdefault(key, []).extend((starts[-1][0] + a, starts[-1][0] + b) for a, b in spans)
                hides = hides or bool(printed[-1][3]) and not printed[-1][2]
                lengths.append((starts[-1][0], clock - starts[-1][0], signs[index]))
        bars, meters = max(bars, starts, key=len), max(meters, lengths, key=len)
        if not voices and drums:
            warnings.append(Text("“{name}”是打击乐，软件不会弹，只显示在谱子上。", name=name))
        read.append(dict(id=part.get("id"), name=name, voices=voices, dyn=dyn, wedges=wedges, pedal=pedal, clock=clock, starts=starts, printed=printed, rests=rests,
                         staves=max([int(x.text or 1) for x in part.iterfind("measure/attributes/staves")] or [1]), sings=tools.get(part.get("id")) is None and not drums, split=[], given=[], also=[]))
    shared.fold(read)
    for part in read:
        name, voices, dyn, wedges, clock, starts, printed = (part[k] for k in ("name", "voices", "dyn", "wedges", "clock", "starts", "printed"))
        for own, mark, staff, chords in part["split"]:                   # 从写在一起的一行里分出来的
            size = max(len(c) for c in chords.values())
            for i in range(size):
                notes = _pick_line(chords, i)
                _solos(notes, dyn.get((staff, "crew"), []), [at for at, _ in starts] + [clock])
                lines.append(Line(own + (f" {i + 1}" if size > 1 else ""), notes, _loudness(dyn.get(staff, []), wedges.get(staff, [])), part=(part["id"], mark),
                                  key=f"{part['id']} {mark}" + (f"-{i + 1}" if size > 1 else ""), named=own, away=[(start, end) for start, end, shown, _ in printed if not shown]))
        if not voices:
            continue
        words = [any(n["lyric"] for n in chord) for voice in voices.values() for chord in voice.values()]
        # 两行的钢琴谱下面偶尔写着几个字，还是钢琴；十个音里有一个以上带歌词，才是写在钢琴谱表上的合唱
        few = sum(words) <= (len(words) / 10 if len({staff for staff, _ in voices}) > 1 else 0)
        tool = tools.get(part["id"])
        if few and tool is not None:
            lines.append(_read_piano(name, voices, dyn, wedges, part["pedal"], clock))
            lines[-1].key, lines[-1].tool = part["id"], tool or None
            continue
        split, before = 0, len(lines)
        for (staff, voice), chords in sorted(voices.items()):
            size = max(len(c) for c in chords.values())
            for i in range(size):          # 同一声部里的和弦，从高到低拆成几条线
                which = f" {staff}-{voice}" + (f"-{i + 1}" if size > 1 else "") if len(voices) > 1 or size > 1 else ""
                split += 1
                notes = _pick_line(chords, i)
                _solos(notes, dyn.get((staff, "crew"), []), [at for at, _ in starts] + [clock])
                lines.append(Line(name + (f" {split}" if which else ""), notes,
                                  _loudness(dyn.get(staff, []), wedges.get(staff, [])), part=(part["id"], staff), key=part["id"] + which, also=part["also"],
                                  away=_gone((staff, voice), printed)))
        _share_lyrics(lines[before:], [at for at, _ in starts])

    played = "、".join(line.name for line in lines if line.tool)
    if played:
        warnings.append(Text("乐器用 MuseScore 自带的声音弹：{names}" if band() else "乐器不唱，用钢琴的声音弹：{names}。要唱就写上歌词", names=played))
    if guess.on:
        guess.fill([line for line in lines if not line.piano], [at for at, _ in bars], root)
    _fill_missing_lyrics([line for line in lines if not line.piano], warnings)
    marks = _tempo_marks(sorted(((at, what) for at, what in tempos if isinstance(what, float)), key=lambda x: not isinstance(x[1], Rough)))
    marks = _bend(marks, sorted({at: what for at, what in sorted(((at, what) for at, what in tempos if isinstance(what, Bend)), key=lambda x: x[1].kind != "end")}.items()), [at for at, _ in bars],
                  max((at + length for at, length, _ in meters), default=0))
    marks = _hold(marks, [(at, at + what.length) for at, what in tempos if isinstance(what, Hold) and what.length])
    straight = marks
    marks = _swing(marks, [(at, what) for at, what in tempos if isinstance(what, Swing)], meters, [at for found in times.values() for at in found])
    to_sec = _tempo_map(marks)
    for line in lines:
        if line.piano:                       # 没写踏板：先不踩，用户打开时按和声换踏板
            line.own, line.auto = line.pedal, _guess_pedal(line.notes, [at for at, _ in bars])
            line.pedalled, line.guessed = bool(line.own), not line.own
        if line.piano:
            line.grid = [(to_sec(at), at, length) for at, length, _ in meters]
        else:
            for n, after in zip(line.notes, line.notes[1:] + [None]):
                if n.staccato and (after is None or after.lyric or after.start > n.end + 1e-6):      # 一字多音的中间不断开
                    n.end = n.start + (n.end - n.start) * .55
            line.notes = [piece for n in line.notes for piece in _split_hanzi(n)]
        for n in line.notes:
            n.start, n.end = to_sec(n.start), to_sec(n.end)
        line.solos = _runs(line.notes)
        line.loudness = [(to_sec(t), v) for t, v in line.loudness]
        line.written = list(line.loudness)
        line.own, line.auto = ([(to_sec(a), to_sec(b)) for a, b in spans] for spans in (line.own, line.auto))
        line.use_auto(False)
        line.away = [(to_sec(a), to_sec(b)) for a, b in line.away]
    return Score(lines, warnings, [(to_sec(t), number) for t, number in bars],
                 {name: [to_sec(t) for t in starts] for name, starts in times.items()}, marks, meters, hides, straight, [index for index, _ in order])


def _rests(measure, divisions):
    """看得见的休止符：{声音: [(开始, 结束)]}，从小节开头数起，单位是拍。"""
    now, found = 0.0, {}
    for el in measure:
        if el.tag not in ("note", "backup", "forward") or el.find("chord") is not None or el.find("grace") is not None:
            continue
        length = float(el.findtext("duration") or 0) / divisions
        if el.tag == "note" and el.find("rest") is not None and el.get("print-object") != "no" and not el.get("away"):
            found.setdefault(voice_key(el), []).append((now, now + length))
        now += -length if el.tag == "backup" else length
    return found


def _gone(key, printed):
    """这个声音在哪几段时间没有印在谱上：写明了没印，或者同一行谱上只有别的声音（两部合成了一部）。"""
    found = []
    for start, end, shown, hidden in printed:
        if key in shown or key not in hidden and not any(staff == key[0] for staff, _ in shown):
            continue
        if found and abs(found[-1][1] - start) < 1e-6:
            found[-1] = found[-1][0], end
        else:
            found.append((start, end))
    return found


def _tool(name, program):
    """没有歌词的声部是钢琴（0）、别的乐器（MIDI 音色，从 0 数起）还是人声（None）。

    音色 1 到 8 是各种钢琴，53 到 55 是人声。很多软件不管什么声部都写 1，这时候听名字的。
    """
    number = int(program) - 1 if program.isdigit() else -1
    other = 8 <= number < 128 and number not in (52, 53, 54)
    if PIANO.search(name):
        return 0
    if VOICE.search(name) and not TOOL.search(name) and number not in range(32, 40):
        return None
    if TOOL.search(name) or other:
        return number if other else next((sound for rule, sound in SOUNDS if re.search(rule, name, re.I)), TOOL_SOUND)
    return 0 if 0 <= number < 8 else None


def _time_sign(time):
    """拍号 (几, 几分音符)。没有或者写法特别的是 None。"""
    try:
        return int(time.findtext("beats")), int(time.findtext("beat-type"))
    except (AttributeError, TypeError, ValueError):
        return None


def _expected(line, note):
    """按谱子上的强弱记号，这个音本来的力度。"""
    return velocity(level_at(line.written or line.loudness, note.start), note.accent)


def level_at(points, at):
    i = bisect_right(points, at, key=lambda p: p[0])
    if not 0 < i < len(points):
        return points[min(max(i - 1, 0), len(points) - 1)][1]
    (a, u), (b, v) = points[i - 1:i + 1]
    return u + (v - u) * (at - a) / max(b - a, 1e-9)


def velocity(level, accent=False):
    """音量曲线上的值（p 是 0.55，f 是 1.0）换算成按键力度 1 到 127。"""
    return min(max(round(30 + (level - .3) * 95 + 12 * accent), 1), 127)


def _read_piano(name, voices, dyn, wedges, pedal, end):
    """两行谱合成一条线。强弱记号常常只写在两行中间，所以两只手共用。"""
    notes = []
    for (staff, _), chords in voices.items():
        held = {}                            # 每个键上一次弹下的音，用来接连音线
        for start, chord in _struck(sorted(chords.items())):
            for n in chord:
                last = held.get(n["midi"])
                if n["tie"] and last and abs(last.end - start) < 1e-6:
                    last.end = n["end"]
                    continue
                stop = start + (n["end"] - start) * (.5 if n["staccato"] else 1)
                held[n["midi"]] = Note(start, stop, n["midi"], accent=n["accent"], strength=n["strength"], ref=n["id"], hand=staff, staccato=n["staccato"])
                notes.append(held[n["midi"]])
    down, spans = None, []
    for t, kind in pedal:
        # MuseScore 有时漏写松开，直接又踩下：前一次就到这里为止
        if kind in ("start", "stop", "change", "resume") and down is not None:
            spans.append((down, t))
            down = None
        if kind in ("start", "change", "resume"):    # MuseScore 有时把踩下写成 resume
            down = t
    if down is not None:
        spans.append((down, end))
    merge = lambda table: sorted({x for marks in table.values() for x in marks})
    return Line(name, sorted(notes, key=lambda n: (n.start, n.midi)), _loudness(merge({k: v for k, v in dyn.items() if isinstance(k, str)}), merge(wedges)), True, spans)


def _struck(chords):
    """琶音从下到上（或者从上到下）一个一个弹；震音反复弹，两个音之间的震音轮流弹。"""
    waiting = None                           # 两个音之间的震音，等第二个音
    for start, chord in chords:
        kind, unit = chord[0]["tremolo"] or (None, None)
        if waiting and kind == "stop" and abs(max(n["end"] for n in waiting[1]) - start) < 1e-6:
            begin, first, unit = waiting
            yield from _repeat([first, chord], begin, max(n["end"] for n in chord), unit)
            waiting = None
            continue
        if waiting:
            yield waiting[:2]
            waiting = None
        if kind == "start":
            waiting = start, chord, unit
        elif kind == "single":
            yield from _repeat([chord], start, max(n["end"] for n in chord), unit)
        elif chord[0]["roll"] and len(chord) > 1:
            order = sorted(chord, key=lambda n: n["midi"], reverse=chord[0]["roll"] == "down")
            gap = min(ROLL, (min(n["end"] for n in chord) - start) / 2 / len(chord))
            for k, n in enumerate(order):
                yield start + k * gap, [n]
        else:
            yield start, chord
    if waiting:
        yield waiting[:2]


def _repeat(chords, start, end, unit):
    """从 start 到 end，每 unit 拍弹一下，几个和弦轮流。"""
    count = max(round((end - start) / unit / len(chords)), 1) * len(chords)
    size = (end - start) / count
    for k in range(count):
        chord = chords[k % len(chords)]
        yield start + k * size, [n | {"end": start + (k + 1) * size, "tie": False, "accent": n["accent"] and not k} for n in chord]


def _guess_pedal(notes, bars):
    """谱上没写踏板时怎么踩：和“自动加踏板”用同一个办法。这时时间的单位还是拍。"""
    from . import pedal                      # 那边也要用这个文件，所以到这里才读
    exact = lambda at: Fraction(at).limit_denominator(960)
    timed = [(exact(n.start), exact(n.end)) for n in notes]
    return [(float(a), float(b)) for a, b in pedal.plan(
        sorted(((a, b, n.midi, False, n.staccato, a, b) for n, (a, b) in zip(notes, timed)), key=lambda x: (x[0], x[2])), [exact(at) for at in sorted(bars)]) if b > a]


SHORT = .125                                 # 颤音、波音里的一个音有几拍
DRUMS = 128                                  # 打击乐没有自己的音色号，接在 127 后面
TOOL_SOUND = 48                              # 不知道是什么音色的乐器，当作弦乐
SOUNDS = (("keyboard|键盘", 0), ("bass guitar|electric bass|贝斯", 33), ("guitar|ukulele|banjo|mandolin|lute|吉他|琵琶|古筝", 24), ("organ|continuo|风琴", 19), ("harp|竖琴", 46),
          ("piccolo|flute|recorder|笛|箫", 73), ("oboe|双簧", 68), ("bassoon", 70), ("clarinet|单簧", 71), ("sax|萨克斯", 65), ("trumpet|小号", 56),
          ("trombone|长号", 57), ("tuba", 58), ("horn|圆号", 60), ("timpani|定音鼓", 47), ("violin|小提", 40), ("viola|中提", 41), ("cello|大提", 42),
          ("bass|低音提", 43), ("vibraphone|marimba|xylophone|glockenspiel|celesta", 11), ("accordion", 21))      # 没写音色的，看名字
ROLL = .08                                   # 琶音里一个音比前一个晚几拍
STACCATO, ACCENT = {"staccato", "staccatissimo", "spiccato"}, {"accent", "strong-accent"}


SPOKEN = {"x", "cross", "circle-x"}           # 念白的符头


MORE = r"(?:^|\b(?:e|and|et|&) )(?:(?:poco|molto|un|a|e|sempre|piu|più) )*"
BENDS = [("back", re.compile(r"^(a tempo|tempo primo|tempo i\b|tempo 1|原速|回原速)|\ba tempo$", re.I)),
         ("slower", re.compile(MORE + r"(rit\b|ritard|riten|rall|allarg|slargando|slowing)|^(渐慢|漸慢)", re.I)),
         ("faster", re.compile(MORE + r"(accel|string\.|stringendo|affrett)|^(渐快|漸快)", re.I))]
SWELLS = [("crescendo", re.compile(MORE + r"cresc|^(渐强|漸強)", re.I)), ("diminuendo", re.compile(MORE + r"(dim\b|dimin|decresc|morendo)|^(渐弱|漸弱)", re.I))]


@dataclass(frozen=True)
class Bend:
    """谱上写的字：rit.、accel.、a tempo。和速度记号记在一起。end 是后面虚线的结尾。"""
    kind: str
    much: float = 1.0                        # molto 多一些，poco 少一些


BEATS = {"whole": 4, "half": 2, "quarter": 1, "eighth": .5, "16th": .25}
TEMPO_WORDS = dict(grave=44.0, largo=50.0, larghetto=60.0, lento=54.0, adagio=66.0, andante=80.0, andantino=88.0, moderato=104.0, allegretto=112.0,
                   allegro=126.0, vivace=152.0, presto=176.0, prestissimo=200.0)


class Rough(float):
    """从 Andante 这样的字猜的速度。同一处还写着数字的话，听数字的。"""


def words_of(direction):
    return " ".join("".join(w.text or "" for w in direction.findall("direction-type/words")).split())


def tempo_of(direction):
    """这个记号写的速度，每分钟多少个四分音符。没有播放用的数字，就看“♩ = 72”，再看 Andante 这样的字。"""
    for sound in [direction] if direction.tag == "sound" else direction.findall("sound"):
        if sound.get("tempo"):
            return float(sound.get("tempo"))
    for mark in direction.findall("direction-type/metronome"):
        number = re.search(r"\d+(\.\d+)?", mark.findtext("per-minute") or "")
        beat = BEATS.get(mark.findtext("beat-unit"))
        if number and beat and float(number[0]) > 0:
            return float(number[0]) * beat * (2 - .5 ** len(mark.findall("beat-unit-dot")))
    word = re.match(r"[a-zA-Z]+", words_of(direction))
    return Rough(TEMPO_WORDS[word[0].lower()]) if word and word[0].lower() in TEMPO_WORDS else None


def bend_of(direction):
    """这个记号写的是 rit.、accel. 或者 a tempo 吗？自己带着速度的，照它的速度，不算。"""
    words = words_of(direction)
    if not words or tempo_of(direction):
        return None
    kind = next((kind for kind, rule in BENDS if rule.search(words)), None)
    much = 1.6 if "molto" in words.lower() else .5 if words.lower().startswith(("poco ", "un poco ")) else 1.0
    return kind and Bend(kind, much)


@dataclass(frozen=True)
class Swing:
    """从这里起八分音符一长一短：first 是一拍里前一个占几成。写着 straight 就是 .5，回到平均的。"""
    first: float


def swing_of(direction):
    """这个记号写的是 Swing、Light swing、摇摆或者 Straight 吗？"""
    exact = direction.find("sound/swing")
    if exact is not None:
        first, second = (float(exact.findtext(x) or 0) for x in ("first", "second"))
        return Swing(first / (first + second) if exact.find("straight") is None and first and second else .5)
    words = words_of(direction).lower()
    if re.search(r"\bstraight|\b(no|not|without) swing|^(平直|不摇摆|不搖擺)", words):
        return Swing(.5)
    if re.search(r"\bswing|\bshuffle\b|^(轻|輕)?(摇摆|搖擺)", words):
        return Swing(.6 if re.search(r"light|轻|輕", words) else 2 / 3)
    return None


@dataclass(frozen=True)
class Hold:
    """延长记号：这么多拍要拉长。和速度记号记在一起。"""
    length: float


def _tremolo(note):
    """震音：(single、start 或 stop, 每一下几拍)。符干上的横线和音符自己的符尾加在一起算。"""
    sign = note.find("notations/ornaments/tremolo")
    if sign is None or sign.get("type", "single") not in ("single", "start", "stop"):
        return None
    tails = {"eighth": 1, "16th": 2, "32nd": 3}.get(note.findtext("type"), 0)
    lines = int(sign.text) if (sign.text or "").strip().isdigit() else 3
    return (sign.get("type", "single"), .5 ** min(lines + tails, 4)) if lines + tails else None


def _neighbour(pitch, step, fifths):
    """这个音在调里的上邻音（1）或下邻音（-1）差几个半音。"""
    scale, name = "CDEFGAB", pitch.findtext("step")
    i = scale.index(name) + step
    other = scale[i % 7]
    sharp = "FCGDAEB".index(other) < fifths
    flat = "BEADGCF".index(other) < -fifths
    return STEP[other] + sharp - flat + 12 * (i // 7) - STEP[name] - round(float(pitch.findtext("alter") or 0))


def _ornament(signs, length):
    """颤音、波音、回音怎么唱：[(从第几拍, 往上还是往下)]，0 是本音。"""
    size = min(SHORT, length / 4)
    if "trill-mark" in signs:
        count = max(int(length / size) // 2 * 2 - 1, 3)              # 从本音开始，也停在本音
        return [(k * length / count, k % 2) for k in range(count)]
    if "inverted-mordent" in signs:
        return [(0, 0), (size, 1), (2 * size, 0)]
    if "mordent" in signs:
        return [(0, 0), (size, -1), (2 * size, 0)]
    if "turn" in signs:
        return [(0, 1), (size, 0), (2 * size, -1), (3 * size, 0)]
    return [(0, 0)]


def _grace_length(graces, length):
    """倚音占主音多少拍。一个不带斜线的是长倚音，占一半；别的都是一带而过。"""
    if len(graces) == 1 and not graces[0][0]["short"]:
        return length / 2
    return min(.15, length / 2 / len(graces))


def _midi(pitch):
    return 12 * (int(pitch.findtext("octave")) + 1) + STEP[pitch.findtext("step")] + round(float(pitch.findtext("alter") or 0))


def voice_key(note):
    return note.findtext("staff") or "1", note.findtext("voice") or "1"


def _strength(note):
    """这个音单独的力度。MusicXML 里写的是百分比，100 等于力度 90。"""
    return float(note.get("dynamics")) * .9 if note.get("dynamics") else None


def _lengths(parts, known):
    """每个小节几拍。各声部写的拍数不一样时按最长的算：小节线是大家一起过的，一个声部写错了，后面也不会错开。"""
    whole = []
    for measures in parts:
        divisions = 1
        for i, m in enumerate(measures):
            divisions = int(m.findtext("attributes/divisions") or divisions)
            seen = {} if known is None else known[id(m)]
            if ("length", divisions) not in seen:
                now = longest = 0.0
                for el in m:
                    if el.tag in ("backup", "forward") or el.tag == "note" and el.find("chord") is None and el.find("grace") is None:
                        now += float(el.findtext("duration") or 0) / divisions * (-1 if el.tag == "backup" else 1)
                        longest = max(longest, now)
                seen["length", divisions] = longest
            if i == len(whole):
                whole.append(0.0)
            whole[i] = max(whole[i], seen["length", divisions])
    return whole


def _read_again(measure, known, divisions, fifths, shift, begin, verse, voices, dyn, wedges, pedal, tempos, times):
    """读一个小节，记到后面这几样里。读过的就用上次的，只挪一下时间。"""
    seen, how = {} if known is None else known[id(measure)], (divisions, fifths, shift, verse)
    if how not in seen:
        fresh = {}, {}, {}, [], [], {}
        _read_measure(measure, divisions, fifths, shift, 0.0, verse, *fresh)
        seen[how] = fresh
    found = seen[how]
    for key, chords in found[0].items():
        mine = voices.setdefault(key, {})
        for at, chord in chords.items():
            mine.setdefault(begin + at, []).extend([n | {"end": begin + n["end"]} for n in chord])
    for old, new in (dyn, found[1]), (wedges, found[2]):
        for staff, marks in new.items():
            old.setdefault(staff, []).extend([(begin + at, what) for at, what in marks])
    for old, new in (pedal, found[3]), (tempos, found[4]):
        old.extend([(begin + at, what) for at, what in new])
    for name, starts in found[5].items():
        times.setdefault(name, []).extend([begin + at for at in starts])


def _read_measure(measure, divisions, fifths, shift, begin, verse, voices, dyn, wedges, pedal, tempos, times):
    now = last_start = begin
    roll = tremolo = None
    signs, waiting, graces = set(), {}, []           # waiting 是还没等到主音的倚音
    for el in measure:
        if el.tag == "backup":
            now -= float(el.findtext("duration")) / divisions
        elif el.tag == "forward":
            now += float(el.findtext("duration")) / divisions
        elif el.tag in ("direction", "sound"):
            at = now + float(el.findtext("offset") or 0) / divisions
            if tempo := tempo_of(el):
                tempos.append((at, tempo))
            staff = el.findtext("staff") or "1"
            for d in el.findall("direction-type/dynamics/*"):
                if d.tag in DYNAMICS:
                    dyn.setdefault(staff, []).append((at, DYNAMICS[d.tag]))
            for w in el.findall("direction-type/wedge"):
                wedges.setdefault(staff, []).append((at, w.get("type")))
            words = words_of(el)
            if crew := crew_of(words):       # 和强弱记号记在一起，不过另放一格
                dyn.setdefault((staff, "crew"), []).append((at, crew))
            if swing := swing_of(el):
                tempos.append((at, swing))
            if bend := bend_of(el):
                tempos.append((at, bend))
            for kind, rule in SWELLS:
                if rule.search(words):
                    wedges.setdefault(staff, []).append((at, kind + " text"))
            if el.find("direction-type/dashes[@type='stop']") is not None:
                wedges.setdefault(staff, []).append((at, "text end"))
                tempos.append((at, Bend("end")))
            for p in el.findall("direction-type/pedal"):
                pedal.append((at, p.get("type")))
        elif el.tag == "note" and el.find("grace") is not None and not silent(el):
            if el.find("pitch") is not None:
                group = waiting.setdefault(voice_key(el), [])
                if el.find("chord") is None or not group:
                    group.append([])
                group[-1].append(dict(id=el.get("id"), midi=_midi(el.find("pitch")) + shift, short=el.find("grace").get("slash") == "yes",
                                      strength=_strength(el)))
        elif el.tag == "note" and silent(el):    # 提示音不唱，但占着拍子
            now += float(el.findtext("duration") or 0) / divisions if el.find("chord") is None else 0
        elif el.tag == "note":
            length = float(el.findtext("duration") or 0) / divisions
            if el.find("chord") is not None:
                start = last_start
            else:
                start, last_start, now, signs = now, now, now + length, set()
                graces = waiting.pop(voice_key(el), [])
            # 和弦的断音、重音只写在第一个音上，对整个和弦都算
            own = {x.tag for x in el.findall("notations/ornaments/*")} - {"tremolo"}
            if el.find("chord") is None:
                roll, tremolo = None, _tremolo(el)
            rolled = el.find("notations/arpeggiate")
            if rolled is not None:
                roll = rolled.get("direction") or "up"
            if el.find("notations/fermata") is not None:
                tempos.append((start, Hold(length)))
            signs |= own | {x.tag for x in el.findall("notations/articulations/*")}
            slides = any(x.get("type") == "start" for tag in ("slide", "glissando") for x in el.findall("notations/" + tag))
            if el.get("id"):
                times.setdefault(el.get("id"), []).append(start)
            pitch, drum = el.find("pitch"), el.get("drum")
            if pitch is not None or drum:
                lyric, joined, unfinished = _lyric(el, verse)
                chords = voices.setdefault(voice_key(el), {})
                add = lambda at, end, midi, **more: chords.setdefault(at, []).append(dict(
                    dict(id=el.get("id"), end=end, midi=midi, lyric=None, joined=False, unfinished=False, tie=False, breath=False,
                         staccato=False, accent=False, glide=False, spoken=False, strength=_strength(el), roll=None, tremolo=None), **more))
                words = dict(lyric=lyric, joined=joined, unfinished=unfinished)
                size = _grace_length(graces, length) if graces else 0
                main = start + size * len(graces)
                if graces and el.find("chord") is None:      # 倚音占掉主音开头的一点时间，歌词从倚音唱起
                    for k, chord in enumerate(graces):
                        for g in chord:
                            add(start + k * size, start + (k + 1) * size, g["midi"], id=g["id"], strength=g["strength"], **words)
                            if g["id"]:
                                times.setdefault(g["id"], []).append(start + k * size)
                        words = dict(lyric=None, joined=False, unfinished=False)
                key = _midi(pitch) + shift if pitch is not None else int(drum)
                pieces = _ornament(signs, start + length - main) if pitch is not None else [(0, 0)]
                for k, (at, step) in enumerate(pieces):
                    last = k + 1 == len(pieces)
                    # 和弦里只有带记号的那个音在动，别的音一直按着
                    moved = _neighbour(pitch, step, fifths) if step and own else 0
                    add(main + at, start + length if last else main + pieces[k + 1][0], key + moved,
                    spoken=(el.findtext("notehead") or "") in SPOKEN,
                        tie=not own if k else not graces and any(t.get("type") == "stop" for t in el.findall("tie")),
                        breath=last and bool(signs & {"breath-mark", "caesura"}), staccato=len(pieces) == 1 and bool(signs & STACCATO),
                        accent=not k and bool(signs & ACCENT), glide=last and slides, tremolo=tremolo if len(pieces) == 1 and not graces else None, **words)
                    words = {}
                if roll and len(pieces) == 1 and not graces:
                    for n in chords[start]:
                        n["roll"] = roll


def _pick_line(chords, i):
    notes, unfinished = [], False
    for start, chord in sorted(chords.items()):
        chord = sorted(chord, key=lambda n: -n["midi"])
        n = chord[min(i, len(chord) - 1)]
        sung = next((c for c in chord if c["lyric"]), n)
        last = notes[-1] if notes else None
        if n["tie"] and last and last.midi == n["midi"] and abs(last.end - start) < 1e-6:
            last.end, last.breath, last.glide = n["end"], n["breath"], n["glide"]
        else:
            if last:
                last.end = min(last.end, start)
            # 打谱时常有多余的连字符，比如 more. 后面的 We're 标成了“词尾”：前一个词已经写完就不连
            notes.append(Note(start, n["end"], n["midi"], sung["lyric"], sung["joined"] and unfinished, n["breath"], glide=n["glide"], ref=n["id"],
                              push=n["strength"], stressed=n["accent"], staccato=n["staccato"], spoken=n["spoken"]))
            if sung["lyric"]:
                unfinished = sung["unfinished"]
    return notes


ALONE = re.compile(r"^\W*(\d+\.? ?)?((soprano|alto|tenor|bass|baritone|[satb])\.? ?\d?\.? )?(solo\b(?! (piano|violin|guitar|organ))|solista|(one|single) (voice|singer))|^\W*(女声|男声|女高音?|女低音?|男高音?|男低音?)?(独唱|獨唱|领唱|領唱|一个人|单人)", re.I)
TOGETHER = re.compile(r"\b(tutti|everyone|everybody|unis|unison|choir|chorus|coro|gli altri)\b|^\W*(all|soli|div|divisi)\b\W*$|full (choir|section)|齐唱|齊唱|合唱|全体|全體|所有人|一起唱", re.I)


def crew_of(words):
    """谱上写的字是不是说几个人唱：“solo”是一个人，“all”是大家一起；都不是就是 None。"""
    return "all" if TOGETHER.search(words) else "solo" if ALONE.search(words) else None


def _solos(notes, marks, bars):
    """给一个人唱的音做上记号。写着 Tutti 就到那里为止；后面没写 Tutti，就到下一次整小节的休息为止。时间的单位是拍。"""
    marks = sorted(marks)
    for k, (begin, crew) in enumerate(marks):
        if crew != "solo":
            continue
        end = marks[k + 1][0] if k + 1 < len(marks) else None
        for i, n in enumerate(notes):
            if n.start < begin - 1e-6:
                continue
            if end is not None and n.start >= end - 1e-6:
                break
            if end is None and i and notes[i - 1].start >= begin - 1e-6 and any(
                    notes[i - 1].end <= a + 1e-6 and b <= n.start + 1e-6 for a, b in zip(bars, bars[1:])):
                break
            n.solo = True


def _runs(notes):
    """一个人唱的音连成一段一段的：[(开始, 结束)]。"""
    found, going = [], False
    for n in notes:
        if n.solo and going:
            found[-1] = found[-1][0], n.end
        elif n.solo:
            found.append((n.start, n.end))
        going = n.solo
    return found


def _split_hanzi(note):
    """一个音符上写了好几个汉字时，平分这个音符。"""
    chars = HANZI.findall(note.lyric or "")
    if len(chars) < 2:
        return [note]
    step = (note.end - note.start) / len(chars)
    return [Note(note.start + k * step, note.start + (k + 1) * step, note.midi, c, False,
                 note.breath and k == len(chars) - 1, glide=note.glide and k == len(chars) - 1, ref=note.ref, push=note.push, solo=note.solo, spoken=note.spoken) for k, c in enumerate(chars)]


def _written_swells(marks, wedges):
    """写成字的 cresc. 和 dim.：到虚线的结尾、下一个强弱记号或者下一个渐强渐弱为止，最多 16 拍。"""
    found = []
    for t, kind in wedges:
        if kind.endswith(" text"):
            stop = min([s for s, _ in marks if s > t] + [s for s, other in wedges if s > t and other != "stop"] + [t + 16])
            found += [(t, kind[:-5]), (stop, "stop")]
    return found


def _loudness(marks, wedges):
    """把 p、f 和渐强渐弱变成音量曲线上的点。"""
    marks = sorted(marks)
    points = [(0.0, marks[0][1] if marks and marks[0][0] <= 0 else .85)]
    level_at = lambda t: next((v for s, v in reversed(marks) if s <= t), points[0][1])
    events = [(t, "mark", v) for t, v in marks]
    opened = None
    wedges = [(t, kind) for t, kind in wedges if not kind.startswith("text") and not kind.endswith("text")] + _written_swells(marks, wedges)
    for t, kind in sorted(wedges, key=lambda x: (x[0], x[1] != "stop")):
        if kind in ("crescendo", "diminuendo"):
            opened = (t, kind)
        elif kind == "stop" and opened:
            t0, k = opened
            target = next((v for s, v in marks if t - .01 <= s <= t + 1), None)
            if target is None:
                target = level_at(t0) * (1.3 if k == "crescendo" else .75)
            events.append((t0, "wedge", (t, target)))
            opened = None
    for t, kind, v in sorted(events, key=lambda e: (e[0], e[1])):
        if t > points[-1][0]:
            points.append((t, points[-1][1]))
        points.append((t + .05, v) if kind == "mark" else (max(v[0], t + .05), v[1]))
    return sorted(points, key=lambda p: p[0])


def _share_lyrics(lines, bars):
    """一行谱上有两个声部，歌词常常只写给一个，另一个一起唱。哪个小节里自己没有歌词，就用同一行谱上别的声部的。"""
    for line in lines:
        others = [x for x in lines if x is not line and x.part == line.part]
        words = {n.start: (n.lyric, n.joined) for x in reversed(others) for n in x.notes if n.lyric}
        if not words or not any(n.lyric for x in lines for n in x.notes):
            continue
        found, bar = {}, lambda n: bisect_right(bars, n.start + 1e-6)
        for n in line.notes:
            found.setdefault(bar(n), []).append(n)
        for notes in found.values():
            if not any(n.lyric for n in notes):
                for n in notes:
                    n.lyric, n.joined = words.get(n.start, (None, False))


def _fill_missing_lyrics(lines, warnings):
    """某个声部没写歌词时，借用同时开始的其他声部的字；借不到就唱“啊”。

    别人在这个音中间换了字，就放到下一个音上（最多晚一拍），不然词里会少一个音节。
    """
    source = {}
    for line in lines:
        for n in line.notes:
            if n.lyric:
                source.setdefault(n.start, (n.lyric, n.joined))
    starts = sorted(source)
    for line in lines:
        if not any(n.lyric for n in line.notes):
            before = -1
            for n in line.notes:
                missed = next((at for at in starts[bisect_right(starts, max(before, n.start - 1 - 1e-6)):] if at <= n.start), None)
                n.lyric, n.joined = source.get(n.start) or source.get(missed, (None, False))
                before = n.start
            borrowed = any(n.lyric for n in line.notes)
            warnings.append(Text("“{name}”没有歌词，借用了其他声部的歌词。" if borrowed
                                 else "“{name}”没有歌词，会全部唱“啊”。", name=line.name))
        if not line.notes[0].lyric:
            line.notes[0].lyric = "啊"


def _tempo_marks(tempos):
    marks = sorted(dict(tempos).items())
    if not marks or marks[0][0] > 0:
        marks.insert(0, (0.0, 90.0))
    return marks


def _bend(marks, bends, bars, end):
    """rit. 和 accel. 从写着的地方开始慢慢变，到 a tempo 或者下一个速度记号为止。

    后面什么都没写的，到下一小节末尾就回到原来的速度；离结尾只有几小节的，一直慢到结束。
    """
    near = lambda a, b: a[1].kind == b[1].kind and b[0] - a[0] < 1      # 几个声部都写着，位置差一点点的只算一次
    bends = [bend for k, bend in enumerate(bends) if not (k and near(bends[k - 1], bend))]
    out, now = list(marks), None             # now：上一个渐慢停在什么速度，后面紧接着再渐慢就从那里接着
    for k, (at, bend) in enumerate(bends):
        if bend.kind not in ("slower", "faster"):
            now = None
            continue
        home = [bpm for t, bpm in marks if t <= at + 1e-6][-1]
        written = dict([(t, bpm) for t, bpm in marks if t > at + 1e-6][:1])
        follow = bends[k + 1] if k + 1 < len(bends) else (float("inf"), None)
        later = [t for t in bars if t > at + 1e-6] + [end]
        stop = min([follow[0], *written])
        if stop > later[min(4, len(later) - 1)] + 1e-6:
            stop = end if len(later) <= 4 else later[1]
        first = now or home
        last = first * (1 - .3 * bend.much if bend.kind == "slower" else 1 + .25 * bend.much)
        last = min(max(last, home * .45), home * 1.6)        # 接连写了好几个，也不会慢到停下来
        if stop in written and (written[stop] < first) == (bend.kind == "slower") and written[stop] != first:
            last = written[stop]             # 后面自己写了慢到多少
        count = max(round((stop - at) * 2), 1)
        out = [(t, bpm) for t, bpm in out if abs(t - at) > 1e-6]
        out += [(at + (stop - at) * i / count, first + (last - first) * (i + .5) / count) for i in range(count)]
        chained = follow[0] == stop and follow[1].kind in ("slower", "faster")
        now = last if chained else None
        if not chained and stop < end - 1e-6 and stop not in written:
            out.append((stop, home))
    return sorted(out)


def _hold(marks, holds):
    """延长记号那里放慢：短的音拉长一倍，两拍以上的拉长一半。几个声部同时写着的只算一次。"""
    spans = []
    for a, b in sorted(holds):
        if spans and a < spans[-1][1] - 1e-6:
            spans[-1] = a, min(b, spans[-1][1])      # 都停下来的那一段
        else:
            spans.append((a, b))
    for a, b in spans:
        slower = 1.5 if b - a >= 2 else 2
        before = [bpm for at, bpm in marks if at <= a + 1e-6][-1]
        after = [bpm for at, bpm in marks if at <= b + 1e-6][-1]
        marks = sorted([(at, bpm / slower if a < at < b else bpm) for at, bpm in marks if abs(at - a) > 1e-6 and abs(at - b) > 1e-6]
                       + [(a, before / slower), (b, after)])
    return marks


def _swing(marks, swings, meters, starts):
    """摇摆的地方，一拍的前半慢、后半快，一拍还是那么长。几个声部、节拍器和播放线都用同一份速度，所以不会散开。

    只管四分音符一拍的拍号；一拍里有三连音、十六分音符的，照原样。starts 是谱上所有的音和休止符从哪里开始。
    """
    turns = sorted(dict(swings).items())
    if not any(x.first != .5 for _, x in turns):
        return marks
    starts, places, now, first = sorted(starts), {}, 0, .5
    for at, length, sign in meters:
        for k in range(math.floor(length + 1e-6)):
            beat = at + k
            while now < len(turns) and turns[now][0] <= beat + 1e-6:
                first, now = turns[now][1].first, now + 1
            inside = starts[bisect_right(starts, beat + 1e-3):bisect_left(starts, beat + 1 - 1e-3)]
            if first != .5 and (sign or (4, 4))[1] in (2, 4) and all(abs(x - beat - .5) < 1e-3 for x in inside):
                places[beat] = first
    edges, bpm = [at for at, _ in marks], [bpm for _, bpm in marks]
    points = sorted({*edges, *(beat + k / 2 for beat in places for k in range(3))})
    points = [t for k, t in enumerate(points) if not k or t - points[k - 1] > 1e-6]
    begins, made = sorted(places), []
    for t in points:
        now = bpm[max(bisect_right(edges, t + 1e-6) - 1, 0)]
        beat = begins[max(bisect_right(begins, t + 1e-6) - 1, 0)] if begins else t - 9
        if beat - 1e-6 <= t < beat + 1 - 1e-6:
            now *= .5 / places[beat] if t < beat + .5 - 1e-6 else .5 / (1 - places[beat])
        made.append((t, now))
    return made


def _tempo_map(marks):
    beats, secs = [marks[0][0]], [0.0]
    for (b0, bpm), (b1, _) in zip(marks, marks[1:]):
        secs.append(secs[-1] + (b1 - b0) * 60 / bpm)
        beats.append(b1)

    def to_sec(beat):
        i = max(0, bisect_right(beats, beat) - 1)
        return secs[i] + (beat - beats[i]) * 60 / marks[i][1]
    return to_sec
