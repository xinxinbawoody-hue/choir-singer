"""把排好的五线谱直接画到窗口里。

排版进程先把一行谱从 SVG 变成 Drawing：线条和符号记成 Skia 的一份“画法”，文字单独记下来。画法和大小无关，
所以放大缩小、翻页都是当场重画看得见的那一块，不用等图片，也不会模糊。
"""
import re
import sys
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

import numpy as np
import skia
from PIL import Image

from .fonts import CHINESE

ROOM = "\u2005\u2009"                       # Verovio 不知道汉字有多宽，留的位置不到一个字；后面垫一点空白才不会叠在一起。画的时候去掉

LINK = "{http://www.w3.org/1999/xlink}href"
BOLD, ITALIC = {"ending", "fing", "reh", "tempo"}, {"dir", "dynam", "mNum"}      # 和 Verovio 写在样式表里的一样
SERIF = "Times New Roman" if sys.platform in ("win32", "darwin") else "Liberation Serif"
SPARE = {"win32": ("Microsoft YaHei", "Segoe UI Symbol"), "darwin": ("PingFang SC", "Songti SC", "Apple Symbols")}.get(sys.platform, ())       # 字体里没有的字，先到这里面找


class Drawing:
    """一行谱怎么画，位置按没放大的一页来算。可以在进程之间传。"""

    def __init__(self, shapes, texts, ink):
        self.shapes, self.texts, self.ink = shapes, texts, ink
        self.ready = None                    # (字体, 画法)

    def __getstate__(self):
        return self.shapes, self.texts, self.ink

    def __setstate__(self, state):
        self.__init__(*state)

    def picture(self, fonts):
        if self.ready is None or self.ready[0] != fonts:
            recorder = skia.PictureRecorder()
            canvas = recorder.beginRecording(skia.Rect(-1e5, -1e5, 1e5, 1e5))
            canvas.drawPicture(skia.Picture.MakeFromData(skia.Data(self.shapes)))
            paint = skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(self.ink)))
            for x, y, anchor, pieces in self.texts:
                _write(canvas, paint, x, y, anchor, pieces, fonts)
            self.ready = fonts, recorder.finishRecordingAsPicture()
        return self.ready[1]


def paint(size, back, sheets, rows, fonts):
    """画一块画面，返回 PIL 的图片。

    size 是宽和高。sheets 是看得见的纸：[(左, 上, 右, 下, 纸色, 边的颜色)]。rows 是 [(Drawing, 这一行的原点在画面里的 x、y, 放大多少)]。
    """
    pixels = np.empty((max(size[1], 1), max(size[0], 1), 4), np.uint8)
    canvas = skia.Surface(pixels, colorType=skia.kRGBA_8888_ColorType).getCanvas()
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
    return Image.fromarray(pixels[:, :, :3])


def save_pdf(path, pages, size, heads, fonts, title="", author=""):
    """存成 PDF。放大不会糊，字可以选中。

    pages 是每一页的 (Page, [(Drawing, 往下移多少)])。size 是纸的宽和高，单位是七十二分之一英寸。
    heads 是写在第一页上的字：[(x, 中间的 y, 多大, start、middle 或 end, 文字, 粗不粗)]。
    """
    stream = skia.DynamicMemoryWStream()
    document = skia.PDF.MakeDocument(stream, skia.PDF.Metadata(dict(Title=title, Author=author, Creator="Choir Singer")))
    for i, (page, rows) in enumerate(pages):
        canvas = document.beginPage(*size)
        canvas.scale(size[0] / page.width, size[0] / page.width)
        for drawing, down in rows:
            canvas.save()
            canvas.translate(0, down)
            canvas.drawPicture(drawing.picture(fonts))
            canvas.restore()
        for x, y, high, anchor, words, bold in heads if i == 0 else ():
            pieces = [(part, high, fonts[0][0] if fonts[0] and CHINESE.match(part) else None, bold, False)
                      for part in re.split(f"({CHINESE.pattern})", words) if part]
            _write(canvas, skia.Paint(AntiAlias=True, Color=skia.ColorBLACK), x, y + .34 * high, anchor, pieces, fonts)
        document.endPage()
    document.close()
    Path(path).write_bytes(bytes(stream.detachAsData()))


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
    return Drawing(bytes(recorder.finishRecordingAsPicture().serialize()), texts, ink)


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
                spots[-1][3].append((re.sub(r"\s+", " ", words.replace(ROOM, "")), size * matrix.getScaleX(), family, bold, italic))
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
    for other in (name, SERIF, *SPARE):
        face = _face(other, files if other == name else (), bold, italic)
        if face is not None and (face.unicharToGlyph(ord(letter)) or letter == " "):
            return face
    style = skia.FontStyle.Bold() if bold else skia.FontStyle.Normal()
    return _manager().matchFamilyStyleCharacter("", style, ["zh-Hans"], ord(letter)) or _face(SERIF, (), bold, italic) or skia.Typeface()


def _write(canvas, paint, x, y, anchor, pieces, fonts):
    chosen = {font[0]: font[1] for font in fonts if font}
    english = fonts[1][0] if fonts[1] else SERIF
    runs = []
    for words, size, family, bold, italic in pieces:
        name = family if family in chosen else english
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
    x -= {"middle": wide / 2, "end": wide}.get(anchor, 0)
    for words, at, font in laid:
        canvas.drawString(words, x + at, y, font, paint)
