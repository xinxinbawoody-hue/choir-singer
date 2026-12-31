"""几个选项里选一个的横条（中文 / English，突出我的 / 只听我的）。

整条是一块画布，换选项时只是白色的底滑过去。以前每个选项是一个按钮，各自重画好几遍，看得见它们一个一个地闪。
"""
import time
import tkinter as tk
from tkinter import font as tkfont

import customtkinter as ctk
from PIL import Image, ImageDraw

from .system import Picture, density
from .theme import FONT, INK, PICKED, QUIET, QUIET_PRESSED, SOFT, blend, on_recolor, shade

SLIDE = .12                                  # 底色滑过去要几秒
FINE = 4                                     # 圆角先画大几倍再缩小


def _pill(wide, high, r, color, back):
    """一块圆角的底，周围是 back。"""
    k = density()
    size = wide * k, high * k
    image = Image.new("RGB", (size[0] * FINE, size[1] * FINE), back)
    ImageDraw.Draw(image).rounded_rectangle((0, 0, size[0] * FINE - 1, size[1] * FINE - 1), r * k * FINE, color)
    return image.resize(size, Image.LANCZOS)


class Choice(ctk.CTkFrame):
    def __init__(self, parent, values, command=None, size=13, height=32, picked=PICKED):
        super().__init__(parent, fg_color="transparent", corner_radius=0, width=1, height=1)
        self.values, self.command, self.letters, self.tall, self.picked = list(values), command, size, height, picked
        self.value, self.usable, self.over, self.turn, self.at = None, True, None, None, None
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, cursor="hand2")
        self.canvas.pack()
        self.canvas.bind("<Motion>", lambda e: self._hover(self._spot(e.x)))
        self.canvas.bind("<Leave>", lambda e: self._hover(None))
        self.canvas.bind("<ButtonPress-1>", lambda e: self._press(self._spot(e.x)))
        on_recolor(self, self.draw)
        self.draw()

    def _set_scaling(self, *given):          # 窗口拖到了放大倍数不一样的屏幕上
        super()._set_scaling(*given)
        if hasattr(self, "canvas"):
            self.draw()

    def destroy(self):
        if self.turn:
            self.after_cancel(self.turn)
        super().destroy()

    def draw(self):
        """从头画一遍。"""
        s, c = ctk.ScalingTracker.get_widget_scaling(self), self.canvas
        px, back = lambda n: round(n * s), self._apply_appearance_mode(self._bg_color)
        font = tkfont.Font(c, (FONT, -px(self.letters)))
        edge, high = max(px(3), 1), px(self.tall)
        wides = [font.measure(words) + px(20) for words in self.values]
        self.spots = [edge + sum(wides[:k]) for k in range(len(wides) + 1)]
        whole = self.spots[-1] + edge
        c.delete("all")
        c.configure(width=whole, height=high, background=back)
        quiet = shade(QUIET)
        self.pictures = {"back": Picture(_pill(whole, high, px(8), quiet, back), c)}
        for k, wide in enumerate(wides):
            for name, color in ("on", self.picked), ("over", QUIET_PRESSED):
                self.pictures[name, k] = Picture(_pill(wide, high - 2 * edge, px(6), shade(color), quiet), c)
        c.create_image(0, 0, image=str(self.pictures["back"]), anchor="nw")
        self.under = c.create_image(0, edge, anchor="nw", state="hidden")
        self.lit = c.create_image(0, edge, anchor="nw", state="hidden")
        self.words = [c.create_text(self.spots[k] + wides[k] // 2, high // 2, text=words, font=font) for k, words in enumerate(self.values)]
        self._settle()

    def _settle(self):
        """滑到头了，或者不用滑：各样东西都在该在的地方。"""
        c, k = self.canvas, self.values.index(self.value) if self.value in self.values else None
        if self.turn:
            self.after_cancel(self.turn)
            self.turn = None
        self.at = None if k is None else self.spots[k]
        c.itemconfigure(self.lit, state="hidden" if k is None else "normal", **({} if k is None else {"image": str(self.pictures["on", k])}))
        if k is not None:
            c.coords(self.lit, self.at, c.coords(self.lit)[1])
        ink = shade(INK) if self.usable else blend(shade(SOFT), shade(QUIET), .4)
        for item in self.words:
            c.itemconfigure(item, fill=ink)
        c.configure(cursor="hand2" if self.usable else "")
        self._hover(self.over)

    def _spot(self, x):
        return next((k for k in range(len(self.values)) if x < self.spots[k + 1]), len(self.values) - 1)

    def _hover(self, k):
        self.over = k
        show = k is not None and self.usable and self.values[k] != self.value
        self.canvas.itemconfigure(self.under, state="normal" if show else "hidden", **({"image": str(self.pictures["over", k])} if show else {}))
        if show:
            self.canvas.coords(self.under, self.spots[k], self.canvas.coords(self.under)[1])

    def _press(self, k):
        if self.usable and self.values[k] != self.value:
            self.set(self.values[k])
            if self.command:
                self.after_idle(self.command, self.value)       # 先让底色动起来，再去做事

    def set(self, value):
        """选上这一个。看得见的时候滑过去。"""
        if value == self.value:
            return
        before, self.value = self.at, value
        if before is None or value not in self.values or not self.winfo_viewable():
            self._settle()
            return
        k = self.values.index(value)
        self.canvas.itemconfigure(self.lit, image=str(self.pictures["on", k]))
        self._hover(self.over)
        if self.turn:
            self.after_cancel(self.turn)
        began, to = time.perf_counter(), self.spots[k]

        def step():
            self.turn = None
            part = min((time.perf_counter() - began) / SLIDE, 1)
            if part >= 1:
                self._settle()
                return
            self.at = before + (to - before) * (1 - (1 - part) ** 3)
            self.canvas.coords(self.lit, round(self.at), self.canvas.coords(self.lit)[1])
            self.turn = self.after(12, step)
        step()

    def get(self):
        return self.value

    def enable(self, on):
        """能不能点。没变就什么都不画。"""
        if bool(on) != self.usable:
            self.usable = bool(on)
            self._settle()
