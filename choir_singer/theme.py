"""颜色和字体。每个颜色都是 (浅色模式, 深色模式)，跟随系统。"""
import re
import sys
import tkinter as tk
from functools import lru_cache

import customtkinter as ctk

FONT = {"win32": "Microsoft YaHei UI", "darwin": "PingFang SC"}.get(sys.platform, "WenQuanYi Zen Hei")

PAGE = ("#EEF1F5", "#171A21")
CARD = ("#FFFFFF", "#212630")
EDGE = ("#D8DEE7", "#323947")
INK = ("#1B2330", "#EDF0F5")
NOTES = ("#000000", "#EDF0F5")               # 谱子上的音符和字，印出来也是黑的
SOFT = ("#647084", "#97A2B5")
ACCENT = ("#3F55C6", "#6C82F0")
PRESSED = ("#3246AC", "#5A70DE")
ON_ACCENT = ("#FFFFFF", "#10131A")
ON_ACCENT_OFF = ("#C6CDEF", "#39415F")
QUIET = ("#E6EAF1", "#2D3441")               # 次要按钮
QUIET_PRESSED = ("#D9DFE9", "#394151")
PICKED = ("#FFFFFF", "#4A5468")
PARTS = (("#CF4A74", "#EE7A9C"), ("#C9801E", "#EDB04F"), ("#23897A", "#4FC0AD"), ("#3C6FC4", "#74A5F2"),
         ("#8453BE", "#B78CEB"), ("#5F7F2E", "#A3C467"))
PIANO = ("#5B6880", "#A9B5CA")


def _ours(self, widget, check=ctk.CTkScrollableFrame._check_if_valid_scroll):
    """滚轮在系统自己的窗口（例如选文件的）上面转的时候，控件只有名字，customtkinter 会出错。"""
    return not isinstance(widget, str) and check(self, widget)


ctk.CTkScrollableFrame._check_if_valid_scroll = _ours


def _scrolling(self, *args, begin=ctk.CTkScrollableFrame.__init__, **more):
    """Windows 上滚动的时候，里面的部件一个一个挪，没来得及重画的地方会留下原来的样子：挪完叫它们马上重画一遍。"""
    begin(self, *args, **more)
    canvas, waiting = self._parent_canvas, []
    move = lambda first, last: (self._scrollbar.set(first, last), waiting or waiting.append(canvas.after_idle(redraw)))

    def redraw():
        waiting.clear()
        import ctypes
        ctypes.windll.user32.RedrawWindow(ctypes.c_void_p(canvas.winfo_id()), None, None, 0x181)
    if sys.platform == "win32":
        canvas.configure(yscrollcommand=move)


ctk.CTkScrollableFrame.__init__ = _scrolling


def _quietly(draw):
    """滚动条和下拉框每画一次，都会让整个窗口当场全部摆好、画好：拉大窗口或者翻页时，同样的事做了好多遍，还看得见画到一半的样子。"""
    def drawn(self, no_color_updates=False):
        self._canvas.update_idletasks = lambda: None
        draw(self, no_color_updates)
        if hasattr(self, "_start_value"):    # 全都看得见，没有什么可滚的：不画那一长条
            self._canvas.itemconfigure("scrollbar_parts", state="hidden" if self._start_value <= 0 and self._end_value >= 1 else "normal")
    return drawn


def _set(self, start, end):
    """滚动条的位置没变就不用画，变了也只是挪一挪，颜色不变。"""
    if (float(start), float(end)) != (self._start_value, self._end_value):
        self._start_value, self._end_value = float(start), float(end)
        self._draw(no_color_updates=True)


def _frame(self, no_color_updates=False, draw=ctk.CTkFrame._draw):
    """透明的框变了大小，看上去什么也没变。"""
    if not (no_color_updates and self._fg_color == "transparent" and not self._border_width and self._background_corner_colors is None):
        draw(self, no_color_updates)


def _measured(self, event=None, measure=ctk.CTk._update_dimensions_event):
    """里面每个部件变了大小都会来叫一次，只有窗口自己的才算。"""
    if event is None or event.widget is self:
        measure(self, event)


ctk.CTk._update_dimensions_event = _measured
ctk.CTkScrollbar._draw, ctk.CTkOptionMenu._draw = _quietly(ctk.CTkScrollbar._draw), _quietly(ctk.CTkOptionMenu._draw)
ctk.CTkScrollbar.set, ctk.CTkFrame._draw = _set, _frame


def _tell_all(cls):
    """换颜色时通知每个控件。通知到一半可能有控件关掉，customtkinter 原来的写法会漏掉后面的。"""
    for draw in list(cls.callback_list):
        if draw in cls.callback_list:
            try:
                draw("Dark" if cls.appearance_mode else "Light")
            except Exception:                # 正好在这时关掉了，别的还要接着换
                pass


ctk.AppearanceModeTracker.update_callbacks = classmethod(_tell_all)


LOOKS = (("system", "跟随系统"), ("light", "浅色"), ("dark", "深色"))


def set_look(window, look):
    """整个软件用浅色、深色，还是跟着系统。苹果电脑上窗口最上面那一条也要一起变。"""
    look = look if look in dict(LOOKS) else "system"
    ctk.set_appearance_mode(look)
    if sys.platform == "darwin":
        try:
            window.tk.call("::tk::unsupported::MacWindowStyle", "appearance", window, {"light": "aqua", "dark": "darkaqua"}.get(look, "auto"))
        except tk.TclError:
            pass


def shade(pair):
    return pair[1] if ctk.get_appearance_mode() == "Dark" else pair[0]


def blend(a, b, amount):
    """把颜色 a 往 b 混合，amount 是 b 占的比例。"""
    channels = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(channels(a), channels(b)))


def on_recolor(widget, draw):
    """换成深色或浅色时叫 draw。控件关掉以后就不叫了，它占的内存也能还回去。"""
    recolor = lambda mode: draw()
    ctk.AppearanceModeTracker.add(recolor, widget)
    widget.bind("<Destroy>", lambda e: e.widget is widget and ctk.AppearanceModeTracker.remove(recolor), add="+")


def fold(words, width, font):
    """中文自己分行：Tk 遇到空格就换行，中英文混在一起时会留下很短的一行。标点不放在一行的开头。"""
    lines, wide = [], font.__dict__.setdefault("wide", lru_cache(None)(font.measure))        # 每种字只量一次，量字宽很慢
    for paragraph in words.split("\n"):
        line, long = "", 0
        for piece in re.findall(r"“?(?:[A-Za-z0-9♯♭#+./_%-]+|.)[，。、；：？！）”…]*", paragraph):
            if line and long + wide(piece.rstrip()) > width:
                lines.append(line.rstrip())
                line, long = "", 0
                piece = piece.lstrip()
            line += piece
            long += wide(piece)
        lines.append(line)
    return "\n".join(lines)
