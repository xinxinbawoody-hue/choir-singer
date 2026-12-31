"""左边一栏：每个声部的名字、声音、音量、人数、静音和独奏。整栏画在一块画布上，所以滚动时不会留下重影。"""
import math
import re
import tkinter as tk
import unicodedata
from tkinter.font import Font

import customtkinter as ctk
from customtkinter.windows.widgets.core_widget_classes import DropdownMenu

from . import teams
from .i18n import t
from .popup import Tip
from .system import own_clicks
from .theme import ACCENT, CARD, EDGE, FONT, INK, ON_ACCENT, QUIET, QUIET_PRESSED, SOFT, blend, on_recolor, shade
from .timeline import ROW

WIDTH = 286
NAME = (6, 10, 210, 34)                      # 双击可以改名
MENU = (10, 44, 168, 78)                     # 一行里各个控件的位置：左、上、右、下（按 100% 缩放）
MUTE, SOLO = (216, 10, 242, 34), (246, 10, 272, 34)
SLIDER = (180, 42, 272, 58)
FEWER, MORE = (180, 63, 202, 85), (250, 63, 272, 85)
COUNT, LEVEL = (204, 63, 248, 85), (192, 88, 260, 104)       # 点一下可以输入数字
PEDAL, LIVELY, OPTIONS = (180, 63, 214, 85), (216, 63, 254, 85), (256, 63, 272, 85)          # 踏板、真人感、高级选项
RESET = (10, 80, 168, 98)
LOUDEST = 2.0                                # 滑块最右边；直接输入可以更大
HIGHEST = 12                                 # 最多能输入多少分贝
WORDS = {MUTE: ("静音", "不听这个声部"), SOLO: ("独奏", "只听这个声部，可以点好几个"), MENU: ("用哪个声音唱", ""), SLIDER: ("音量", "双击回到 0 dB"),
         MORE: ("多几个人唱", ""), FEWER: ("少几个人唱", ""), COUNT: ("人数", "点它可以打字"), LEVEL: ("音量", "点它可以打字"), NAME: ("双击改名", ""),
         PEDAL: ("钢琴踩不踩踏板", ""), LIVELY: ("弹得有轻有重，像真人", ""), OPTIONS: ("踏板、起伏、混响的细节", "")}          # 鼠标停上去说的话
CROWD = 16                                   # 一条线最多几个人


def has_pedal(line):
    """小提琴这样的乐器没有踏板；竖琴、颤音琴的谱子上写了，就算有。"""
    return line.piano and not (line.tool and line.guessed)


class Headers:
    def __init__(self, parent, rows, on_voice, on_mix, on_reset, on_volume, on_pedal, on_lively, on_options, title, on_name, on_space=lambda: None, key=lambda: 0):
        self.key = key                       # 现在的调号，音名照着它写
        self.rows, self.on_voice, self.on_mix, self.on_reset, self.on_volume = rows, on_voice, on_mix, on_reset, on_volume
        self.on_options = on_options
        self.on_pedal, self.on_lively, self.typing, self.title, self.on_name, self.on_space = on_pedal, on_lively, None, title, on_name, on_space
        self.s = ctk.ScalingTracker.get_widget_scaling(parent)
        self.held = self.over = self.menu = None
        self.canvas = tk.Canvas(parent, width=round(WIDTH * self.s), height=10, highlightthickness=0, borderwidth=0)
        own_clicks(self.canvas)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Double-Button-1>", self._double)
        self.canvas.bind("<Motion>", self._hover)
        self.canvas.bind("<Leave>", lambda e: self._point_at(None))
        self.tip = Tip(self.canvas, "")
        on_recolor(self.canvas, self.redraw)
        self.redraw()

    # ---------- 画图 ----------
    def redraw(self):
        self.canvas.delete("all")
        self.canvas.configure(background=shade(CARD), scrollregion=(0, 0, WIDTH * self.s, ROW * len(self.rows) * self.s))
        if not self.rows:
            words = t("写了音以后，每个声部的声音、音量和人数在这里调。")
            self.canvas.create_text(10 * self.s, 14 * self.s, text=words, anchor="nw", width=(WIDTH - 20) * self.s, fill=shade(SOFT),
                                    font=(FONT, -round(12 * self.s)))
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
        reach = row.range(self.key())
        pitches = Font(self.canvas, font(11)).measure(reach) / s
        shown = fit(row.line.name, lambda words: name.measure(words) / s, MUTE[0] - 26 - pitches)
        text(12, 22, shown, row.color, 14, "bold")
        text(20 + name.measure(shown) / s, 23, reach, SOFT, 11)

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
        knob = left + (right - left) * min(row.volume / LOUDEST, 1)
        for a, b, color, thick in ((left, right, QUIET, 4), (left, knob, row.color, 4)):
            self.canvas.create_line(a * s, middle, b * s, middle, fill=shade(color), width=thick * s, tags=tag)
        self.canvas.create_line(knob * s, middle - 5 * s, knob * s, middle + 5 * s, fill=shade(row.color), width=8 * s,
                                capstyle="round", tags=tag)
        across = (SLIDER[0] + SLIDER[2]) / 2
        if not row.line.piano:
            for box, sign in ((FEWER, "－"), (MORE, "＋")):
                self._box(box, top, self._shade_of(r, box), 6, tag)
                text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, sign, INK, 11, anchor="center")
            text(across, 74, t("共 {count} 人" if len(teams.mates(row, self.rows)) > 1 else "{count} 人", count=row.people), INK, 11, anchor="center")
        elif has_pedal(row.line):
            for box, words, on in ((PEDAL, t("踏板"), row.line.pedalled), (LIVELY, t("真人感"), row.line.lively), (OPTIONS, "…", False)):
                self._box(box, top, row.color if on else self._shade_of(r, box), 6, tag)
                text((box[0] + box[2]) / 2, 74, words, ON_ACCENT if on else SOFT, 11, anchor="center")
        self._box(LEVEL, top, self._shade_of(r, LEVEL) if self.over == (r, LEVEL) else CARD, 5, tag)
        text(across, 96, decibels(row.volume), INK if self.over == (r, LEVEL) else SOFT, 11, anchor="center")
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
        for box in (NAME, MUTE, SOLO, MENU, SLIDER) + (LEVEL,) + ((FEWER, MORE, COUNT) if not self.rows[r].line.piano else (PEDAL, LIVELY, OPTIONS) if has_pedal(self.rows[r].line) else ()) + ((RESET,) if self.rows[r].edited else ()):
            if box[0] <= x <= box[2] and box[1] <= y - r * ROW <= box[3]:
                return r, box
        return None

    def _hover(self, event):
        self._point_at(self._find(event))

    def _say(self, target):
        """停一会儿就说这个按钮是做什么的。"""
        about = target and WORDS.get(target[1])
        if not about:
            self.tip.point("", None)
            return
        (r, box), s = target, self.s
        top = round((r * ROW + box[1]) * s - self.canvas.canvasy(0))
        self.tip.point(tuple(t(x) if x else "" for x in about), (round(box[0] * s), top, round((box[2] - box[0]) * s), round((box[3] - box[1]) * s)))

    def _point_at(self, target):
        if target == self.over:
            return
        changed = {x[0] for x in (self.over, target) if x}
        self.over = target
        self._say(target)
        self.canvas.configure(cursor="xterm" if target and target[1] == NAME else "hand2" if target else "")
        for r in changed:
            self.refresh(self.rows[r])

    def _type(self, r, row, box):
        """在数字的位置放一个输入框。回车或点别处确定，Esc 取消。"""
        self.finish_typing()
        text = self.title(row) if box == NAME else str(row.people) if box == COUNT else decibels(row.volume).split()[0].replace("−", "-").replace("∞", "60")
        field = tk.Entry(self.canvas, font=(FONT, -round((14 if box == NAME else 11) * self.s)), justify="left" if box == NAME else "center", relief="flat", highlightthickness=1,
                         highlightbackground=shade(ACCENT), highlightcolor=shade(ACCENT), background=shade(CARD),
                         foreground=shade(INK), insertbackground=shade(INK))
        field.insert(0, text)
        field.select_range(0, "end")
        middle = r * ROW + (box[1] + box[3]) / 2
        item = self.canvas.create_window((box[0] + box[2]) / 2 * self.s, middle * self.s, window=field,
                                         width=(box[2] - box[0] + 6) * self.s, height=(28 if box == NAME else 22) * self.s)

        def close(save=True):
            if self.typing != close:
                return
            self.typing = None
            words = field.get()
            self.canvas.delete(item)
            field.destroy()
            if box == NAME:
                if save and words.strip() and words != text:
                    self.on_name(row, words)
                return
            number = read_number(words) if save and words != text else None
            if number is None:
                return
            if box == COUNT:
                self._count(row, round(number))
            else:
                row.set_volume(0.0 if number <= -60 else 10 ** (min(number, HIGHEST) / 20))
            self.refresh(row)
            self.on_volume()

        self.typing = close
        field.bind("<Return>", lambda e: close())
        field.bind("<KP_Enter>", lambda e: close())
        field.bind("<Escape>", lambda e: close(False))
        if box != NAME:                      # 数字里没有空格，按了就是想播放或暂停
            field.bind("<space>", lambda e: (close(), self.canvas.focus_set(), self.on_space(), "break")[3])
        field.bind("<FocusOut>", lambda e: close())
        # 输入时，空格、加减号、Ctrl+Z 是在改数字，不是在操作整个窗口
        field.bindtags((str(field), "Entry", "all"))
        self.canvas.update_idletasks()               # 放上去了才接得住键盘
        field.focus_set()

    def _count(self, row, number):
        """人数是这一批的总数，同一批的几行一起变。"""
        for mate in teams.mates(row, self.rows):
            mate.set_people(min(max(number, 1), CROWD))
            self.refresh(mate)

    def type_name(self, row):
        """改这个声部的名字。"""
        if not row.locked:
            self._type(self.rows.index(row), row, NAME)

    def finish_typing(self):
        if self.typing:
            self.typing()

    def _press(self, event):
        self.finish_typing()
        self.canvas.focus_set()
        target = self._find(event)
        if not target:
            return
        row, box = self.rows[target[0]], target[1]
        if box == NAME:                      # 双击才改名，见 _double
            return
        if box == MUTE:
            row.muted = not row.muted
        elif box == SOLO:
            row.solo = not row.solo
        elif box == SLIDER:
            self.held = row
            return self._drag(event)
        elif box in (LEVEL, COUNT):
            return self._type(target[0], row, box)
        elif box in (FEWER, MORE):
            self._count(row, row.people + (1 if box == MORE else -1))
            return self.on_volume()
        elif row.locked:
            return
        elif box == RESET:
            return self.on_reset(row)
        elif box == PEDAL:
            return self.on_pedal(row)
        elif box == LIVELY:
            return self.on_lively(row)
        elif box == OPTIONS:
            return self.on_options(row)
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
        elif target and target[1] == NAME:
            self.type_name(self.rows[target[0]])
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


def read_number(words):
    """用户输入的数字，比如“-3.5”“＋2 dB”“4人”；看不懂就是 None。"""
    found = re.search(r"[-+]?\d+(\.\d*)?|[-+]?\.\d+", unicodedata.normalize("NFKC", words).replace("−", "-").replace(",", "."))
    return float(found.group()) if found else None


def fit(text, measure, room):
    """太长的文字截短，末尾加省略号。"""
    if measure(text) <= room:
        return text
    while text and measure(text + "…") > room:
        text = text[:-1]
    return text + "…"
