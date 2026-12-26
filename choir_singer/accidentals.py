"""升降号的样子。改了音、新的谱子还没排好时，先用它画上去；形状和排版软件画的一样（Leipzig 字体，SIL 开放字体许可）。"""
import re
from functools import lru_cache

from PIL import Image, ImageDraw

_FLAT = ("M20 110Q74 137 113 137Q142 137 167 124Q190 112 194 86L198 61Q198 22 153 -28Q104 -81 88 -96L0 -175L0 469L20 469L20 110Z",
         "M90 106Q54 106 20 77L20 -117Q63 -74 91 -33Q123 16 123 51Q124 60 124 71Q124 89 113 101L105 104L90 106Z")
_MOVED = [re.sub(r"(-?\d+) (-?\d+)", lambda m: f"{int(m[1]) + 190} {m[2]}", path) for path in _FLAT]
SHAPES = {                                   # MusicXML 里的名字 -> (轮廓, 里面的洞)；y 朝上，1000 个单位是四格
    "sharp": (("M136 186L136 355L153 355L153 191L197 205L197 114L153 100L153 -65L197 -53L197 -144L153 -157L153 -312L136 -312L136 -162"
               "L60 -184L60 -339L43 -339L43 -190L0 -203L0 -113L43 -99L43 68L0 54L0 146L43 159L43 328L60 328L60 165L136 186Z",),
              ("M60 73L60 -94L136 -72L136 96L60 73Z",)),
    "flat": (_FLAT[:1], _FLAT[1:]),
    "natural": (("M0 -188L0 351L18 351L18 160L157 182Q157 182 157 -351L140 -351L140 -165L0 -188Z",), ("M18 -100L140 -83L140 93L18 74L18 -100Z",)),
    "double-sharp": (("M0 120L74 120L74 66L89 49L168 49L183 65L183 120L257 120L257 48L198 48L173 20L173 -18L198 -50L257 -50L257 -120L182 -120"
                      "L182 -65L168 -50L88 -50L74 -65L74 -120L0 -120L0 -48L60 -48L86 -18L86 20L58 49L0 49L0 120Z",), ()),
    "flat-flat": ((_FLAT[0], _MOVED[0]), (_FLAT[1], _MOVED[1]))}
WIDE = {"sharp": 197, "flat": 198, "natural": 157, "double-sharp": 257, "flat-flat": 388}
UNIT = 250                                   # 五线谱两条线之间是多少个单位


def _points(path):
    """轮廓上的点，弯的地方拆成几小段。"""
    points = []
    for kind, given in re.findall(r"([MLQ])([^MLQZ]*)", path):
        v = [int(x) for x in re.findall(r"-?\d+", given)]
        if kind == "Q":
            (x0, y0), (x1, y1, x2, y2) = points[-1], v
            points += [((1 - k) ** 2 * x0 + 2 * k * (1 - k) * x1 + k * k * x2, (1 - k) ** 2 * y0 + 2 * k * (1 - k) * y1 + k * k * y2)
                       for k in (.2, .4, .6, .8, 1)]
        else:
            points.append(tuple(v))
    return points


@lru_cache(32)
def draw(kind, gap):
    """升降号的样子（“L”图片，255 是墨）。gap 是五线谱两条线隔多少像素；左边贴着图片的边，它对着的那条线在 2 × gap 高的地方。"""
    fine = 4
    k = gap * fine / UNIT
    picture = Image.new("L", (round(WIDE[kind] * k) + 2 * fine, round(3.4 * gap * fine)))
    pen = ImageDraw.Draw(picture)
    for paths, ink in zip(SHAPES[kind], (255, 0)):
        for path in paths:
            pen.polygon([(x * k, 2 * gap * fine - y * k) for x, y in _points(path)], fill=ink)
    return picture.resize((picture.width // fine, picture.height // fine), Image.Resampling.BOX)
