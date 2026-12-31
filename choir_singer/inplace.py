"""谱子上的文字：标题、作者、声部的名字、表情和速度的字、和弦、排练记号。

鼠标指着，字后面有浅蓝色的底；点一下选中；双击就在原来的地方改，回车确定，Esc 不改。
"""
import tkinter as tk
from dataclasses import dataclass
from dataclasses import field as part
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageFilter

from . import chords, fonts, heading
from .drawing import picture_of, width_of
from .harmony import parse, text_of
from .i18n import t
from .marks import set_rehearsal, set_words
from .system import Picture, density
from .theme import ACCENT, CARD, NOTES, blend, shade

WRITTEN = "words", "chord", "rehearsal"


@dataclass
class Spot:
    kind: str                                # heading、label、words、chord 或 rehearsal
    key: tuple                               # 是哪一个：重新排过以后，照它再找出来
    box: tuple = part(compare=False)        # 画布上的 左、上、右、下
    text: str = part(compare=False)         # 能改的字
    size: float = part(compare=False)
    side: str = part(compare=False, default="start")        # start 左边不动，往右变长；middle；end
    face: tuple = part(compare=False, default=(None, None))
    place: tuple = part(compare=False, default=None)         # 在第几页、第几行
    drawn: tuple = part(compare=False, default=None)         # 标题和作者：(整行字, 粗不粗, 画布上的 x, 中间的 y, 对齐)


def field(canvas, typed, face, s, justify="left"):
    """谱子上打字用的输入框：和谱子一样的底和字，没有边，外面的框由 Frame 画。"""
    entry = tk.Entry(canvas, textvariable=typed, font=face, relief="flat", borderwidth=0, highlightthickness=0, background=shade(CARD), foreground=shade(ACCENT),
                     insertbackground=shade(ACCENT), insertwidth=max(round(1.5 * s), 2), selectbackground=blend(shade(ACCENT), shade(CARD), .8),
                     selectforeground=shade(ACCENT), justify=justify)
    entry.face = face                        # Font 对象没人留着就失效了
    return entry


class Frame:
    """输入框外面的圆角框，带一点影子。"""

    def __init__(self, canvas, old, size, s):
        """old 是原来的字在哪里，先盖掉。"""
        self.canvas, self.size, self.s, self.picture = canvas, size, s, None
        left, top, right, bottom = old
        canvas.create_rectangle(left - 1, top, right + 1, bottom, fill=shade(CARD), width=0, tags="entry")
        self.item = canvas.create_image(0, 0, anchor="nw", tags="entry")

    def fit(self, x, y, wide):
        """框住从 x 开始、中间在 y、这么宽的输入框。"""
        n = density()
        side, up, soft = .45 * self.size + 3 * self.s, .72 * self.size + 2 * self.s, 6 * self.s
        w, h = round((wide + 2 * (side + soft)) * n), round(2 * (up + soft) * n)
        box = [soft * n, soft * n, w - soft * n, h - soft * n]
        image = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(image).rounded_rectangle([box[0], box[1] + 1.5 * n, box[2], box[3] + 1.5 * n], 6 * self.s * n, fill=(20, 28, 60, 70))
        image = image.filter(ImageFilter.GaussianBlur(2.2 * self.s * n))
        big = Image.new("RGBA", (w * 3, h * 3), (0, 0, 0, 0))
        ImageDraw.Draw(big).rounded_rectangle([v * 3 for v in box], 6 * self.s * n * 3, fill=shade(CARD), outline=shade(ACCENT), width=max(round(1.2 * self.s * n * 3), 3))
        image.alpha_composite(big.resize((w, h), Image.LANCZOS))
        self.picture = Picture(image, self.canvas)
        self.canvas.itemconfigure(self.item, image=self.picture)
        self.canvas.coords(self.item, round(x - side - soft), round(y - up - soft))


class Texts:
    def __init__(self, view):
        self.view = view
        self.over = self.chosen = None       # 鼠标指着的、选中的
        self.entry = None                    # 正在改：(输入框, Spot)
        self.pictures, self.shown = {}, None

    # ---------- 找 ----------
    def at(self, event):
        """鼠标指着哪一处文字。压在音符上的不算。"""
        view = self.view
        x, y = view.canvas.canvasx(event.x), view.canvas.canvasy(event.y)
        found = next((spot for spot in self.headings() if _inside(spot.box, x, y, .15 * view.gap)), None)
        if found or view._spot_at(event)[0]:
            return found
        i = view._page_at(y, x)
        if i is None:
            return None
        found = next((spot for spot in self.labels(i) if _inside(spot.box, x, y, .6 * view.gap)), None)
        if found:
            return found
        found = view._mark_at(event)
        return self._written(*found) if found and found[0].kind in WRITTEN else None

    def headings(self):
        """标题和作者每一行字。"""
        view, values = self.view, heading.read(self.view.app.document.root)
        for (_, (x, y), *_, (words, size, side, face, bold)), line in zip(view.heads, view.titles[1]):
            lines = heading.written(values, line.kind)
            if line.row >= len(lines):       # 谱子刚改过，画面还没有跟上
                continue
            wide, top = width_of(words, size, face), y - .34 * size
            left = x - {"middle": wide / 2, "end": wide}.get(side, 0)
            text = lines[line.row]
            if words != text and words.endswith(text):       # 前面自动写上的“作曲：”不能在这里改
                left += width_of(words[:-len(text)], size, face)
            yield Spot("heading", (line.kind, line.row), (left, top - .65 * size, x - {"middle": wide / 2, "end": wide}.get(side, 0) + wide, top + .65 * size), text, size,
                       side, face, drawn=(words, bold, x, top, side))

    def labels(self, i):
        """第 i 页左边声部的名字。"""
        view, page = self.view, self.view.pages[i]
        for kind, row, said, x0, y0, x1, y1 in page.marks:
            if kind != "label" or row >= len(page.systems):
                continue
            staff = view._staff_at(i, row, (y0 + y1) / 2)
            if staff:
                size = y1 - y0
                wide, middle = width_of(said, size, view.app.fonts), page.top + (y0 + y1) / 2
                yield Spot("label", (staff[0], i, row), (x1 - wide, middle - .65 * size, x1, middle + .65 * size), said, size, "end", view.app.fonts, (i, row))

    def _written(self, mark, i, drawn):
        view = self.view
        _, _, said, x0, y0, x1, y1 = drawn
        top, size = view.pages[i].top, y1 - y0
        if mark.kind == "rehearsal":
            size = min(size * .72, 2.6 * view.gap)
            return Spot("rehearsal", (mark, i), (x0, top + y0, x1, top + y1), mark.text, size, "middle", view.app.fonts, (i, drawn[1]))
        if mark.kind == "words":
            x1 = x0 + 1.08 * width_of(said, size, view.app.fonts)         # 谱子上是粗的斜体
        middle = top + (y0 + y1) / 2
        return Spot(mark.kind, (mark, i), (x0, middle - .65 * size, x1, middle + .65 * size), mark.text, size, "start", view.app.fonts, (i, drawn[1]))

    def lyric(self, name, verse):
        """一个音的第 verse 段歌词。"""
        view, i = self.view, self.view._page_of(name)
        if i is None or name not in view.app.document.notes:
            return None
        x, y, size = view._word_place(i, name, verse)
        text = view.app.document.lyric(name, verse)[0] or view._guess(name)
        wide = width_of(text.partition("=")[0], size, view.app.fonts)
        return Spot("lyric", (name, verse), (x, y - .65 * size, x + wide, y + .65 * size), text, size, "start", view.app.fonts, (i, view.pages[i].spots[name][2]))

    def _again(self, spot):
        """重新排过或者放大以后，它现在在哪里。"""
        view = self.view
        if spot.kind == "heading":
            return next((new for new in self.headings() if new == spot), None)
        if spot.kind == "lyric":
            return self.lyric(*spot.key)
        i = spot.key[1]
        if i >= len(view.pages):
            return None
        if spot.kind == "label":
            return next((new for new in self.labels(i) if new == spot), None)
        return next((self._written(spot.key[0], i, drawn) for drawn in view.pages[i].marks
                     if drawn[0] == spot.kind and view._written(i, drawn) == spot.key[0]), None)

    # ---------- 指着、选中 ----------
    def hover(self, spot):
        """字后面垫上浅蓝色，看得出能改。"""
        if spot and spot == self.chosen:     # 已经是蓝的了
            spot = None
        if spot and self.over and spot.box == self.over.box:
            return
        self.over = spot
        c = self.view.canvas
        c.delete("over")
        if spot and not self.entry:
            left, top, right, bottom = self._around(spot)
            wide, high = max(right - left, 1), max(bottom - top, 1)
            key = wide, high, shade(ACCENT)
            if key not in self.pictures:
                n = density()
                color = tuple(v // 257 for v in c.winfo_rgb(shade(ACCENT)))
                shape = Image.new("L", (wide * n * 3, high * n * 3), 0)
                ImageDraw.Draw(shape).rounded_rectangle([0, 0, wide * n * 3 - 1, high * n * 3 - 1], 5 * self.view.s * n * 3, fill=30)
                tint = Image.new("RGBA", (wide * n, high * n), (*color, 0))
                tint.putalpha(shape.resize(tint.size, Image.LANCZOS))
                self.pictures = {key: Picture(tint, c)}
            c.create_image(left, top, image=self.pictures[key], anchor="nw", tags="over")

    def _around(self, spot):
        pad = max(.35 * self.view.gap, 3)
        left, top, right, bottom = spot.box
        return round(left - pad), round(top), round(right + pad), round(bottom)

    def pick(self, spot):
        view = self.view
        view.typing = False
        if not spot:
            return
        view.select([])
        view._unpick()
        view.bow.clear()
        self.chosen = spot
        self.hover(None)
        view.app.tell(t("双击改字") if spot.kind == "label" else t("双击改字，按 Delete 去掉"))
        view._mark()

    def clear(self):
        """不选了。返回原来有没有选中。"""
        had, self.chosen = self.chosen, None
        return had is not None

    def draw(self):
        if self.chosen and not self.entry:
            now = self._again(self.chosen)
            if now:
                self._blue(now)

    def _blue(self, spot):
        """选中的字自己变成蓝色。"""
        view, (left, top, right, bottom), size = self.view, spot.box, spot.size
        if spot.kind == "heading":
            words, bold, x, y, side = spot.drawn
            n = density()
            self.shown = Picture(picture_of(words, size * n, spot.face, bold, shade(ACCENT), shade(CARD)), view.canvas)
            view.canvas.create_image(x + {"start": -2, "end": 2}.get(side, 0), y, image=self.shown, tags="mark", anchor={"start": "w", "middle": "center", "end": "e"}[side])
            return
        base = (top + bottom) / 2 + .33 * size           # 字的底线
        area = (left - .4 * size, base - .45 * size, right + .4 * size, base + .45 * size) if spot.kind != "rehearsal" else spot.box
        words = view._words_in(spot.place, area, spot.kind == "lyric")
        view._patch(spot.place, (left - .5 * size, top - .1 * size, right + .8 * size, bottom + .15 * size), words=words)
        if spot.kind == "rehearsal":
            view.canvas.create_rectangle(*spot.box, outline=shade(ACCENT), width=max(.15 * view.gap, 1), tags="mark")

    # ---------- 改 ----------
    def edit(self, spot=None):
        """在原来的地方放一个输入框。"""
        view, spot = self.view, spot or self.chosen
        spot = spot and self._again(spot)
        if not spot:
            return
        if view.app.blocked:
            view.app.tell(t("正在忙，等一下或者先点“停止”再改"))
            return
        if spot.kind == "lyric":
            view.select([spot.key[0]])
            view.write_words(spot.key[1])
            return
        view.close_entry()
        self.chosen = spot
        self.hover(None)
        c, text = view.canvas, spot.text.replace("♯", "#").replace("♭", "b") if spot.kind == "chord" else spot.text
        look = fonts.face(spot.face, text), -max(round(spot.size), 9)
        look = tkfont.Font(c, look)
        measure, typed = look.measure, tk.StringVar(c, text)
        left, top, right, bottom = spot.box
        middle, edge = (top + bottom) / 2, self._edge(spot)
        entry = field(c, typed, look, view.s, {"start": "left", "middle": "center", "end": "right"}[spot.side])
        entry.select_range(0, "end")
        entry.icursor("end")
        frame = Frame(c, (left, top, right, bottom), spot.size, view.s)
        box = c.create_window(0, middle, window=entry, anchor="w", tags="entry")

        def fit(*_):
            """框跟着字变宽。"""
            wide = round(max(measure(typed.get()), .8 * spot.size)) + 3
            start = max({"start": left, "middle": (left + right - wide) / 2, "end": right - wide + 2}[spot.side], edge)
            c.itemconfigure(box, width=wide)
            c.coords(box, start, middle)
            frame.fit(start, middle, wide)
        typed.trace_add("write", fit)
        entry.typed = typed
        fit()
        view._mark()
        c.update_idletasks()                 # 框真的放上去了才接得住键盘
        entry.focus_set()
        self.entry = entry, spot
        entry.bind("<Return>", lambda e: (self._enter(), "break")[1])
        entry.bind("<KP_Enter>", lambda e: (self._enter(), "break")[1])
        entry.bind("<Tab>", lambda e: (self._enter(), "break")[1])
        entry.bind("<Escape>", lambda e: (self.close(False), "break")[1])
        entry.bind("<FocusOut>", lambda e: self.close())
        view.app.tell(t("写例如 C、Am、F#m7、G/B，回车确定，Esc 不改") if spot.kind == "chord" else t("回车确定，Esc 不改"))

    def _edge(self, spot):
        """输入框最左能到哪里：纸的左边。"""
        pages = self.view.pages
        return pages[0 if spot.kind == "heading" else spot.key[1]].left + 2

    def _enter(self):
        """按了回车。和弦写得看不懂，就留着让人接着改。"""
        entry, spot = self.entry
        text = entry.get().strip()
        if spot.kind == "chord" and text and parse(text) is None:
            self.view.app.tell(t("看不懂这个和弦。要写成 C、F#m7、Bbmaj7、G/B 这样"))
            return
        self.close()

    def close(self, save=True):
        """收起输入框，字有变化就写进谱子。"""
        if not self.entry:
            return
        (entry, spot), self.entry = self.entry, None
        view, text = self.view, " ".join(entry.get().split())
        view.canvas.delete("entry")
        entry.destroy()
        view.canvas.focus_set()
        old = spot.text.replace("♯", "#").replace("♭", "b") if spot.kind == "chord" else spot.text
        if save and text != old and (text or spot.kind != "label"):
            self._change(spot, text)
        else:
            view._mark()

    def delete(self):
        """按了 Delete：去掉选中的文字。声部的名字不能没有。"""
        spot = self.chosen and self._again(self.chosen)
        if spot and spot.kind == "label":
            self.view.app.tell(t("要去掉声部，用“谱子 → 声部”"))
        elif spot and spot.kind == "lyric":
            name, verse = spot.key
            self.view._edit([name], lambda d: d.set_lyric(name, "", False, False, verse) and [], sound=False)
            self.clear()
            self.view._mark()
        elif spot:
            self._change(spot, "")

    def _change(self, spot, text):
        view, app = self.view, self.view.app
        self.chosen = None
        if spot.kind == "heading":
            kind, row = spot.key
            values = heading.read(app.document.root)
            lines = heading.written(values, kind)
            lines[row:row + 1] = [text] if text else []
            values[kind] = "\n".join(lines)
            if view._edit([True], lambda d: heading.write(d, values), sound=False) is not None:
                view.titles = None, []
                view._draw_heading()         # 字先换上，五线谱要不要挪随后就到
        elif spot.kind == "label":
            p, document = spot.key[0], app.document
            short = spot.text != document.title(p) and spot.text == document.short(p)
            if app.edit(lambda d: d.set_short(p, text) if short else d.rename(p, text), quick=False) is not None:
                self._over(spot, text)
                app.tell(t("声部改好了，不对的话按 Ctrl+Z 撤回"))
        else:
            mark = spot.key[0]
            change = {"words": lambda d: set_words(d, mark, text), "chord": lambda d: chords.set_chord(d, [], text, mark),
                      "rehearsal": lambda d: set_rehearsal(d, mark.start, text or None)}[spot.kind]
            if view._edit([True], change, sound=False, quick=spot.kind != "rehearsal") is not None:
                self._over(spot, text_of(parse(text)) if spot.kind == "chord" and text else text)
        view._mark()

    def _over(self, spot, text):
        """谱子重画要一小会儿，新的字先直接写上去。"""
        c, (left, top, right, bottom) = self.view.canvas, spot.box
        frame = spot.kind == "rehearsal"
        c.create_rectangle(left + 2 * frame, top + 2 * frame, right - 2 * frame, bottom - 2 * frame, fill=shade(CARD), width=0, tags="fresh")
        x, anchor = {"start": (left, "w"), "middle": ((left + right) / 2, "center"), "end": (right, "e")}[spot.side]
        c.create_text(x, (top + bottom) / 2, text=text, anchor=anchor, font=(fonts.face(spot.face, text), -max(round(spot.size), 1)), fill=shade(NOTES), tags="fresh")


def _inside(box, x, y, pad):
    left, top, right, bottom = box
    return left - pad <= x <= right + pad and top - pad / 2 <= y <= bottom + pad / 2
