"""把谱子排成五线谱的图片（排版用 Verovio），并记下每个音符画在哪里。"""
import copy
import os
import queue
import re
import sys
import threading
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


@dataclass
class Page:
    width: int
    height: int
    image: bytes = b""
    spots: dict = field(default_factory=dict)            # 编号 -> (x, y, 第几行谱)
    heads: dict = field(default_factory=dict)            # 编号 -> 符头的半宽
    words: dict = field(default_factory=dict)            # 编号 -> 歌词的 (x, y)
    systems: list = field(default_factory=list)


def tidy(root):
    """给排版用的副本：去掉原来的分页和坐标，改正 Verovio 不认识的写法。"""
    root = copy.deepcopy(root)
    for measure in root.iter("measure"):
        for item in measure.findall("print"):
            measure.remove(item)
        for item in measure.iter():
            for name in ("default-x", "default-y", "relative-x", "relative-y"):
                item.attrib.pop(name, None)
            if item.tag == "pedal" and item.get("type") == "resume":
                item.set("type", "start")
    return ET.tostring(root, encoding="unicode")


def _fonts():
    """写歌词用的字体。直接指定文件，比让它找遍系统里的字体快得多。"""
    if sys.platform == "win32":
        folder = Path(os.environ.get("WINDIR", r"C:\\Windows")) / "Fonts"
        files = [str(folder / name) for name in ("msyh.ttc", "seguisym.ttf") if (folder / name).exists()]
        if len(files) == 2:
            return dict(skip_system_fonts=True, font_files=files, font_family="Microsoft YaHei", serif_family="Microsoft YaHei")
        return dict(font_family="Segoe UI", serif_family="Segoe UI")
    return dict(font_family="WenQuanYi Zen Hei", serif_family="WenQuanYi Zen Hei")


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
        xs, ys = [], []
        for g in system.iter(SVG + "g"):
            kind, name = g.get("class", "").split()[:1], g.get("id")
            if kind == ["staff"]:
                for line in g.findall(SVG + "path"):
                    numbers = re.findall(r"-?[\d.]+", line.get("d", ""))
                    if len(numbers) == 4 and numbers[1] == numbers[3]:
                        for x, y in (at(*numbers[:2]), at(*numbers[2:])):
                            xs.append(x), ys.append(y)
            elif kind in (["note"], ["rest"], ["mRest"]):
                head = next((h for h in g.iter(SVG + "g") if h.get("class", "").split()[:1] == ["notehead"]), g)
                spot = first_glyph(head)
                if spot:
                    page.spots[name] = (*spot, row)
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
            page.systems.append(System(min(ys), max(ys), min(xs), max(xs)))
        else:
            page.systems.append(System(0, 0, 0, 0))
    return page


class Engraver:
    """在后台线程里排版。只做最新的要求，旧的还没做完就不要了。

    结果放进 self.done：("size", 第几版, 页数)、("page", 第几版, 第几页, Page) 或 ("failed", 第几版, 说明)。
    """

    def __init__(self):
        self.asked, self.done = queue.Queue(), queue.Queue()
        self.latest = 0
        threading.Thread(target=self._run, daemon=True).start()

    def ask(self, root, width, scale, ink, paper, look_at=None):
        """排版 root；先画有 look_at 这个音的那一页。返回这一版的号码。"""
        self.latest += 1
        self.asked.put((self.latest, tidy(root), width, scale, ink, paper, look_at))
        return self.latest

    def _run(self):
        import resvg_py
        import verovio
        verovio.enableLog(verovio.LOG_OFF)
        tools, fonts = verovio.toolkit(), _fonts()
        while True:
            number, xml, width, scale, ink, paper, look_at = self.asked.get()
            if number != self.latest:
                continue
            try:
                tools.setOptions(dict(
                    pageWidth=round(width * 100 / scale), pageHeight=round(900 * 100 / scale), adjustPageHeight=True, scale=scale,
                    breaks="auto", header="none", footer="none", condense="none", systemDivider="none", mnumInterval=1,
                    pageMarginLeft=30, pageMarginRight=30, pageMarginTop=40, pageMarginBottom=40, svgViewBox=False))
                if not tools.loadData(xml):
                    raise ValueError("loadData")
                count = tools.getPageCount()
                self.done.put(("size", number, count))
                first = tools.getPageWithElement(look_at) - 1 if look_at else 0
                for i in sorted(range(count), key=lambda i: abs(i - first)):
                    if number != self.latest:
                        break
                    svg = tools.renderToSVG(i + 1)
                    page = read_svg(svg)
                    # 速度标记里的小音符用的是乐谱字体，换成普通字体里有的
                    svg = re.sub("[\\uE1D0-\\uE1FF\\uECA0-\\uECB6]", "♩", svg)
                    svg = svg.replace("<style", f'<style>svg{{color:{ink}}}</style><style', 1).replace("currentColor", ink)
                    page.image = bytes(resvg_py.svg_to_bytes(svg_string=svg, background=paper, **fonts))
                    self.done.put(("page", number, i, page))
            except Exception as e:
                self.done.put(("failed", number, str(e)))
