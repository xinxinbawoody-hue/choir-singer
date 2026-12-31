"""“记号”和“反复”面板里面的东西：窄窄的一条。常用的画成小图标，一直露着；别的按类收起，点一下类名才展开。

说明平时不显示，鼠标停在上面才出来。
"""
import tkinter as tk
import tkinter.font as tkfont

import numpy as np
import skia

from .drawing import MUSIC, _face, _image, _rgb
from .popup import Sheet
from .system import Picture, density, veil
from .theme import ACCENT, CARD, EDGE, FONT, INK, QUIET, SOFT, shade

WIDE, EDGES, GAP = 236, 9, 4                 # 面板多宽，两边留多少，按钮之间空多少
ICONS = 6                                    # 图标一行几个
WAIT = 450                                   # 鼠标停多久才出来说明（毫秒）
LETTERS = {"p": "\ue520", "m": "\ue521", "f": "\ue522", "s": "\ue524", "z": "\ue525"}        # 强弱记号用乐谱字体里的字母
SIGNS = {"断音": ("\ue0a4", "\ue4a2"), "重音": ("\ue4a0",), "延长记号": ("\ue4c0",), "换气": ("\ue4ce",), "短倚音": ("\ue560",), "颤音": ("\ue566",), "加踏板线": ("\ue650",),
         "三连音": ("\ue883",)}
BIG = {"三连音": 23, "短倚音": 19, "加踏板线": 19, "换气": 28}
opened = {}                                  # 哪个面板里展开着哪一类


def icon(name, wide, high, scale, ink, back):
    """一个图标的图片。name 是中文名字或者 pp、mf 这样的强弱。"""
    k = scale * density()
    pixels = np.empty((round(high * density()), round(wide * density()), 4), np.uint8)
    canvas = skia.Surface(pixels, colorType=skia.kRGBA_8888_ColorType).getCanvas()
    canvas.clear(skia.Color(*_rgb(back)))
    canvas.translate(pixels.shape[1] / 2, pixels.shape[0] / 2)
    canvas.scale(k, k)
    pen = skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(ink)))
    line = skia.Paint(AntiAlias=True, Color=skia.Color(*_rgb(ink)), Style=skia.Paint.kStroke_Style, StrokeWidth=1.4, StrokeCap=skia.Paint.kRound_Cap)
    if name in ("渐强", "渐弱"):
        tip = -9 if name == "渐强" else 9
        for y in (-4, 4):
            canvas.drawLine(tip, 0, -tip, y, line)
    elif name == "连音线":
        bow = skia.Path()
        bow.moveTo(-10, 3)
        bow.cubicTo(-5, -6, 5, -6, 10, 3)
        bow.cubicTo(5, -3.4, -5, -3.4, -10, 3)
        canvas.drawPath(bow, pen)
    elif name == "写文字":
        font = skia.Font(_face("Edwin", (), False, True), 18)
        canvas.drawString("T", -7, 6, font, pen)
    else:
        font = skia.Font(_face(MUSIC, (), False, False), BIG.get(name, 24))
        font.setSubpixel(True)
        rows = [SIGNS[name]] if name in SIGNS and name != "断音" else [("".join(LETTERS[x] for x in name),)] if name not in SIGNS else [("\ue0a4",), ("\ue4a2",)]
        for i, (words,) in enumerate(rows):
            box = skia.Rect()
            font.measureText(words, bounds=box)
            canvas.drawString(words, -box.centerX(), -box.centerY() + (0 if len(rows) == 1 else (-3.5, 6)[i]), font, pen)
    return _image(pixels)


class Palette(Sheet):
    def fill(self, name, groups, common=()):
        """groups 是 [(类名, 说明, [(名字, 做什么) 或 (名字, 做什么, 说明)])]；common 是 [(图标, 名字)]，一直露着。

        没有 common 就全都展开。"""
        self.name, self.groups, self.common, self.marked = name, groups, common, None
        self.hint, self.waiting = None, None
        self.board = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.board.pack(fill="both", expand=True)
        self.board.bind("<Motion>", lambda e: self._point(self._spot(e.x, e.y)))
        self.board.bind("<Leave>", lambda e: self._point(None))
        self.board.bind("<ButtonRelease-1>", self._release)
        self.draw()

    def fold(self, limit):
        """本来就矮，不用分栏。"""

    def draw(self):
        c, px = self.board, lambda n: round(n * self.s)
        self._quiet()
        c.delete("all")
        self.spots, self.lit, self.tips, self.pictures = [], None, [], []
        c.configure(background=shade(CARD), cursor="")
        small = tkfont.Font(c, (FONT, -px(12)))
        about = {item[0]: (item[1], item[2] if len(item) > 2 else tip) for _, tip, items in self.groups for item in items}
        cell, tall, y = (WIDE - 2 * EDGES - (ICONS - 1) * GAP) / ICONS, 31, EDGES
        for i, (kind, name, *action) in enumerate(self.common):
            x, top = EDGES + i % ICONS * (cell + GAP), y + i // ICONS * (tall + GAP)
            action, tip = (action[0], self.groups[0][1]) if action else about[name]
            box = px(x), px(top), px(x + cell), px(top + tall)
            self._put(box, action, name, tip)
            for color in QUIET, EDGE:
                self.pictures.append(Picture(icon(kind, box[2] - box[0], box[3] - box[1], self.s, shade(INK), shade(color)), c))
            c.create_image(box[0], box[1], image=str(self.pictures[-2]), activeimage=str(self.pictures[-1]), anchor="nw")
            self._ring(name, box)
        if self.common:
            y += -(-len(self.common) // ICONS) * (tall + GAP) + 3
        line = small.metrics("linespace") / self.s
        for title, tip, items in self.groups:
            shown = not self.common or opened.get(self.name) == title
            if self.common:
                box = px(4), px(y), px(WIDE - 4), px(y + line + 9)
                self._put(box, lambda title=title: self._turn(title), title, tip, CARD, QUIET)
                middle, x, r = (box[1] + box[3]) / 2, px(EDGES + 6), 3.4 * self.s
                spots = (x - r, middle - r / 2, x, middle + r / 2, x + r, middle - r / 2) if shown else (x - r / 2, middle - r, x + r / 2, middle, x - r / 2, middle + r)
                c.create_line(*spots, fill=shade(SOFT), width=max(1.3 * self.s, 1), capstyle="round")
                c.create_text(px(EDGES + 16), middle, text=title, font=small, fill=shade(INK), anchor="w")
                y += line + 11
            elif title:
                c.create_text(px(EDGES + 1), px(y), text=title, font=small, fill=shade(SOFT), anchor="nw")
                y += line + 6
            if not shown:
                continue
            x, y = EDGES, y + 2
            for name, action, *own in items:
                wide = max(small.measure(name) / self.s + 15, 30)
                if x > EDGES and x + wide > WIDE - EDGES:
                    x, y = EDGES, y + line + 10 + GAP
                box = px(x), px(y), px(min(x + wide, WIDE - EDGES)), px(y + line + 10)
                self._put(box, action, name, own[0] if own else tip)
                c.create_text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, text=name, font=small, fill=shade(INK))
                self._ring(name, box)
                x += wide + GAP
            y += line + 10 + 8
        c.configure(width=px(WIDE), height=px(y + 3))

    def _put(self, box, action, name, tip, rest=QUIET, lit=EDGE):
        self._button(box, action, rest, lit, name)
        self.tips.append((name, tip))

    def _ring(self, name, box):
        """从“找功能”来的：把找的那个圈出来。"""
        if name == self.marked:
            w = max(round(2 * self.s), 1)
            self.board.create_rectangle(box[0] + w // 2, box[1] + w // 2, box[2] - w // 2 - 1, box[3] - w // 2 - 1, outline=shade(ACCENT), width=w)

    def _turn(self, title):
        """展开这一类，别的收起；再点一次收起来。"""
        opened[self.name] = None if opened.get(self.name) == title else title
        self.draw()

    def point_out(self, name):
        """圈出这个按钮；它在收着的类里就展开。"""
        self.marked = name
        if name not in [x[1] for x in self.common]:
            opened[self.name] = next((title for title, _, items in self.groups if any(item[0] == name for item in items)), opened.get(self.name))
        self.draw()

    # ---------- 停上去才出来的说明 ----------
    def _point(self, k):
        if k != self.lit:
            self._quiet()
            super()._point(k)
            if k is not None:
                self.waiting = self.after(WAIT, self._explain, k)

    def _quiet(self):
        if self.waiting:
            self.after_cancel(self.waiting)
        if self.hint:
            self.hint.destroy()
        self.waiting = self.hint = None

    def _explain(self, k):
        self.waiting, (name, tip) = None, self.tips[k]
        px = lambda n: round(n * self.s)
        box = self.hint = tk.Toplevel(self, background=shade(CARD), highlightthickness=1, highlightbackground=shade(EDGE))
        box.withdraw()
        box.overrideredirect(True)
        box.transient(self.winfo_toplevel())
        words = tk.Frame(box, background=shade(CARD))
        words.pack(padx=px(9), pady=px(6))
        for text, size, ink in (name, 12, INK), (tip, 11, SOFT):
            if text:
                tk.Label(words, text=text, font=(FONT, -px(size)), foreground=shade(ink), background=shade(CARD), justify="left", wraplength=px(230), borderwidth=0).pack(anchor="w", pady=1)
        box.update_idletasks()
        spot, left, top = self.spots[k][0], self.board.winfo_rootx(), self.board.winfo_rooty()
        wide = box.winfo_reqwidth()
        x = left - wide - px(8)              # 放在面板旁边，不挡住别的按钮
        if x < self.winfo_vrootx():
            x = left + self.board.winfo_width() + px(8)
        box.geometry(f"+{x}+{top + spot[1]}")
        veil(box)
        box.deiconify()
        box.lift()

    def _release(self, event):
        self._quiet()
        super()._release(event)

    def destroy(self):
        self._quiet()
        super().destroy()
