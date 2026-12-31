"""把谱子排成五线谱（排版用 Verovio），并记下每个音符画在哪里。怎么画到窗口里见 drawing。

排一整份谱子要一两秒，这期间 Verovio 不让同一个程序里的别的线程动，播放就会断。所以排版放在另一个进程里。
"""
import base64
import copy
import math
import multiprocessing
import os
import queue
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from . import heading
from .document import _short, own_break, word_down
from . import courtesy, curves, hints, longrests, shared, showing, snippet
from .drawing import ROOM, read_row
from .fonts import CHINESE, OWN, edwin, single
from .harmony import suffix
from .marks import timed
from .score import bend_of, tempo_of
from .spacing import TOP
from .turns import hurry

LINK = "{http://www.w3.org/1999/xlink}href"
SVG = "{http://www.w3.org/2000/svg}"
MARKS = {"dynam": "dynamics", "hairpin": "wedge", "pedal": "pedal", "octave": "octave", "reh": "rehearsal"}


LOUD = {"E520": "p", "E521": "m", "E522": "f", "E523": "r", "E524": "s", "E525": "z", "E52A": "ppp", "E52B": "pp", "E52C": "mp", "E52D": "mf", "E52F": "ff",
        "E530": "fff", "E534": "fp", "E535": "fz", "E536": "sf", "E539": "sfz"}         # 乐谱字体里的强弱记号是哪几个字母
GAP = .18                                    # 五线谱两条线的距离，是大小的几倍
SCALE = 38                                   # Verovio 的大小；看着多大由界面另外放大
PEDAL_GAP = 136                              # 前后两条踏板线之间至少隔多少（SVG 里的单位）
NOTE = 470                                   # 速度记号里的小音符多大；后面的字是 405
HANGING = 62                                 # 五线谱下面还有力度记号之类的时候，它们离纸边最少多远
BOTTOM = 84                                  # 一页最下面留多少空
SPACE = 180                                  # 两条线之间的距离（SVG 里的单位）
LYRIC_AIR = 70                               # 歌词和上面的符干、符头之间至少隔多少（SVG 里的单位）
ABOVE = 29.6                                 # 每行谱上面留多少地方给速度、排练号这些


@dataclass
class System:
    """一行谱：从上到下、从左到右占的地方。"""
    top: float
    bottom: float
    left: float
    right: float
    staves: list = field(default_factory=list)           # 每一条五线谱的 (上边, 下边)
    measures: list = field(default_factory=list)         # 每一小节的 (左边, 右边)
    hems: list = field(default_factory=list)             # 每一条五线谱下面的歌词，最低的一行在多高；没有歌词就是五线谱的下边
    rows: list = field(default_factory=list)             # 每一条五线谱是排的谱子里的第几条；空着没画的不在里面
    which: list | None = None                            # 有的谱表空着没印时，印出来的是第几条


@dataclass
class Page:
    """一页纸上各种东西的位置。"""
    width: float
    height: float
    spots: dict = field(default_factory=dict)            # 编号 -> (x, y, 第几行谱)
    hollow: set = field(default_factory=set)             # 二分音符和全音符：符头是空心的
    words: dict = field(default_factory=dict)            # 编号 -> 歌词的 (x, y)
    marks: list = field(default_factory=list)            # 强弱、渐强渐弱和踏板：[(种类, 第几行谱, 这一行的第几小节（歌词延长线是哪个音，强弱是哪几个字母，左边的声部名字是什么字）, 左, 上, 右, 下)]
    curves: list = field(default_factory=list)           # 延音线和连音线：[((tie 或 slur, 开头的音, 结尾的音, 哪一段), 第几行谱, 左 x, y, 中间 x, y, 右 x, y)]
    downs: dict = field(default_factory=dict)            # 编号 -> 它的歌词往下挪了多少（SVG 里的单位），从上一行接过来的延长线记在 None 里
    systems: list = field(default_factory=list)
    bars: list = field(default_factory=list)             # 每一行有哪些小节，由界面填
    top: float = 0                                       # 在整份谱子里从哪里开始
    left: float = 0                                      # 横着摆的时候，纸的左边在哪里。上面所有的 x 都已经加上它了
    scale: float = 1                                     # 现在放大了多少
    big: float = 1                                       # 谱子自动印小了的时候，标题、页边距要放大几倍才和平常一样大，见 _fitted

    def resize(self, scale):
        """连同里面所有位置一起放大或缩小到 scale 倍。"""
        f, self.scale = scale / self.scale, scale
        by = lambda values: tuple(v * f for v in values)
        self.width, self.height, self.top, self.left = by((self.width, self.height, self.top, self.left))
        self.spots = {n: (x * f, y * f, row) for n, (x, y, row) in self.spots.items()}
        self.words = {n: by(spot) for n, spot in self.words.items()}
        self.marks = [(*m[:3], *by(m[3:])) for m in self.marks]
        self.curves = [(*c[:2], *by(c[2:])) for c in self.curves]
        for s in self.systems:
            s.top, s.bottom, s.left, s.right = by((s.top, s.bottom, s.left, s.right))
            s.staves, s.measures, s.hems = [by(x) for x in s.staves], [by(x) for x in s.measures], list(by(s.hems))
        return self

    def slide(self, left):
        """整张纸连同里面所有东西左右挪，左边到 left。"""
        d, self.left = left - self.left, left
        if d:
            self.spots = {n: (x + d, y, row) for n, (x, y, row) in self.spots.items()}
            self.words = {n: (x + d, y) for n, (x, y) in self.words.items()}
            self.marks = [(*m[:3], m[3] + d, m[4], m[5] + d, m[6]) for m in self.marks]
            self.curves = [(k, r, a + d, b, c + d, e, f + d, g) for k, r, a, b, c, e, f, g in self.curves]
            for s in self.systems:
                s.left, s.right, s.measures = s.left + d, s.right + d, [(a + d, b + d) for a, b in s.measures]
        return self

    def spread(self, last):
        """一页没排满，就把各行谱之间拉开一点。返回每一行往下移了多少。最后一页不用。"""
        end = len(self.systems) - 1
        low = max([m[6] for m in self.marks if m[1] == end] + [y for _, y, r in self.spots.values() if r == end], default=0)       # 挂在最下面的力度记号这些
        room = min(self.height - BOTTOM - self.systems[-1].bottom, self.height - HANGING - low) if self.systems else 0
        step = 0 if last or len(self.systems) < 2 else min(max(room / (len(self.systems) - 1), 0), 200)
        downs = [step * r for r in range(len(self.systems))]
        for s, down in zip(self.systems, downs):
            s.top, s.bottom, s.staves = s.top + down, s.bottom + down, [(a + down, b + down) for a, b in s.staves]
            s.hems = [y + down for y in s.hems]
        self.words = {n: (x, y + downs[self.spots[n][2]]) for n, (x, y) in self.words.items() if n in self.spots}
        self.spots = {n: (x, y + downs[r], r) for n, (x, y, r) in self.spots.items()}
        self.marks = [(k, r, m, a, b + downs[r], c, d + downs[r]) for k, r, m, a, b, c, d in self.marks]
        self.curves = [(k, r, a, b + downs[r], c, d + downs[r], e, f + downs[r]) for k, r, a, b, c, d, e, f in self.curves]
        return downs

    def floor(self, r):
        """第 r 行谱最低能到哪里，再低就碰到下一行了。"""
        return self.systems[r + 1].top - ABOVE * self.scale if r + 1 < len(self.systems) else self.height

    def replace(self, r, new):
        """第 r 行谱换成单独重排的 new（只有一行），最上面那条线对齐。返回往下移了多少。"""
        old, fresh = self.systems[r], new.systems[0]
        down = old.top - fresh.top
        self.spots = {n: s for n, s in self.spots.items() if s[2] != r} | {n: (x, y + down, r) for n, (x, y, _) in new.spots.items()}
        self.words = {n: w for n, w in self.words.items() if n in self.spots} | {n: (x, y + down) for n, (x, y) in new.words.items()}
        self.marks = [m for m in self.marks if m[1] != r] + [(m[0], r, m[2], m[3], m[4] + down, m[5], m[6] + down) for m in new.marks]
        self.curves = [c for c in self.curves if c[1] != r] + [(k, r, a, b + down, c, d + down, e, f + down) for k, _, a, b, c, d, e, f in new.curves]
        self.hollow = {n for n in self.hollow if n in self.spots} - set(new.spots) | new.hollow
        old.staves, old.hems = [(a + down, b + down) for a, b in fresh.staves], [y + down for y in fresh.hems]
        old.bottom, old.measures, old.rows = fresh.bottom + down, fresh.measures, fresh.rows
        return down


WIDE = re.compile("[\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff01-\uff60]")          # 汉字、假名、谚文


def words_down(root):
    """用户挪过的歌词：音的编号 -> 往下挪了几格。"""
    return {note.get("id"): down for note in root.iter("note") for lyric in note.findall("lyric")[:1] if (down := word_down(lyric))}


def tidy(root):
    """去掉原来的分页和坐标，只留下用户自己加的换行；改正 Verovio 不认识的写法。"""
    for credit in root.findall("credit"):    # 谱头由界面自己写
        root.remove(credit)
    marked = set()
    for part in root.findall("part"):        # 有的谱子同一个速度写了好几遍，只留一个
        for i, measure in enumerate(part.findall("measure")):
            for item in [d for d in measure.findall("direction") if d.find("direction-type/metronome") is not None]:
                mark = i, item.findtext("direction-type/metronome/per-minute")
                if mark in marked:
                    measure.remove(item)
                marked.add(mark)
    _even(root)
    curves.loose(root)
    _short_names(root)
    for part in root.findall("part"):
        _closing_words(part)
        _own_line(part)
        _end_lines(part)
    for measure in root.iter("measure"):
        for item in measure.findall("print"):
            if not own_break(item):
                measure.remove(item)
        for item in measure.findall("attributes"):           # 好几小节的休止不合成一个，不然点不到中间的小节，也没法写音
            for style in item.findall("measure-style"):
                item.remove(style)
        for item in measure.iter():
            for name in ("default-x", "default-y", "relative-x", "relative-y"):
                item.attrib.pop(name, None)
            if item.tag == "pedal" and item.get("type") == "resume":
                item.set("type", "start")
            if item.tag == "direction":      # Verovio 只看号码，两只手的 8va 号码一样就会接错
                for line in item.findall("direction-type/octave-shift"):
                    line.set("number", item.findtext("staff") or "1")
            if item.tag == "harmony" and item.find("kind") is not None:      # 显示成和界面上说的一样
                item.find("kind").set("text", suffix(item))
                for degree in item.findall("degree"):
                    item.remove(degree)
            if item.tag == "lyric":
                for text in item.findall("text"):
                    text.text = WIDE.sub(lambda found: found[0] + ROOM, text.text or "")
    return root


def _short_names(root):
    """第二行起左边写声部的简称（S. A. T. B. Pno.）。谱子里没写简称的，照名字来。只有一个声部就不用写。"""
    parts = root.findall("part-list/score-part")
    for about in parts:
        written, name = about.find("part-abbreviation"), about.find("part-name")
        hidden = written is not None and written.get("print-object") == "no" or name is not None and name.get("print-object") == "no"
        if written is None:
            written = ET.Element("part-abbreviation")
            before = next((i for i, x in enumerate(about) if x.tag not in ("identification", "part-link", "part-name", "part-name-display")), len(about))
            about.insert(before, written)
        if hidden or len(parts) < 2:
            written.text = ""
        elif not (written.text or "").strip():
            written.text = _short(" ".join((about.findtext("part-name") or "").split()))


def _even(root):
    """中间换谱号的谱子，各声部的一拍要分得一样细：Verovio 只看其中一个声部的，不一样就把谱号画到别的地方去。"""
    parts = root.findall("part")
    if not any(measure.find("attributes/clef") is not None for part in parts for measure in part.findall("measure")[1:]):
        return
    sizes = {int(x.text) for x in root.iter("divisions")}
    if len(sizes) < 2:
        return
    fine = math.lcm(*sizes)
    for part in parts:
        size = 1
        for item in part.iter():
            if item.tag == "divisions":
                size, item.text = int(item.text), str(fine)
            elif item.tag in ("duration", "offset") and item.text:
                item.text = str(int(float(item.text)) * fine // size)


def _own_line(part):
    """同一行谱上两个声部都写了歌词：同时唱的词一样，就只写一遍；真的唱不同的词，第二个声部的那一句写到下面一行，不然会叠在一起。"""
    rows = {}                                # 谱 -> 声部 -> [句子]，一句是中间没有休止的 [(第几小节, 从哪里开始, 音)]，只记有歌词的
    for m, measure in enumerate(part.findall("measure")):
        now, seen = 0, set()
        for note in measure:
            size = float(note.findtext("duration") or 0)
            if note.tag == "note" and note.find("chord") is None:
                key = note.findtext("voice") or "1"
                lines = rows.setdefault(note.findtext("staff") or "1", {}).setdefault(key, [[]])
                if note.find("rest") is not None or key not in seen and now > 0:
                    lines.append([])
                seen.add(key)
                if note.find("lyric") is not None:
                    lines[-1].append((m, now, note))
            if note.tag in ("backup", "forward") or note.tag == "note" and note.find("chord") is None:
                now += size * (-1 if note.tag == "backup" else 1)
    number = lambda lyric: int(lyric.get("number")) if (lyric.get("number") or "").isdigit() else 1
    for voices in rows.values():
        voices = [lines for _, lines in sorted(voices.items(), key=lambda x: (len(x[0]), x[0])) if any(lines)]
        if len(voices) < 2:
            continue
        top, down = {}, 0                    # top：第几小节 -> {(从哪里开始, 第几段): 写在上面一行的字}
        for lines in voices:
            deep = max(number(lyric) for line in lines for *_, note in line for lyric in note.findall("lyric"))
            low, upper, tips = False, [], []
            for line in lines:
                said = {}
                for m, at, note in line:
                    for lyric in note.findall("lyric"):
                        said.setdefault(m, {})[at, number(lyric)] = "".join(x.text or "" for x in lyric.findall("text"))
                if any(_clash(top.get(m, {}), words) for m, words in said.items()):
                    low = True
                    for *_, note in line:
                        for lyric in note.findall("lyric"):
                            lyric.set("number", str(number(lyric) + down))
                    continue
                for m, at, note in line:
                    for lyric in note.findall("lyric"):
                        words, above = said[m][at, number(lyric)], top.get(m, {}).get((at, number(lyric)))
                        if above is None:
                            upper.append((m, (at, number(lyric)), words))
                        elif _plain_word(above) == _plain_word(words):
                            note.remove(lyric)
                        else:
                            tips.append(lyric)               # 词一样，下面的读音或唱名不一样：都写到最下面去
            for m, key, words in upper:
                top.setdefault(m, {})[key] = words
            for lyric in tips:
                lyric.set("number", str(number(lyric) + down))
            if low or tips or not down:
                down += deep


def _plain_word(words):
    """比较两个声部唱的是不是一样，不管标点和大小写。"""
    return re.sub(r"[^\w']|_", "", words).lower() or words.strip()


def _clash(above, words):
    """一小节里，两个声部的词能不能写在一行：above 是上面一行已经有的，都是 {(从哪里开始, 第几段): 字}。"""
    tip = lambda text: text.startswith(hints.SIGN) and not text.startswith(hints.SIGN * 2)
    above, words = ({key: text for key, text in x.items() if text and not tip(text)} for x in (above, words))
    if not above or not words:
        return False
    both = [key for key in words if key in above]
    if both:
        return any(_plain_word(above[key]) != _plain_word(words[key]) for key in both)
    a, b = [at for at, _ in above], [at for at, _ in words]
    return min(a) <= max(b) and min(b) <= max(a)             # 一个唱完另一个才唱的，写在一行里也不会碰到


def _end_lines(part):
    """歌词延长线到休止符为止。后面的音没写歌词的话，Verovio 会一直画下去，画好几页。"""
    lines = {}                               # (谱, 声部) -> (写着延长线的歌词, 它唱到的最后一个音)
    for note in part.iter("note"):
        key = note.findtext("staff") or "1", note.findtext("voice") or "1"
        if note.find("rest") is not None:
            for word, first, last in lines.pop(key, ()):
                if last is first:            # 就这一个音，后面没有要唱的了
                    word.remove(word.find("extend"))
                elif last.find("lyric") is None:
                    ET.SubElement(ET.SubElement(last, "lyric", number=word.get("number") or "1"), "extend", type="stop")
        elif note.find("chord") is None and note.find("grace") is None:
            words = note.findall("lyric")
            if words:
                lines[key] = [(word, note, note) for word in words if word.find("extend") is not None and word.find("extend").get("type") != "stop"]
            else:
                lines[key] = [(word, first, note) for word, first, _ in lines.get(key, ())]


def _closing_words(part):
    """写在小节末尾的字（Fine、D.C. 这些），往前挪到最后一拍上。不然 Verovio 把它画到小节线外面，还多出一截空的五线谱。"""
    beat = 1
    for measure in part.findall("measure"):
        beat = int(measure.findtext("attributes/divisions") or beat)
        for item in reversed(measure):
            if item.tag in ("note", "backup", "forward"):
                break
            if item.tag == "direction" and item.find("direction-type/words") is not None and item.find("offset") is None:
                offset = ET.Element("offset")
                offset.text = str(-beat)
                kinds = item.findall("direction-type")
                item.insert(list(item).index(kinds[-1]) + 1, offset)


def _room(top, margin):
    """要让第一条线在 top 那里（上面留的是 margin），得放几行占位置的字、下面再空多少。一行占 14.256，空的地方一格 3.426，最多 24 格。"""
    start = 45.24 + margin * SCALE / 100
    count = min(max(math.ceil((top - start - 82) / 14.256), 0) + 1, 24)
    return count, min(max((top - start - 14.256 * (count - 1)) / 3.426, 0), 24)


def _make_room(text, count):
    """给谱头留位置。Verovio 只能用字把第一页往下推，所以放几个占位置的字，画的时候再去掉。"""
    room = "".join(f'<credit page="1"><credit-words default-x="600" default-y="{1500 - 80 * k}" justify="center" valign="top">x</credit-words></credit>' for k in reversed(range(count)))
    return text.replace("<part-list", room + "<part-list", 1)


def _open_lines(measures):
    """这些小节里开始了、还没结束的渐强线和踏板线。"""
    opened = {}
    for measure in measures:
        for direction in measure.findall("direction"):
            for item in direction.findall("direction-type/*"):
                if item.tag in ("wedge", "pedal", "octave-shift"):
                    key = item.tag, direction.findtext("staff"), item.get("number")
                    opened.pop(key, None)
                    if item.get("type") not in ("stop", "discontinue", "continue"):
                        line = ET.Element("direction", direction.attrib)
                        ET.SubElement(line, "direction-type").append(copy.deepcopy(item))
                        if key[1]:
                            ET.SubElement(line, "staff").text = key[1]
                        opened[key] = line
    return [copy.deepcopy(line) for line in opened.values()]


def _part_pedals(svg):
    """前后两条踏板线在同一个地方一收一放时，把前一条缩短一点，中间看得出断开。"""
    shape = re.compile(r'points="(\d+),(\d+) (\d+),(\d+) (\d+),(\d+) (\d+),(\d+) "')
    begins = {(int(m[1]), int(m[4])) for m in shape.finditer(svg)}

    def cut(m):
        x0, top, _, y, x1, *_ = map(int, m.groups())
        near = [x for x, level in begins if level == y and x0 < x - PEDAL_GAP and x - PEDAL_GAP < x1 < x + 200]
        x1 = min(near, default=x1 + PEDAL_GAP) - PEDAL_GAP
        return f'points="{x0},{top} {x0},{y} {x1},{y} {x1},{top} "'
    return re.sub(r'(<g [^>]*class="pedal.*?</g>)', lambda g: shape.sub(cut, g[0]), svg, flags=re.S)


def excerpt(root, first, last, before=None, pad=1):
    """只留下第 first 到 last 小节，单独排成一行，和整份谱子里的那一行一模一样。改完一个音，先只排这一行，快得多。

    前面多留一小节、排在上一行，这样从上一行连过来的延音线也在；后面也多留一小节、排在下一行，这一行的宽窄才和原来一样。
    给了 before 就把从 before 开始的上一行也完整留下。pad 是 0 就不要前面多的那一小节。
    """
    breaks = [first] if before is None else [before, first]
    begin = max(breaks[0] - pad, 0)
    for part in root.findall("part"):
        measures, given = part.findall("measure"), {}
        lines = _open_lines(measures[:begin])
        for measure in measures[:begin]:
            for attributes in measure.findall("attributes"):
                for item in attributes:
                    given[item.tag, item.get("number")] = item
        for i, measure in enumerate(measures):
            if not begin <= i <= last + 1:
                part.remove(measure)
        if given and begin < len(measures):
            own = {(x.tag, x.get("number")) for a in measures[begin].findall("attributes") for x in a}
            attributes = ET.Element("attributes")
            for tag in ("divisions", "key", "time", "staves", "clef", "transpose"):
                for (kind, number), item in given.items():
                    if kind == tag and (kind, number) not in own:
                        if tag == "time":    # 拍号只在变化的地方写
                            item = copy.deepcopy(item)
                            item.set("print-object", "no")
                        attributes.append(item)
            measures[begin].insert(0, attributes)
        for line in lines if begin < len(measures) else ():        # 从更前面连过来的渐强线和踏板线
            measures[begin].insert(1, line)
        for measure in measures:             # 从哪里换行，下面重新写
            for item in measure.findall("print"):
                measure.remove(item)
        for at in breaks:
            if begin < at < len(measures):
                measures[at].insert(0, ET.Element("print", {"new-system": "yes"}))
        if last + 1 < len(measures):         # 最后一行本来就不用排满
            measures[last + 1].insert(0, ET.Element("print", {"new-system": "yes"}))
            for line in _open_lines(measures[:last + 2]):    # 还没画完的线，在后面那一小节里结束
                line.find("direction-type/*").set("type", "stop")
                if line.find("direction-type/octave-shift") is not None:         # 八度线停在前一个音上：那一小节要有音，不然停在这一行里
                    note = ET.SubElement(measures[last + 1], "note")
                    ET.SubElement(note, "rest", measure="yes")
                    ET.SubElement(note, "duration").text = "1"
                    ET.SubElement(note, "voice").text = ET.SubElement(note, "staff").text = line.findtext("staff") or "1"
                measures[last + 1].append(line)
    return root


def _word_downs(system, moved, size=1):
    """一行谱里的歌词要往下挪多少（SVG 里的单位）：碰到符干、符头的，整行让开；再加上用户自己挪的。

    size 是歌词的字有多大（平常的几倍）。
    返回 ({verse 的编号: 多少}, {音的编号: 多少}, [从上一行接过来的延长线各是多少])。
    """
    lines, spanning, now, k = {}, [], None, -1               # 第几条五线谱 -> (占着地方的东西, 歌词)
    numbers = lambda text: [float(x) for x in re.findall(r"-?[\d.]+", text or "")]
    loud, owner, together, tops = [], None, set(), {}                  # tops：每条五线谱最上面一条线在哪里
    for g in system.iter(SVG + "g"):
        kind = (g.get("class") or "").split()
        kind = kind[0] if kind else ""
        if kind == "measure":
            k = -1
        elif kind == "staff":
            k += 1
            now = lines.setdefault(k, ([], []))
            rules = [v[1] for x in g.findall(SVG + "path") if len(v := numbers(x.get("d"))) == 4 and v[1] == v[3]]
            if rules:
                tops[k] = min(rules)
        elif kind == "chord":                # 和弦里的歌词算在第一个音上
            notes = [n.get("id") for n in g.iter(SVG + "g") if (n.get("class") or "").split()[:1] == ["note"]]
            owner, together = notes[0] if notes else None, set(notes)
        elif kind == "note" and g.get("id") not in together:
            owner = g.get("id")
        elif kind == "stem":
            for x in g.findall(SVG + "path"):
                x0, y0, x1, y1 = (numbers(x.get("d")) + [0] * 4)[:4]
                now[0].append((x0, x1, min(y0, y1), max(y0, y1)))
        elif kind == "beam":
            for x in g.findall(SVG + "polygon"):
                v = numbers(x.get("points"))
                now[0].append((min(v[::2]), max(v[::2]), min(v[1::2]), max(v[1::2])))
        elif kind in ("notehead", "artic"):
            for use in g.iter(SVG + "use"):
                v = numbers((use.get("transform") or "").partition(")")[0])
                if len(v) == 2:
                    half = 90 if kind == "notehead" else 60
                    now[0].append((v[0], v[0] + 234, v[1] - half, v[1] + half))
        elif kind == "dynam":                # mp 这些写在小节里，不在五线谱里，后面再看它在哪条下面
            for use in g.iter(SVG + "use"):
                v = numbers((use.get("transform") or "").partition(")")[0])
                if len(v) == 2:
                    loud.append((v[0], v[0] + 260, v[1] - 180, v[1] + 70))
        elif kind == "verse":
            text = next((x for x in g.iter(SVG + "text") if x.get("y")), None)
            if text is not None:
                now[1].append((g.get("id"), owner, float(text.get("x")), float(text.get("y")), "".join(text.itertext()).strip()))
        elif kind == "syl" and "spanning" in g.get("class"):
            spanning.append(next((float(x.get("y")) for x in g.findall(SVG + "rect")), 0))
    for spot in loud:
        above = [k for k, top in tops.items() if top < spot[2]]
        if above:
            lines[max(above, key=tops.get)][0].append(spot)
    verses, notes, levels = {}, {}, []
    for k, (ink, words) in lines.items():
        need, room = 0, 2 * SPACE            # 要让多少；最多能让多少，再往下就碰到下一条五线谱上的音了
        under = lines.get(k + 1, ((), ()))[0]
        for _, _, x, y, said in words:
            wide = sum(405 if WIDE.match(c) else 210 for c in said) * size
            top = y - (345 if WIDE.search(said) else 300) * size
            near = lambda ink: [spot[2:] for spot in ink if spot[0] < x + wide + 40 and spot[1] > x - 40]
            low = max((bottom for _, bottom in near(ink) if bottom < y + SPACE), default=0)
            room = min([room, tops.get(k + 1, y + 10 * SPACE) - y - 60 * size - LYRIC_AIR] + [top - y - LYRIC_AIR for top, _ in near(under)])
            need = max(need, low + LYRIC_AIR - top)
        need = round(max(min(need, room), 0))
        for verse, name, _, y, _ in words:
            verses[verse] = notes[name] = need + round(SPACE * moved.get(name, 0))
            levels.append((y, verses[verse]))
    return verses, notes, [min(levels, key=lambda x: abs(x[0] - y))[1] if levels else 0 for y in spanning]


def _shift_words(svg, verses, spanning):
    """按 _word_downs 算好的，把歌词连同后面的连字符和延长线往下挪。"""
    given = iter(spanning)
    move = lambda tag, down: f'{tag[:-1]} transform="translate(0,{down})">' if down else tag
    return re.sub(r'<g id="([^"]*)" class="verse"[^>]*>|<g class="syl [^"]*spanning"[^>]*>',
                  lambda m: move(m[0], verses.get(m[1], 0) if m[1] else next(given, 0)), svg)


def read_svg(text, moved={}, size=1):
    """从排好的一页里找出音符、歌词和每行谱的位置。moved 是用户挪过的歌词，见 words_down。"""
    root, lines = ET.fromstring(text), curves.find(text)
    width, height = (int(float(root.get(k).removesuffix("px"))) for k in ("width", "height"))
    page, inner = Page(width, height), next(e for e in root.iter(SVG + "svg") if e.get("viewBox"))
    scale = width / float(inner.get("viewBox").split()[2])
    margin = next((g for g in inner.iter(SVG + "g") if g.get("class") == "page-margin"), None)
    dx, dy = map(float, re.findall(r"-?[\d.]+", margin.get("transform", "translate(0,0)"))[:2]) if margin is not None else (0, 0)
    at = lambda x, y: ((float(x) + dx) * scale, (float(y) + dy) * scale)

    def first_glyph(g):
        for use in g.iter(SVG + "use"):
            found = re.search(r"translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)", use.get("transform", ""))
            if found:
                return at(*found.groups())
        return None

    for system in (g for g in root.iter(SVG + "g") if "system" in g.get("class", "").split()):
        row, (verses, notes, spanning) = len(page.systems), _word_downs(system, moved, size)
        page.downs |= verses
        page.downs.setdefault(None, []).extend(spanning)
        spanning = iter(spanning)
        xs, ys, staves, measures, sung = [], [], {}, [], []
        for g in system.iter(SVG + "g"):
            kind, name = g.get("class", "").split()[:1], g.get("id")
            if kind == ["measure"]:
                measures.append([])
            if kind == ["staff"]:
                before = len(ys)
                for line in g.findall(SVG + "path"):
                    numbers = re.findall(r"-?[\d.]+", line.get("d", ""))
                    if len(numbers) == 4 and numbers[1] == numbers[3]:
                        for x, y in (at(*numbers[:2]), at(*numbers[2:])):
                            xs.append(x), ys.append(y)
                if len(ys) > before:
                    if measures:
                        measures[-1] += xs[before:]
                    staves[round(min(ys[before:]), 1), round(max(ys[before:]), 1)] = int(g.get("data-n") or 0) - 1
            elif kind in (["note"], ["rest"], ["mRest"]):
                head = next((h for h in g.iter(SVG + "g") if h.get("class", "").split()[:1] == ["notehead"]), g)
                spot = first_glyph(head)
                if spot:
                    page.spots[name] = (*spot, row)
                    if any(code in use.get(LINK, use.get("href", "")) for use in head.iter(SVG + "use") for code in ("E0A2", "E0A3")):
                        page.hollow.add(name)
            elif kind == ["multiRest"] and name:
                bars = [(float(x.get("x")), float(x.get("y")), float(x.get("width")), float(x.get("height"))) for x in g.findall(SVG + "rect")]
                if bars:
                    page.spots[name] = (*at((min(b[0] for b in bars) + max(b[0] + b[2] for b in bars)) / 2, bars[0][1] + bars[0][3] / 2), row)
            if kind in (["tie"], ["slur"]):
                key = kind[0], (g.get("data-startid") or "")[1:], (g.get("data-endid") or "")[1:]
                for which in ("last",) if "spanning" in g.get("class") else ("whole", "first"):
                    if (*key, which) in lines:
                        a, b, c, d, e, f = lines[*key, which]
                        page.curves.append(((*key, which), row, *at(a, b), *at(c, d), *at(e, f)))
            if kind and kind[0] in MARKS:
                points = [at(*p.split(",")) for line in g.iter(SVG + "polyline") for p in line.get("points", "").split()]
                if kind == ["octave"]:
                    points += [at(*p.split()) for line in g.iter(SVG + "path") for p in re.split("[ML]", line.get("d", "")) if p.strip()]
                for use in g.iter(SVG + "use"):
                    found = re.search(r"translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)", use.get("transform", ""))
                    if found:
                        x, y = at(*found.groups())
                        points += [(x - 2, y - 11), (x + 13, y + 4)]
                for box in g.findall(SVG + "rect") if kind == ["reh"] else ():
                    x, y = float(box.get("x")), float(box.get("y"))
                    points += [at(x, y), at(x + float(box.get("width")), y + float(box.get("height")))]
                if points:
                    x, y = zip(*points)
                    glyphs = "".join(LOUD.get(use.get(LINK, use.get("href", ""))[1:5], "?") for use in g.iter(SVG + "use"))
                    page.marks.append((MARKS[kind[0]], row, glyphs if kind == ["dynam"] and "?" not in glyphs else len(measures) - 1, min(x), min(y), max(x), max(y)))
            if kind == ["harm"]:
                text = g.find(SVG + "text")
                runs = [x for x in text.iter(SVG + "tspan") if x.text and x.text.strip()] if text is not None and text.get("x") else []
                if runs:
                    size = min(float(re.sub("[^0-9.]", "", x.get("font-size") or "") or 405) for x in runs)
                    x, y = at(text.get("x"), text.get("y"))
                    page.marks.append(("chord", row, None, x, y - .8 * size * scale, x + sum(len(r.text.strip()) for r in runs) * .6 * size * scale, y + .2 * size * scale))
            if kind == ["mNum"]:
                text = g.find(SVG + "text")
                if text is not None:
                    x, y = at(text.get("x") or 0, text.get("y"))
                    size, half = 405 * scale, .3 * len("".join(text.itertext()).strip()) * 405 * scale
                    x -= half if text.get("text-anchor") == "end" else 0
                    page.marks.append(("number", row, None, x - half, y - .8 * size, x + half, y))
            if kind in (["label"], ["labelAbbr"]):       # 左边的声部名字
                text = g.find(SVG + "text")
                runs = [x for x in text.iter(SVG + "tspan") if x.text and x.text.strip()] if text is not None and text.get("x") else []
                if runs:
                    high = float(re.sub("[^0-9.]", "", runs[0].get("font-size") or "") or 405) * scale
                    x, y = at(text.get("x"), text.get("y"))
                    page.marks.append(("label", row, " ".join("".join(r.text for r in runs).split()), x - .6 * high * len(runs[0].text), y - .8 * high, x, y + .2 * high))
            if kind in (["dir"], ["tempo"]):  # 表情、速度这些字。第三项记的是字，点的时候好对上
                text = g.find(SVG + "text")
                runs = [x for x in text.iter(SVG + "tspan") if x.text and x.text.strip() and x.get("font-family") not in ("Leipzig", "Leland")] if text is not None and text.get("x") else []
                said = " ".join("".join(x.text for x in runs).split())
                if said:
                    size = float(re.sub("[^0-9.]", "", runs[0].get("font-size") or "") or 405)
                    x, y = at(text.get("x"), text.get("y"))
                    wide = sum(1 if ord(c) > 0x2E80 else .5 for c in said) * size * scale
                    if re.search(r"[^\W\d_]", said):
                        page.marks.append(("words", row, said, x, y - .8 * size * scale, x + wide, y + .2 * size * scale))
                    if kind == ["tempo"]:    # 连同 ♩=80 一共占多宽
                        wide = sum(1 if ord(c) > 0x2E80 else .6 for c in " ".join("".join(text.itertext()).split())) * size * scale
                        page.marks.append(("metronome", row, None, x, y - 1.05 * size * scale, x + wide, y + .2 * size * scale))
            if kind == ["note"]:
                words = next((x for x in g.iter(SVG + "text")), None)
                if words is not None and words.get("x") and not hints.only_hint(words):
                    page.words[name] = at(words.get("x"), float(words.get("y")) + notes.get(name, 0))
            if kind and kind[0] == "verse":
                verse = verses.get(name, 0)
                sung += [at(0, float(x.get("y")) + verse)[1] for x in g.iter(SVG + "text") if x.get("y")]
            if kind == ["syl"]:
                down = next(spanning, 0) if "spanning" in g.get("class") else verse
                last = next(reversed([n for n in page.spots]), None) if g.find(SVG + "text") is not None else None
                for line in g.findall(SVG + "rect"):
                    x, y = at(line.get("x"), float(line.get("y")) + down)
                    page.marks.append(("extend", row, last, x, y, x + float(line.get("width")) * scale, y + 1))
        # 和弦里的歌词挂在和弦上，不在音符上
        for g in (g for g in system.iter(SVG + "g") if g.get("class", "").split()[:1] == ["chord"]):
            words = next((x for x in g.iter(SVG + "text")), None)
            first = next((n.get("id") for n in g.iter(SVG + "g") if n.get("class", "").split()[:1] == ["note"]), None)
            if words is not None and words.get("x") and not hints.only_hint(words) and first:
                page.words[first] = at(words.get("x"), float(words.get("y")) + notes.get(first, 0))
        if xs:
            rows = [k for _, k in sorted(staves.items())]
            staves = sorted(staves)
            ends = [a for a, _ in staves[1:]] + [float("inf")]
            page.systems.append(System(min(ys), max(ys), min(xs), max(xs), staves, [(min(x), max(x)) for x in measures if x],
                                       [max([y for y in sung if low < y < end], default=low) for (_, low), end in zip(staves, ends)], rows))
        else:
            page.systems.append(System(0, 0, 0, 0))
    return page


class Engraver:
    """把排版的要求交给另一个进程。它只管算出各种东西在哪里、怎么画，真正画到窗口里是界面的事，所以放大缩小、翻页都不用问它。

    结果从 results() 拿：("whole", 第几次, [Page], 照多大排的)、("system", 第几次, 哪一版排版, (页, 行), Page, Drawing, 往下移多少)、
    ("row", 第几次, 哪一版排版, (页, 行), Drawing, 往下移多少) 或 ("failed", 第几次, 说明)。
    """

    def __init__(self):
        self.process, self.number = None, 0
        self.steps = {}                      # 第几次 -> 排版进程什么时候做了什么，给 speedlog 用

    def _start(self):
        self.close()
        context = multiprocessing.get_context("spawn")
        self.asked, self.done = context.Queue(), context.Queue()
        self.asked.cancel_join_thread()      # 关软件时还没送出去的要求就不要了，不然会一直等
        self.process = context.Process(target=_work, args=(self.asked, self.done), daemon=True)
        self.process.start()

    def warm_up(self):
        """软件刚打开就把进程准备好，打开谱子时不用再等它启动。"""
        if self.process is None:
            self._start()

    def wait_for(self, number, seconds=60):
        """一直等到第 number 次的结果。没有窗口的时候用。"""
        until = time.monotonic() + seconds
        while time.monotonic() < until and not self.broken:
            for result in self.results():
                if result[1] == number:
                    return result
            time.sleep(.02)
        return None

    def ask(self, xml, look):
        """排整份谱子。xml 是 Document.xml；look 是 (间距 Spacing.options, 墨色, 纸色, (中文字体, 英文字体), 一页纸的宽和高（Paper.units）)。"""
        return self._ask("whole", xml, look)

    def ask_print(self, xml, look):
        """整份谱子和每一行怎么画，一次全要。导出 PDF 时用。"""
        return self._ask("print", xml, look)

    def ask_system(self, xml, look, layout, place, first, last):
        """只重排一行：layout 是在哪一版排版上改，place 是它的 (页, 行)，first 和 last 是它的头尾小节。"""
        return self._ask("system", xml.lines(first, last), look, layout, place, first, last)

    def ask_row(self, layout, place):
        """一行谱怎么画。"""
        return self._ask("row", layout, place)

    def _ask(self, *request):
        if self.process is None or self.broken:
            self._start()
        self.number += 1
        self.asked.put((self.number, *request))
        return self.number

    def results(self):
        while self.process is not None:
            try:
                kind, number, *result = self.done.get_nowait()
            except queue.Empty:
                break
            if kind == "step":
                self.steps = {n: x for n, x in self.steps.items() if n > number - 50}
                self.steps.setdefault(number, []).append(result[0])
            else:
                yield kind, number, *result

    @property
    def broken(self):
        """排版进程意外退出了。"""
        return self.process is not None and not self.process.is_alive()

    def close(self):
        if self.process is not None:
            self.process.terminate()
        self.process = None


def _wide_boxes(svg):
    """排练记号的方框：Verovio 不知道汉字有多宽，方框太窄，这里每个字补上 0.7 个字宽。"""
    def widen(found):
        size, count = re.search(r'font-size="(\d+)px">[^<]*[^<\s]', found[0]), len(WIDE.findall(found[0]))
        if not size or not count:
            return found[0]
        more = round(.7 * int(size[1]) * count)
        return re.sub(r'(<rect [^>]*?x=")(-?\d+)("[^>]*? width=")(\d+)', lambda m: f"{m[1]}{int(m[2]) - more // 2}{m[3]}{int(m[4]) + more}", found[0], count=1)
    return re.sub(r'<g [^>]*class="reh".*?</g>', widen, svg, flags=re.S)


def _long(text):
    """一处字大概有多长：汉字一个字宽，别的六成。"""
    return sum(int(size) * (len(WIDE.findall(said)) + .58 * (len(said) - len(WIDE.findall(said)))) if int(size) < 700 else .5 * int(size)
               for size, said in re.findall(r'font-size="(\d+)px">([^<]*)', text))


def _over_tempo(svg):
    """排练记号的方框压在前面的速度记号上：Verovio 以为汉字没有多宽，两个就排在一样高的地方了。往上挪到它上面。"""
    rows = re.split(r'(?=<g [^>]*class="system")', svg)
    for r, row in enumerate(rows):
        speeds = [(int(x), int(y), int(x) + _long(rest)) for x, y, rest in re.findall(r'<g [^>]*class="tempo"[^>]*>\s*<text x="(-?\d+)" y="(-?\d+)"(.*?)</text>', row, flags=re.S)]

        def up(found):
            box = re.search(r'<rect [^>]*?x="(-?\d+)" y="(-?\d+)" height="(\d+)" width="(\d+)', found[0])
            if not box:
                return found[0]
            x, y, high, wide = map(int, box.groups())
            under = [b - 330 for a, b, c in speeds if a < x + wide and c + 40 > x and b - 330 < y + high and b + 90 > y]
            by = y + high + 50 - min(under) if under else 0
            return re.sub(r'(<(?:rect|text)\b[^>]*? y=")(-?\d+)', lambda m: f"{m[1]}{int(m[2]) - by}", found[0]) if 0 < by < y else found[0]
        if speeds:
            rows[r] = re.sub(r'<g [^>]*class="reh".*?</g>', up, row, flags=re.S)
    return "".join(rows)


def _numbered(svg):
    """一行谱开头正好有排练记号的时候，Verovio 就不写小节号了：补在方框左边。"""
    def add(found):
        measure, said, rest = found.groups()
        first = rest.split('class="measure"')[0]
        box = re.search(r'(<g [^>]*class="reh".*?<rect [^>]*?x="(-?\d+)" y="(-?\d+)" height="(\d+)".*?</g>)', first, flags=re.S)
        staff = re.search(r'class="staff"[^>]*>\s*<path d="M(-?\d+)', first)
        if 'class="mNum' in first or not box or not staff or int(box[2]) > int(staff[1]) + 700 or said in ("0", "1"):
            return found[0]
        number = (f'<g class="mNum autogenerated"><text x="{int(box[2]) - 70}" y="{int(box[3]) + int(box[4]) - 110}" text-anchor="end" font-size="0px">'
                  f'<tspan class="text"><tspan font-size="324px">{said}</tspan></tspan></text></g>')
        return measure + rest.replace(box[1], box[1] + number, 1)
    rows = re.split(r'(?=<g [^>]*class="system")', svg)
    return "".join([rows[0]] + [re.sub(r'(<g [^>]*class="measure"[^>]*data-n="(\d+)"[^>]*>)(.*)', add, row, count=1, flags=re.S) for row in rows[1:]])


def _plain_signs(found):
    """和弦里的升降号用普通的字来写：Verovio 用的那几个，乐谱字体里没有。"""
    for sign, code in {"♭": 0xEA64, "♮": 0xEA65, "♯": 0xEA66}.items():
        found = re.sub(f'<tspan [^>]*>{chr(code)}</tspan>', f'<tspan font-size="405px">{sign}</tspan>', found[1] if hasattr(found, "group") else found)
    return found


def _first_line(root):
    """第一行谱列出所有的声部；只有 SA、TB 这种几个声部另外合写的一行，空着就收起来。

    Verovio 只看一行里有没有音，所以别的声部第一小节没有音的时候，放一个看不见的音。
    """
    titles = {x.get("id"): x.findtext("part-name") or "" for x in root.iter("score-part")}
    alone = {found[0][0] for found in map(shared.parts_of, titles.values()) if len(found) == 1}
    for part in root.findall("part") if len(titles) > 1 else ():
        bar, together = part.find("measure"), shared.members(titles.get(part.get("id"), ""))
        if bar is None or any(x[0] in alone for x in together):
            continue
        for staff in range(1, max((int(x.text) for x in part.iter("staves")), default=1) + 1):
            notes = [n for n in bar.findall("note") if (n.findtext("staff") or "1") == str(staff)]
            if not notes or any(n.find("pitch") is not None for n in notes):
                continue
            note = ET.Element("note", {"print-object": "no"})        # 没有符头和符干的倚音：看不见，也不占地方
            ET.SubElement(note, "grace")
            pitch = ET.SubElement(note, "pitch")
            ET.SubElement(pitch, "step").text, ET.SubElement(pitch, "octave").text = "B", "4"
            for tag, text in (("voice", notes[0].findtext("voice") or "1"), ("stem", "none"), ("notehead", "none"), ("staff", str(staff))):
                ET.SubElement(note, tag).text = text
            bar.insert(list(bar).index(notes[0]), note)


def _wrapped(root):
    """不在任何组里的一行谱声部，外面套上看不见的组：不套的话，空着的时候 Verovio 也不肯收起来。"""
    found = root.find("part-list")
    if found is None:
        return root
    # 钢琴不套：套了组，左边的花括号就没有了
    grand = {p.get("id") for p in root.findall("part") if any(x.text.strip() != "1" for x in p.iter("staves"))}

    def wrap(first, last, number):
        start = ET.Element("part-group", number=number, type="start")
        ET.SubElement(start, "group-symbol").text = "none"
        found.insert(last + 1, ET.Element("part-group", number=number, type="stop"))
        found.insert(first, start)
    depth, runs, tops = 0, [], 0
    for i, x in enumerate(found):
        if x.tag == "part-group":
            tops += depth == 0 and x.get("type") == "start"
            depth += 1 if x.get("type") == "start" else -1
        elif depth == 0 and x.get("id") in grand:
            tops += 1
        elif depth == 0 and runs and runs[-1][1] == i - 1:
            runs[-1][1] = i
        elif depth == 0:
            runs.append([i, i])
    for first, last in reversed(runs):
        wrap(first, last, "98")
    if tops + len(runs) == 1 and not grand:  # 全在一个组里的时候，最外面这一层不算
        wrap(0, len(found) - 1, "99")
    return root


def _folded(root, pages):
    """收起来的谱表上写着和弦、“渐慢”这些大家都要看的，会跟着看不见：找出来该搬去哪里。

    pages 是排好的。返回 {第几小节: (那一行看得见的是哪几条五线谱, 搬到第几个声部)}。"""
    table = [p for p, part in enumerate(root.findall("part")) for _ in range(max((int(x.text) for x in part.iter("staves")), default=1))]
    at, found = 0, {}
    for page in pages:
        for system in page.systems:
            seen = {table[k] for k in system.rows if 0 <= k < len(table)}
            for m in range(at, at + len(system.measures)):
                if seen and len(seen) < len(set(table)):
                    found[m] = seen, min(seen)
            at += len(system.measures)
    return found


def _lend(root, places):
    """照 _folded 说的搬过去。返回搬了几个。"""
    parts, count = root.findall("part"), 0
    if not places:
        return 0
    has = lambda item: (item.tag, "".join(item.itertext()).split())
    listed = [list(timed(part)) for part in parts]
    for p, part in enumerate(parts):
        for m, beat, _, item in listed[p]:
            if m not in places or p in places[m][0] or not (item.tag == "harmony" or tempo_of(item) or bend_of(item)) or item.find("direction-type/metronome") is not None:
                continue
            to = places[m][1]
            if any((k, b) == (m, beat) and has(x) == has(item) for k, b, _, x in listed[to]):
                continue
            measure, item = parts[to].findall("measure")[m], copy.deepcopy(item)
            unit = next((int(x.text) for bar in reversed(parts[to].findall("measure")[:m + 1]) for x in bar.iter("divisions")), 1)
            for x in item.findall("offset") + item.findall("staff"):
                item.remove(x)
            staff = ET.SubElement(item, "staff")
            staff.text = "1"
            if beat:
                offset = ET.Element("offset")
                offset.text = str(round(beat * unit))
                item.insert(list(item).index(staff), offset)
            measure.insert(next((i for i, x in enumerate(measure) if x.tag == "note"), len(measure)), item)
            count += 1
    return count


def _more_words(root, options):
    """不改谱子、只画出来的字：怎么读，和唱名。"""
    if options.get("unseen"):
        showing.keep(root, options["unseen"])
    if options.get("courtesy"):
        courtesy.add(root)
    hints.put_guesses(root, options.get("guesses"))
    hints.put(root, options.get("hints"))
    hints.put(root, options.get("solfege"), alone=True)


class Sheet:
    """排版进程里记着的一页：每行谱的 SVG 和位置。"""

    def __init__(self, svg, look, moved={}, lines=({}, {})):
        self.look = look
        svg = curves.shape(svg, lines)
        # 短得只剩一个点的歌词延长线，不如不画
        svg = re.sub(r'<rect x="\d+" y="\d+" height="22" width="(\d\d?|1[0-4]\d)" />', "", svg)
        svg = _numbered(_over_tempo(_wide_boxes(_part_pedals(svg))))
        svg = re.sub(r'(<g [^>]*class="harm".*?</g>)', _plain_signs, svg, flags=re.S)
        chinese, english = look[3]
        if english:
            svg = re.sub(r'font-family="[^"]*, serif"', lambda m: f'font-family="{escape(english[0])}, serif"', svg)
        if chinese:                          # 英文字体里也可能有汉字，所以要写明
            svg = re.sub(rf"(?<=>)[^<>]*{CHINESE.pattern}[^<>]*(?=</tspan>)", lambda m: CHINESE.sub(
                lambda c: f'<tspan font-family="{escape(chinese[0])}">{c[0]}</tspan>', m[0]), svg)
        self.page = read_svg(svg, moved, dict(look[0])["lyricSize"] / 4.5)
        svg = _shift_words(svg, self.page.downs, self.page.downs.pop(None, ()))
        self.page.downs = {}                 # 用过了，不用传给界面
        # 速度标记里的小音符比后面的字大太多，缩到和字差不多高
        svg = re.sub('font-family="Leland" font-size="720px">', f'font-family="Leland" font-size="{NOTE}px">', svg)
        # 每行谱单独取出来，画的时候不用管别的行
        starts = [m.start() for m in re.finditer(r'<g [^>]*class="system"', svg)]
        end = svg.rindex("</g>", 0, svg.index("</svg>", starts[-1] if starts else 0))
        head = svg[:starts[0]] if starts else svg[:end]
        size = f'width="{self.page.width}" '
        self.head = re.sub(r"(<svg\b[^>]*?)(viewBox=)", lambda m: m[1] + size + m[2], head[head.index(">") + 1:], count=1)
        self.rows = [svg[a:b] for a, b in zip(starts, starts[1:] + [end])]

    def drawing(self, r):
        """第 r 行谱怎么画。"""
        return read_row(self.head, self.rows[r], self.look[1])


def words_larger(big):
    """谱子自动印小了的时候，歌词没有小那么多，还看得清。"""
    return max(big, 1) ** .5


def _fitted(look):
    """自动排版挑好的大小和疏密，放进排版的要求里：谱子印小一点，就是纸大一点。返回 (新的要求, 大几倍)。"""
    options = dict(look[0])
    size, staves = options.pop("fit", None) or (100, 100)
    big = 100 / size
    for name, times in ("pageMarginLeft", big), ("pageMarginRight", big), ("pageMarginTop", big), ("spacingStaff", staves / 100), ("spacingBracketGroup", staves / 100):
        options[name] = round(options[name] * times)
    options["lyricSize"] *= words_larger(big)
    return (tuple(options.items()), *look[1:4], tuple(round(v * big) for v in look[4])), big


TRIES = 100, 84, 92, 80, 88, 96, 104         # 自动排版先后试的大小
STAFF = re.compile(r'class="staff"[^>]*>\s*<path d="M-?\d+ (-?\d+)')


def _measure(svg):
    """一页上每一行谱：[(最上面一条线, 最下面一条线, 几条五线谱)]，SVG 里的单位。"""
    found = []
    for row in svg.split('class="system"')[1:]:
        tops = sorted({int(y) for y in STAFF.findall(row)})
        if tops:
            found.append((tops[0], tops[-1] + 4 * SPACE, len(tops)))
    return found


def _rows(svg):
    """一页上每一行谱：[(从第几小节起, 最上面一条线, 最下面一条线)]。第几小节先从 0 数，见 _turns。"""
    found, at = [], 0
    for row in svg.split('class="system"')[1:]:
        tops = sorted({int(y) for y in STAFF.findall(row)})
        found.append((at, tops[0] if tops else 0, tops[-1] + 4 * SPACE if tops else 0))
        at += len(re.findall('class="measure"', row))
    return [(*row, at) for row in found]


def _turns(pages, leaves, high):
    """自己定了在 leaves 这几小节换页：每一行从哪里起，哪几行到新的一页去。返回 (行首的小节, 页首的小节)。"""
    rows, before = [], 0
    for page in pages:
        for k, (at, top, low, count) in enumerate(page):
            tall = page[k + 1][1] - top if k + 1 < len(page) else None               # 到下一行有多远；一页的最后一行不知道，照别的行估
            rows.append([before + at, top, low, tall, not k])
        before += page[-1][3] if page else 0
    gaps = [tall - (low - top) for _, top, low, tall, _ in rows if tall]
    gap = sorted(gaps)[len(gaps) // 2] if gaps else 9 * SPACE
    begin = min((page[0][1] for page in pages[1:] if page), default=rows[0][1] if rows else 0)
    turns, y, moved = set(), 0, False
    for at, top, low, tall, new in rows:
        if at and (at in leaves or (y + low - top > high - 4 * SPACE if moved else new)):
            turns.add(at)
            y, moved = begin, moved or at in leaves          # 自己定的换页以后，后面的都要重新分页
        elif not at:
            y = top
        y += tall or low - top + gap
    return {row[0] for row in rows}, turns


def _as_lines(text):
    """换页的地方至少要换行。"""
    return re.sub(r'(<print\b[^>]*?) new-page="yes"', r'\1 new-page="yes" new-system="yes"', text)


def _broken(text, starts, turns):
    """每一处换行、换页都写在谱子里。"""
    parts = re.split(r"(?=<part )", text)
    for i, part in enumerate(parts[1:], 1):
        count = iter(range(10 ** 6))

        def write(found):
            m = next(count)
            return found[0] + (f'<print new-{"page" if m in turns else "system"}="yes"/>' if m and (m in starts or m in turns) else "")
        parts[i] = re.sub(r"<measure\b[^>]*(?<!/)>", write, re.sub(r"<print\b[^>]*new-(page|system)[^>]*/>", "", part))
    return "".join(parts)


def _spare(rows, high):
    """一页还空着多少：(空的占几分之几, 摊到每两行谱之间是几分之几)。high 是最低能排到哪里。"""
    room = high - rows[0][0]
    empty = max(1 - sum(b - a for a, b, _ in rows) / max(room, 1), 0)
    return empty, empty / max(len(rows) - 1, 1)


def _small(size):
    """不是平常的大小，要扣多少分。"""
    return (.6 * (100 - size) if size < 100 else .8 * (size - 100)) / 100


def _cost(size, pages, high):
    """这样排有多不好看：每一页空得多不多，字小了多少，最后一页是不是只有一点点。"""
    full = pages[:-1]
    loose = sum(max(_spare(rows, high)[1] - .1, 0) for rows in full) / len(full) if full else 0
    last = 1 - _spare(pages[-1], high)[0]
    return loose + _small(size) + (.25 * max(.4 - last, 0) / len(pages) if full else 0)


def _looser(pages, high):
    """五线谱之间可以拉开多少，是平常的百分之几：最挤的那一页也还放得下。"""
    steps = []
    for rows in pages[:-1] or pages:
        gaps = sum(count - 1 for *_, count in rows)
        room = high - rows[0][0] - sum(b - a for a, b, _ in rows) - 1500 * (len(rows) - 1) - (900 if len(rows) > 1 else 6000)
        if gaps:
            steps.append(room * .7 / gaps / (SPACE / 2))
    return 100 + round(min(max(min(steps, default=0) / 14 * 100, 0), 60))


def _work(asked, done):
    """排版进程：总是先排改过的那一行，再准备看得见的几行怎么画，最后才排整份。"""
    import verovio
    hurry(process=True)                      # 后台在唱的时候会占满处理器，排版要抢在前面
    verovio.enableLog(verovio.LOG_OFF)
    # 软件放在有中文名字的文件夹里时，Verovio 在 Windows 上找不到自己的字体，所以先走进那个文件夹，用不带中文的相对位置
    os.chdir(Path(verovio.__file__).parent / "data")
    tools, waiting, registered = verovio.toolkit(False), {}, {}
    tools.setResourcePath(".")
    given = lambda file: base64.b64encode(Path(file).read_bytes()).decode()          # 音符和文字都用 MuseScore 的字体
    music = tools.registerMusicFontBase64(given(OWN / "Leland.otf"), (OWN / "leland_metadata.json").read_text("utf-8")) or "Leipzig"
    plain = [tools.registerTextFontBase64(given(edwin(bold, italic))) for bold in (False, True) for italic in (False, True)][0] or "Tinos"
    held = [None, {}]                       # 收起空谱表的时候：交给 Verovio 的谱子（还没有搬过），和照什么搬的
    ready = []                               # 见 _prepared：[哪一份谱子, 要求, 谱头上的字, 整理好的文字, 字搬去了哪里]
    resting = []                             # 合成一条的休止，每条第一个休止符的编号
    whole_lines, loaded = [{}, ({}, {})], [None]          # 整份谱子的歌词和弧线挪了多少，画每一页的时候要用；Verovio 里现在是哪一份、照什么排的
    layouts = {}                             # 第几次排的 -> ([Page], {(页, 行): (Sheet, 里面第几行, 往下移多少)})

    def collect(wait=False):
        while True:
            try:
                number, kind, *request = asked.get(timeout=2) if wait else asked.get_nowait()
            except queue.Empty:
                if wait and multiprocessing.parent_process() and not multiprocessing.parent_process().is_alive():
                    os._exit(0)          # 软件已经关了
                return
            wait = False
            # 每一行只要最新的样子；整份谱子也是
            key = {"system": lambda: (kind, request[3]), "row": lambda: (kind, *request), "whole": lambda: (kind,), "print": lambda: (kind,)}[kind]()
            waiting.pop(key, None)
            waiting[key] = number, *request

    def measured(font):
        """按这种字体的字宽留位置。返回排版软件里的字体名字；它读不了的字体就按默认的留。"""
        if not font:
            return plain
        if font[0] not in registered:
            registered[font[0]] = plain
            for file in font[1]:
                try:
                    data = single(file, font[0])
                    registered[font[0]] = tools.registerTextFontBase64(base64.b64encode(data).decode()) or registered[font[0]]
                except Exception:
                    pass
        return registered[font[0]]

    def load(xml, look, **options):
        width, height = look[4]
        tools.setOptions(dict(
            pageWidth=width, pageHeight=height, adjustPageHeight=False, scale=SCALE, xmlIdSeed=1,
            breaks="auto", header="none", footer="none", condense="none", systemDivider="none",
            pageMarginBottom=140, minLastJustification=.8, measureMinWidth=30,
            lyricTopMinMargin=3, defaultBottomMargin=.8, defaultTopMargin=1, rightMarginBarLine=.6,
            svgAdditionalAttribute=["tie@startid", "tie@endid", "slur@startid", "slur@endid", "staff@n", "measure@n"], multiRestStyle="block", octaveAlternativeSymbols=True, font=music, staffLineWidth=.2, barLineWidth=.32, fontText=measured(look[3][1])) | {k: v for k, v in look[0] if k not in ("heading", "hints", "guesses", "solfege", "joined", "hidden", "unseen", "courtesy", "clip", "fit")} | options)
        if not tools.loadData(xml if isinstance(xml, str) else ET.tostring(xml, encoding="unicode")):
            raise ValueError("Verovio")

    def system(number, xml, look, layout, place, first, last):
        if layout not in layouts:
            return
        look, _ = _fitted(look)
        began, (pages, sheets) = time.time(), layouts[layout]
        root = xml.tree()
        _more_words(root, dict(look[0]))
        moved, lines, root = words_down(root), curves.read(root), tidy(root)
        if dict(look[0]).get("hidden"):
            _wrapped(root)
            _first_line(root)
        (i, r), before, own = place, None, 1 if first else 0         # 前面垫了一行
        breaks = "line"                      # 排出来和整份谱子一样宽
        if last + 1 >= max(len(bars) for _, bars in xml.parts):      # 最后一行多宽，要看前面完整的一行
            above = first - len((pages[i].systems[r - 1] if r else pages[i - 1].systems[-1]).measures) if i or r else 0
            if above > first - xml.ROW:
                before, own, breaks = (above, 2, "line") if above else (0, own, "smart")
            else:
                breaks = "encoded"
        load(excerpt(root, first, last, before), look, breaks=breaks, breaksSmartSb=0, condenseFirstPage=True, condense="auto" if dict(look[0]).get("hidden") else "none", pageHeight=12000, adjustPageHeight=True, pageMarginTop=400)
        sheet = Sheet(tools.renderToSVG(1), look, moved, lines)
        new = sheet.page
        new.systems, new.marks = [new.systems[own]], [(m[0], 0, *m[2:]) for m in new.marks if m[1] == own]
        new.curves = [(c[0], 0, *c[2:]) for c in new.curves if c[1] == own]
        new.spots = {name: (x, y, 0) for name, (x, y, row) in new.spots.items() if row == own}
        new.words = {name: spot for name, spot in new.words.items() if name in new.spots}
        down = pages[i].replace(r, new)
        sheets[place] = sheet, own, down
        drawing = sheet.drawing(own)
        done.put(("step", number, ("engrave", began, time.time())))
        done.put(("system", number, layout, place, new, drawing, down))

    def pages_of(xml, look, stop=lambda: False):
        """排好的每一页、每一行在哪张 Sheet 里，和照多大排的。stop 说不用排了，就返回 None。"""
        if dict(look[0]).get("fit", 1) is None:
            size = _best(xml, look, stop)
            if not size:
                return None
            look = (*look[0], ("fit", size)), *look[1:]
        fit = dict(look[0]).get("fit") or (100, 100)
        look, big = _fitted(look)
        if loaded[0] != (id(xml), look):     # 挑大小的时候最后试的就是它，不用再来一遍
            load_whole(xml, look, big)
        made = _drawn(look, big, stop)
        for _ in range(2):                   # 搬过去的字可能让换行的地方变了，再看一遍
            places = _folded(held[0], made[0]) if made and dict(look[0]).get("hidden") else {}
            if places == held[1] or not _lend(copy.deepcopy(held[0]), places):
                break
            load_whole(xml, look, big, places)
            made = _drawn(look, big, stop)
        loaded[0] = None
        ready.clear()
        return made and (*made, fit)

    def _drawn(look, big, stop):
        """排好的画出来：(每一页, 每一行怎么画)。"""
        pages, sheets, long = [], {}, iter(resting)
        for i in range(tools.getPageCount()):
            if stop():
                return None
            svg = re.sub(r'<g [^>]*class="pgHead.*?</g>', "", tools.renderToSVG(i + 1), count=1, flags=re.S)
            if resting:                      # 合成一条的休止，Verovio 随便给了一个编号
                svg = re.sub(r'id="[^"]*" class="multiRest"', lambda m: f'id="{next(long, "")}" class="multiRest"', svg)
            sheet = Sheet(svg, look, *whole_lines)
            sheet.page.big = big
            pages.append(sheet.page)
            sheets |= {(i, r): (sheet, r, down) for r, down in enumerate(sheet.page.spread(last=i + 1 == tools.getPageCount()))}
        return pages, sheets

    def load_whole(xml, look, big, places=None):
        """把整份谱子交给 Verovio。places 见 _folded。"""
        options = dict(look[0])
        front, text = _prepared(xml, options, places)
        margin = options["pageMarginTop"]
        top = None if options.get("clip") else heading.staff_top(front, (margin / big / TOP, options["heading"]), look[4][1] * SCALE / 100, big)
        count, below = _room(top, margin) if top else (0, 0)
        text = _make_room(text, count)
        how = dict(header="encoded" if top else "none", bottomMarginHeader=below, condenseFirstPage=True, condense="auto" if options.get("hidden") else "none")
        leaves = set() if options.get("clip") or options.get("joined") else xml.pages()
        load(_as_lines(text) if leaves else text, look, breaks="smart", breaksSmartSb=0, **how)
        if leaves:                           # Verovio 自动换行的时候不理自己写的换页：先看自动排成哪几行，再把每一处换行、换页都写明了重排
            high = 10 * look[4][1] - BOTTOM * 1000 / SCALE - 10 * margin
            pages = [_rows(tools.renderToSVG(i + 1)) for i in range(tools.getPageCount())]
            for _ in range(4):
                starts, turns = _turns(pages, leaves, high)
                load(_broken(text, starts, turns), look, breaks="encoded", **how)
                pages = [_rows(tools.renderToSVG(i + 1)) for i in range(tools.getPageCount())]
                over = {rows[-1][0] for rows in pages if len(rows) > 1 and rows[-1][2] > high}
                if not over:
                    break
                leaves = leaves | turns | over           # 有一页放不下：最后一行挪到下一页，再来一遍
        loaded[0] = id(xml), look

    def _prepared(xml, options, places):
        """整理好的谱子：(谱头上的字, 交给 Verovio 的文字)。和排多大没有关系，所以试几种大小的时候只做一次。"""
        kind = xml, [options.get(name) for name in ("unseen", "courtesy", "guesses", "hints", "solfege", "clip", "hidden", "joined")]
        if not ready or ready[0] is not kind[0] or ready[1] != kind[1]:
            ready.clear()
            root = xml.tree()
            _more_words(root, options)
            front = ET.Element(root.tag)
            front.extend(copy.deepcopy(x) for x in root if x.tag != "part")
            whole_lines[:] = words_down(root), curves.read(root)
            tidy(root)
            if options.get("clip"):          # 只要几个小节
                snippet.cut(root, options["clip"], excerpt)
            if options.get("hidden"):
                _wrapped(root)
                _first_line(root)
                held[0] = copy.deepcopy(root)
        elif places == ready[4]:
            return ready[2:4]
        else:                                # 字搬去别的地方了
            front, root = ready[2], copy.deepcopy(held[0])
        if options.get("hidden"):
            held[1] = places or {}
            _lend(root, places)
        resting[:] = longrests.join(root) if options.get("joined") else []
        ready[:] = *kind, front, ET.tostring(root, encoding="unicode"), places
        return ready[2:4]

    def _best(xml, look, stop):
        """试几种大小，挑排出来最匀称的：(大小, 五线谱之间多宽)，都是百分之几。"""
        best, bars = None, sum(len(bars) for _, bars in xml.parts)
        for size in TRIES[:3 if bars > 800 else 4 if bars > 300 else 7]:             # 谱子长的，少试几种
            if stop():
                return None
            if best and _small(size) >= best[0]:         # 再好也好不过已经有的
                continue
            asked, big = _fitted((look[0] + (("fit", (size, 100)),), *look[1:]))
            load_whole(xml, asked, big)
            high = 10 * asked[4][1] - BOTTOM * 1000 / SCALE - 10 * dict(asked[0])["pageMarginTop"]
            count = tools.getPageCount()     # 只看前面几页和最后一页
            pages = [rows for rows in (_measure(tools.renderToSVG(i + 1)) for i in range(count) if i < 5 or i == count - 1) if rows]
            if not pages:
                return 100, 100
            cost = _cost(size, pages, high)
            if best is None or cost < best[0]:
                best = cost, size, _looser(pages, high) if dict(look[0])["spacingStaff"] == 14 else 100, count
        if best[2] > 100:                    # 拉开以后多出一页来，就不拉了
            load_whole(xml, *_fitted((look[0] + (("fit", best[1:3]),), *look[1:])))
            if tools.getPageCount() > best[3]:
                return best[1], 100
        return best[1:3]

    def whole(number, xml, look):
        def stop():
            collect()                        # 排到一半又改了谱子：先管新的
            return any(key[0] in ("system", "whole") for key in waiting)
        found = pages_of(xml, look, stop)
        if not found:
            return
        pages, sheets, fit = found
        layouts[number] = pages, sheets
        for old in sorted(layouts)[:-3]:
            del layouts[old]
        done.put(("whole", number, pages, fit))

    def everything(number, xml, look):
        pages, sheets, _ = pages_of(xml, look)
        rows = [[(sheet.drawing(r), down) for (i, _), (sheet, r, down) in sheets.items() if i == k] for k in range(len(pages))]
        done.put(("print", number, list(zip(pages, rows))))

    def row(number, layout, place):
        if layout in layouts and place in layouts[layout][1]:
            sheet, r, down = layouts[layout][1][place]
            done.put(("row", number, layout, place, sheet.drawing(r), down))

    while True:
        collect(wait=not waiting)
        key = next((k for kind in ("system", "row", "whole", "print") for k in waiting if k[0] == kind), None)
        if key is None:
            continue
        number, *request = waiting.pop(key)
        try:
            {"system": system, "row": row, "whole": whole, "print": everything}[key[0]](number, *request)
        except Exception as e:
            done.put(("failed", number, repr(e)))
