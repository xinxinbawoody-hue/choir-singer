"""把排好的五线谱直接画到窗口里。

排版进程先把一行谱从 SVG 变成 Drawing：线条和符号记成 Skia 的一份“画法”，文字单独记下来。画法和大小无关，
所以放大缩小、翻页都是当场重画看得见的那一块，不用等图片，也不会模糊。
"""
import math
import re
import sys
import xml.etree.ElementTree as ET
from functools import lru_cache
from itertools import count
from pathlib import Path

import numpy as np
import skia
from PIL import Image

from .fonts import CHINESE, EDWIN, OWN, edwin
from .pieces import Piece

SIGN = "\u2060"                              # 发音提示前面那个看不见的字，见 hints
HINT = .8                                    # 发音提示是歌词的几倍大
ROOM = "\u2005\u2009"                       # Verovio 不知道汉字有多宽，留的位置不到一个字；后面垫一点空白才不会叠在一起。画的时候去掉

LINK = "{http://www.w3.org/1999/xlink}href"
BOLD, ITALIC = {"ending", "fing", "reh", "tempo"}, {"dir", "dynam", "mNum"}      # 和 Verovio 写在样式表里的一样
MUSIC = "Leland"                             # 音符的字体，速度记号里的小音符也用它
SERIF = "Times New Roman" if sys.platform in ("win32", "darwin") else "Liberation Serif"
SPARE = {"win32": ("Microsoft YaHei", "Segoe UI Symbol"), "darwin": ("PingFang SC", "Songti SC", "Apple Symbols")}.get(sys.platform, ())       # 字体里没有的字，先到这里面找


class Drawing:
    """一行谱怎么画，位置按没放大的一页来算。可以在进程之间传。"""

    def __init__(self, shapes, texts, ink, loose=None):
        """loose 是 (去掉能动的东西以后的 shapes, [Piece], 它们的变换, 每条五线谱的上下两条线)，改音符的时候才用。"""
        self.shapes, self.texts, self.ink, self.loose = shapes, texts, ink, loose
        self.ready = None                    # (字体, 画法)
        self.tints = {}                      # texts 里的第几个 -> 别的颜色

    def __getstate__(self):
        return self.shapes, self.texts, self.ink, self.loose

    def __setstate__(self, state):
        self.__init__(*state)

    def altered(self, change, tints={}):
        """能动的东西换过以后的样子。change 收到 ([Piece], 每条五线谱的上下两条线)，返回新的 [Piece]。tints 是哪几个字换颜色。"""
        base, pieces, matrix, staves = self.loose
        new = Drawing(None, self.texts, self.ink, (base, change(pieces, staves), matrix, staves))
        new.tints = dict(tints)
        return new

    def _draw_loose(self, canvas):
        base, pieces, matrix, _ = self.loose
        if base:
            canvas.drawPicture(skia.Picture.MakeFromData(skia.Data(base)))
        canvas.save()
        canvas.concat(skia.Matrix.MakeAll(*matrix))
        for p in pieces:
            color, n = skia.Color(*_rgb(p.color or self.ink)), p.numbers
            fill = skia.Paint(AntiAlias=True, Color=color)
            if p.shape == "glyph":
                canvas.save()
                canvas.translate(n[0], n[1])
                canvas.scale(n[2], n[2])
                canvas.drawPath(_glyph(*p.glyph), fill)
                canvas.restore()
                continue
            if p.shape == "poly":
                shape = skia.Path()
                shape.addPoly([skia.Point(*n[i:i + 2]) for i in range(0, len(n), 2)], True)
                canvas.drawPath(shape, fill)
                continue
            line = skia.Paint(AntiAlias=True, Color=color, Style=skia.Paint.kStroke_Style)
            if p.shape == "line":
                line.setStrokeWidth(n[4])
                canvas.drawLine(*n[:4], line)
            elif p.shape == "oval":
                shape = skia.Path()
                shape.addOval(skia.Rect(n[0] - n[2], n[1] - n[3], n[0] + n[2], n[1] + n[3]))
                line.setStrokeWidth(n[4])
                canvas.drawPath(shape, fill)
                canvas.drawPath(shape, line)
            else:
                line.setStrokeWidth(p.glyph[1])
                line.setStrokeCap(skia.Paint.kRound_Cap)
                line.setStrokeJoin(skia.Paint.kRound_Join)
                shape = read_path(p.glyph[0].format(*n))
                canvas.drawPath(shape, fill)
                canvas.drawPath(shape, line)
        canvas.restore()

    def picture(self, fonts, screen=True):
        """screen 是画到屏幕上：很细的中文字体描粗一点，不然字小的时候发灰。"""
        if self.ready is None or self.ready[0] != fonts:
            recorder = skia.PictureRecorder()
            canvas = recorder.beginRecording(skia.Rect(-1e5, -1e5, 1e5, 1e5))
            if self.shapes is None:
                self._draw_loose(canvas)
            else:
                canvas.drawPicture(skia.Picture.MakeFromData(skia.Data(self.shapes)))
            paint = skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(self.ink)))
            for k, (x, y, anchor, pieces) in enumerate(self.texts):
                _write(canvas, skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(self.tints[k]))) if k in self.tints else paint, x, y, anchor, pieces, fonts, screen)
            self.ready = fonts, recorder.finishRecordingAsPicture()
        return self.ready[1]


def paint(size, back, sheets, rows, fonts, over=None, room=None, veils=(), windows=False):
    """画一块画面，返回 PIL 的图片。windows 是颜色按蓝绿红排，给 system.put_pixels 用，返回的图片就不能要了。

    size 是宽和高。sheets 是看得见的纸：[(左, 上, 右, 下, 纸色, 边的颜色)]。rows 是 [(Drawing, 这一行的原点在画面里的 x、y, 放大多少)]。
    over 是最后盖在上面的 (skia.Picture, x, y, 放大多少)。room 是上次用过的 pixels，一帧一帧接着画的时候不用每次都要新的内存。
    """
    pixels = room if room is not None else np.empty((max(size[1], 1), max(size[0], 1), 4), np.uint8)
    canvas = skia.Surface(pixels, colorType=skia.kBGRA_8888_ColorType if windows else skia.kRGBA_8888_ColorType).getCanvas()
    canvas.clear(skia.Color(*_rgb(back)))
    for left, top, right, bottom, paper, edge in sheets:
        canvas.drawRect(skia.Rect(left, top, right, bottom), skia.Paint(Color=skia.Color(*_rgb(edge))))
        canvas.drawRect(skia.Rect(left + 1, top + 1, right - 1, bottom - 1), skia.Paint(Color=skia.Color(*_rgb(paper))))
    for drawing, x, y, scale in rows:
        canvas.save()
        canvas.translate(x, y)
        canvas.scale(scale, scale)
        canvas.drawPicture(drawing.picture(fonts))
        canvas.restore()
    _strips(canvas, veils)                   # 跟唱练习时，别的声部上面蒙一层半透明的纸色
    if over:
        canvas.translate(*over[1:3])
        canvas.scale(over[3], over[3])
        canvas.drawPicture(over[0])
    return _image(pixels)


def _image(pixels):
    """不用再抄一遍内存：PIL 的 RGB 本来就是四个字节一个点。"""
    return Image.frombuffer("RGB", pixels.shape[1::-1], pixels, "raw", "RGBX", 0, 1)


def knob(across, line, color, inside):
    """两头能拉的小圆点：直径、边的粗细、边和里面的颜色。"""
    size = round(across) + 3
    pixels = np.zeros((size, size, 4), np.uint8)
    canvas, middle = skia.Surface(pixels, colorType=skia.kRGBA_8888_ColorType).getCanvas(), size / 2
    for radius, look in (across / 2, color), (across / 2 - line, inside):
        canvas.drawCircle(middle, middle, radius, skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(look))))
    pixels[..., :3] = np.where(pixels[..., 3:] > 0, np.minimum(pixels[..., :3] * 255. / np.maximum(pixels[..., 3:], 1), 255), 0)      # 边上半透明的点，颜色还原
    return Image.fromarray(pixels, "RGBA")


def traced(lines, thick, color):
    """几条折线，边是透明的：(图片, 左, 上)。"""
    left, top = (math.floor(min(p[k] for line in lines for p in line) - thick - 1) for k in (0, 1))
    right, bottom = (math.ceil(max(p[k] for line in lines for p in line) + thick + 1) for k in (0, 1))
    pixels = np.zeros((bottom - top, right - left, 4), np.uint8)
    canvas = skia.Surface(pixels, colorType=skia.kRGBA_8888_ColorType).getCanvas()
    paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=thick, StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join)
    for line in lines:
        path = skia.Path()
        path.addPoly([skia.Point(x - left, y - top) for x, y in line], False)
        canvas.drawPath(path, paint)
    pixels[..., :3] = _rgb(color)
    return Image.fromarray(pixels, "RGBA"), left, top


def tinged(picture, ink, paper, color):
    """一小块图里的墨换成另一种颜色，纸和深浅都不变。"""
    ink, paper, color = (np.array(_rgb(v), np.float32) for v in (ink, paper, color))
    pixels = np.asarray(picture)[..., :3].astype(np.float32)
    part = np.clip(((pixels - paper) @ (ink - paper)) / float((ink - paper) @ (ink - paper)), 0, 1)[..., None] ** .6      # 细线变了颜色会显得淡，加深一点
    found = np.full((*pixels.shape[:2], 4), 255, np.uint8)
    found[..., :3] = paper + (color - paper) * part
    return _image(found)


def save(picture, path):
    """存成图片文件。_image 给的图片每个点多一个字节，PIL 存不了。"""
    Image.fromarray(np.asarray(picture)[..., :3].copy()).save(path)


def copied(items, fonts):
    """把画布上零散的东西记成一张 skia.Picture，放大缩小的时候跟着谱子一起变。

    items 是 [(polygon、line、oval 或 text, 坐标, 颜色, 边的颜色, 多粗, 虚线或者 (字, 大小, 对齐, 字体, 粗不粗))]。"""
    recorder = skia.PictureRecorder()
    canvas = recorder.beginRecording(skia.Rect(-1e6, -1e6, 1e6, 1e6))
    for kind, spots, fill, edge, width, more in items:
        if kind == "text":
            words, size, anchor, own, bold = more
            _write(canvas, skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(fill))), *spots, anchor, _split(words, size, own or fonts, bold), own or fonts, True)
            continue
        shape = skia.Path()
        if kind == "oval":
            shape.addOval(skia.Rect(*spots))
        else:
            shape.addPoly([skia.Point(*spots[i:i + 2]) for i in range(0, len(spots), 2)], kind == "polygon")
        if fill and kind != "line":
            canvas.drawPath(shape, skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(fill))))
        if edge or kind == "line":
            pen = skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(fill if kind == "line" else edge)), Style=skia.Paint.kStroke_Style, StrokeWidth=width)
            if more:
                pen.setPathEffect(skia.DashPathEffect.Make([v * width for v in more], 0))
            canvas.drawPath(shape, pen)
    return recorder.finishRecordingAsPicture()


def _strips(canvas, strips):
    """一条一条的颜色：[(左, 上, 右, 下, 颜色, 多浓)]。"""
    for left, top, right, bottom, color, part in strips:
        canvas.drawRect(skia.Rect(left, top, right, bottom), skia.Paint(Color=skia.ColorSetA(skia.Color(*_rgb(color)), round(255 * part))))


def save_pdf(path, pages, size, heads, fonts, title="", author="", marked=()):
    """存成 PDF。放大不会糊，字可以选中。

    pages 是每一页的 (Page, [(Drawing, 往下移多少)])。size 是纸的宽和高，单位是七十二分之一英寸。
    heads 是写在第一页上的字：[(x, 中间的 y, 多大, start、middle 或 end, 文字, 粗不粗, 用的字体)]。
    marked 是每一页 (音符下面垫的颜色, 上面蒙的颜色)，见 _strips。
    """
    stream = skia.DynamicMemoryWStream()
    document = skia.PDF.MakeDocument(stream, skia.PDF.Metadata(dict(Title=title, Author=author, Creator="Choir Singer")))
    for i, (page, rows) in enumerate(pages):
        canvas = document.beginPage(*size)
        canvas.scale(size[0] / page.width, size[0] / page.width)
        under, over = marked[i] if marked else ((), ())
        _strips(canvas, under)
        for drawing, down in rows:
            canvas.save()
            canvas.translate(0, down)
            canvas.drawPicture(drawing.picture(fonts, False))
            canvas.restore()
        _strips(canvas, over)
        for x, y, high, anchor, words, bold, own in [*(heads if i == 0 else ()), *numbered(i, pages, fonts)]:
            _write(canvas, skia.Paint(AntiAlias=True, Color=skia.ColorBLACK), x, y + .34 * high, anchor, _split(words, high, own, bold), own)
        document.endPage()
    document.close()
    Path(path).write_bytes(bytes(stream.detachAsData()))


def numbered(i, pages, fonts):
    """第 i 页的页数，写法和 save_pdf 的 heads 一样。"""
    from . import heading
    page = pages[i][0]
    edge = min((s.left for s in page.systems), default=heading.SIDE) if i else 0
    return [(*spot, fonts) for *spot, _ in heading.number(i, page.width, min(edge / heading.SIDE, 1.5 * page.big), page.big)]


def texts(heads):
    """标题和作者那几行字，记成一张 skia.Picture。heads 同 save_pdf。"""
    recorder = skia.PictureRecorder()
    canvas = recorder.beginRecording(skia.Rect(-1e6, -1e6, 1e6, 1e6))
    for x, y, high, anchor, words, bold, own in heads:
        _write(canvas, skia.Paint(AntiAlias=True, Color=skia.ColorBLACK), x, y + .34 * high, anchor, _split(words, high, own, bold), own)
    return recorder.finishRecordingAsPicture()


def page_pictures(pages, heads, fonts, scale=2):
    """每一页画成一张图片。pages 和 heads 同 save_pdf。scale 是比屏幕上大多少，A4 的两倍是每英寸 250 点左右。"""
    for i, (page, rows) in enumerate(pages):
        size = round(page.width * scale), round(page.height * scale)
        written = [*(heads if i == 0 else ()), *numbered(i, pages, fonts)]
        over = (texts(written), 0, 0, scale) if written else None
        yield paint(size, "#FFFFFF", [], [(drawing, 0, down * scale, scale) for drawing, down in rows], fonts, over)


def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


# ---------- 从 SVG 读出画法 ----------
NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")
NEEDS = {"M": 2, "L": 2, "C": 6, "S": 4, "Q": 4, "T": 2, "H": 1, "V": 1, "Z": 0}


def _numbers(text):
    return [float(x) for x in NUMBER.findall(text)]


def read_path(text):
    """SVG 的 d 变成 Skia 的路径。"""
    path, x, y, begin, handle, before = skia.Path(), 0.0, 0.0, (0.0, 0.0), (0.0, 0.0), ""
    for letter, rest in re.findall(r"([A-DF-Za-df-z])([^A-DF-Za-df-z]*)", text):
        kind, numbers = letter.upper(), _numbers(rest)
        if kind not in NEEDS:
            raise ValueError(f"path {letter}")
        step = NEEDS[kind]
        for k in range(0, max(len(numbers), 1), step or 1):
            p = numbers[k:k + step]
            if letter.islower():
                p = [p[0] + (x if kind == "H" else y)] if kind in "HV" else [v + (y if i % 2 else x) for i, v in enumerate(p)]
            if kind == "M" and k == 0:
                path.moveTo(*p)
                begin = tuple(p)
            elif kind in "ML":
                path.lineTo(*p)
            elif kind == "H":
                p = [p[0], y]
                path.lineTo(*p)
            elif kind == "V":
                p = [x, p[0]]
                path.lineTo(*p)
            elif kind in "CS":
                if kind == "S":              # 前一段的把手反过来接着用
                    p = [*((2 * x - handle[0], 2 * y - handle[1]) if before in ("C", "S") else (x, y)), *p]
                path.cubicTo(*p)
                handle = p[2], p[3]
            elif kind in "QT":
                if kind == "T":
                    p = [*((2 * x - handle[0], 2 * y - handle[1]) if before in ("Q", "T") else (x, y)), *p]
                path.quadTo(*p)
                handle = p[0], p[1]
            else:
                path.close()
                p = begin
            (x, y), before = p[-2:], kind
    return path


@lru_cache(2000)
def _glyph(text, transform):
    path = read_path(text)
    path.transform(_matrix(transform))
    return path


def _matrix(text):
    """SVG 的 transform。"""
    matrix = skia.Matrix()
    for kind, numbers in re.findall(r"(\w+)\(([^)]*)\)", text or ""):
        v = _numbers(numbers)
        if kind == "translate":
            matrix.preTranslate(v[0], v[1] if len(v) > 1 else 0)
        elif kind == "scale":
            matrix.preScale(v[0], v[1] if len(v) > 1 else v[0])
        elif kind == "rotate":
            matrix.preRotate(*v)
        elif kind == "matrix":
            matrix.preConcat(skia.Matrix.MakeAll(v[0], v[2], v[4], v[1], v[3], v[5], 0, 0, 1))
        else:
            raise ValueError(f"transform {kind}")
    return matrix


def read_row(head, row, ink):
    """head 是一页开头的定义和外框，row 是一行谱，都是 SVG 的文字。"""
    root = ET.fromstring(f'<svg xmlns:xlink="http://www.w3.org/1999/xlink">{head}{row}</g></svg></svg>')
    shapes, texts = _record(root, ink, {})
    found, matrix, staves = _find_loose(root)
    base = _record(root, ink, found)[0] if found else shapes
    return Drawing(shapes, texts, ink, (base, list(found.values()), matrix, staves))


KINDS = {"notehead": "head", "rest": "rest", "mRest": "rest", "stem": "stem", "flag": "flag", "accid": "sign", "dots": "dot", "ledgerLines": "ledger",
         "tie": "tie", "dynam": "dynam", "beam": "bar"}


def _find_loose(root):
    """能单独动的东西：({SVG 里的那一样: Piece}, 它们的变换（九个数）, 每条五线谱的上下两条线)。"""
    glyphs = {p.get("id"): p for p in root.iter("path") if p.get("id")}
    inner = next(e for e in root.iter("svg") if e.get("viewBox"))
    unit = float(inner.get("width")) / _numbers(inner.get("viewBox"))[2]
    found, staves, common, beams = {}, {}, [], count(1)

    def walk(e, owners, k, kind, beam, plain):
        name = (e.get("class") or "").split()[:1]
        name = name[0] if name else ""
        if e.tag in ("defs", "style", "desc", "text"):
            return
        if e.tag == "g" and e.get("transform"):
            plain = False
        if name == "staff":
            k += 1
            lines = [v[1] for x in e.findall("path") if len(v := _numbers(x.get("d"))) == 4 and v[1] == v[3]]
            if lines:
                low, high = staves.get(k, (min(lines), max(lines)))
                staves[k] = min(low, *lines), max(high, *lines)
        elif name == "chord":
            owners = tuple(n.get("id") for n in e.iter("g") if (n.get("class") or "").split()[:1] == ["note"])
        elif name in ("note", "rest", "mRest"):
            owners = e.get("id"),
        elif name in ("beam", "fTrem"):
            beam = beam or next(beams)
        kind = KINDS.get(name, None if name else kind)
        if kind and plain:
            shape = None
            if e.tag == "use":
                at = re.fullmatch(r"translate\((\S+),\s*(\S+)\) scale\((\S+),\s*(\S+)\)", e.get("transform") or "")
                glyph = glyphs.get((e.get(LINK) or e.get("href") or "")[1:])
                if at and at[3] == at[4] and glyph is not None and not e.get("x") and not e.get("y"):
                    shape = "glyph", tuple(map(float, at.groups()[:3])), (glyph.get("d"), glyph.get("transform"))
            elif e.tag == "path":
                numbers, width = _numbers(e.get("d")), float(e.get("stroke-width") or 1)
                if kind == "tie":
                    if len(numbers) == 14 and not e.get("stroke-dasharray"):
                        shape = "path", tuple(numbers), (NUMBER.sub("{}", e.get("d")), width)
                elif len(numbers) == 4:
                    shape = "line", (*numbers, width), ()
            elif e.tag == "polygon" and kind == "bar" and len(numbers := _numbers(e.get("points"))) == 8:
                shape = "poly", tuple(numbers), ()
            elif e.tag == "ellipse" and kind == "dot":
                shape = "oval", tuple(float(e.get(n) or 0) for n in ("cx", "cy", "rx", "ry")) + (float(e.get("stroke-width") or 1),), ()
            if shape:
                found[e] = Piece(kind, owners, k, *shape, beam if kind in ("stem", "bar") else 0)
        for child in e:
            walk(child, owners, k, kind, beam, plain)

    def measures(e, plain):
        """每一小节里的五线谱从头数起。"""
        for child in e:
            if (child.get("class") or "").split()[:1] == ["measure"]:
                k = -1
                for part in child:
                    here = (part.get("class") or "").split()[:1]
                    walk(part, (), k if here == ["staff"] else -1, None, 0, plain)
                    k += here == ["staff"]
            elif child.tag in ("g", "svg"):
                if (child.get("class") or "") == "page-margin":
                    common.append(child.get("transform") or "")
                    measures(child, plain)
                else:
                    measures(child, plain and not child.get("transform"))
    measures(inner, True)
    matrix = skia.Matrix.Concat(skia.Matrix.Scale(unit, unit), _matrix(common[0] if common else ""))
    return found, tuple(matrix.get(i) for i in range(9)), [staves[k] for k in sorted(staves)]


def _record(root, ink, without):
    """画成 Skia 的画法：(画法, 文字)。without 里的不画。"""
    glyphs = {p.get("id"): p for p in root.iter("path") if p.get("id")}
    inner = next(e for e in root.iter("svg") if e.get("viewBox"))
    _, _, wide, high = _numbers(inner.get("viewBox"))
    unit = float(inner.get("width")) / wide
    recorder, texts = skia.PictureRecorder(), []
    canvas = recorder.beginRecording(skia.Rect(-1e5, -1e5, 1e5, 1e5))
    fill = skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(ink)))
    line = skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(ink)), Style=skia.Paint.kStroke_Style)
    caps = {"round": skia.Paint.kRound_Cap, "square": skia.Paint.kSquare_Cap}
    joins = {"round": skia.Paint.kRound_Join, "bevel": skia.Paint.kBevel_Join}

    def draw(e, shape, filled=True):
        if filled and e.get("fill") != "none" and e.get("fill-opacity") != "0":
            canvas.drawPath(shape, fill)
        line.setStrokeWidth(float(e.get("stroke-width") or 1))
        line.setStrokeCap(caps.get(e.get("stroke-linecap"), skia.Paint.kButt_Cap))
        line.setStrokeJoin(joins.get(e.get("stroke-linejoin"), skia.Paint.kMiter_Join))
        dashes, pen = _numbers(e.get("stroke-dasharray") or ""), line
        if any(dashes):
            pen = skia.Paint(line)
            pen.setPathEffect(skia.DashPathEffect.Make(dashes * (1 + len(dashes) % 2), 0))
        canvas.drawPath(shape, pen)

    def walk(e, matrix, bold, italic):
        if e in without:
            return
        kinds = (e.get("class") or "").split()
        if "placeholder" in kinds or e.tag in ("defs", "style", "desc"):
            return
        if kinds and e.tag == "g":
            bold, italic = bold or kinds[0] in BOLD, italic or kinds[0] in ITALIC
            if kinds[0] == "label":
                bold = False
        moved = e.get("transform") and e.tag != "use"
        if moved:
            canvas.save()
            canvas.concat(_matrix(e.get("transform")))
            matrix = skia.Matrix.Concat(matrix, _matrix(e.get("transform")))
        if e.tag == "use":
            glyph = glyphs.get((e.get(LINK) or e.get("href") or "")[1:])
            if glyph is not None:
                canvas.save()
                canvas.concat(_matrix(e.get("transform")))
                canvas.translate(float(e.get("x") or 0), float(e.get("y") or 0))
                canvas.drawPath(_glyph(glyph.get("d"), glyph.get("transform")), fill)
                canvas.restore()
        elif e.tag == "path":
            text = e.get("d")
            straight = re.fullmatch(r"\s*M(\S+)[ ,](\S+) L(\S+)[ ,](\S+)\s*", text)
            # 大多数都是一条直线
            draw(e, skia.Path().moveTo(*map(float, straight.groups()[:2])).lineTo(*map(float, straight.groups()[2:])) if straight
                 else read_path(text), filled=not straight)
        elif e.tag in ("polygon", "polyline"):
            v = _numbers(e.get("points"))
            shape = skia.Path()
            shape.addPoly([skia.Point(*v[i:i + 2]) for i in range(0, len(v) - 1, 2)], e.tag == "polygon")
            draw(e, shape)
        elif e.tag in ("rect", "ellipse", "circle"):
            v = lambda *names: [float(e.get(n) or 0) for n in names]
            shape = skia.Path()
            if e.tag == "rect":
                shape.addRect(skia.Rect.MakeXYWH(*v("x", "y", "width", "height")))
            else:
                x, y, a, b = v("cx", "cy", "r", "r") if e.tag == "circle" else v("cx", "cy", "rx", "ry")
                shape.addOval(skia.Rect(x - a, y - b, x + a, y + b))
            draw(e, shape)
        elif e.tag == "text":
            _collect(e, matrix, bold, italic, texts)
        else:
            for child in e:
                walk(child, matrix, bold, italic)
        if moved:
            canvas.restore()
    base = skia.Matrix.Scale(unit, unit)
    canvas.concat(base)
    for child in inner:
        walk(child, base, False, False)
    return bytes(recorder.finishRecordingAsPicture().serialize()), texts


def _collect(text, matrix, bold, italic, texts):
    """一处文字：(x, y, 对齐, [(文字, 多大, 字体, 粗, 斜)])。里面单独写了位置的，从那里另起一处。"""
    spots = []

    def walk(e, size, family, bold, italic):
        size = float((e.get("font-size") or f"{size}").removesuffix("px"))
        family = (e.get("font-family") or family or "").split(",")[0].strip("' ") or None
        bold = {"bold": True, "normal": False}.get(e.get("font-weight"), bold)
        italic = {"italic": True, "normal": False}.get(e.get("font-style"), italic)
        if e.get("x") is not None and e.get("y") is not None or not spots:
            point = matrix.mapXY(float(e.get("x") or 0), float(e.get("y") or 0))
            spots.append((point.x(), point.y(), e.get("text-anchor") or text.get("text-anchor") or "start", []))

        def add(words):
            if words and not ("\n" in words and not words.strip()):      # 只是为了排得好看的空白
                part = HINT if words.startswith(SIGN) else 1         # 发音提示写小一点
                spots[-1][3].append((re.sub(r"\s+", " ", words.replace(ROOM, "").replace(SIGN, "")), part * size * matrix.getScaleX(), family, bold, italic or words.startswith(SIGN * 2)))
        add(e.text)
        for child in e:
            walk(child, size, family, bold, italic)
            add(child.tail)
    walk(text, 0, None, bold, italic)
    texts.extend(spot for spot in spots if spot[3])


# ---------- 文字 ----------
@lru_cache(1)
def _manager():
    return skia.FontMgr()


@lru_cache(200)
def _face(name, files, bold, italic):
    """按名字找字体；系统里找不到，就从文件里找。"""
    if name in (EDWIN, MUSIC):
        return skia.Typeface.MakeFromFile(edwin(bold, italic) if name == EDWIN else str(OWN / "Leland.otf"))
    style = skia.FontStyle(skia.FontStyle.kBold_Weight if bold else skia.FontStyle.kNormal_Weight, skia.FontStyle.kNormal_Width,
                           skia.FontStyle.kItalic_Slant if italic else skia.FontStyle.kUpright_Slant)
    found = _manager().matchFamilyStyle(name, style)
    for file in files if found is None or found.getFamilyName() != name else ():
        for index in range(12):
            face = skia.Typeface.MakeFromFile(file, index)
            if face is None:
                break
            if face.getFamilyName() == name:
                return face
    return found


@lru_cache(5000)
def _face_for(letter, name, files, bold, italic):
    """写这个字用的字体：先用指定的，里面没有就找别的。"""
    for other in (name, EDWIN, SERIF, *SPARE):
        face = _face(other, files if other == name else (), bold, italic)
        if face is not None and (face.unicharToGlyph(ord(letter)) or letter == " "):
            return face
    style = skia.FontStyle.Bold() if bold else skia.FontStyle.Normal()
    return _manager().matchFamilyStyleCharacter("", style, ["zh-Hans"], ord(letter)) or _face(SERIF, (), bold, italic) or skia.Typeface()


def _split(words, size, fonts, bold):
    """一行字分成汉字和别的字，各用各的字体。"""
    return [(part, size, fonts[0][0] if fonts[0] and CHINESE.match(part) else None, bold, False) for part in re.split(f"({CHINESE.pattern})", words) if part]


def width_of(words, size, fonts):
    """一行字有多宽。"""
    return _lay(_split(words, size, fonts, False), fonts)[1]


def picture_of(words, size, fonts, bold, ink, paper):
    """一行字画成图片，四周刚好包住，左右各多留 2。"""
    laid, wide = _lay(_split(words, size, fonts, bold), fonts)
    pixels = np.empty((max(round(size * 1.3), 1), max(round(wide) + 4, 1), 4), np.uint8)
    canvas = skia.Surface(pixels, colorType=skia.kRGBA_8888_ColorType).getCanvas()
    canvas.clear(skia.Color(*_rgb(paper)))
    _draw_words(canvas, skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(ink))), 2, pixels.shape[0] / 2 + .34 * size, laid, True)
    return _image(pixels)


def _write(canvas, paint, x, y, anchor, pieces, fonts, screen=False):
    laid, wide = _lay(pieces, fonts)
    _draw_words(canvas, paint, x - {"middle": wide / 2, "end": wide}.get(anchor, 0), y, laid, screen)


THIN = re.compile("SimSun|Song|Fang|Kai", re.I)              # 笔画很细的中文字体


def _draw_words(canvas, paint, x, y, laid, screen):
    for words, at, font in laid:
        pen = paint
        if screen and font.getSize() and CHINESE.search(words) and THIN.search(font.getTypeface().getFamilyName()):
            pen = skia.Paint(paint)
            pen.setStyle(skia.Paint.kStrokeAndFill_Style)
            pen.setStrokeWidth(.018 * font.getSize())
        canvas.drawString(words, x + at, y, font, pen)


def _lay(pieces, fonts):
    """每一段字用什么字体、从哪里开始：([(文字, x, 字体)], 一共多宽)。"""
    chosen = {font[0]: font[1] for font in fonts if font}
    english = fonts[1][0] if fonts[1] else EDWIN
    runs = []
    for words, size, family, bold, italic in pieces:
        name = family if family in chosen or family == MUSIC else english
        for letter in words:
            face = _face_for(letter, name, tuple(chosen.get(name, ())), bold, italic)
            if runs and runs[-1][1] is face and runs[-1][2] == size:
                runs[-1][0] += letter
            else:
                runs.append([letter, face, size, bold and not face.isBold(), italic and not face.isItalic()])
    laid, wide = [], 0
    for words, face, size, heavy, slanted in runs:
        font = skia.Font(face, size)
        font.setSubpixel(True)
        font.setLinearMetrics(True)
        font.setHinting(skia.FontHinting.kNone)
        font.setEdging(skia.Font.Edging.kAntiAlias)
        font.setEmbolden(heavy)
        font.setSkewX(-.2 if slanted else 0)
        laid.append((words, wide, font))
        bounds = skia.Rect()
        width = font.measureText(words, bounds=bounds)
        wide += bounds.right() if words == "♩" else width            # 这个符号在很多字体里占一个汉字那么宽
    return laid, wide
