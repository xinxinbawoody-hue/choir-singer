"""把谱子排成五线谱的图片（排版用 Verovio），并记下每个音符画在哪里。

排一整份谱子要一两秒，这期间 Verovio 不让同一个程序里的别的线程动，播放就会断。所以排版放在另一个进程里。
"""
import copy
import multiprocessing
import os
import queue
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

LINK = "{http://www.w3.org/1999/xlink}href"
SVG = "{http://www.w3.org/2000/svg}"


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
    width: int
    height: int
    image: bytes = b""
    spots: dict = field(default_factory=dict)            # 编号 -> (x, y, 第几行谱)
    hollow: set = field(default_factory=set)             # 二分音符和全音符：符头是空心的
    words: dict = field(default_factory=dict)            # 编号 -> 歌词的 (x, y)
    systems: list = field(default_factory=list)
    bars: list = field(default_factory=list)             # 每一行有哪些小节，由界面填
    look: tuple = ()                                     # 排这一页时的宽、大小、颜色和歌词间距
    top: float = 0                                       # 在整份谱子里从哪里开始
    stretch: float = 1                                   # 刚放大或缩小、还没重新排好时，图片先拉伸多少

    def resize(self, factor):
        """连同里面所有位置一起放大或缩小。"""
        by = lambda pair: tuple(v * factor for v in pair)
        self.width, self.height, self.stretch = round(self.width * factor), round(self.height * factor), self.stretch * factor
        self.spots = {n: (x * factor, y * factor, row) for n, (x, y, row) in self.spots.items()}
        self.words = {n: by(spot) for n, spot in self.words.items()}
        for s in self.systems:
            s.top, s.bottom, s.left, s.right = by((s.top, s.bottom, s.left, s.right))
            s.staves, s.measures = [by(x) for x in s.staves], [by(x) for x in s.measures]


def tidy(root):
    """去掉原来的分页和坐标，改正 Verovio 不认识的写法。"""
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
            measure.remove(item)
        for item in measure.iter():
            for name in ("default-x", "default-y", "relative-x", "relative-y"):
                item.attrib.pop(name, None)
            if item.tag == "pedal" and item.get("type") == "resume":
                item.set("type", "start")
    return root


def excerpt(root, first, last):
    """只留下第 first 到 last 小节，看起来仍像整份谱子里的那一行。改完一个音，先只排这一行，快得多。"""
    for part in root.findall("part"):
        measures, given = part.findall("measure"), {}
        for measure in measures[:first]:
            for attributes in measure.findall("attributes"):
                for item in attributes:
                    given[item.tag, item.get("number")] = item
        for i, measure in enumerate(measures):
            if not first <= i <= last:
                part.remove(measure)
        if given and first < len(measures):
            own = {(x.tag, x.get("number")) for a in measures[first].findall("attributes") for x in a}
            attributes = ET.Element("attributes")
            for tag in ("divisions", "key", "time", "staves", "clef", "transpose"):
                for (kind, number), item in given.items():
                    if kind == tag and (kind, number) not in own:
                        if tag == "time":    # 拍号只在变化的地方写
                            item = copy.deepcopy(item)
                            item.set("print-object", "no")
                        attributes.append(item)
            measures[first].insert(0, attributes)
        if last + 1 >= len(measures):        # 最后一行本来就不用排满
            continue
        # 垫一个空小节并从这里换行，前面的小节才会正好排满一行
        blank = ET.SubElement(part, "measure", number="")
        ET.SubElement(blank, "print", {"new-system": "yes"})
        rest = ET.SubElement(blank, "note")
        ET.SubElement(rest, "rest", measure="yes")
        ET.SubElement(rest, "duration").text = "1"
    if first:                                # 第一行写全名，后面写简称
        for item in root.iter("score-part"):
            for name in item.findall("part-name-display"):
                item.remove(name)
            if item.find("part-name") is not None:
                item.find("part-name").text = item.findtext("part-abbreviation") or ""
    return root


def _fonts():
    """写歌词用的字体。Verovio 按 Times 的字宽留位置，换成更宽的字体歌词就会挤在一起；汉字用另一种字体补。

    直接指定文件，比让它找遍系统里的字体快得多。
    """
    if sys.platform == "win32":
        folder = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        files = [str(folder / name) for name in ("times.ttf", "timesi.ttf", "timesbd.ttf", "msyh.ttc", "seguisym.ttf") if (folder / name).exists()]
        names = dict(font_family="Times New Roman", serif_family="Times New Roman")
        return names | dict(skip_system_fonts=True, font_files=files) if len(files) == 5 else names
    return dict(font_family="Liberation Serif", serif_family="Liberation Serif")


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
            if kind == ["note"]:
                words = next((x for x in g.iter(SVG + "text")), None)
                if words is not None and words.get("x"):
                    page.words[name] = at(words.get("x"), words.get("y"))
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
    """在 Windows 上，让这个线程（或者整个进程）比后台的演唱优先。别的系统不用管。"""
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = kernel.GetCurrentThread.restype = ctypes.c_void_p
        if process:
            kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), 0x8000)      # 高于正常
        else:
            kernel.SetThreadPriority(ctypes.c_void_p(kernel.GetCurrentThread()), 1)


class Engraver:
    """把排版的要求交给另一个进程。

    结果从 results() 拿：("size", 第几版, 页数)、("page", 第几版, 第几页, Page)、
    ("system", 第几版, 要换掉的 (页, 行), Page) 或 ("failed", 第几版, 说明)。
    """

    def __init__(self):
        self.process, self.number = None, 0

    def _start(self):
        context = multiprocessing.get_context("spawn")
        self.asked, self.done = context.Queue(), context.Queue()
        self.asked.cancel_join_thread()      # 关软件时还没送出去的要求就不要了，不然会一直等
        self.process = context.Process(target=_work, args=(self.asked, self.done), daemon=True)
        self.process.start()

    def ask(self, xml, look, look_at=None):
        """排整份谱子。xml 是 Document.xml；look 是 (宽, 大小, 墨色, 底色, 歌词间距)；先画有 look_at 这个音的那一页。"""
        return self._ask("whole", xml, look, look_at)

    def ask_system(self, xml, look, place, first, last):
        """只重排一行：place 是它的 (页, 行)，first 和 last 是它的头尾小节。"""
        return self._ask("system", xml.lines(first, last), look, (place, first, last))

    def _ask(self, *request):
        if self.process is None or not self.process.is_alive():
            self._start()
        self.number += 1
        self.asked.put((self.number, *request))
        return self.number

    def results(self):
        while self.process is not None:
            try:
                yield self.done.get_nowait()
            except queue.Empty:
                break

    @property
    def broken(self):
        """排版的进程意外退出了。"""
        return self.process is not None and not self.process.is_alive()

    def close(self):
        if self.process is not None:
            self.process.terminate()
            self.process = None


def _work(asked, done):
    """排版进程：总是先排改过的那一行；整份谱子只排最新的一版。"""
    import resvg_py
    import verovio
    hurry(process=True)                      # 后台在唱的时候会占满处理器，排版要抢在前面
    verovio.enableLog(verovio.LOG_OFF)
    tools, fonts, waiting = verovio.toolkit(), _fonts(), {}

    def collect(wait=False):
        while True:
            try:
                number, kind, *request = asked.get(timeout=2) if wait else asked.get_nowait()
            except queue.Empty:
                if wait and multiprocessing.parent_process() and not multiprocessing.parent_process().is_alive():
                    sys.exit()               # 软件已经关了
                return
            # 每一行只排最新的样子；整份谱子也是
            waiting[(kind, request[2][0]) if kind == "system" else (kind,)], wait = (number, *request), False

    def load(xml, look, **options):
        width, scale, _, _, space = look
        tools.setOptions(dict(
            pageWidth=round(width * 100 / scale), pageHeight=round(900 * 100 / scale), adjustPageHeight=True, scale=scale,
            breaks="auto", header="none", footer="none", condense="none", systemDivider="none", mnumInterval=1,
            pageMarginLeft=30, pageMarginRight=30, pageMarginTop=40, pageMarginBottom=40, minLastJustification=.8,
            lyricWordSpace=space) | options)
        if not tools.loadData(ET.tostring(xml, encoding="unicode")):
            raise ValueError("Verovio")

    def draw(i, look, crop=False):
        _, _, ink, paper, _ = look
        svg = tools.renderToSVG(i + 1)
        page = read_svg(svg)
        if crop and len(page.systems) > 1:   # 只要第一行，不要垫的那一行
            whole, page.height = page.height, int(page.systems[1].top - 28 * look[1] / 36)
            svg = svg.replace(f'height="{whole}px"', f'height="{page.height}px"', 1)
            svg = re.sub(r'(<svg\b[^>]*)(viewBox=)', rf'\1width="{page.width}" height="{whole}" \2', svg, count=1)
            page.systems = page.systems[:1]
            page.spots = {name: spot for name, spot in page.spots.items() if spot[2] == 0}
            page.words = {name: spot for name, spot in page.words.items() if name in page.spots}
        # 速度标记里的小音符用的是乐谱字体，换成普通字体里有的
        svg = re.sub("[\uE1D0-\uE1FF\uECA0-\uECB6]", "♩", svg)
        svg = svg.replace("<style", f"<style>svg{{color:{ink};fill:{ink}}}</style><style", 1).replace("currentColor", ink)
        page.image = bytes(resvg_py.svg_to_bytes(svg_string=svg, background=paper, **fonts))
        return page

    while True:
        collect(wait=not waiting)
        try:
            lines = [key for key in waiting if key[0] == "system"]
            if lines:
                number, xml, look, (place, first, last) = waiting.pop(lines[-1])
                root = tidy(xml.tree())
                end = last + 1 >= max(len(p.findall("measure")) for p in root.findall("part"))
                load(excerpt(root, first, last), look, breaks="auto" if end else "encoded",
                     pageMarginTop=0, pageMarginBottom=0)
                done.put(("system", number, place, draw(0, look, crop=True)))
            elif ("whole",) in waiting:
                number, xml, look, look_at = waiting.pop(("whole",))
                load(tidy(xml.tree()), look)
                count = tools.getPageCount()
                done.put(("size", number, count))
                first = tools.getPageWithElement(look_at) - 1 if look_at else 0
                for i in sorted(range(count), key=lambda i: abs(i - first)):
                    collect()
                    if waiting:
                        break
                    done.put(("page", number, i, draw(i, look)))
        except Exception as e:
            done.put(("failed", number, repr(e)))
