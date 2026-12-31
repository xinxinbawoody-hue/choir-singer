"""同时打开几份谱子：每份谱子的全部内容，和窗口上面那一排标签。"""
import os
import threading
import tkinter as tk
from tkinter import font as tkfont

import customtkinter as ctk

from .backup import Backup
from .i18n import t
from .mixer import Mixer
from .theme import ACCENT, CARD, EDGE, FONT, INK, PAGE, QUIET, SOFT, on_recolor, shade


class Work:
    """一份打开着的谱子。还没打开谱子的空白页也是一个，它的 score 是 None。"""

    def __init__(self):
        self.path = self.score = self.result = None
        self.document = None                 # 可以修改的谱子；score 是从它读出来的
        self.rows, self.unknown, self.lost = [], [], []
        self.history = self.saved_state = None
        self.export_choice = None            # 上次导出到哪里、叫什么名字
        self.new = False                     # 刚新建的，还没存过；path 只是给它起的名字
        self.stamp, self.changed = None, False       # 谱子文件的修改时间、是不是在别处改过了
        self.quality_choice, self.latin_choice, self.tuning_choice = 1, 0, 0
        self.hide_choice = 0                 # 空着的谱表在屏幕上收不收起来：0 是看谱子，1 是不收，2 是收，见 showing
        self.backup, self.backed = Backup(), None    # 自动备份，和上次备份时的样子
        self.mixer = Mixer()
        self.stop = threading.Event()        # 让正在进行的演唱停下来
        self.working = self.singing = False  # 正忙着，不能改；其中 singing 是在演唱，这时可以去看别的谱子
        self.exporting = False               # 正在导出声音、视频或网页：不能改，可以播放
        self.progress = None                 # 唱到哪里了：(多少, 说明)
        self.news = None                     # 去看别的谱子时，这一份唱完了或者出错了：回来时要说的话
        self.eager = False                   # 改过谱子了：停手的时候在后台唱，不用等用户点“开始演唱”
        self.looping = False
        self.mine = ()                       # 合唱排练时自己是哪几行，见 rehearse
        self.unseen = frozenset()            # 从屏幕上的五线谱里收起来的声部（编号），见 showing
        self.hush = None                     # 跟唱打分的时候，自己的声部放多响，见 singalong
        self.widgets = None                  # 收起来的界面
        self.position, self.zoom, self.view = 0, 1, None     # 离开时播放到哪里、音轨放大多少、五线谱的样子

    @property
    def choices(self):
        """演唱的几个选项，和每个声部的设置一起记住。"""
        return dict(quality=self.quality_choice, latin=self.latin_choice, tuning=self.tuning_choice, hide=self.hide_choice)

    @property
    def name(self):
        return (self.path.stem if self.new else self.path.name) if self.path else t("打开谱子")


def same_file(a, b):
    tidy = lambda path: os.path.normcase(os.path.abspath(path))
    return tidy(a) == tidy(b)


def titles(works):
    """标签上写什么：文件名；有重名的，后面加上文件夹的名字。"""
    names = [work.name for work in works]
    return [f"{name}  ·  {work.path.parent.name}" if work.path and names.count(name) > 1 else name for name, work in zip(names, works)]


def shorten(words, fits):
    """太长就省掉中间：开头和结尾最能看出是哪一份。"""
    if fits(words):
        return words
    for keep in range(len(words) - 1, 2, -1):
        end = keep // 3
        short = words[:keep - end] + "…" + (words[-end:] if end else "")
        if fits(short):
            return short
    return words[:2] + "…"


class Tabs(tk.Frame):
    """窗口上面的一排标签。点标签换过去，点 × 或者按鼠标中键关掉，最右边的 ＋ 再打开一份。"""

    WIDEST = 230

    def __init__(self, app, parent):
        super().__init__(parent, background=shade(PAGE))
        self.app, self.s, self.shown = app, ctk.ScalingTracker.get_widget_scaling(parent), None
        self.font, self.bold = tkfont.Font(self, (FONT, -self._px(13))), tkfont.Font(self, (FONT, -self._px(13), "bold"))
        self.configure(height=self._px(34))
        self.bind("<Configure>", lambda e: self.refresh())
        on_recolor(self, lambda: self.refresh(True))

    def _px(self, n):
        return round(n * self.s)

    def refresh(self, force=False):
        """有变化才重新画。"""
        app = self.app
        now = [(name, work is app.work, bool(work.document) and app.unsaved(work), work.singing and round((work.progress or (0,))[0] * 100),
                bool(work.news), app.player.playing and app.on_air is work) for name, work in zip(titles(app.works), app.works)]
        look = now, self.winfo_width()
        if look == self.shown and not force:
            return
        self.shown = look
        for child in self.winfo_children():
            child.destroy()
        self.configure(background=shade(PAGE))
        px, plus = self._px, self._px(34)
        wide = max(px(70), min(px(self.WIDEST), (max(self.winfo_width(), px(300)) - plus) // len(now) - px(4)))
        for i, (name, here, unsaved, sung, news, sounding) in enumerate(now):
            self._tab(app.works[i], name, here, unsaved, sung, news, sounding).place(x=i * (wide + px(4)), y=0, width=wide, height=px(32))
        add = tk.Label(self, text="＋", font=self.font, cursor="hand2", background=shade(PAGE), foreground=shade(SOFT))
        add.place(x=len(now) * (wide + px(4)), y=0, width=plus - px(4), height=px(32))
        add.bind("<Button-1>", lambda e: app.open_page())
        add.bind("<Enter>", lambda e: (add.configure(foreground=shade(INK)), app.tell(t("再打开一份谱子，现在的不会关掉"))))
        add.bind("<Leave>", lambda e: add.configure(foreground=shade(SOFT)))

    def _tab(self, work, name, here, unsaved, sung, news, sounding):
        app, px, face = self.app, self._px, self.bold if here else self.font
        back = shade(CARD if here else QUIET)
        tab = tk.Frame(self, background=back, highlightthickness=1, highlightbackground=shade(ACCENT if here else EDGE), cursor="hand2")
        close = tk.Label(tab, text="×", font=self.font, background=back, foreground=shade(SOFT), cursor="hand2")
        close.pack(side="right", padx=(0, px(6)))
        close.bind("<Enter>", lambda e: close.configure(foreground=shade(INK)))
        close.bind("<Leave>", lambda e: close.configure(foreground=shade(SOFT)))
        close.bind("<ButtonRelease-1>", lambda e: app.close_work(work))
        parts = [tab]
        if sung is not False or news:
            state = tk.Label(tab, text="✓" if sung is False else f"♪ {sung}%", font=self.font, background=back, foreground=shade(ACCENT))
            state.pack(side="right", padx=(0, px(4)))
            parts.append(state)
        if sounding:                         # 正在播放的是这一份
            speaker = tk.Label(tab, text="►", font=self.font, background=back, foreground=shade(ACCENT))
            speaker.pack(side="left", padx=(px(8), 0))
            parts.append(speaker)
        words = tk.Label(tab, font=face, anchor="w", background=back, foreground=shade(INK if here else SOFT))
        words.pack(side="left", fill="both", expand=True, padx=(px(10), 0))
        parts.append(words)
        mark = "• " if unsaved else ""

        def fit(event):
            words.configure(text=mark + shorten(name, lambda text: face.measure(mark + text) <= event.width - px(4)))
        words.bind("<Configure>", fit)
        for part in parts:
            part.bind("<Button-1>", lambda e: app.after_idle(app.switch_to, work))
            part.bind("<Button-2>", lambda e: app.after_idle(app.close_work, work))
            part.bind("<Enter>", lambda e: work.path and app.tell(str(work.path)))
        return tab
