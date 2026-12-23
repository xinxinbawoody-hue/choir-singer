"""左边一栏：每个声部的名字、声音、音量、人数、静音和独奏。整栏画在一块画布上，所以滚动时不会留下重影。"""
import math
import tkinter as tk
from tkinter.font import Font

import customtkinter as ctk
from customtkinter.windows.widgets.core_widget_classes import DropdownMenu

from .i18n import t
from .theme import CARD, EDGE, FONT, INK, ON_ACCENT, QUIET, QUIET_PRESSED, SOFT, blend, shade
from .timeline import ROW

WIDTH = 286
MENU = (10, 44, 168, 78)                     # 一行里各个控件的位置：左、上、右、下（按 100% 缩放）
MUTE, SOLO = (216, 10, 242, 34), (246, 10, 272, 34)
SLIDER = (180, 42, 272, 58)
FEWER, MORE = (180, 63, 202, 85), (250, 63, 272, 85)
RESET = (10, 80, 168, 98)
LOUDEST = 2.0
CROWD = 16                                   # 一条线最多几个人


class Headers:
    def __init__(self, parent, rows, on_voice, on_mix, on_reset, on_volume):
        self.rows, self.on_voice, self.on_mix, self.on_reset, self.on_volume = rows, on_voice, on_mix, on_reset, on_volume
        self.s = ctk.ScalingTracker.get_widget_scaling(parent)
        self.held = self.over = self.menu = None
        self.canvas = tk.Canvas(parent, width=round(WIDTH * self.s), height=10, highlightthickness=0, borderwidth=0)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Double-Button-1>", self._double)
        self.canvas.bind("<Motion>", self._hover)
        self.canvas.bind("<Leave>", lambda e: self._point_at(None))
        ctk.AppearanceModeTracker.add(lambda mode: self.canvas.winfo_exists() and self.redraw(), self.canvas)
        self.redraw()

    # ---------- 画图 ----------
    def redraw(self):
        self.canvas.delete("all")
        self.canvas.configure(background=shade(CARD), scrollregion=(0, 0, WIDTH * self.s, ROW * len(self.rows) * self.s))
        for row in self.rows:
            self.refresh(row)

    def refresh(self, row):
        r, s = self.rows.index(row), self.s
        tag, top = f"row{r}", r * ROW
        self.canvas.delete(tag)
        font = lambda size, *style: (FONT, -round(size * s), *style)
        text = lambda x, y, words, color, size, *style, **kw: self.canvas.create_text(
            x * s, (top + y) * s, text=words, fill=shade(color), font=font(size, *style), tags=tag, **{"anchor": "w", **kw})
        if r:
            self.canvas.create_line(0, top * s, WIDTH * s, top * s, fill=shade(EDGE), tags=tag)

        name = Font(self.canvas, font(14, "bold"))
        pitches = Font(self.canvas, font(11)).measure(row.range) / s
        shown = fit(row.line.name, lambda words: name.measure(words) / s, MUTE[0] - 26 - pitches)
        text(12, 22, shown, row.color, 14, "bold")
        text(20 + name.measure(shown) / s, 23, row.range, SOFT, 11)

        for box, letter, on in ((MUTE, "M", row.muted), (SOLO, "S", row.solo)):
            self._box(box, top, row.color if on else self._shade_of(r, box), 6, tag)
            text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, letter, ON_ACCENT if on else SOFT, 11, "bold", anchor="center")

        ink = blend(shade(INK), shade(QUIET), .55) if row.locked else shade(INK)
        self._box(MENU, top, self._shade_of(r, MENU), 8, tag)
        size = Font(self.canvas, font(13))
        label = text(MENU[0] + 9, 61, fit(row.voice_name, lambda words: size.measure(words) / s, 122), INK, 13)
        self.canvas.itemconfigure(label, fill=ink)
        x, y = MENU[2] - 16, top + 60
        self.canvas.create_line((x - 5) * s, (y - 2) * s, x * s, (y + 3) * s, (x + 5) * s, (y - 2) * s, fill=ink, width=2 * s,
                                capstyle="round", joinstyle="round", tags=tag)

        left, right, middle = SLIDER[0] + 4, SLIDER[2] - 4, (top + 50) * s
        knob = left + (right - left) * row.volume / LOUDEST
        for a, b, color, thick in ((left, right, QUIET, 4), (left, knob, row.color, 4)):
            self.canvas.create_line(a * s, middle, b * s, middle, fill=shade(color), width=thick * s, tags=tag)
        self.canvas.create_line(knob * s, middle - 5 * s, knob * s, middle + 5 * s, fill=shade(row.color), width=8 * s,
                                capstyle="round", tags=tag)
        across = (SLIDER[0] + SLIDER[2]) / 2
        if not row.line.piano:
            for box, sign in ((FEWER, "－"), (MORE, "＋")):
                self._box(box, top, self._shade_of(r, box), 6, tag)
                text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, sign, INK, 11, anchor="center")
            text(across, 74, t("{count} 人", count=row.people), INK, 11, anchor="center")
        text(across, 72 if row.line.piano else 96, decibels(row.volume), SOFT, 11, anchor="center")
        if row.edited:
            text(12, 89, t("恢复谱面力度"), INK if self.over == (r, RESET) else SOFT, 11)

    def _shade_of(self, r, box):
        return QUIET_PRESSED if self.over == (r, box) and not (box == MENU and self.rows[r].locked) else QUIET

    def _box(self, box, top, color, radius, tag):
        """圆角方块。"""
        a, b, c, d = (v * self.s for v in (box[0], box[1] + top, box[2], box[3] + top))
        k = radius * 1.7 * self.s
        self.canvas.create_polygon(a + k, b, a + k, b, c - k, b, c - k, b, c, b, c, b + k, c, b + k, c, d - k, c, d - k, c, d,
                                   c - k, d, c - k, d, a + k, d, a + k, d, a, d, a, d - k, a, d - k, a, b + k, a, b + k, a, b,
                                   smooth=True, fill=shade(color), tags=tag)

    # ---------- 鼠标 ----------
    def _find(self, event):
        """鼠标在第几行的哪个控件上。"""
        x, y = event.x / self.s, self.canvas.canvasy(event.y) / self.s
        r = int(y // ROW)
        if not 0 <= r < len(self.rows):
            return None
        for box in (MUTE, SOLO, MENU, SLIDER) + (() if self.rows[r].line.piano else (FEWER, MORE)) + ((RESET,) if self.rows[r].edited else ()):
            if box[0] <= x <= box[2] and box[1] <= y - r * ROW <= box[3]:
                return r, box
        return None

    def _hover(self, event):
        self._point_at(self._find(event))

    def _point_at(self, target):
        if target == self.over:
            return
        changed = {x[0] for x in (self.over, target) if x}
        self.over = target
        self.canvas.configure(cursor="hand2" if target else "")
        for r in changed:
            self.refresh(self.rows[r])

    def _press(self, event):
        target = self._find(event)
        if not target:
            return
        row, box = self.rows[target[0]], target[1]
        if box == MUTE:
            row.muted = not row.muted
        elif box == SOLO:
            row.solo = not row.solo
        elif box == SLIDER:
            self.held = row
            return self._drag(event)
        elif box in (FEWER, MORE):
            row.set_people(min(max(row.people + (1 if box == MORE else -1), 1), CROWD))
            self.refresh(row)
            return self.on_volume()
        elif row.locked:
            return
        elif box == RESET:
            return self.on_reset(row)
        else:
            return self._open_menu(target[0], row)
        self.on_mix()

    def _drag(self, event):
        if self.held:
            part = (event.x / self.s - SLIDER[0] - 4) / (SLIDER[2] - SLIDER[0] - 8)
            self.held.set_volume(min(max(part, 0), 1) * LOUDEST)
            self.refresh(self.held)

    def _release(self, event):
        if self.held:
            self.held = None
            self.on_volume()

    def _double(self, event):
        """双击滑块回到 0 分贝；点得快的时候，其他按钮的第二下也会变成双击。"""
        target = self._find(event)
        if target and target[1] == SLIDER:
            self.held = None
            self.rows[target[0]].set_volume(1.0)
            self.refresh(self.rows[target[0]])
            self.on_volume()
        else:
            self._press(event)

    def _open_menu(self, r, row):
        if self.menu:
            self.menu.destroy()
        texts = [text for _, text in row.choices()]
        self.menu = DropdownMenu(self.canvas, values=texts, font=ctk.CTkFont(FONT, 13), fg_color=CARD, text_color=INK,
                                 hover_color=QUIET, command=lambda text: self.on_voice(row, texts.index(text)))
        self.menu.open(self.canvas.winfo_rootx() + round(MENU[0] * self.s),
                       self.canvas.winfo_rooty() + round((r * ROW + MENU[3] + 2) * self.s - self.canvas.canvasy(0)))


def decibels(volume):
    """音量滑块的位置换算成分贝，0 是原来的音量。"""
    return f"{20 * math.log10(volume):+.1f} dB".replace("+0.0", "0").replace("-", "−") if volume > .01 else "−∞ dB"


def fit(text, measure, room):
    """太长的文字截短，末尾加省略号。"""
    if measure(text) <= room:
        return text
    while text and measure(text + "…") > room:
        text = text[:-1]
    return text + "…"
