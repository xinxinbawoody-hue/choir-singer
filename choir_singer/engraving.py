"""把谱子排成五线谱的图片（排版用 Verovio），并记下每个音符画在哪里。

排一整份谱子要一两秒，这期间 Verovio 不让同一个程序里的别的线程动，播放就会断。所以排版放在另一个进程里。
"""
import base64
import copy
import multiprocessing
import os
import queue
import re
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from math import ceil, floor
from pathlib import Path
from xml.sax.saxutils import escape

from . import heading
from .document import own_break
from .fonts import CHINESE, single

LINK = "{http://www.w3.org/1999/xlink}href"
SVG = "{http://www.w3.org/2000/svg}"
MARKS = {"dynam": "dynamics", "hairpin": "wedge", "pedal": "pedal"}


GAP = .18                                    # 五线谱两条线的距离，是大小的几倍
SCALE = 38                                   # Verovio 的大小；看着多大由界面另外放大
SHEET = 3260, 4610                           # 一页纸的宽和高（Verovio 的单位），和 A4 一样的形状。固定不变，所以缩放不用重新排版
PEDAL_GAP = 136                              # 前后两条踏板线之间至少隔多少（SVG 里的单位）
BOTTOM = 80                                  # 一页最下面留多少空
PIECES = min(max(os.cpu_count() or 1, 2), 5)  # 一行谱最多分成几段同时画，也就是有几个画图的进程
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


@dataclass
class Page:
    """一页纸上各种东西的位置。"""
    width: float
    height: float
    spots: dict = field(default_factory=dict)            # 编号 -> (x, y, 第几行谱)
    hollow: set = field(default_factory=set)             # 二分音符和全音符：符头是空心的
    words: dict = field(default_factory=dict)            # 编号 -> 歌词的 (x, y)
    marks: list = field(default_factory=list)            # 强弱、渐强渐弱和踏板：[(种类, 第几行谱, 这一行的第几小节（歌词延长线是哪个音）, 左, 上, 右, 下)]
    systems: list = field(default_factory=list)
    bars: list = field(default_factory=list)             # 每一行有哪些小节，由界面填
    top: float = 0                                       # 在整份谱子里从哪里开始
    scale: float = 1                                     # 现在放大了多少

    def resize(self, scale):
        """连同里面所有位置一起放大或缩小到 scale 倍。"""
        f, self.scale = scale / self.scale, scale
        by = lambda values: tuple(v * f for v in values)
        self.width, self.height, self.top = by((self.width, self.height, self.top))
        self.spots = {n: (x * f, y * f, row) for n, (x, y, row) in self.spots.items()}
        self.words = {n: by(spot) for n, spot in self.words.items()}
        self.marks = [(*m[:3], *by(m[3:])) for m in self.marks]
        for s in self.systems:
            s.top, s.bottom, s.left, s.right = by((s.top, s.bottom, s.left, s.right))
            s.staves, s.measures = [by(x) for x in s.staves], [by(x) for x in s.measures]
        return self

    def spread(self, last):
        """一页没排满，就把各行谱之间拉开一点。返回每一行往下移了多少。最后一页不用。"""
        room = self.height - BOTTOM - self.systems[-1].bottom if self.systems else 0
        step = 0 if last or len(self.systems) < 2 else min(max(room / (len(self.systems) - 1), 0), 170)
        downs = [step * r for r in range(len(self.systems))]
        for s, down in zip(self.systems, downs):
            s.top, s.bottom, s.staves = s.top + down, s.bottom + down, [(a + down, b + down) for a, b in s.staves]
        self.words = {n: (x, y + downs[self.spots[n][2]]) for n, (x, y) in self.words.items() if n in self.spots}
        self.spots = {n: (x, y + downs[r], r) for n, (x, y, r) in self.spots.items()}
        self.marks = [(k, r, m, a, b + downs[r], c, d + downs[r]) for k, r, m, a, b, c, d in self.marks]
        return downs

    def strip(self, r):
        """第 r 行谱的图片从哪里到哪里。"""
        edge = ABOVE * self.scale
        return (self.systems[r].top - edge if r else 0), (self.systems[r + 1].top - edge if r + 1 < len(self.systems) else self.height)

    def replace(self, r, new):
        """第 r 行谱换成单独重排的 new（只有一行），最上面那条线对齐。返回往下移了多少。"""
        old, fresh = self.systems[r], new.systems[0]
        down = old.top - fresh.top
        self.spots = {n: s for n, s in self.spots.items() if s[2] != r} | {n: (x, y + down, r) for n, (x, y, _) in new.spots.items()}
        self.words = {n: w for n, w in self.words.items() if n in self.spots} | {n: (x, y + down) for n, (x, y) in new.words.items()}
        self.marks = [m for m in self.marks if m[1] != r] + [(m[0], r, m[2], m[3], m[4] + down, m[5], m[6] + down) for m in new.marks]
        self.hollow = {n for n in self.hollow if n in self.spots} - set(new.spots) | new.hollow
        old.staves = [(a + down, b + down) for a, b in fresh.staves]
        old.bottom, old.measures = fresh.bottom + down, fresh.measures
        return down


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
    for measure in root.iter("measure"):
        for item in measure.findall("print"):
            if not own_break(item):
                measure.remove(item)
        for item in measure.iter():
            for name in ("default-x", "default-y", "relative-x", "relative-y"):
                item.attrib.pop(name, None)
            if item.tag == "pedal" and item.get("type") == "resume":
                item.set("type", "start")
    return root


def _room(top):
    """要让第一条线在 top 那里，得放几行占位置的字、下面再空多少。"""
    count, start = (1, 93.9) if top <= 176 else (3, 120.7)
    return count, min(max((top - start) / 3.42, 0), 24)


def _make_room(root, top):
    """给谱头留位置。Verovio 只能用字把第一页往下推，所以放几个占位置的字，画的时候再去掉。"""
    before = next(i for i, x in enumerate(root) if x.tag == "part-list")
    for k in range(_room(top)[0] if top else 0):
        credit = ET.Element("credit", page="1")
        ET.SubElement(credit, "credit-words", {
            "default-x": "600", "default-y": str(1500 - 100 * k), "justify": "center", "valign": ("top", "middle", "bottom")[k]}).text = "x"
        root.insert(before, credit)
    return root


def _open_lines(measures):
    """这些小节里开始了、还没结束的渐强线和踏板线。"""
    opened = {}
    for measure in measures:
        for direction in measure.findall("direction"):
            for item in direction.findall("direction-type/*"):
                if item.tag in ("wedge", "pedal"):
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


def excerpt(root, first, last, before=None):
    """只留下第 first 到 last 小节，单独排成一行，和整份谱子里的那一行一模一样。改完一个音，先只排这一行，快得多。

    前面多留一小节、排在上一行，这样从上一行连过来的延音线也在；后面也多留一小节、排在下一行，这一行的宽窄才和原来一样。
    给了 before 就把从 before 开始的上一行也完整留下。
    """
    breaks = [first] if before is None else [before, first]
    begin = max(breaks[0] - 1, 0)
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
                measures[last + 1].append(line)
    return root


def _fonts(chosen):
    """画文字用的字体。chosen 是用户选的 (中文字体, 英文字体)，见 fonts.saved；没选的用默认的。

    直接指定文件，比让它找遍系统里的字体快得多。
    """
    given = [str(file) for font in chosen if font for file in font[1]]
    english = chosen[1][0] if chosen[1] else "Times New Roman" if sys.platform == "win32" else "Liberation Serif"
    names = dict(font_family=english, serif_family=english, font_files=given)
    if sys.platform == "win32":
        folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        files = [str(folder / name) for name in ("times.ttf", "timesi.ttf", "timesbd.ttf", "msyh.ttc", "seguisym.ttf") if (folder / name).exists()]
        if len(files) == 5:
            return names | dict(skip_system_fonts=True, font_files=given + [f for f in files if f not in given])
    return names


def read_svg(text):
    """从排好的一页里找出音符、歌词和每行谱的位置。"""
    root = ET.fromstring(text)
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
        row = len(page.systems)
        xs, ys, staves, measures = [], [], set(), []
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
                    staves.add((round(min(ys[before:]), 1), round(max(ys[before:]), 1)))
            elif kind in (["note"], ["rest"], ["mRest"]):
                head = next((h for h in g.iter(SVG + "g") if h.get("class", "").split()[:1] == ["notehead"]), g)
                spot = first_glyph(head)
                if spot:
                    page.spots[name] = (*spot, row)
                    if any(code in use.get(LINK, use.get("href", "")) for use in head.iter(SVG + "use") for code in ("E0A2", "E0A3")):
                        page.hollow.add(name)
            if kind and kind[0] in MARKS:
                points = [at(*p.split(",")) for line in g.iter(SVG + "polyline") for p in line.get("points", "").split()]
                for use in g.iter(SVG + "use"):
                    found = re.search(r"translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)", use.get("transform", ""))
                    if found:
                        x, y = at(*found.groups())
                        points += [(x - 2, y - 11), (x + 13, y + 4)]
                if points:
                    x, y = zip(*points)
                    page.marks.append((MARKS[kind[0]], row, len(measures) - 1, min(x), min(y), max(x), max(y)))
            if kind == ["note"]:
                words = next((x for x in g.iter(SVG + "text")), None)
                if words is not None and words.get("x"):
                    page.words[name] = at(words.get("x"), words.get("y"))
            if kind == ["syl"]:
                last = next(reversed([n for n in page.spots]), None) if g.find(SVG + "text") is not None else None
                for line in g.findall(SVG + "rect"):
                    x, y = at(line.get("x"), line.get("y"))
                    page.marks.append(("extend", row, last, x, y, x + float(line.get("width")) * scale, y + 1))
        # 和弦里的歌词挂在和弦上，不在音符上
        for g in (g for g in system.iter(SVG + "g") if g.get("class", "").split()[:1] == ["chord"]):
            words = next((x for x in g.iter(SVG + "text")), None)
            first = next((n.get("id") for n in g.iter(SVG + "g") if n.get("class", "").split()[:1] == ["note"]), None)
            if words is not None and words.get("x") and first:
                page.words[first] = at(words.get("x"), words.get("y"))
        if xs:
            page.systems.append(System(min(ys), max(ys), min(xs), max(xs), sorted(staves), [(min(x), max(x)) for x in measures if x]))
        else:
            page.systems.append(System(0, 0, 0, 0))
    return page


def hurry(process=False):
    """在 Windows 上，让这个线程（或者整个进程）比后台的演唱优先。别的系统不用管。

    没有窗口的进程，Windows 为了省电会让它跑得慢，笔记本上尤其明显。所以整个进程的时候，还要说明不要省电。
    """
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = kernel.GetCurrentThread.restype = ctypes.c_void_p
        if process:
            this = ctypes.c_void_p(kernel.GetCurrentProcess())
            kernel.SetPriorityClass(this, 0x8000)            # 高于正常
            power = (ctypes.c_uint32 * 3)(1, 1, 0)           # PROCESS_POWER_THROTTLING_STATE：不要为了省电降低速度
            kernel.SetProcessInformation(this, 4, ctypes.byref(power), ctypes.sizeof(power))
        else:
            kernel.SetThreadPriority(ctypes.c_void_p(kernel.GetCurrentThread()), 1)


class Engraver:
    """把排版的要求交给另外几个进程：一个排版，算出位置；几个画图。图片按要的大小一行一行地画，所以放大缩小不用重排。

    结果从 results() 拿：("whole", 第几次, [Page])、("system", 第几次, 哪一版排版, (页, 行), Page, 是不是整行都重画了, [图片])、
    ("tile", 第几次, 哪一版排版, (页, 行), [图片]) 或 ("failed", 第几次, 说明)。
    图片是 (PNG, 在这一页的左边, 上边, 放大了多少)；一行分成几段同时画，全部画好了才一起给。
    """

    def __init__(self):
        self.process, self.painters, self.number, self.parts = None, [], 0, {}
        self.steps = {}                      # 第几次 -> 各个进程什么时候做了什么，给 speedlog 用

    def _start(self):
        self.close()
        context = multiprocessing.get_context("spawn")
        self.asked, self.done, self.paint = context.Queue(), context.Queue(), context.Queue()
        self.asked.cancel_join_thread()      # 关软件时还没送出去的要求就不要了，不然会一直等
        self.oldest = context.Value("q", 0)  # 比这更早要的图片不用画了
        self.process = context.Process(target=_work, args=(self.asked, self.paint, self.done, self.oldest), daemon=True)
        self.painters = [context.Process(target=_paint, args=(self.paint, self.done, self.oldest), daemon=True)
                         for _ in range(PIECES)]
        for process in (self.process, *self.painters):
            process.start()

    def warm_up(self):
        """软件刚打开就把几个进程准备好，打开谱子时不用再等它们启动。"""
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
        """排整份谱子。xml 是 Document.xml；look 是 (歌词间距, 墨色, 纸色, (中文字体, 英文字体))。"""
        return self._ask("whole", xml, look)

    def ask_system(self, xml, look, layout, place, first, last, scale):
        """只重排一行：layout 是在哪一版排版上改，place 是它的 (页, 行)，first 和 last 是它的头尾小节。"""
        return self._ask("system", xml.lines(first, last), look, layout, place, first, last, scale)

    def ask_tile(self, layout, place, scale):
        """画一行的图片。"""
        return self._ask("tile", layout, place, scale)

    def forget_tiles(self):
        """还没画的图片不要了：大小又变了，或者已经翻过去了。"""
        if self.process is not None:
            self.oldest.value = self.number + 1
            self.parts = {n: x for n, x in self.parts.items() if x[0] and x[0][0] == "system"}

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
                continue
            if kind in ("system", "tile"):
                self.parts.setdefault(number, [None, []])[0] = kind, *result
            elif kind == "picture":
                self.parts.setdefault(number, [None, []])[1].append(result[0])
            else:
                yield kind, number, *result
                continue
            head, pictures = self.parts[number]
            if head and len(pictures) == head[-1]:
                del self.parts[number]
                yield head[0], number, *head[1:-1], pictures

    @property
    def broken(self):
        """有进程意外退出了。"""
        return self.process is not None and not all(p.is_alive() for p in (self.process, *self.painters))

    def close(self):
        for process in (self.process, *self.painters) if self.process is not None else ():
            process.terminate()
        self.process, self.painters, self.parts = None, [], {}


def _paint(asked, done, oldest):
    """画图的进程：把一小段谱子的 SVG 画成图片。"""
    import resvg_py
    hurry(process=True)
    while True:
        try:
            number, kept, svg, look, place = asked.get(timeout=2)
        except queue.Empty:
            if not multiprocessing.parent_process().is_alive():
                os._exit(0)              # 软件已经关了
            continue
        if not kept and number < oldest.value:
            continue
        try:
            began = time.time()
            picture = bytes(resvg_py.svg_to_bytes(svg_string=svg, background=look[2], **_fonts(look[3])))
            done.put(("step", number, ("paint", began, time.time())))
            done.put(("picture", number, (picture, *place)))
        except Exception as e:
            done.put(("failed", number, repr(e)))


class Sheet:
    """排版进程里记着的一页：每行谱的 SVG 和位置。"""

    def __init__(self, svg, look):
        self.look = look
        # 短得只剩一个点的歌词延长线，不如不画
        svg = re.sub(r'<rect x="\d+" y="\d+" height="22" width="(\d\d?|1[0-4]\d)" />', "", svg)
        svg = _part_pedals(svg)
        chinese, english = look[3]
        if english:
            svg = re.sub(r'font-family="[^"]*, serif"', lambda m: f'font-family="{escape(english[0])}, serif"', svg)
        if chinese:                          # 英文字体里也可能有汉字，所以要写明
            svg = re.sub(rf"(?<=>)[^<>]*{CHINESE.pattern}[^<>]*(?=</tspan>)", lambda m: CHINESE.sub(
                lambda c: f'<tspan font-family="{escape(chinese[0])}">{c[0]}</tspan>', m[0]), svg)
        self.page = read_svg(svg)
        self.places = [list(system.measures) for system in self.page.systems]      # 每行谱各小节的 (左边, 右边)
        # 速度标记里的小音符用的是乐谱字体，换成普通字体里有的
        svg = re.sub("[\uE1D0-\uE1FF\uECA0-\uECB6]", "♩", svg)
        svg = svg.replace("<style", f"<style>svg{{color:{look[1]};fill:{look[1]}}}</style><style", 1).replace("currentColor", look[1])
        # 每行谱单独取出来，画的时候不用管别的行
        starts = [m.start() for m in re.finditer(r'<g [^>]*class="system"', svg)]
        end = svg.rindex("</g>", 0, svg.index("</svg>", starts[-1] if starts else 0))
        head = svg[:starts[0]] if starts else svg[:end]
        # 里层的 svg 默认只露出自己范围里的东西，为此要多做一层和图片一样大的遮罩，图越大越慢，占了画图的一大半时间
        # 高度不取整，不然里面的东西会居中，整行差出零点几个像素，单独重排的一行看起来就会抖一下
        *_, across, down = map(float, re.search(r'viewBox="([^"]+)"', head)[1].split())
        size = f'overflow="visible" width="{self.page.width}" height="{self.page.width * down / across}" '
        self.head = re.sub(r"(<svg\b[^>]*?)(viewBox=)", lambda m: m[1] + size + m[2], head[head.index(">") + 1:], count=1)
        self.name = re.search(r'<svg\b[^>]*? id="([^"]+)"', svg)[1]      # 样式表里用到
        self.rows = [svg[a:b] for a, b in zip(starts, starts[1:] + [end])]

    def pieces(self, r):
        """第 r 行谱按小节拆开：(小节前面的, 各小节, 各小节里会伸到后面小节去的线)。拆不开就只有前面的。"""
        row = self.rows[r]
        starts = [m.start() for m in re.finditer(r'<g [^>]*class="measure"', row)]
        bars = [row[a:b] for a, b in zip(starts, starts[1:] + [row.rindex("</g>")])]
        if not bars or len(bars) != len(self.places[r]) or any(
                len(re.findall(r"<g\b[^>]*[^/]>", bar)) != bar.count("</g>") for bar in bars):
            return row, [], []
        long = r'<g [^>]*class="(?:tie|slur|pedal|hairpin|octave|phrase|lv)\b[^>]*[^/]>.*?</g>|<rect [^>]*/>'
        return row[:starts[0]], bars, ["".join(re.findall(long, bar, re.S)) for bar in bars]

    def cut(self, r, top, bottom, scale, down=0, first=0, last=None):
        """画第 r 行谱的第 first 到 last 小节要的几段 SVG。这一行画的时候往下移 down。返回 [(SVG, (左, 上, 放大了多少))]。"""
        front, bars, long = self.pieces(r)
        places = self.places[r]
        last = len(places) - 1 if last is None else last
        if not bars:
            groups = [(0, max(len(places) - 1, 0))]
        else:                                # 图越宽画得越久，所以每段差不多宽；太窄的不值得再分
            wide = places[last][1] - places[first][0]
            share = max(wide / PIECES, 400 / scale)
            groups, begin = [], first
            for k in range(first, last + 1):
                if k == last or places[k][1] - places[begin][0] + .4 * (places[k + 1][1] - places[k + 1][0]) >= share:
                    groups.append((begin, k))
                    begin = k + 1
        made, y, y1 = [], floor(top * scale), ceil(bottom * scale)
        for a, b in groups:
            x = floor(places[a][0] * scale) if a else 0
            x1 = floor(places[b + 1][0] * scale) if b + 1 < len(places) else ceil(self.page.width * scale)
            inside = front if not bars else (front if not a else front[:front.index(">") + 1]) + "".join(
                long[:max(a - 1, 0)] + bars[max(a - 1, 0):b + 2]) + "</g>"
            made.append((
                f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{x1 - x}" height="{y1 - y}" '
                f'viewBox="{x / scale} {y / scale - down} {(x1 - x) / scale} {(y1 - y) / scale}" preserveAspectRatio="none" id="{self.name}">'
                f"{self.head}{inside}</g></svg></svg>", (x, y, scale)))
        return made


def _moved(old, r, new, changed):
    """单独重排以后，没改过的小节是不是都还在原处。"""
    measures = old.systems[r].measures
    if len(measures) != len(new.systems[0].measures) or len(old.systems[r].staves) != len(new.systems[0].staves):
        return True
    down = old.systems[r].top - new.systems[0].top
    near = lambda a, b: all(abs(x - y) < .4 for x, y in zip(a, b))
    if not all(near(a, b) for a, b in zip(measures, new.systems[0].measures)) or not all(
            near(a, (b[0] + down, b[1] + down)) for a, b in zip(old.systems[r].staves, new.systems[0].staves)):
        return True
    spans = [measures[k] for k in changed]
    inside = lambda x: any(a <= x <= b for a, b in spans)
    before = {n: s for n, s in old.spots.items() if s[2] == r and not inside(s[0])}
    after = {n: (x, y + down) for n, (x, y, _) in new.spots.items() if not inside(x)}
    return before.keys() != after.keys() or not all(near(s[:2], after[n]) for n, s in before.items()) or any(
        abs(old.words[n][1] - w[1] - down) > .4 for n, w in new.words.items() if n in old.words and n in after)


def _along_wedges(before, after, changed):
    """渐强线改了长短，张开的角度整条都会变，所以这条线经过的小节都算改过。"""
    changed = set(changed)
    for bars in (part for pair in zip(before, after) for part in pair if pair[0] != pair[1]):
        opened, spans = None, []
        for k, bar in enumerate(bars):
            for kind in re.findall(r'<wedge[^>]*?type="([^"]+)"', bar):
                if kind == "stop":
                    spans.append((opened or 0, k))       # 没有开头的，是从上一行连过来的
                    opened = None
                elif kind != "continue" and opened is None:
                    opened = k
        if opened is not None:
            spans.append((opened, len(bars) - 1))
        for a, b in spans:
            if any(a <= k <= b for k in changed):
                changed |= set(range(a, b + 1))
    return sorted(changed)


def _narrow(old, r, new, changed, before, after, xml, top, bottom):
    """只改了一两个声部，别的声部都在原处时，图片从上到下也只画那几条谱，又快几倍。返回 (上边, 下边)。"""
    staves, down = old.systems[r].staves, old.systems[r].top - new.systems[0].top
    many = [max(map(int, re.findall(r"<staves>(\d+)", "".join(bars))), default=1) for _, bars in xml.parts]
    if sum(many) != len(staves):
        return top, bottom
    touched = [p for p, (a, b) in enumerate(zip(before, after)) if a != b]
    for p, bars in enumerate(after):
        if p not in touched:
            for name in re.findall(r'<note[^>]*? id="([^"]+)"', "".join(bars[k] for k in changed)):
                a, b = old.spots.get(name), new.spots.get(name)
                if (a is None) != (b is None) or a and (abs(a[0] - b[0]) > .1 or abs(a[1] - b[1] - down) > .1):
                    return top, bottom
    # 画到上面和下面那条谱的中间为止，够放加线、力度记号和歌词
    first, last = sum(many[:touched[0]]), sum(many[:touched[-1] + 1]) - 1
    return (sum(staves[first - 1]) / 2 if first else top), (sum(staves[last + 1]) / 2 if last + 1 < len(staves) else bottom)


def _work(asked, paint, done, oldest):
    """排版进程：总是先排改过的那一行，再送图片去画，最后才排整份。"""
    import verovio
    hurry(process=True)                      # 后台在唱的时候会占满处理器，排版要抢在前面
    verovio.enableLog(verovio.LOG_OFF)
    # 软件放在有中文名字的文件夹里时，Verovio 在 Windows 上找不到自己的字体，所以先走进那个文件夹，用不带中文的相对位置
    os.chdir(Path(verovio.__file__).parent / "data")
    tools, waiting, registered = verovio.toolkit(False), {}, {}
    tools.setResourcePath(".")
    layouts = {}                             # 第几次排的 -> ([Page], {(页, 行): (Sheet, 里面第几行, 往下移多少)}, {(页, 行): 各小节的文字})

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
            key = {"system": lambda: (kind, request[3]), "tile": lambda: (kind, request[1]), "whole": lambda: (kind,)}[kind]()
            waiting.pop(key, None)
            waiting[key] = number, *request

    def measured(font):
        """按这种字体的字宽留位置。返回排版软件里的字体名字；它读不了的字体就按默认的留。"""
        if not font:
            return "Tinos"
        if font[0] not in registered:
            registered[font[0]] = "Tinos"
            for file in font[1]:
                try:
                    data = single(file, font[0])
                    registered[font[0]] = tools.registerTextFontBase64(base64.b64encode(data).decode()) or registered[font[0]]
                except Exception:
                    pass
        return registered[font[0]]

    def load(xml, look, **options):
        width, height = SHEET
        tools.setOptions(dict(
            pageWidth=width, pageHeight=height, adjustPageHeight=False, scale=SCALE, xmlIdSeed=1,
            breaks="auto", header="none", footer="none", condense="none", systemDivider="none", mnumInterval=1,
            pageMarginLeft=110, pageMarginRight=110, pageMarginTop=150, pageMarginBottom=110, minLastJustification=.8,
            lyricWordSpace=look[0], fontText=measured(look[3][1])) | options)
        if not tools.loadData(ET.tostring(xml, encoding="unicode")):
            raise ValueError("Verovio")

    def draw(kind, number, given, pieces, look):
        done.put((kind, number, *given, len(pieces)))
        for svg, place in pieces:
            paint.put((number, kind == "system", svg, look, place))

    def system(number, xml, look, layout, place, first, last, scale):
        if layout not in layouts:
            return
        began, (pages, sheets, texts) = time.time(), layouts[layout]
        root = tidy(xml.tree())
        (i, r), before, own = place, None, 1 if first else 0         # 前面垫了一行
        breaks = "line"                      # 排出来和整份谱子一样宽
        if last + 1 >= max(len(bars) for _, bars in xml.parts):      # 最后一行多宽，要看前面完整的一行
            above = first - len((pages[i].systems[r - 1] if r else pages[i - 1].systems[-1]).measures) if i or r else 0
            if above > first - xml.ROW:
                before, own, breaks = (above, 2, "line") if above else (0, own, "smart")
            else:
                breaks = "encoded"
        load(excerpt(root, first, last, before), look, breaks=breaks, breaksSmartSb=0, pageHeight=12000, adjustPageHeight=True, pageMarginTop=400)
        sheet = Sheet(tools.renderToSVG(1), look)
        new = sheet.page
        new.systems, new.marks = [new.systems[own]], [(m[0], 0, *m[2:]) for m in new.marks if m[1] == own]
        new.spots = {name: (x, y, 0) for name, (x, y, row) in new.spots.items() if row == own}
        new.words = {name: spot for name, spot in new.words.items() if name in new.spots}
        page = pages[i]
        bars = [bars[first:last + 1] for _, bars in xml.parts]
        changed = sorted({k for a, b in zip(texts.get(place, ()), bars) for k, (x, y) in enumerate(zip(a, b)) if x != y})
        changed = _along_wedges(texts.get(place, ()), bars, changed)
        small = place in texts and changed and not _moved(page, r, new, changed)
        top, bottom = page.strip(r)
        if small:
            top, bottom = _narrow(page, r, new, changed, texts[place], bars, xml, top, bottom)
        down = page.replace(r, new)
        sheets[place], texts[place] = (sheet, own, down), bars
        span = (changed[0], changed[-1]) if small else (0, None)     # 只画改过的小节，快得多
        done.put(("step", number, ("engrave", began, time.time())))
        draw("system", number, (layout, place, new, not small), sheet.cut(own, top, bottom, scale, down, *span), look)

    def whole(number, xml, look):
        root = xml.tree()
        top = heading.staff_top(root)
        load(_make_room(tidy(root), top), look, breaks="smart", breaksSmartSb=0, header="encoded" if top else "none",
             bottomMarginHeader=_room(top)[1] if top else 0)
        pages, sheets, texts = [], {}, {}
        for i in range(tools.getPageCount()):
            collect()                        # 排到一半又改了谱子：先管新的
            if any(key[0] in ("system", "whole") for key in waiting):
                return
            svg = re.sub(r'<g [^>]*class="pgHead.*?</g>', "", tools.renderToSVG(i + 1), count=1, flags=re.S)
            sheet = Sheet(svg, look)
            pages.append(sheet.page)
            sheets |= {(i, r): (sheet, r, down) for r, down in enumerate(sheet.page.spread(last=i + 1 == tools.getPageCount()))}
        # 哪一行有哪些小节，用来看以后改了哪几个
        where = {name: (i, spot[2]) for i, page in enumerate(pages) for name, spot in page.spots.items()}
        rows = {}
        for m in range(max(len(bars) for _, bars in xml.parts)):
            for _, bars in xml.parts:
                found = next((where[n] for n in re.findall(r'<note[^>]*? id="([^"]+)"', bars[m]) if n in where), None) if m < len(bars) else None
                if found:
                    rows.setdefault(found, []).append(m)
                    break
        texts = {place: [bars[min(ms):max(ms) + 1] for _, bars in xml.parts] for place, ms in rows.items()}
        layouts[number] = pages, sheets, texts
        for old in sorted(layouts)[:-3]:
            del layouts[old]
        done.put(("whole", number, pages))

    def tile(number, layout, place, scale):
        if number >= oldest.value and layout in layouts and place in layouts[layout][1]:
            pages, sheets, _ = layouts[layout]
            (sheet, r, down), (top, bottom) = sheets[place], pages[place[0]].strip(place[1])
            draw("tile", number, (layout, place), sheet.cut(r, top, bottom, scale, down), sheet.look)

    while True:
        collect(wait=not waiting)
        key = next((k for kind in ("system", "tile", "whole") for k in waiting if k[0] == kind), None)
        if key is None:
            continue
        number, *request = waiting.pop(key)
        try:
            {"system": system, "tile": tile, "whole": whole}[key[0]](number, *request)
        except Exception as e:
            done.put(("failed", number, repr(e)))
