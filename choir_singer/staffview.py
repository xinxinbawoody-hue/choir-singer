"""五线谱界面：看谱、选音、改音高和长短、写歌词。画面由 engraving 排好，这里负责显示和操作。"""
import hashlib
import sys
import time
import tkinter as tk
import unicodedata
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from functools import lru_cache
from io import BytesIO
from math import exp, log
from tkinter import font as tkfont

import customtkinter as ctk
import numpy as np
import resvg_py
from PIL import Image

from . import chords, clefs, explode, fonts, ghost, glides, guess, heading, hints, humming, layers, measures, menus, pedal, pickup, playhead, rehearse, sayas, showing, repeats, scaled, settings, singalong, snippet, solfege, syllab, wordsheet
from .bow import Bow, Touch
from .bars import Bars, copy_bars, names as names_in, paste_bars
from .document import midi_of, FLAGS, STEPS, VALUES, Document, EditError, pitch_of, staff_of, syllables, word_down
from .drawing import Drawing, _rgb, copied, paint, picture_of, tinged, width_of
from .engraving import GAP, SCALE, words_larger
from .form import Form
from .headers import fit
from .i18n import Text, t
from .marks import (DYNAMICS, MORE_DYNAMICS, Mark, moment, step_from, add_line, add_words, change_dynamic, delete_mark, limits, marks, octaves_at, set_dynamic, set_strength, set_words, share,
                    strength, stretch, tempo_word, crew_word,
                    _span as marks_span)
from .palette import Palette
from .piano import pressed
from .pieces import SPACE, shift
from .popup import Popup, Tip, ToolWindow, close as close_popup
from .score import SINGLE
from .signdialog import INTERVALS, ask_rehearsal, ask_sign, ask_tempo, ask_transpose, ask_words
from .system import CTRL, MAC, RIGHT, Picture, alone, density, own_clicks, put_pixels, turned
from .inplace import Frame, Texts, field
from .theme import ACCENT, CARD, EDGE, FONT, INK, NOTES, ON_ACCENT, PAGE, PRESSED, QUIET, QUIET_PRESSED, SOFT, blend, on_recolor, shade

LYRIC = 15.4                                 # 歌词有多大（没放大时的像素）
TURN = .32                                   # 翻一页用多久（秒）
FRAME, EASE = 1 / 75, .04                    # 放大缩小的动画：一帧多久，多久走完剩下的六成（秒）
REST = .25                                   # 到了以后等这么久再摆好：接着转滚轮的话，不用每一格都停下来重摆、再重新开始
MARGIN = 18                                  # 纸和纸之间、纸和窗口边之间留多少空
LENGTHS = ["whole", "half", "quarter", "eighth", "16th", "32nd"]
NAMES = {"whole": "全音符", "half": "二分音符", "quarter": "四分音符", "eighth": "八分音符", "16th": "十六分音符", "32nd": "三十二分音符"}
KEYS = {"7": "whole", "6": "half", "5": "quarter", "4": "eighth", "3": "16th", "2": "32nd"}        # 和 MuseScore 一样
LETTERS = "ABCDEFG"
SIGNS = {-2: "♭♭", -1: "♭", 0: "", 1: "♯", 2: "×"}


class StaffView:
    """app 提供：document、score、edit()、tell()、seek()、sound()、playing 和 position。"""

    def __init__(self, parent, app):
        self.app, self.s = app, ctk.ScalingTracker.get_widget_scaling(parent)
        self.engraver, self.zoom = app.engraver, app.staff_zoom      # zoom 是 None 就跟着窗口的宽度走
        self.scale = self.drawn = self.s     # 现在该放大多少；画面上已经放大了多少
        self.pages, self.rows = [], {}       # 每一页的位置；(页, 行) -> (怎么画, 按那个画法最上面一条线在哪里)
        self.asked, self.zooming = set(), None           # 还没拿到画法的 (页, 行)；等着一起做的缩放
        self.photo = None                    # 画布上现在的画面
        self.layout = self.whole = self.latest = 0       # 画面上是第几次排的；最近一次排整份、排一行的号码
        self.shown, self.crowd, self.found_marks = None, {}, (None, {})
        self.tabled, self.turns = (None, []), 0.0            # table 上次的答案；这一帧里滚轮已经放大了多少
        self.autos, self.autoed = {}, set()                  # (页, 行) -> 自动踏板要画的线和字；哪几行已经在画布上
        self.found_autos, self.unders = (None, {}), {}   # 自动踏板的每一段；(页, 行) -> (哪个声部, 画在多高的地方)
        self.selected, self.anchor, self.typing = [], None, False
        self.glide = None                    # 正在放大或缩小的动画
        self.block = self.cell = None      # 选中的是整个小节：哪一块地方，见 bars；从哪一格选起：(第几条谱, 第几小节)
        self.printing = None, None           # 正在排、准备导出的那一次，和排好后做什么
        self.writing = False                 # 正在用鼠标写音
        self.layer = 0                       # 写在这行谱的第几个声部：0 是第一个，1 是第二个
        self.placing = False                 # 要写文字，正等着点一个音
        self.panel = None                    # 开着的“记号”面板
        self.headed = {}                     # 画好的标题和作者
        self.fit, self.unfit = (100, 100), True      # 自动排成多大，见 engraving.Fit；还没有挑过
        self.touch = Touch(self)             # 蓝色的线和能拉的小圆点
        self.feet = []                       # 页数写在哪里，也是给动画用
        self.heads, self.blue = [], {}       # 它们写在哪里，给动画用；(页, 行) -> (那行的画法, 有几个符号涂成蓝色的画法)
        self.choice = None                   # 换力度记号的小窗口
        self.breaks = set()                  # 上次排版时，用户让哪些小节从新的一行开始
        self.titles = None, []               # 谱头：(哪一版谱子, 每行字放在哪里)
        self.patches = []                    # 涂成蓝色的小图片，画布不会替我们留着
        self.tinted = None, None
        self.tinted_block = None             # 画面上现在哪些小节有底色
        self.corner = 0, 0                   # 离开这份谱子时翻到哪里
        self.heights = {}                    # 第几次排版 -> 那时选中的音有多高
        self.restarts = 0                    # 排版的进程意外退出、重新启动过几次
        self.beats = {}                      # 小节里每个时间的位置，见 _beats
        self.value, self.dots = "quarter", 0
        self.waiting = self.entry = self.drag = self.ahead = None
        self.word = None                     # 按住了歌词：((音, 第几段), 按在多高的地方, 一起挪哪些音的歌词, 往下拖了几格)
        self.among = None                    # 按下的是选中的好几个音里的哪一个
        self.hand = "end"                    # 键盘改选中的线的哪一头
        self.picked = self.pull = None       # 选中的记号：(记号, 第几页, 画面上的位置)；正在拖它的哪一头
        self.bow = Bow(self)                 # 选中的延音线或连音线
        self.texts = Texts(self)             # 标题、声部名字这些文字：指着、选中、在原地改
        self.named = None, {}                # 上次算的唱名
        self.hinted = None, {}               # 上次查的发音提示
        self.legend = None
        self.sung = {}                       # 跟唱打分：音 -> 唱得怎么样
        self.mine = set()                    # 跟唱练习时自己是谱子里哪几个声部
        self.shown_width, self.following = 0, True
        self.sideways = bool(settings.get("sideways"))      # 纸从左往右摆，像翻书一样
        self.turning = None                  # 正在翻页：(定时, 翻到哪里)
        self.path, self.starts = [], []      # 播放光标走的路：[(秒, 页, 行, x)]

        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.frame.bind("<Destroy>", lambda e: self.close_marks(), add="+")
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(1, weight=1)
        self._build_tools()
        self.canvas = tk.Canvas(self.frame, highlightthickness=0, borderwidth=0, width=200, height=10, yscrollincrement=1,
                                xscrollincrement=1, background=shade(PAGE), takefocus=1)
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=(12, 0))
        bar = ctk.CTkScrollbar(self.frame, width=14, command=self._scroll, button_color=EDGE, button_hover_color=SOFT)
        bar.grid(row=1, column=1, sticky="ns", padx=6)
        across = ctk.CTkScrollbar(self.frame, orientation="horizontal", height=12, command=self._scroll_across, button_color=EDGE,
                                  button_hover_color=SOFT)
        self.across = across
        self.canvas.configure(yscrollcommand=bar.set, xscrollcommand=across.set)
        self._bind()
        on_recolor(self.canvas, self._recolor)

    # ---------- 工具栏 ----------
    def _build_tools(self):
        tools = ctk.CTkFrame(self.frame, fg_color="transparent")
        tools.grid(row=0, columnspan=2, sticky="ew", padx=17, pady=(2, 8))
        self.keys = {}
        for value in LENGTHS[:5]:
            key = next(k for k, v in KEYS.items() if v == value)
            self.keys[value] = self._note_key(tools, value, lambda v=value: self.set_length(v), t(NAMES[value]), key)
        self.keys["dot"] = self._note_key(tools, "dot", self.toggle_dot, t("附点"), ".")
        self.keys["tie"] = self._note_key(tools, "tie", self.tie, t("延音线：和后面同样高的音连成一个长音。选中几个音，就把它们连起来"), "T")
        self.keys["staccato"] = self._note_key(tools, "staccato", lambda: self.articulate("staccato"), t("跳音（断音）：给选中的音加上小圆点，唱得短促分开；再按一次去掉"), "Shift+S")
        self.write_button = self.app._button(tools, t("写音"), self.toggle_writing, width=60)
        self._explain(self.write_button, t("先选长短，再在五线谱上点，点哪里就写在哪里"), "N").pack(side="left", padx=(8, 0))
        self.mark_button = self.app._button(tools, t("记号"), self.open_marks, width=60)
        self._explain(self.mark_button, t("给选中的音加 p、f、渐强渐弱、踏板线、连音线、断音、三连音、装饰音……"), "").pack(side="left", padx=(8, 0))
        self.layer_button = self.app._button(tools, t("声部 {k}", k=1), self.switch_layer, width=68)
        self._explain(self.layer_button, t("同一行谱上写两个声部：第 1 个符干朝上，第 2 个朝下。写着选中的音是第几个，点一下就换到另一个"), "V").pack(side="left", padx=(8, 0), after=self.write_button)
        self._show_layer()
        self.force_name = self.app._label(tools, t("力度"), 12, color=SOFT)
        self.force_name.pack(side="left", padx=(14, 0))
        self.force = ctk.CTkEntry(tools, width=58, height=32, corner_radius=8, border_width=1, border_color=EDGE, fg_color=CARD,
                                  text_color=INK, justify="center", font=self.app._font(12))
        self._explain(self.force, t("选中的音弹多重、唱多响：1 到 127，空着就跟着谱上的 p、f 走"), "").pack(side="left", padx=(6, 0))
        self.force.bind("<space>", lambda e: (self.canvas.focus_set(), self.app.after_idle(self.app.toggle), "break")[2])     # 数字里没有空格，按了就是想播放
        self.force.bind("<Return>", lambda e: (self.canvas.focus_set(), "break")[1])
        self.force.bind("<Escape>", lambda e: (self._show_force(), self.canvas.focus_set(), "break")[2])
        self.force.bind("<FocusIn>", lambda e: self.force.after_idle(self.force.select_range, 0, "end"), add="+")    # 直接打数字就换掉原来的
        self.force.bind("<FocusOut>", lambda e: self._take_force(), add="+")
        self._show_force()
        self.force.bind("<Up>", lambda e: self._nudge_force(5))
        self.force.bind("<Down>", lambda e: self._nudge_force(-5))
        self.side_button = self.app._button(tools, t("音量控制"), self.app.toggle_side, width=84)
        self._explain(self.side_button, t("打开或收起右边的音量、静音、独奏、人数和声音"), "F10").pack(side="right")
        self.bottom_button = self.app._button(tools, t("底栏"), lambda: self.app.toggle_shown("bottom"), width=60)
        self._explain(self.bottom_button, t("打开或收起最下面的演唱和播放那几行"), "F9").pack(side="right", padx=(0, 8))
        self.rehearse_button = self.app._button(tools, t("跟唱练习"), self.app.open_rehearsal, width=84)
        self._explain(self.rehearse_button, t("选自己的声部，跟着合唱一起唱：它会突出来，别的变淡变轻，还可以放慢、循环。麦克风听着，告诉你每个音唱得准不准"), "").pack(side="right", padx=(0, 8))
        self.about = ctk.CTkLabel(tools, text="", font=self.app._font(12), text_color=SOFT, anchor="w")
        self.about.pack(side="left", padx=(14, 8), fill="x", expand=True)
        self.words_about = ""
        self.about.bind("<Configure>", lambda e: self._fit_about(), add="+")
        tools.bind("<Configure>", lambda e: self._fit_tools(tools, e.width), add="+")

    def _fit_tools(self, tools, wide):
        """窗口窄得放不下时，先不要“底栏”按钮（右下角还有一个一样的），再不要“力度”两个字，然后不要“音量控制”按钮（菜单里有，
        也可以按 F10），最后不要“声部 1”（V 也一样）：挤掉半个字更难看。"""
        spare = [(self.bottom_button, dict(side="right", padx=(0, 8), after=self.side_button)),
                 (self.force_name, dict(side="left", padx=(14, 0), before=self.force)),
                 (self.side_button, dict(side="right", before=self.rehearse_button)),
                 (self.layer_button, dict(side="left", padx=(8, 0), after=self.write_button))]
        extras = [x for x, _ in spare]
        both = lambda pad: sum(_both(pad))
        left = wide - sum(x.winfo_reqwidth() + both(x.pack_info()["padx"]) for x in tools.winfo_children()
                          if x.winfo_manager() and x is not self.about and x not in extras)
        room = [x.winfo_reqwidth() + both(how.get("padx", 0)) * self.s for x, how in spare]
        for i in reversed(range(len(spare))):            # 从最要紧的开始放
            (x, how), fits = spare[i], sum(room[i:]) <= left
            if fits != bool(x.winfo_manager()):
                x.pack(**how) if fits else x.pack_forget()

    def _fit_about(self):
        """选中了什么：放不下就省掉后面的，只剩一两个字的地方就不写。"""
        font = self.about.cget("font")
        room = self.about.winfo_width() / self.s - 14
        self.about.configure(text=fit(self.words_about, font.measure, room) if room > 60 else "")

    def show_side(self, on):
        self.side_button.configure(fg_color=QUIET_PRESSED if on else QUIET)

    def show_bottom(self, on):
        self.bottom_button.configure(fg_color=QUIET_PRESSED if on else QUIET)

    def _note_key(self, parent, kind, command, about, key):
        button = NoteKey(parent, kind, command, self.s)
        self._explain(button, about, key).pack(side="left", padx=(0, 4))
        return button

    def _explain(self, widget, about, key):
        """鼠标停上去时，说明这个按钮是做什么的、快捷键是什么。"""
        Tip(widget, (about, t("快捷键 {press}", press=key) if key else ""))
        return widget

    # ---------- 键盘和鼠标 ----------
    def _bind(self):
        c = self.canvas
        own_clicks(c)
        c.bind("<Configure>", self._resized)
        c.bind("<Button-1>", self._press)
        c.bind("<Shift-Button-1>", lambda e: self._press(e, "between"))
        c.bind(f"<{CTRL}-Button-1>", lambda e: self._press(e, "one more"))
        c.bind("<B1-Motion>", self._drag_note)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Double-Button-1>", self._double)
        for click in RIGHT:
            c.bind(click, lambda e: (self._right(e), "break")[1])
        c.bind("<Motion>", self._hover)
        c.bind("<Leave>", lambda e: (c.delete("ghost"), self.texts.hover(None)))
        c.bind("<MouseWheel>", lambda e: self._wheel(round(-turned(e) * .8)))
        c.bind("<Shift-MouseWheel>", lambda e: self._scroll_across("scroll", round(-turned(e) * .8), "units"))
        c.bind(f"<{CTRL}-MouseWheel>", lambda e: self._turn(turned(e) / 120, (e.x, e.y)))
        for button, step in ((4, -90), (5, 90)):
            c.bind(f"<Button-{button}>", lambda e, step=step: self._wheel(step))
            c.bind(f"<{CTRL}-Button-{button}>", lambda e, step=step: self._turn(1 if step < 0 else -1, (e.x, e.y)))
        for keys, action in {
            "<Up>": lambda: self.move(semitones=1), "<Down>": lambda: self.move(semitones=-1),
            f"<{CTRL}-Up>": lambda: self.move(octaves=1), f"<{CTRL}-Down>": lambda: self.move(octaves=-1),
            "<Left>": lambda: self.step(-1), "<Right>": lambda: self.step(1),
            "<Shift-Left>": lambda: self._shift(-1), "<Shift-Right>": lambda: self._shift(1),
            "<Prior>": lambda: self.turn(-1),
            "<Next>": lambda: self.turn(1),
            f"<{CTRL}-Home>": lambda: self._to_end(0), f"<{CTRL}-End>": lambda: self._to_end(1),
            "<Delete>": self.delete, "<BackSpace>": self.delete,
            "<Return>": lambda: self.texts.edit() if self.texts.chosen else self.toggle_break(), "<Escape>": self._escape,
        }.items():
            c.bind(keys, lambda e, action=action: (action(), "break")[1])
        for letter, action in {"l": self.write_words, "c": self.copy, "x": self.cut, "v": self.paste, "t": self.edit_words, "k": self.edit_chord, "a": self.select_all}.items():
            for key in letter, letter.upper():               # 大写的是开着大写锁定
                c.bind(f"<{CTRL}-{key}>", lambda e, action=action: (action(), "break")[1])
        for key in "v", "V":
            c.bind(f"<{CTRL}-Shift-{key}>", lambda e: (self.paste_lyrics(), "break")[1])
        c.bind(f"<{CTRL}-Return>", lambda e: (self.toggle_page(), "break")[1])
        c.bind("<period>", alone(self.toggle_dot))
        for letter, action in {"t": self.tie, "s": self.slur, "x": self.flip, "n": self.toggle_writing, "r": self.repeat, "j": self.respell, "v": self.switch_layer, "p": self.pedal_here}.items():
            c.bind(f"<Key-{letter}>", alone(action))
            c.bind(f"<Key-{letter.upper()}>", alone(action))
        for key in "s", "S":
            c.bind(f"<Shift-Key-{key}>", alone(lambda: self.articulate("staccato")))
        for key, value in KEYS.items():
            c.bind(f"<Key-{key}>", alone(lambda value=value: self.set_length(value)))
        for key in "0", "KP_0":
            c.bind(f"<Key-{key}>", alone(self.write_rest))
        for letter in LETTERS:
            for key in letter, letter.lower():
                c.bind(f"<Key-{key}>", alone(lambda letter=letter: self.write(letter)))
                c.bind(f"<Shift-Key-{key}>", alone(lambda letter=letter: self.add_above(letter)))

    def _spot_at(self, event):
        """鼠标下面的音：编号，没有就是 None。同时返回点在哪一页、哪一行。"""
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        i = self._page_at(y, x)
        if i is None:
            return None, None, None
        page, y = self.pages[i], y - self.pages[i].top
        row = next((r for r, s in enumerate(page.systems) if s.top - 5 * self.gap <= y <= s.bottom + 5 * self.gap), None)
        near = [(abs(px - x) + 1.6 * abs(py - y), name) for name, (px, py, _) in page.spots.items()
                if abs(px - x) < 1.6 * self.gap and abs(py - y) < 1.1 * self.gap]
        return min(near)[1] if near else None, i, row

    def _shift(self, way):
        """Shift 加左右键：选中了线就改长短，不然多选一个音。"""
        self.nudge_line(way) if self.picked and self.picked[0].kind in LINES else self.step(way, True)

    def _escape(self):
        """先退出写音，再按一次取消选择。"""
        if close_popup(self.app):
            return
        if self.picked:
            self._unpick()
        elif self.bow.key or self.texts.chosen:
            self._unbow()
        elif self.placing:
            self._place_words(False)
        elif self.writing:
            self.toggle_writing()
        elif self.close_marks():
            pass
        elif self.selected or not self.sung:
            self.select([])
        elif not self.app.rehearsal or not self.app.rehearsal.winfo_exists() or not self.app.rehearsal.scorer.ear:        # 跟唱留下的记号
            self.show_sung([])

    # ---------- 用鼠标写音 ----------
    def toggle_writing(self):
        self.writing = not self.writing
        self.canvas.delete("ghost")
        self.canvas.configure(cursor="")
        self.write_button.configure(fg_color=ACCENT if self.writing else QUIET, hover_color=PRESSED if self.writing else QUIET_PRESSED,
                                    text_color=ON_ACCENT if self.writing else INK)
        if self.writing:
            self.layer = 0
        self._show_layer()
        self.app.tell(t("在五线谱上点一下就写一个音，点在原有的音上面或下面就加成和弦。上面换的长短只管下一个音，按 Esc 结束") if self.writing else self.app._hint())

    def _show_layer(self):
        """按钮上写着第几个声部：正在写的，或者选中的音现在的。什么也没选就变淡。"""
        document = self.app.document
        names = [] if self.writing or not document else [n for n in self.selected if n in document.notes and document.notes[n].find("pitch") is not None]
        layer = self.layer if self.writing else layers.layer_of(document, names[0]) if names else 0
        on, usable = layer == 1, bool(self.writing or names)
        look = t("声部 {k}", k=layer + 1), on, usable
        if look != getattr(self, "layer_look", None):        # 选音要快：没变就不重画
            self.layer_look = look
            self.layer_button.configure(text=look[0], fg_color=ACCENT if on else QUIET, hover_color=PRESSED if on else QUIET_PRESSED,
                                        text_color=ON_ACCENT if on else INK if usable else SOFT)

    def switch_layer(self):
        """写音的时候：换到这行谱的另一个声部接着写。没在写音：把选中的音换到另一个声部。"""
        if self.writing:
            self.layer = 1 - self.layer
            self.typing = False
            self.canvas.delete("ghost")
            self._show_layer()
            self.app.tell(t("现在写的是同一行谱的第二个声部，符干朝下，原来的音不动。再按 V 回到第一个") if self.layer else t("现在写的是第一个声部"))
        elif self.selected:
            self.typing, names = False, list(self.selected)
            if self._edit(names, lambda d: layers.swap(d, names), sound=False) and self.selected:
                self.app.tell(t("换到同一行谱的声部 {k} 了，再点一下就换回来", k=layers.layer_of(self.app.document, self.selected[0]) + 1))
        else:
            self.app.tell(t("请先点选一个音符"))

    def table(self, system=None):
        """画出来的每一条五线谱，从上到下：[(第几个声部, 声部里第几条)]。收起来的声部不算。给了 system 就是这一行谱里的，空着没画的也不算。"""
        document, gone = self.app.document, showing.unseen(self.app)
        if self.tabled[0] != (document, document.version, gone):             # 一次重画要问几百遍
            self.tabled = (document, document.version, gone), [x for x in document.table() if x[0] not in gone]
        found = self.tabled[1]
        if system is None or len(system.rows) >= len(found) or any(k >= len(found) for k in system.rows):
            return found
        return [found[k] for k in system.rows]

    def show_parts(self, gone):
        """收起第几个声部。空的就是全部打开。"""
        document = self.app.document
        names, called = showing.ids(document), [document.title(p) for p in sorted(gone)]
        self.close_entry()
        self.close_marks()
        self._unpick()
        self.app.work.unseen = frozenset(names[p] for p in gone)
        self.select([n for n in self.selected if document.place[n][0] not in gone])
        self.engrave_soon()
        self.app.tell(t("收起来了：{names}。要再打开，点“视图 → 只看几个声部”", names=t("、").join(called)) if gone else t("所有声部都在谱子上了"))

    def _staff_at(self, i, row, y):
        """画面里这个高度最近的五线谱：(第几个声部, 声部里第几条, 上边, 下边)。"""
        staves, table = self.pages[i].systems[row].staves, self.table(self.pages[i].systems[row])
        if len(table) != len(staves):
            return None
        return min(((*x, *s) for x, s in zip(table, staves)), key=lambda s: abs((s[2] + s[3]) / 2 - y))

    def _measure_at(self, i, row, x):
        """x 落在哪个小节：(第几小节, 左边, 右边)。"""
        page = self.pages[i]
        bars, places = page.bars[row], page.systems[row].measures
        if len(bars) != len(places):
            return None
        return next(((m, *place) for m, place in zip(bars, places) if place[0] <= x <= place[1]), None)

    def _beats(self, i, row, m, left, right):
        """这个小节里每个时间在哪里：[(第几拍, x)]。各个声部的音是对齐的，所以空小节也能借别的声部来定位。"""
        document, page = self.app.document, self.pages[i]
        key = document.version, id(page), row, m
        if key not in self.beats:
            found, longest = {}, Fraction(0)
            for p in range(len(document.parts)):
                measure = document.measure(p, m)
                if measure is None:
                    continue
                unit = document.divisions(p, m)
                for voice in {n.findtext("voice") or "1" for n in measure.findall("note")}:
                    events = document.events(measure, voice)
                    for e in events:
                        spot = page.spots.get(e.notes[0].get("id"))
                        longest = max(longest, Fraction(e.end, unit))
                        if spot and spot[2] == row and not (e.rest and len(events) == 1):
                            at = Fraction(e.start, unit)
                            found[at] = min(spot[0], found.get(at, spot[0]))
            first = page.bars[row][0] == m
            found.setdefault(Fraction(0), left + (8 if first else 1.5) * self.gap)
            points = []
            for at, x in sorted(found.items()):          # 装饰音之类可能让顺序乱掉
                if not points or x > points[-1][1]:
                    points.append((at, x))
            if len(self.beats) > 60:         # 拖一条线时，一行里每个小节都要反复用到
                self.beats = {}
            self.beats[key] = points + [(longest, max(right, points[-1][1] + 1))]
        return self.beats[key]

    def _target(self, event):
        """鼠标指着的地方能写什么音：(声部, 小节, 第几条谱, 第几拍, 音名和八度, x, y, 谱的上边, 下边)。"""
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        _, i, row = self._spot_at(event)
        if row is None:
            return None
        page = self.pages[i]
        y -= page.top
        staff, bar = self._staff_at(i, row, y), self._measure_at(i, row, x)
        if not staff or not bar:
            return None
        (p, number, top, bottom), (m, left, right), document = staff, bar, self.app.document
        measure = document.measure(p, m)
        voice = document.voice_on(p, m, number) if measure is not None else None
        if voice is None:
            return None
        points, x = self._beats(i, row, m, left, right), x - .6 * self.gap
        at_x = lambda at: _x_of(points, at)
        # 可以写的位置：每一拍（写短音时是每半拍、四分之一拍），还有原来有音的地方
        unit, step = document.divisions(p, m), min(VALUES[self.value], Fraction(1))
        first = document.events(measure, voice)
        voice = layers.second(document, p, m, number, make=False) if self.layer else voice
        events = document.events(measure, voice) if voice else []
        inside = lambda at: any(e.tuplet and e.start < at * unit < e.end for e in events)
        length = min(points[-1][0], Fraction(first[-1].end, unit)) if first else 0
        grid = {k * step for k in range(int(length / step) + 1) if k * step < length and not inside(k * step)}
        grid |= {Fraction(e.start, unit) for e in events}
        at = min(grid, key=lambda at: abs(at_x(at) - x), default=None)
        if at is None:
            return None
        step = round((bottom - y) / (self.gap / 2))
        line, place = bottom - step * self.gap / 2, document.clef(p, m, number) + step + 7 * octaves_at(self._marks(p), number, (m, at))
        return p, m, number, at, place, at_x(at), line + page.top, top + page.top, bottom + page.top

    def _hover(self, event):
        """写音时，鼠标下面先显示音符会写在哪里；指着歌词时换成输入文字的光标。"""
        c = self.canvas
        if self.glide:                       # 正在缩放，画布上的东西还是原来的大小
            return
        c.delete("ghost")
        if not self.writing:
            picked = self._end_at(event)
            for end in ("start", "end"):
                c.itemconfigure(f"grip-{end}", image=self.touch.knobs()[end == picked])
            text = None if self.placing or picked or self.app.blocked else self.texts.at(event)
            self.texts.hover(text)
            c.configure(cursor="crosshair" if self.placing else "sb_h_double_arrow" if picked else "hand2" if self.bow.at(event) else "xterm" if text else LINE_CURSOR.get(self._mark_at(event)[0].kind, "hand2") if self._mark_at(event) else "xterm" if self._word_at(event) else "")
            return
        target = None if self.app.blocked else self._target(event)
        if target:
            *_, x, y, top, bottom = target
            _, i, row = self._spot_at(event)
            document, (p, m, number) = self.app.document, target[:3]
            shared = self.layer or len(layers.voices(document, p, m, number)) > 1        # 两个声部的符干一上一下
            self._ghost((i, row), x, y, top, bottom, bool(self.layer) if shared else None)

    def _ghost(self, place, x, y, top, bottom, down=None):
        """选了哪种音符，就在 (x, y) 画一个浅蓝色的那种音符。"""
        c, g, n, color = self.canvas, self.gap, density(), blend(shade(ACCENT), shade(CARD), .35)
        if place not in self.rows:
            return
        f = g / SPACE                        # 音符按自己的单位画，原点在 (x, 最上面一条线)
        made = [replace(p, color=color) for p in ghost.note(0, round((y - top) / g * 2) * SPACE / 2, (0, 4 * SPACE), self.value, self.dots, 0, down)]
        spots = [v for p in made for v in (p.numbers[1], p.numbers[3] if p.shape == "line" else p.numbers[1])]
        left, high, right, low = round(x - .6 * g), round(top + min(spots) * f - 1.2 * g), round(x + 3.6 * g), round(top + max(spots) * f + 1.2 * g)
        page, (drawing, begin) = self.pages[place[0]], self.rows[place]
        plain, blue = self.blue.get(place, (None, None))
        below = page.top + page.systems[place[1]].top - begin * self.drawn
        picture = paint(((right - left) * n, (low - high) * n), shade(CARD), self._tinted_sheets(left, high, n), [
            (blue if plain is drawing else drawing, (page.left - left) * n, (below - high) * n, self.drawn * n),
            (Drawing(None, [], color, (None, made, (f, 0, 0, 0, f, 0, 0, 0, 1), ())), (x - left) * n, (top - high) * n, n)], self.app.fonts, veils=self._veils(left, high, n))
        self.under = Picture(picture, c)
        c.create_image(left, high, image=self.under, anchor="nw", tags="ghost")
        c.tag_raise("fresh")

    def _short_lines(self, x, y, top, bottom, color, tag):
        """五线谱外面的音要加的短线。"""
        g = self.gap
        for edge, way in ((bottom, 1), (top, -1)):
            at = edge + way * g
            while way * (y - at) >= -1:
                self.canvas.create_line(x - .4 * g, at, x + 1.6 * g, at, fill=color, width=self.s, tags=tag)
                at += way * g

    def _write_here(self, event):
        target = self._target(event)
        if not target:
            self.app.tell(t("请点在五线谱上"))
            return
        p, m, staff, at, place = target[:5]
        value, dots = self.value, self.dots
        write = layers.write if self.layer else Document.write_at
        if self._edit([None, True], lambda d: write(d, p, m, staff, at, place, value, dots)):
            self._go_on(value, dots)

    def _word_at(self, event):
        """鼠标下面的歌词属于哪个音、是第几段：(音, 段)。"""
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        i = self._page_at(y, x)
        if i is None:
            return None
        page, g = self.pages[i], self.gap
        document, near = self.app.document, []
        for name, (wx, wy) in page.words.items():
            down = round((y - page.top - wy + .8 * g) / (self.app.spacing.verse * self.words_big * g))         # 往下第几行；字的中间比底线高 .8 格
            if -.8 * g < x - wx < 20 * g and 0 <= down < 9 and name in document.notes:
                verses = document.verses(name) or [1]            # 没有的是猜的歌词
                if verses[0] + down in verses:
                    text = (document.lyric(name, verses[0] + down)[0] or self._guess(name)).partition("=")[0]
                    if x - wx < max(4, sum(2.5 if SINGLE.match(c) else 1.2 for c in text)) * g:
                        near.append((x < wx, abs(x - wx), name, verses[0] + down))      # 先看从左边开始的字，再看离得近的
        return min(near)[2:] if near else None

    def _press(self, event, more=None):
        """按下鼠标。more 是 between（按着 Shift，选到这里）或 one more（按着 Ctrl，多选一个或少选一个）。"""
        self._land()
        self.close_entry()
        self._take_force()                   # 填了力度没按回车，就点了别处
        self.canvas.focus_set()
        if self.placing:                     # 正等着点一个音，好在上面写字
            self._place_words(False)
            name, i, row = self._spot_at(event)
            name = name or row is not None and self._empty_at(event, i, row)
            if name:
                self._unpick()
                self.select([name])
                self.canvas.after_idle(self.edit_words)
                return
        if more:
            self._choose_more(event, more)
            return
        if self.writing:
            self._write_here(event)
            return
        if self._end_at(event):              # 选中的线：抓着它的哪里都能拖近的那一头
            self._grab(event)
            return
        text = self.texts.at(event)          # 点一下只是选中，双击才改
        if text and text.kind == "heading":
            self.texts.pick(text)
            return
        if self.bow.key and self.bow.press(event):               # 选中的线，圆点常常压在音符上
            return
        name, *_ = self._spot_at(event)
        if not name and self.bow.press(event):
            return
        self._unbow()
        if text:
            self.texts.pick(text)
            return
        found = None if name else self._mark_at(event)
        if found:
            self._pick(*found)
            if self._end_at(event):          # 不用先点一下再拖
                self._grab(event)
            return
        self._unpick()
        word = self._word_at(event)
        if word:                             # 点歌词就改歌词，按住上下拖就挪位置：等松开鼠标才知道
            chosen = len(self.selected) > 1 and self._words_beside(word[0], self.selected)
            self.word = word, event.y, chosen or self._words_beside(word[0]), 0
            return
        name, i, row = self._spot_at(event)
        self.typing = False
        if name:
            if name not in self.selected or len(self.selected) < 2:
                self.select([name])
            self.drag = event.y, 0
            self.among = name if len(self.selected) > 1 else None
            if not self.app.sounding:
                self.app.sound(self.selected if name in self.selected else [name])
                times = self.app.score.times.get(name)
                if times:                    # 从选中的音开始播放
                    self.app._seek(times[0], show=False)
        else:                                # 五线谱上空白的地方：选中整个小节
            cell = self._cell_at(event, i, row) if row is not None else None
            self.select_bars(cell, cell) if cell else self.select([])
            if row is not None and not self.app.sounding:
                at = self._time_at(i, row, self.canvas.canvasx(event.x))
                if at is not None:
                    self.app._seek(at, show=False)

    def _right(self, event):
        """点右键：点的东西没有选中就先选中，再弹出能对它做什么。"""
        self._land()
        self.close_entry()
        self._take_force()
        self.canvas.focus_set()
        if self.placing:
            self._place_words(False)
        self.typing = False
        name, i, row = self._spot_at(event)
        bow = None if name else self.bow.at(event)
        text = None if bow else self.texts.at(event)
        self._unbow()
        if text:
            self.texts.pick(text)
            menu = Popup(self.app)
            menu.rows(menus.beside(self.app))
            menu.show(event.x_root, event.y_root)
            return
        if bow:
            self.select([])
            self._unpick()
            self.bow.pick(bow[0])
        found = None if name or bow else self._mark_at(event)
        word = None if name or found or bow else self._word_at(event)
        cell = self._cell_at(event, i, row) if row is not None and not (name or found or word or bow) else None
        name = name or word and word[0]
        if found:
            self._pick(*found)
            self._close_choice()
        elif name:
            if name not in self.selected:
                self.select([name])
        elif bow:
            pass
        elif cell:
            a, b, first, last = self.block or (0, -1, 0, -1)
            if not (a <= cell[0] <= b and first <= cell[1] <= last):
                self.select_bars(cell, cell)
        else:
            self.select([])
        menu = Popup(self.app)
        menu.rows(menus.beside(self.app))
        menu.show(event.x_root, event.y_root)

    def show_marks(self, find=None):
        """打开“记号”面板；已经开着就不动。find 是要圈出来的按钮。"""
        if not (self.panel is not None and self.panel.winfo_exists() and getattr(self.panel, "name", "marks") == "marks"):
            self.open_marks(find)
        elif find:
            self.panel.inside.point_out(find)
            self.panel.lift()

    def _choose_more(self, event, more):
        """按着 Shift 或 Ctrl 点音符：只管选，开着“写音”也不会写。"""
        self._unpick()
        self.typing, document = False, self.app.document
        name, i, row = self._spot_at(event)
        cell = self._cell_at(event, i, row) if row is not None else None
        if cell and more == "between" and (self.block or not name):
            at = self.anchor if self.anchor in document.notes else None
            self.select_bars(self.cell if self.block else (self._row_of(at), document.place[at][1]) if at else cell, cell)
            return
        if not name:
            return
        if more == "between" and self.anchor in document.notes:
            self.select(document.between(self.anchor, name), anchor=self.anchor)
        else:
            self.select(document.in_order(set(self.selected) ^ {name}), anchor=name)

    def _cell_at(self, event, i, row):
        """鼠标下面是哪一格：(第几条五线谱, 第几小节)；不在五线谱上就是 None。"""
        y = self.canvas.canvasy(event.y) - self.pages[i].top
        staff, bar = self._staff_at(i, row, y), self._measure_at(i, row, self.canvas.canvasx(event.x))
        if not staff or not bar or not staff[2] - self.gap <= y <= staff[3] + self.gap or self.app.document.measure(staff[0], bar[0]) is None:
            return None
        return self.app.document.table().index(staff[:2]), bar[0]

    def _row_of(self, name):
        """这个音在第几条五线谱上，从整份谱子最上面数。"""
        document = self.app.document
        return document.table().index((document.place[name][0], staff_of(document.notes[name])))

    def select_bars(self, corner, other):
        """选中两格之间的整块小节。"""
        (a, m), (b, n) = corner, other
        whole, seen = self.app.document.table(), self.table()
        way = 1 if b >= a else -1            # 中间隔着收起来的声部，就到那里为止，不去动看不见的音
        b = next((k - way for k in range(a, b + way, way) if whole[k] not in seen and k != a), b)
        block = min(a, b), max(a, b), min(m, n), max(m, n)
        self.select(names_in(self.app.document, block), block=block)
        self.cell = corner

    def select_all(self):
        """选中整份谱子。"""
        self.close_entry()
        whole = self.app.document.table()
        self.select_bars((whole.index(self.table()[0]), 0), (len(whole) - 1, len(self.app.document.parts[0].findall("measure")) - 1))

    def _tints(self, left, top):
        """选中的小节在画布上占哪些地方，左上角算 (left, top)：[(左, 上, 右, 下)]。"""
        found = []
        if self.block:
            a, b, first, last = self.block
            chosen = self.app.document.table()[a:b + 1]
            for page in self.pages:
                for system, bars in zip(page.systems, page.bars):
                    here = [place for m, place in zip(bars, system.measures) if first <= m <= last]
                    seen = [k for k, x in enumerate(self.table(system)) if x in chosen] if here else ()
                    if seen and len(bars) == len(system.measures) and seen[-1] < len(system.staves):
                        found.append((here[0][0] - left, page.top + system.staves[seen[0]][0] - self.gap - top,
                                      here[-1][1] - left, page.top + system.staves[seen[-1]][1] + self.gap - top))
        return found

    def _empty_at(self, event, i, row):
        """点在空小节里任何地方，都算点中那个休止符。"""
        y = self.canvas.canvasy(event.y) - self.pages[i].top
        staff, bar = self._staff_at(i, row, y), self._measure_at(i, row, self.canvas.canvasx(event.x))
        if not staff or not bar or not staff[2] - self.gap <= y <= staff[3] + self.gap:
            return None
        document = self.app.document
        measure = document.measure(staff[0], bar[0])
        notes = [n for n in measure.findall("note") if staff_of(n) == staff[1]] if measure is not None else []
        return notes[0].get("id") if len(notes) == 1 and notes[0].find("rest") is not None else None

    def _drag_note(self, event):
        """上下拖动音符。松开鼠标才真的改。"""
        if self.bow.grab:
            self.bow.drag(event)
            return
        if self.pull:
            self._pull_to(event)
            return
        if self.word:
            self._drag_words(event)
            return
        if not self.drag or self.app.blocked:
            return
        steps = round((self.drag[0] - event.y) / (self.gap / 2))
        if steps != self.drag[1]:
            self.drag = self.drag[0], steps
            self._mark(steps)

    def _release(self, event):
        if self.bow.grab:
            self.bow.release()
            return
        if self.pull:
            self._let_go()
            return
        if self.word:
            self._drop_words()
            return
        steps, self.drag = self.drag[1] if self.drag else 0, None
        among, self.among = self.among, None
        if steps:
            self.move(steps=steps)
            self._mark()
        elif among:                          # 点了选中的好几个音里的一个，又没有拖：只留这一个
            self.select([among])

    def _double(self, event):
        if self.bow.key and self.bow.at(event) and not self.app.blocked:
            self.bow.grab = None
            self.bow.reset()
            return
        text = None if self.writing or self.placing else self.texts.at(event)
        if text:
            self.texts.edit(text)
            return
        word = None if self.writing or self.entry or self.placing or self._spot_at(event)[0] else self._word_at(event)
        if word:
            self.word = None
            self.select([word[0]])
            self.write_words(word[1])
            return
        name = None if self.writing or self.entry else self._spot_at(event)[0]
        if name and self.app.document.notes[name].find("pitch") is not None:
            self.drag = None
            self.write_words()

    # ---------- 选择 ----------
    def _one(self):
        return self.selected[-1] if self.selected else None

    def _first(self):
        """选中的一段里最前面的音符：歌词从这里写起。一个音符也没有，就是最后点的那个。"""
        document = self.app.document
        if self.texts.chosen and self.texts.chosen.kind == "lyric" and self.texts.chosen.key[0] in document.notes:
            return self.texts.chosen.key[0]
        notes = [n for n in self.selected if document.notes[n].find("pitch") is not None and document.notes[n].find("grace") is None]
        notes = [n for n in notes if not any(x.get("type") == "stop" for x in document.notes[n].findall("tie"))] or notes      # 延音线后面的音不另外唱字
        return min(notes, key=lambda n: (document.place[n], document.event(n)[3].start), default=self._one())

    def select(self, names, anchor=None, show=False, block=None):
        notes = self.app.document.notes
        self.block = block
        if names:
            self._unpick()
            self.bow.clear()
            self.texts.clear()
        self.selected = [n for n in names if n in notes]
        gone = showing.unseen(self.app)
        if gone and self.selected:
            seen = [n for n in self.selected if self.app.document.place[n][0] not in gone]
            if seen or not show:             # 看不见的音不选，免得不知不觉改了
                self.selected = seen
            else:                            # 要去看的地方收起来了，就打开
                self.app.work.unseen = frozenset()
                self.engrave_soon()
        self.anchor = anchor or (self.selected[0] if self.selected else None)
        name = self._one()
        if name and notes[name].find("pitch") is not None and notes[name].findtext("type") in LENGTHS:
            self.value, self.dots = notes[name].findtext("type"), min(len(notes[name].findall("dot")), 1)
        self._mark()
        self._describe()
        if show and name:
            self._reveal(name)

    def step(self, direction, extend=False):
        """左右方向键：选前一个或后一个音。"""
        self.typing = False
        if not self.selected:
            return
        if extend and self.block:            # 选着整个小节：多选或少选一个小节
            a, b, first, last = self.block
            row, m = self.cell
            other = (last if first == m and (last > m or direction > 0) else first) + direction
            if 0 <= other < len(self.app.document.parts[0].findall("measure")):
                self.select_bars((row, m), (b if a == row else a, other))
                self._reveal(next((n for n in self.selected if self.app.document.place[n][1] == other), None))
            return
        try:
            beside = (self.app.document.around if extend else self.app.document.beside)(self._one() if direction > 0 or extend else self.selected[0], direction)
            if beside and extend:
                self.select(self.app.document.between(self.anchor, beside), anchor=self.anchor, show=True)
                if self._one() != beside and beside in self.selected:      # 最后一个是刚走到的
                    self.selected.remove(beside)
                    self.selected.append(beside)
            elif beside:
                self.select([beside], show=True)
                if not self.app.sounding:
                    self.app.sound([beside])
        except EditError as e:
            self.app.tell(t(str(e)))

    def _describe(self):
        """说明选中了什么，并在工具栏上标出它的长短。"""
        document, name, words = self.app.document, self._one(), t("点音符改音，双击歌词改歌词")
        tied = short = False
        if name:
            note, (p, m) = document.notes[name], document.place[name]
            part = document.parts[p].get("id")
            title = next((x.findtext("part-name") for x in document.root.iter("score-part") if x.get("id") == part), "") or ""
            what = t("休止符：按 A 到 G 写音，按上面的音符改长短")
            short = note.find("rest") is None and not document.is_grace(name) and any(
                n.find("notations/articulations/staccato") is not None for n in document.event(name)[3].notes)
            if len(self.selected) > 1:
                what = t("选中 {count} 个音", count=len(self.selected))
            elif note.find("pitch") is not None:
                step, alter, octave = pitch_of(note)
                kind = note.findtext("type")
                what = f"{step}{SIGNS.get(alter, '')}{octave}" + (f" {t(NAMES[kind])}" if kind in NAMES else "")
                tied = any(x.get("type") == "start" for x in note.findall("tie"))
            words = t("{part}，第 {number} 小节，{what}", part=title.strip(), what=what,
                      number=document.measure(p, m).get("number", str(m + 1)))
            if self.block:
                a, b, first, last = self.block
                rows = list(dict.fromkeys(document.title(p) for p, _ in document.table()[a:b + 1]))
                words = t("{part}，选中第 {first} 到 {last} 小节" if first < last else "{part}，选中第 {first} 小节", first=self._number(first), last=self._number(last),
                          part=rows[0] if len(rows) == 1 else t("{first} 到 {last}", first=rows[0], last=rows[-1]))
        self.words_about = words
        self._fit_about()
        for value, key in self.keys.items():
            key.press({"dot": self.dots, "tie": tied, "staccato": short}.get(value, value == self.value) if name else False)
        self._show_force()
        self._show_layer()

    def _mark(self, steps=0):
        """给选中的音涂上颜色。steps 是正在拖动时移了几格。"""
        c = self.canvas
        if self.block != self.tinted_block:  # 小节的底色画在音符下面，要整块重画
            self.tinted_block = self.block
            self._show(repaint=True)
        c.delete("mark")
        self.blue = {}
        color, g, blue = shade(ACCENT), self.gap, {}
        for name in self.selected:
            i = self._page_of(name)
            if i is None or name not in self.app.document.notes:       # 换了谱子，新的样子还没有画出来
                continue
            page = self.pages[i]
            x, y, row = page.spots[name]
            y += page.top
            if not steps or self.app.document.notes[name].find("pitch") is None:
                blue.setdefault((i, row), []).append((name, x, y))
                continue
            for lift in (0, steps):          # 正在拖：原来的地方留一个空心的
                hollow = name in page.hollow or not lift
                c.create_polygon(_head(x, y - lift * g / 2, g), fill="" if hollow else color, outline=color, width=2 * self.s if hollow else 1, tags="mark")
            staff = self._staff_of(page, row, page.spots[name][1])
            if staff:                        # 拖到五线谱外面时补上短线
                self._short_lines(x, y - steps * g / 2, staff[0] + page.top, staff[1] + page.top, color, "mark")
        middle = c.canvasy(c.winfo_height() / 2)
        for k, (place, here) in enumerate(sorted(blue.items(), key=lambda kv: abs(kv[1][0][2] - middle))):       # 符头和休止符自己变成蓝色
            if k > 7:                        # 全选的时候，离得远的行画得简单一些，不用等
                hollow = self.pages[place[0]].hollow
                for name, x, y in here:
                    if self.app.document.notes[name].find("pitch") is not None:
                        c.create_polygon(_head(x, y, g), fill="" if name in hollow else color, outline=color, width=2 * self.s if name in hollow else 1, tags="mark")
                continue
            names = {name for name, *_ in here}
            chosen = [k for k, p in enumerate(self.rows[place][0].loose[1]) if p.kind in ("head", "rest") and names & set(p.owners)] if place in self.rows else []
            boxes = [(x - .4 * g, y - 2.2 * g, x + 2 * g, y + 2.2 * g) for _, x, y in here]
            if len(boxes) > 4:               # 很多的时候，一整块画一次更快
                boxes = [tuple(pick(v) for pick, v in zip((min, min, max, max), zip(*boxes)))]
            for box in boxes:
                self._patch(place, box, chosen)
        self._mark_picked()
        self.bow.draw()
        self.texts.draw()
        c.tag_raise("mark")
        c.tag_raise("fresh")
        c.tag_raise("playhead")
        c.tag_raise("entry")

    @staticmethod
    def _staff_of(page, row, y):
        """y 最近的那一条五线谱：(上边, 下边)。"""
        return min(page.systems[row].staves, key=lambda s: abs((s[0] + s[1]) / 2 - y), default=None)

    # ---------- 修改 ----------
    def _edit(self, names, action, sound=True, quick=True):
        """改谱子：action 收到可以修改的谱子，返回改完以后选中哪些音。"""
        notes = self.app.document.notes      # 传 True 的是不用选音符的改动
        if not any(name is True or name in notes for name in names or ()):
            self.app.tell(t("请先点选一个音符或休止符"))
            return None
        chosen = self.app.edit(action, quick)
        if chosen is None:
            return None
        self.select(chosen, show=not (len(chosen) > 1 and any(self._page_of(n) is not None and self._visible(n) for n in chosen)))      # 改一长段时不跳到最后
        if sound and not self.app.player.playing:
            self.app.sound(chosen)
        return chosen

    def move(self, **how):
        self.typing = False
        names, anchor, before = list(self.selected), self.anchor, self._looks()
        if self._edit(names, lambda d: d.move(names, **how)):
            self.anchor = anchor
            if self._lift(before):           # 重新排要一会儿，改过的音先动起来
                self._show()
            self._mark()

    def _looks(self):
        """选中的音和它们旁边几小节里的音：{音: (多高（音名和八度）, 写着什么升降号)}。延音线连着的音、同一小节后面的升降号会跟着变。"""
        document = self.app.document
        near = {(p, m + k) for p, m in (document.place[n] for n in self.selected if n in document.place) for k in (-1, 0, 1)}
        return {n: (STEPS.index(step) + 7 * octave, note.findtext("accidental") or "") for n, note in document.notes.items()
                if document.place[n] in near and note.find("pitch") is not None for step, _, octave in (pitch_of(note),)}

    def _lift(self, before):
        """把改过的音从 before 里的样子换成现在的样子，见 pieces。返回有没有换。"""
        rows = {}
        for name, (height, sign) in self._looks().items():
            i = self._page_of(name)
            if i is not None and name in before and (height, sign) != before[name]:
                x, y, row = self.pages[i].spots[name]
                self.pages[i].spots[name] = x, y - (height - before[name][0]) * self.gap / 2, row
                rows.setdefault((i, row), {})[name] = before[name][0] - height, sign
        for place, changes in rows.items():
            if place in self.rows:
                drawing, begin = self.rows[place]
                notes = self.app.document.notes
                stems = {n: notes[n].findtext("stem") for n in self.pages[place[0]].spots if n in notes and notes[n].findtext("stem") in ("up", "down")}
                self.rows[place] = drawing.altered(lambda pieces, staves: shift(pieces, staves, changes, stems)), begin
        if rows:
            self.shown = None                # 下次 _show 重画
        return bool(rows)

    def _uncover(self, place=None):
        """新图画好了（place 是哪一行，没有就是全部）：盖在上面的可以拿掉了。"""
        self.canvas.delete("cover" if place is None else "cover{}-{}".format(*place))

    def _patch(self, place, box, chosen=(), words=(), whole=False):
        """把一行谱上的几个符号涂成蓝色：重画 box（画布上的 左、上、右、下）那一小块贴上去。chosen 说是哪几个 Piece，words 是第几处字，whole 是这一块里的都涂。"""
        if place not in self.rows:
            return
        (i, r), n = place, density()
        left, top, right, bottom = (round(v) for v in box)
        drawing, begin = self.rows[place]
        page, key = self.pages[i], (id(drawing), tuple(chosen), tuple(words))
        if self.tinted[0] != key:
            self.tinted = key, drawing.altered(lambda pieces, _: [replace(p, color=shade(ACCENT)) if k in chosen else p for k, p in enumerate(pieces)], dict.fromkeys(words, shade(ACCENT)))
        self.blue[place] = self.rows[place][0], self.tinted[1]
        picture = paint(((right - left) * n, (bottom - top) * n), shade(CARD), self._tinted_sheets(left, top, n), [
            (self.tinted[1], (page.left - left) * n, (page.top + page.systems[r].top - begin * self.drawn - top) * n, self.drawn * n)], self.app.fonts, veils=self._veils(left, top, n))
        if whole:
            picture = tinged(picture, shade(NOTES), shade(CARD), shade(ACCENT))
        self.patches = self.patches[-60:] + [Picture(picture, self.canvas)]
        self.canvas.create_image(left, top, image=self.patches[-1], anchor="nw", tags="mark")

    def _words_in(self, place, box, start=False):
        """写在 box（画布上的位置）里的字：[Drawing.texts 里的第几个]。start 是只要从最左边开始的那个。"""
        if place not in self.rows:
            return []
        (i, r), (drawing, begin) = place, self.rows[place]
        page, found = self.pages[i], []
        for k, (x, y, *_) in enumerate(drawing.texts):
            x, y = page.left + x * self.drawn, page.top + page.systems[r].top + (y - begin) * self.drawn
            if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                found.append((x, k))
        return [k for _, k in (sorted(found)[:1] if start else found)]

    def _tinted_sheets(self, left, top, n):
        """选中的小节的底色，给 paint 用。"""
        color = blend(shade(CARD), shade(ACCENT), .14)
        return self._bright(left, top, n) + [(*(round(v * n) for v in box), color, color) for box in self._tints(left, top)]

    def _pieces_in(self, place, kind, box):
        """画在 box（画布上的位置）里的这种符号：[第几个 Piece]。"""
        if place not in self.rows:
            return []
        (i, r), (drawing, begin) = place, self.rows[place]
        _, pieces, (a, _, dx, _, b, dy, *_), _ = drawing.loose
        page, found = self.pages[i], []
        for k, p in enumerate(pieces):
            if p.kind == kind and p.shape == "glyph":
                x = page.left + (a * p.numbers[0] + dx) * self.drawn
                y = page.top + page.systems[r].top + (b * p.numbers[1] + dy - begin) * self.drawn
                if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                    found.append(k)
        return found

    def set_length(self, value):
        self.value, self.dots = value, 0     # 和 MuseScore 一样：换了长短，附点要另外再点
        self._apply_length()

    def toggle_dot(self):
        note = self.app.document.notes[self._one()] if self.selected and not self.typing and not self.writing else None
        if note is not None and note.find("rest") is not None and note.findtext("type") in LENGTHS:
            self.value, self.dots = note.findtext("type"), len(note.findall("dot"))      # 给这个休止符加附点，不是给接着要写的音
        self.dots = 0 if self.dots else 1
        self._apply_length()

    def _apply_length(self):
        """选中的音符或休止符改成这么长；正在写音时，只是定下接着要写的长短。"""
        value, dots, name = self.value, self.dots, self._one()
        self._describe_length()              # 按钮先亮，谱子随后就到
        self.canvas.update_idletasks()
        if name and not self.typing and not self.writing:
            self._edit([name], lambda d: d.set_length(name, value, dots), sound=False)
        self.value, self.dots = value, dots
        self._describe_length()

    def _describe_length(self):
        for value in LENGTHS[:5]:
            self.keys[value].press(value == self.value)
        self.keys["dot"].press(self.dots)

    def write(self, letter):
        """按音名：选中音符就改音高；选中休止符就写上去，接着按会一个一个往后写。"""
        if self.block:                       # 选着整个小节：从第一个音写起，别的不动
            value, dots = self.value, self.dots
            self.select(self.selected[:1])
            self.value, self.dots = value, dots
        document, name = self.app.document, self._one()
        value, dots = self.value, self.dots
        if name and self.typing:
            last, name = document.after(name)
            if name is None:                 # 写到了谱子最后：自动加一个小节接着写
                if self._edit([last], lambda d: d.add_measure(last) and d.write_note(d.around(last, 1), letter, value, dots), quick=False):
                    self._go_on(value, dots)
                return
        if name and (self.typing or document.notes[name].find("pitch") is None):
            if self._edit([name], lambda d: d.write_note(name, letter, value, dots)):
                self._go_on(value, dots)
        else:
            names = list(self.selected)
            self._edit(names, lambda d: d.name_pitch(names, letter))

    def write_rest(self):
        """按 0：写一个休止符，长短是现在选的。"""
        if self.block:
            value, dots = self.value, self.dots
            self.select(self.selected[:1])
            self.value, self.dots = value, dots
        document, name = self.app.document, self._one()
        value, dots = self.value, self.dots
        if name and self.typing:
            last, name = document.after(name)
            if name is None:
                name = last
                action = lambda d: d.add_measure(last) and d.write_rest(d.around(last, 1), value, dots)
            else:
                action = lambda d: d.write_rest(name, value, dots)
        else:
            action = lambda d: d.write_rest(d.main(name), value, dots)
        if self._edit([name], action, sound=False):
            self._go_on(value, dots)

    def _go_on(self, value, dots):
        """写好了一个，等着写下一个。跨小节的音拆成了几段，接着写的还是选好的那个长短。"""
        self.value, self.dots, self.typing = value, dots, True
        self._describe_length()

    def play_key(self, midi, together=False):
        """弹了 MIDI 键盘的一个键：和按音名一样写上去。together 是还按着前一个键：加成和弦。"""
        name = self._one()
        if self.entry or name is None or self.app.document.is_grace(name):
            return
        if together and self.typing and self.app.document.notes[name].find("pitch") is not None:
            value, dots = self.value, self.dots
            if self._edit([name], lambda d: d.add_key(name, midi)):
                self._go_on(value, dots)
        elif not self.typing and self.app.document.notes[name].find("pitch") is not None:
            now = midi_of(self.app.document.notes[name])
            if midi != now:
                self.move(semitones=midi - now)
        else:
            self.write(midi)

    def add_above(self, letter):
        name = self._one()
        self._edit([name], lambda d: d.add_above(name, letter))

    def tie(self):
        document, name = self.app.document, self._one()
        if self.typing and name and document.notes[name].find("pitch") is not None:
            following, value, dots = document.after(name)[1], self.value, self.dots
            if following is None or document.notes[following].find("rest") is not None:     # 正在一个一个往后写：接着写一个连着的
                if self._edit([name], lambda d: d.hold(name, value, dots), sound=False):
                    self._go_on(value, dots)
                return
        self.typing = False
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.tie(names), sound=False)

    def delete(self):
        self.typing = False
        if self.picked:
            self.delete_picked()
            return
        if self.bow.key:
            self.bow.delete()
            return
        if self.texts.chosen:
            self.texts.delete()
            return
        names, block, corner = list(self.selected), self.block, self.cell
        if self._edit(names, lambda d: layers.delete(d, names, block), sound=False) and block:
            self.select(names_in(self.app.document, block), block=block)
            self.cell = corner

    def copy(self):
        if not self.selected:
            self.app.tell(t("请先点选一个音符或休止符"))
        else:
            try:
                if self.block:
                    self.app.clip, self.app.clip_words = copy_bars(self.app.document, self.block), self._words_copied()
                    self.app.tell(t("复制了 {count} 个小节，点一下要贴的小节，按 Ctrl+V 粘贴；按 Ctrl+Shift+V 只粘贴歌词", count=self.app.clip.count))
                    return True
                self.app.clip, self.app.clip_words = self.app.document.copy(self.selected), self._words_copied()
                self.app.tell(t("复制了 {count} 个音，选好位置按 Ctrl+V 粘贴；按 Ctrl+Shift+V 只粘贴歌词", count=sum(len(lane.items) for lane in self.app.clip)))
                return True
            except EditError as e:
                self.app.tell(t(str(e)))

    def cut(self):
        if self.copy():
            before, bars = self.app.document.version, isinstance(self.app.clip, Bars)
            count = self.app.clip.count if bars else sum(len(lane.items) for lane in self.app.clip)
            self.delete()
            if self.app.document.version != before:
                self.app.tell(t("剪下了 {count} 个小节，点一下要贴的小节，按 Ctrl+V 粘贴", count=count) if bars else
                              t("剪下了 {count} 个音，选好位置按 Ctrl+V 粘贴", count=count))

    def _words_copied(self):
        """剪贴板里的文字。"""
        try:
            return self.canvas.clipboard_get()
        except tk.TclError:
            return ""

    def paste(self):
        self.typing = False
        words = self._words_copied()
        if self.selected and len(syllables(words)) > 1 and (not self.app.clip or words != self.app.clip_words):      # 后来又在别处复制了文字：贴的是歌词
            self.paste_words()
            return
        if isinstance(self.app.clip, Bars) and self.selected and (self.block or self._starts_bar(self.selected[0])):
            clip, found = self.app.clip, []
            row, first = (self.block[0], self.block[2]) if self.block else (self._row_of(self.selected[0]), self.app.document.place[self.selected[0]][1])

            def paste(document):
                found.append(paste_bars(document, row, first, clip))
                return names_in(document, found[0])
            if self._covers(row, clip.lanes):
                return
            if self._edit([True], paste, sound=False):
                a, b, first, last = found[0]
                self.select_bars((a, first), (b, last))
                self.app.tell(t("贴好了，不对的话按 Ctrl+Z 撤回"))
            return
        if self.app.clip and self.selected:
            name, lanes = self.selected[0], getattr(self.app.clip, "lanes", self.app.clip)
            if not self._covers(self._row_of(name), lanes):
                self._edit([name], lambda d: d.paste(name, lanes), sound=False)
        else:
            self.app.tell(t("先复制一段音，再点要贴的地方"))

    def copy_picture(self):
        """选中的几个小节做成图片，放进剪贴板。选的不是整个小节，就要它们所在的小节。"""
        document, table = self.app.document, self.app.document.table()
        if self.block:
            a, b, first, last = self.block
            parts = {p for p, _ in table[a:b + 1]}
        elif self.selected:
            places = [document.place[n] for n in self.selected]
            parts, bars = {p for p, _ in places}, [m for _, m in places]
            first, last = min(bars), max(bars)
        else:
            self.app.tell(t("请先点选一个音符或休止符"))
            return
        kept, fonts = tuple(showing.ids(document)[p] for p in sorted(parts)), self.app.fonts

        def finish(pages):
            try:
                if not pages:
                    raise OSError(t("五线谱没有排出来"))
                if len(pages) > 5:
                    raise OSError(t("选得太长了，请用“导出 → 五线谱图片”"))
                snippet.put(snippet.picture(pages, fonts))
            except OSError as e:
                self.app.tell(t("图片没有复制成：{reason}", reason=e))
            else:
                self.app.tell(t("复制成图片了，到聊天或文档里按 {keys} 贴上", keys="⌘V" if MAC else "Ctrl+V"))
        self.app.tell(t("正在做图片……"))
        self.print_out(finish, clip=(first, last, kept))
        self.engrave_soon()

    def _covers(self, row, lanes):
        """从第 row 条谱往下贴，会不会盖住收起来的声部。会就说一声。"""
        here, seen = self.app.document.table()[row:row + max(x.row for x in lanes) - lanes[0].row + 1], self.table()
        if all(x in seen for x in here):
            return False
        self.app.tell(t("这几行里有收起来的声部，先用“视图 → 只看几个声部”打开再粘贴"))
        return True

    def paste_scaled(self, times):
        """贴成 times 倍长：两倍或者一半。"""
        self.typing = False
        if not self.app.clip or not self.selected:
            self.app.tell(t("先复制一段音，再点要贴的地方"))
            return
        name, clip = self.selected[0], getattr(self.app.clip, "lanes", self.app.clip)
        if not self._covers(self._row_of(name), clip):
            self._edit([name], lambda d: d.paste(name, scaled.lanes(clip, times)), sound=False)

    def _starts_bar(self, name):
        note = self.app.document.notes[name]
        return note.find("grace") is None and not self.app.document.event(name)[3].start

    def paste_lyrics(self):
        """只把复制的音上的歌词贴过来，音不动。"""
        self.typing, names, result = False, list(self.selected), []
        clip = getattr(self.app.clip, "lanes", self.app.clip) or []
        if not clip and len(syllables(self._words_copied())) > 1:
            self.paste_words()
            return
        if not any(notes[0].find("lyric") is not None for lane in clip for *_, inner in lane.items for _, notes in inner):
            self.app.tell(t("先选中有歌词的一段音（按住 Shift 点头尾），按 Ctrl+C，再点另一行的第一个音"))
            return

        def fill(document):
            result[:] = document.paste_lyrics(names, clip)
            if not result[0]:
                raise EditError(Text("后面没有音符可以写歌词了"))
            return result[0]
        if self._edit(names, fill, sound=False):
            filled, left = result
            self.app.tell(t("给 {count} 个音写上了歌词，不对的话按 Ctrl+Z 撤回", count=len(filled)) if not left else
                          t("给 {count} 个音写上了歌词；还有 {left} 个字，那里没有对应的音，没有写", count=len(filled), left=left))

    # ---------- 强弱、渐强渐弱、踏板和延长线 ----------
    def open_marks(self, find=None):
        """“记号”面板：给选中的音加记号。它一直开着，可以一边选音一边加；再点一下按钮就收起来。find 是要圈出来的按钮。"""
        if self.close_marks() == "marks":
            return
        close_popup(self.app)
        window = self.panel = ToolWindow(self.app, t("记号"), "marks", self.close_marks, inside=Palette)
        add = lambda action: lambda: self._edit(list(self.selected), action, sound=False)
        names = lambda: list(self.selected)
        loud = lambda x: add(lambda d: set_dynamic(d, names(), x))
        line = lambda text: add(lambda d: add_line(d, names(), text))
        word = lambda text: lambda: self._edit(list(self.selected), lambda d, names=names(): tempo_word(d, names, text))
        crew = lambda text: lambda: self._edit(list(self.selected), lambda d, names=names(): crew_word(d, names, text), sound=False)
        way, sign = lambda kind: lambda: self.articulate(kind), lambda kind: lambda: self.articulate(kind, "ornaments")
        lines, pedals = t("线，画在选中的一段音下面"), t("先选中一段音再点，也可以按 P。谱上的踏板线左右拖就能改长短，挨着的那条会跟着走")
        eighth = t("声音不变，谱子上写低（或写高）一个八度，不用加那么多线。点它可以拖长短，按 Delete 删掉")
        solo = t("从选中的第一个音开始；选中一段再点 Solo，后面会接着写 Tutti。再点一次就去掉")
        window.inside.fill("marks", [
            (t("更多强弱"), t("写在选中的第一个音那里"), [(x, loud(x)) for x in MORE_DYNAMICS] + [
                (t("渐强  ＜"), line("crescendo"), lines), (t("渐弱  ＞"), line("diminuendo"), lines)]),
            (t("唱法和连音"), t("加在选中的音上；已经有了就去掉"), [
                (t("连音线"), self.slur), (t("断音"), way("staccato")), (t("重音"), way("accent")), (t("换气"), way("breath-mark")), (t("延长记号"), self.fermata),
                (t("滑音"), self.write_glide), (t("念白 ×"), self.speak), (t("琶音（和弦）"), self.roll), (t("翻转符干"), self.flip)]),
            (t("几连音"), t("把选中的音平分成几个。附点音符能分成 2、4、5、7 个，别的能分成 3、5、6、7 个"),
             [(t("三连音"), self.triplet), *((str(k), lambda k=k: self.triplet(k)) for k in (2, 4, 5, 6, 7))]),
            (t("装饰音"), t("倚音加在选中的音前面，点它可以改音高，按 Delete 删掉"), [
                (t("短倚音"), self.add_grace), (t("长倚音"), lambda: self.add_grace(False)), (t("颤音"), sign("trill-mark")),
                (t("上波音"), sign("inverted-mordent")), (t("下波音"), sign("mordent")), (t("回音"), sign("turn"))]),
            (t("踏板和八度"), "", [
                (t("加踏板线"), self.pedal_here, pedals), (t("自动加踏板"), self.app.auto_pedal, ""), (t("去掉所有踏板线"), self.app.clear_pedal, ""),
                (t("高八度 8va"), line("8va"), eighth), (t("低八度 8vb"), line("8vb"), eighth)]),
            (t("速度和摇摆"), t("从选中的第一个音开始；再点一次就去掉"), [
                (t("渐慢 rit."), word("rit.")), (t("渐快 accel."), word("accel.")), (t("回原速 a tempo"), word("a tempo")),
                (t("摇摆 Swing"), word("Swing")), (t("轻一点 Light swing"), word("Light swing")), (t("回到平均 Straight"), word("Straight"))]),
            (t("文字、排练和独唱"), "", [
                (t("写文字（表情、速度）…"), self.edit_words, t("写在选中的音上面，例如 dolce、More intense")),
                (t("排练记号 A、B、C1…"), lambda: self.change_sign("rehearsal"), ""), (t("歌词延长线（加上或去掉）"), self.toggle_extend, lines),
                (t("一个人唱 Solo"), crew("Solo"), solo), (t("大家一起唱 Tutti"), crew("Tutti"), solo)])],
            [(x, x, loud(x)) for x in DYNAMICS] + [
                ("渐强", t("渐强  ＜")), ("渐弱", t("渐弱  ＞")), *((x, t(x)) for x in ("连音线", "断音", "重音", "延长记号", "换气", "三连音", "短倚音", "颤音", "加踏板线")),
                ("写文字", t("写文字（表情、速度）…"))])
        if find:
            window.inside.point_out(find)
        self._show_panel()

    def share_dynamics(self):
        """选中的一段里的强弱、渐强渐弱，抄给别的演唱声部。"""
        names, count = list(self.selected), []
        others = sorted({p for row in self.app.rows if not row.line.piano for p in self.app._parts_of(row)})
        if self._edit(names, lambda d: count.append(share(d, names, others)) or names, sound=False, quick=False):
            self.app.tell(t("力度抄给了 {count} 个声部，不对的话按 Ctrl+Z 撤回", count=count[-1]))

    def open_repeats(self):
        """“反复”面板：反复记号、一二结尾和 D.C. 这些跳转记号。和“记号”面板一样一直开着。"""
        if self.close_marks() == "repeats":
            return
        close_popup(self.app)
        window = self.panel = ToolWindow(self.app, t("反复和跳转"), "repeats", self.close_marks, inside=Palette)
        window.name = "repeats"
        do = lambda action, *more: lambda: self._edit(list(self.selected), lambda d, names=list(self.selected): action(d, names, *more), False, False)
        sign = lambda text, kind: (text, do(repeats.jump, kind))
        window.inside.fill("repeats", [
            (t("反复"), t("先选中一段音，再点。已经有了就去掉"),
             [(t("反复选中的小节  |: :|"), do(repeats.repeat)), (t("第一结尾"), do(repeats.ending, 1)), (t("第二结尾"), do(repeats.ending, 2)), (t("第三结尾"), do(repeats.ending, 3))]),
            (t("跳转"), t("跳回去以后，唱到 Fine 就结束，唱到 To Coda 就跳到 Coda"), [
                sign(t("D.C.（回到开头）"), "dacapo"), sign(t("D.S.（回到 Segno）"), "dalsegno"), sign("Segno", "segno"),
                sign("Fine", "fine"), sign("To Coda", "tocoda"), sign("Coda", "coda")]),
            ("", "", [(t("去掉这几小节的反复和跳转"), do(repeats.clear))])])
        self._show_panel()

    def _show_panel(self):
        """面板一开始放在窗口最右边：音量控制开着时，挡住的是它，不是五线谱。"""
        self.panel.show(self.app.winfo_width() - round(22 * self.s), self.canvas.winfo_rooty() - self.app.winfo_rooty() + 8)

    def close_marks(self):
        """收起“记号”或者“反复”面板。返回刚才开着的是哪一个。"""
        window, self.panel = self.panel, None
        if window is None or not window.winfo_exists():
            return False
        window.destroy()
        return getattr(window, "name", "marks")

    def flip(self):
        if self.bow.key:
            self.bow.flip()
            return
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.flip(names), sound=False)

    def join_beams(self):
        """符尾连起来或者断开。"""
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.join_beams(names), sound=False)

    def slur(self):
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.slur(names), sound=False)

    def write_glide(self):
        """选中的音滑到后面一个音。"""
        self._edit(list(self.selected), lambda d, names=list(self.selected): glides.toggle(d, names))

    def fermata(self):
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.fermata(names))

    def speak(self):
        """选中的音念出来，不唱。"""
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.speak(names), sound=False)

    def roll(self):
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.roll(names))

    def articulate(self, kind, group="articulations"):
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.articulate(names, kind, group))

    def add_grace(self, short=True):
        if self._edit(list(self.selected), lambda d, names=list(self.selected): d.add_grace(names, short)):
            self.app.tell(t("加好了，现在选中的就是倚音：按 ↑ ↓ 改音高，按 → 回到主音"))

    def triplet(self, count=3):
        name = self._one()
        if self._edit([name], lambda d: d.triplet(name, count), sound=False) and self.app.document.event(self._one())[3].tuplet:
            self.app.tell(t("分好了。后面几格是休止符，用方向键 → 选中，再按音名键写音"))

    def respell(self):
        self._edit(list(self.selected), lambda d, names=list(self.selected): d.respell(names), sound=False)

    def repeat(self):
        """把选中的一段紧接着再写一遍。选着整个小节，就在后面再写一遍这几个小节。"""
        self.typing = False
        names, block, found = list(self.selected), self.block, []

        def again(document):
            if not block:
                return document.repeat(names)
            found.append(paste_bars(document, block[0], block[3] + 1, copy_bars(document, block)))
            return names_in(document, found[0])
        if self._edit(names, again, sound=False) and found:
            a, b, first, last = found[0]
            self.select_bars((a, first), (b, last))

    def explode(self):
        """选中的和弦从高到低拆给几行人声。"""
        self.typing = False
        if self._edit(list(self.selected), lambda d, names=list(self.selected): explode.split(d, names), sound=False, quick=False):
            self.app.tell(t("拆好了：最高的音在最上面一行。不对的话按 Ctrl+Z 撤回"))

    def transpose(self):
        """选中的音移高或移低一个音程。"""
        self.close_entry()
        names, block = list(self.selected), self.block
        if not names:
            self.app.tell(t("请先点选一个音符"))
            return
        form = Form(self.app, t("选中的音移高或移低"))
        form.menu("", [t("移高"), t("移低")], 0, 110)
        far = form.menu("", [t(x) for x in INTERVALS], 2, 200)
        form.tick(t("只用调里的音（按音阶走，不加临时记号）"))
        form.tick(t("原来的音也留着（变成两个音的和弦）"))
        found = form.ask(t("移调"))
        if found:
            sign, steps = -1 if found[0] else 1, (1, 1, 2, 2, 3, 3, 4, 5, 5, 6, 6, 7)[far()]
            how = dict(steps=sign * steps) if found[2] else dict(interval=(sign * steps, sign * (far() + 1)))
            act = lambda d: (d.add_moved if found[3] else d.move)([n for n in names if d.notes[n].find("pitch") is not None], **how)
            if self._edit(names, act) and block:
                self.select_bars((block[0], block[2]), (block[1], block[3]))
        self.canvas.focus_set()

    def change_clef(self):
        self.close_entry()
        document, name = self.app.document, self._one()
        if not name:
            self.app.tell(t("请先点选要换谱号的那一行里的一个音或者小节"))
            return
        name = self.selected[0]
        p, m = document.place[name]
        staff = staff_of(document.notes[name])
        found = clefs.ask(self.app, document, p, staff, m)
        if found and self._edit([name], lambda d: clefs.set_clef(d, p, staff, *found) or [name], sound=False, quick=False):
            self.app.tell(t("谱号换好了，不对的话按 Ctrl+Z 撤回"))
        self.canvas.focus_set()

    def insert_measures(self):
        """插入几个空小节：选中的小节前面、后面，或者谱子最后。"""
        self.close_entry()
        document, last = self.app.document, len(self.app.document.parts[0].findall("measure")) - 1
        first, end = (self.block[2:] if self.block else (document.place[self._one()][1],) * 2) if self._one() else (None, None)
        form = Form(self.app, t("插入小节"))
        many = form.entry(t("加几个"), "4", 70)
        places = [t("第 {number} 小节前面", number=self._number(first)), t("第 {number} 小节后面", number=self._number(end))] if self._one() else []
        form.menu(t("加在"), [*places, t("谱子最后")], 0 if places else 0, 200)
        form.checks.append(lambda: "" if many().isdigit() and 1 <= int(many()) <= measures.MOST else t("小节数要在 1 到 {most} 之间", most=measures.MOST))
        found = form.ask(t("插入"))
        if found:
            count, where = int(found[0]), found[1] if places else 2
            at = document.measure(0, (first, end, last)[where]).find("note").get("id")
            if self._edit([True], lambda d: measures.insert(d, at, count, where == 0), sound=False):
                self.app.tell(t("加了 {count} 个空小节，不对的话按 Ctrl+Z 撤回", count=count))
        self.canvas.focus_set()

    def change_line(self):
        """换选中的小节右边的小节线。"""
        self.close_entry()
        document, names = self.app.document, list(self.selected)
        if not names:
            self.app.tell(t("请先点选一个音符或休止符"))
            return
        m, kinds = max(document.place[n][1] for n in names), list(measures.LINES)
        form = Form(self.app, t("小节线"))
        now = measures.line_at(document, m)
        form.menu(t("第 {number} 小节右边画", number=self._number(m)), [t(x) for x in kinds], next((i for i, x in enumerate(measures.LINES.values()) if x == now), 0), 200)
        found = form.ask()
        if found:
            self._edit(names, lambda d: measures.set_line(d, names, measures.LINES[kinds[found[0]]]), sound=False)
        self.canvas.focus_set()

    def toggle_extend(self):
        """给选中的音唱的那个字加上或去掉延长线。"""
        name = self._one()
        if not name:
            self.app.tell(t("请先点选一个音符"))
            return
        document = self.app.document
        try:
            name = document.sung_at(document.event(name)[3].notes[0].get("id"))
            if not name:
                raise EditError(Text("这个音没有歌词"))
        except EditError as e:
            self.app.tell(t(str(e)))
            return
        on = not document.extended(name)
        if self._edit([name], lambda d: d.extend(name, on), sound=False) and on:
            self.app.tell(t("加上了延长线。这个字要唱到后面没有歌词的音，才看得见线"))

    def _mark_at(self, event):
        """鼠标下面的记号：(记号, 第几页, 画的时候的位置)。"""
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        i = self._page_at(y, x)
        if i is None:
            return None
        page, g = self.pages[i], self.gap
        y -= page.top
        near = [(max(m[3] - x, x - m[5], 0) + 2 * max(m[4] - y, y - m[6], 0), k) for k, m in enumerate(page.marks)
                if m[0] != "label" and m[3] - .5 * g <= x <= m[5] + .5 * g and m[4] - .7 * g <= y <= m[6] + .7 * g]
        if not near:
            return self._auto_at(x, y, i)
        drawn = page.marks[min(near)[1]]
        mark = self._sung_line(i, drawn) if drawn[0] == "extend" else self._written(i, drawn)
        return (mark, i, drawn) if mark else None

    def _auto_at(self, x, y, i):
        """这里画着自动踏板的哪一段。"""
        for (at, row), (p, under) in self.unders.items():
            if at == i and -1.4 * self.gap <= y - under <= .7 * self.gap:
                for mark, x0, x1 in self._auto_spans(i, row, p):
                    if x0 - .5 * self.gap <= x <= x1:
                        return mark, i, ("pedal", row, -1, x0, under - .9 * self.gap, x1, under)
            size = max(round(1.5 * self.gap), 8)
            if at == i and .7 * self.gap < y - under <= .6 * self.gap + 1.2 * size and (spans := self._auto_spans(i, row, p)):       # “自动踏板”几个字，写在第一段下面
                mark, x0, x1 = min(spans, key=lambda s: s[1])
                if x0 <= x <= x0 + 1.1 * size * len(t("自动踏板")) * (1 if t("自动踏板") == "自动踏板" else .55):
                    return mark, i, ("pedal", row, -1, x0, under - .9 * self.gap, x1, under)
        return None

    def _auto_spans(self, i, row, p):
        """这一行谱上自动踏板的每一段：[(记号, 左, 右)]。"""
        document, bars = self.app.document, self.pages[i].bars[row]
        if self.found_autos[0] != document.version:
            self.found_autos = document.version, {}
        if p not in self.found_autos[1]:
            self.found_autos[1][p] = pedal.spans(document, p)
        here = [m for m in self.found_autos[1][p] if bars and m.start[0] <= bars[-1] and m.end > (bars[0], 0)]
        return [(m, self._x_at(i, row, m.start), self._x_at(i, row, m.end) - .2 * self.gap) for m in here]

    def _sung_line(self, i, drawn):
        """画出来的延长线属于哪个字。"""
        _, row, name, *_ = drawn
        document, page = self.app.document, self.pages[i]
        if name not in document.notes:       # 从上一行连过来的：看这一行这条谱的第一个音
            staff = self._staff_above(i, row, drawn[4])
            here = [n for n, s in page.spots.items() if s[2] == row and document.place.get(n, (None,))[0] == staff[0]
                    and staff_of(document.notes[n]) == staff[1]] if staff else []
            name = min(here, key=lambda n: page.spots[n][0], default=None)
        try:
            name = document.sung_at(document.event(name)[3].notes[0].get("id")) if name else None
        except EditError:
            return None
        return Mark("extend", name, document.place[name][0], "", document.place[name]) if name else None

    def _staff_above(self, i, row, y):
        """y 上面最近的五线谱。"""
        staves, table = self.pages[i].systems[row].staves, self.table(self.pages[i].systems[row])
        found = [(*x, *s) for x, s in zip(table, staves) if s[1] < y]
        return found[-1] if found and len(table) == len(staves) else None

    def _written(self, i, drawn):
        """画出来的记号是谱子里的哪一个：同一种里，离得最近的那个。"""
        kind, row, said, x0, y0, x1, y1 = drawn
        page, document = self.pages[i], self.app.document
        staves, bars = page.systems[row].staves, page.bars[row]
        table = self.table(page.systems[row])
        if not bars or len(table) != len(staves):
            return None
        best = []
        for p in range(len(document.parts)):
            for mark in self._marks(p):
                until = mark.end or mark.start
                if mark.kind != kind or kind == "words" and mark.text != said or kind == "dynamics" and isinstance(said, str) and mark.text != said or mark.start[0] > bars[-1] or until[0] < bars[0]:
                    continue
                lent = (p, mark.staff) not in table          # 它的谱表收起来了，和弦和速度搬到了看得见的谱表上
                if lent and kind not in ("chord", "words"):
                    continue
                top, bottom = staves[0 if lent else table.index((p, mark.staff))]
                away = max(top - y1, y0 - bottom, 0)
                start = self._x_at(i, row, mark.start)
                far = abs(x0 - start) + (abs(x1 - self._x_at(i, row, mark.end)) if mark.end else 0)
                best.append((far + 2 * away + lent * self.gap, mark))
        cost, mark = min(best, key=lambda x: x[0], default=(0, None))
        return mark if cost < 30 * self.gap else None

    def _marks(self, p):
        """一个声部里所有的记号。找一遍要一会儿，谱子没变就用上次的。"""
        document = self.app.document
        if self.found_marks[0] != document.version:
            self.found_marks = document.version, {}
        if p not in self.found_marks[1]:
            self.found_marks[1][p] = marks(document, p)
        return self.found_marks[1][p]

    def _x_at(self, i, row, at):
        """某个时间在这一行的哪里；不在这一行就是这一行的头或尾。"""
        page, (m, beat) = self.pages[i], at
        bars, places = page.bars[row], page.systems[row].measures
        if m < bars[0] or not places:
            return page.systems[row].left
        if m > bars[-1] or m not in bars or bars.index(m) >= len(places):
            return page.systems[row].right
        return _x_of(self._beats(i, row, m, *places[bars.index(m)]), beat)

    def _pick(self, mark, i, drawn):
        """选中一个记号。"""
        self.typing = False
        self.select([])
        self.picked, self.hand = (mark, i, drawn), "end"
        if mark.kind != "dynamics":
            self._close_choice()
        if mark.kind == "extend":
            self.app.tell(t("选中了歌词延长线，按 Delete 去掉"))
        elif mark.kind == "dynamics":
            self.app.tell(t("选中了力度记号：在面板里换，或者按 Delete 去掉"))
            self._open_choice(mark, i, drawn)
        elif mark.text == "automatic":
            self.app.tell(t("这是自动踏板。左右拖就能改这一段；右键点它，可以整条写进谱子"))
        else:
            self.app.tell(t("左右拖改长短，或者按 Shift+←→ 一个音一个音地改；按 Delete 去掉"))
        self._mark()

    def _open_choice(self, mark, i, drawn):
        """力度记号旁边的面板：换成别的，或者删掉。"""
        c, page = self.canvas, self.pages[i]
        close_popup(self.app)
        window = self.choice
        fresh = window is None
        if fresh:                            # 开着就只换里面标出来的那一个，不动它的位置
            window = self.choice = ToolWindow(self.app, t("力度记号"), "dynamics", self._unpick)
        window.inside.clear()
        window.inside.grid_of([(x, lambda x=x: self._change_picked(x)) for x in DYNAMICS + MORE_DYNAMICS], 6, picked=mark.text)
        window.inside.rows([(t("删掉这个记号"), "Delete", self.delete_picked)])
        if fresh:
            window.update_idletasks()        # 先知道它有多宽
            left = c.winfo_rootx() - self.app.winfo_rootx() + round(drawn[5] - c.canvasx(0) + 3 * self.gap)
            window.show(left + window.winfo_reqwidth(), c.winfo_rooty() - self.app.winfo_rooty() + round(page.top + drawn[6] - c.canvasy(0) + 2 * self.gap))

    def _change_picked(self, text):
        """把选中的力度记号换成别的。换完它还是选中的，可以接着换。"""
        if not self.picked:
            return
        mark, i, drawn = self.picked
        if text != mark.text and self._edit([True], lambda d: change_dynamic(d, mark, text), sound=False) is not None:
            self.picked = replace(mark, text=text), i, drawn
            self._open_choice(*self.picked)
            self._mark()

    def _close_choice(self):
        window, self.choice = self.choice, None
        if window is not None and window.winfo_exists():
            window.destroy()

    def _unbow(self):
        if any([self.bow.clear(), self.texts.clear()]):
            self._mark()

    def _unpick(self):
        if self.picked:
            self.picked = self.pull = None
            close_popup(self.app)
            self._close_choice()
            self._mark()

    def _find_picked(self):
        """重排以后，选中的记号画到了哪里。"""
        if not self.picked:
            return
        mark, i, old = self.picked
        self.picked = None
        found = [(mark, k, drawn) for k, page in enumerate(self.pages) for drawn in page.marks
                 if drawn[0] == mark.kind and mark.kind in ("dynamics", *LINES) and abs(k - i) < 2 and self._written(k, drawn) == mark]
        self.picked = min(found, key=lambda x: (x[1] != i, x[2][1] != old[1]), default=None)        # 整份重排以后可能换了一页；线跨两行时还是原来那一段
        if not self.picked:
            self._close_choice()

    def _mark_picked(self):
        """标出选中的记号；线的两头画上可以拖的圆点。"""
        if not self.picked:
            return
        g = self.gap
        mark, i, (_, row, _, x0, y0, x1, y1) = self.picked
        top = self.pages[i].top
        if mark.kind == "dynamics":          # 记号自己变成蓝色
            self._patch((i, row), (x0 - .8 * g, top + y0 - .8 * g, x1 + 1.4 * g, top + y1 + .8 * g),
                        self._pieces_in((i, row), "dynam", (x0 - .3 * g, top + y0, x1, top + y1 + .3 * g)))
            return
        if mark.kind == "extend":
            self.touch.lines([[(x0, top + y0), (x1, top + y0)]])
            return
        y = top + (y1 if mark.kind == "pedal" else (y0 + y1) / 2)
        if mark.text != "automatic":         # 记号自己变成蓝色
            self._patch((i, row), (x0 - .2 * g, top + y0 - .2 * g, x1 + .3 * g, top + y1 + .3 * g), whole=True)
        else:
            self.touch.lines([[(a, top + b), (d, top + e)] for a, b, d, e in self._strokes(mark, x0, y0, x1, y1)])
        for x, end in ((x0, "start"), (x1, "end")):      # 两头的圆点：空心的，鼠标放上去变实，看得出能拉
            self.touch.knob(x, y, tags=("mark", f"grip-{end}"))

    def _end_at(self, event):
        """鼠标指着选中的线的哪一头：start、end 或 None。整条线都算，近的那一头。"""
        if not self.picked or self.picked[0].kind not in LINES or self.app.blocked:
            return None
        mark, i, (_, row, _, x0, y0, x1, y1) = self.picked
        x, y, g = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y) - self.pages[i].top, self.gap
        if abs(y - (y1 if mark.kind == "pedal" else (y0 + y1) / 2)) > 1.6 * g or not x0 - 1.8 * g <= x <= x1 + 1.8 * g:
            return None
        return "start" if x < (x0 + x1) / 2 else "end"

    def _grab(self, event):
        """抓住选中的线。抓在中间也行：那一头从现在的地方跟着鼠标走，不会一下跳过来。"""
        self.hand = self._end_at(event)
        x = self.canvas.canvasx(event.x)
        self.pull, self.reach = [self.hand, None, x, self.picked[2][3 if self.hand == "start" else 5] - x], self._reach(self.picked[0])

    def _reach(self, mark):
        """选中的线最多能拉到哪里。"""
        return limits(self.app.document, mark)

    def _pull_to(self, event):
        """拖线的一头：线跟着鼠标走，竖的虚线是松手以后停的地方，也就是最近的音或拍子。"""
        (end, at, begun, off), (mark, was, drawn) = self.pull, self.picked
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        if at is None and abs(x - begun) < 4 and abs(y - self.pages[was].top - drawn[6]) < 6 * self.gap:
            return                           # 只是点一下
        i = self._page_at(y, x)
        i = was if i is None else i
        page = self.pages[i]
        row = min(range(len(page.systems)), key=lambda r: max(page.systems[r].top - (y - page.top), y - page.top - page.systems[r].bottom - 6 * self.gap, 0))
        here = (was, drawn[1]) == (i, row)
        x += off if here else 0
        low, high = self.reach
        low, high = (low, mark.end) if end == "start" else (mark.start, high)
        places = []
        for m, place in zip(page.bars[row], page.systems[row].measures):
            points = self._beats(i, row, m, *place)
            last = points[-1][0]
            for beat in {at for at, _ in points} | {Fraction(k) for k in range(int(last) + 1)}:
                at = m, beat
                if (end == "end" or beat < last) and low <= at <= high and at != (mark.start if end == "end" else mark.end):
                    places.append((_x_of(points, beat), at))
        if not places:
            return
        spot, at = min(places, key=lambda p: abs(p[0] - x))
        self.pull[1] = at
        # 先画出松手以后的样子
        c, g, color, top = self.canvas, self.gap, shade(ACCENT), page.top
        c.delete("pull")
        if here:
            x = min(max(x, min(places)[0]), max(places)[0])
            self._sketch_beside(end, x, "pull")
            self._sketch_line(end, x, color, "pull")
        c.create_line(spot, top + page.systems[row].top, spot, top + page.systems[row].bottom + 4 * g, fill=color, dash=(4, 3), tags="pull")

    def _lines_beside(self):
        """同一行谱上，和选中的同一种的别的线：[(记号, 左, 右)]。"""
        mark, i, drawn = self.picked
        if mark.text == "automatic":
            return [x for x in self._auto_spans(i, drawn[1], mark.part) if x[0] != mark]
        return [(self._written(i, m), m[3], m[5]) for m in self.pages[i].marks if m[0] == mark.kind and m[1] == drawn[1] and m != drawn and abs(m[6] - drawn[6]) < 3 * self.gap]

    def _sketch_beside(self, end, x, tag):
        """拖着的时候，挨着的线让到哪里也画出来。"""
        mark, i, (_, row, _, x0, y0, x1, y1) = self.picked
        if mark.kind == "octave":
            return
        g, top, when = self.gap, self.pages[i].top, lambda at: moment(self.app.document, mark.part, at)
        for other, a, b in self._lines_beside():
            if other is None or other.staff != mark.staff:
                continue
            left, right = a, b
            if end == "start" and other.end <= mark.start:
                right = x - .2 * g if mark.kind == "pedal" and when(other.end) == when(mark.start) else min(b, x - .2 * g)
            elif end == "end" and other.start >= mark.end:
                left = x + .2 * g if mark.kind == "pedal" and when(other.start) == when(mark.end) else max(a, x + .2 * g)
            if (left, right) != (a, b):
                self.canvas.create_rectangle(a - .15 * g, top + y0 - .15 * g, b + .15 * g, top + y1 + .15 * g, fill=shade(CARD), width=0, tags=tag)
                if right - left > .5 * g:
                    self.touch.lines([[(p, top + q), (d, top + e)] for p, q, d, e in self._strokes(other, left, y0, right, y1)], tag, .13 * g, shade(NOTES))

    def _sketch_line(self, end, x, color, tag):
        """选中的线，一头挪到 x 的样子：盖掉图上原来的，再画新的。"""
        c, g = self.canvas, self.gap
        mark, i, (_, row, _, x0, y0, x1, y1) = self.picked
        top = self.pages[i].top
        c.delete("mark")
        c.create_rectangle(x0 - .15 * g, top + y0 - .15 * g, x1 + .15 * g, top + y1 + .15 * g, fill=shade(CARD), width=0, tags=tag)
        x0, x1 = (min(x, x1 - g), x1) if end == "start" else (x0, max(x, x0 + g))
        self.touch.lines([[(a, top + b), (d, top + e)] for a, b, d, e in self._strokes(mark, x0, y0, x1, y1)], tag, None if tag == "pull" else .13 * g, color)
        if tag == "pull":
            self.touch.knob(x0 if end == "start" else x1, top + (y1 if mark.kind == "pedal" else (y0 + y1) / 2), True, tag)
        return x0, x1

    @staticmethod
    def _strokes(mark, x0, y0, x1, y1):
        """踏板线、八度线、渐强渐弱是哪几条直线。"""
        if mark.kind == "pedal":
            return [(x0, y0, x0, y1), (x0, y1, x1, y1), (x1, y1, x1, y0)]
        if mark.kind == "octave":
            return [(x0, (y0 + y1) / 2, x1, (y0 + y1) / 2)]
        closed, open_ = (x0, x1) if mark.text == "crescendo" else (x1, x0)
        return [(closed, (y0 + y1) / 2, open_, y) for y in (y0, y1)]

    def _let_go(self):
        (end, at, *_), self.pull = self.pull, None
        self.canvas.delete("pull")
        if at is None or at == getattr(self.picked[0], end):
            self._mark()
            return
        self._set_end(end, at)

    def _set_end(self, end, at):
        """选中的线，一头改到 at 这个时间。改好了还是选中的，可以接着改。"""
        mark, i, drawn = self.picked
        start, until = (at, mark.end) if end == "start" else (mark.start, at)
        if (self.app.own_pedal(mark, lambda d, m: stretch(d, m, start, until)) if mark.text == "automatic" else
                self._edit([True], lambda d: stretch(d, mark, start, until), sound=False) is not None):
            when = lambda at: moment(self.app.document, mark.part, at)
            new = next((m for m in marks(self.app.document, mark.part) if m.kind == mark.kind and m.staff == mark.staff
                        and when(m.start) == when(start) and when(m.end) == when(until)), None)
            self.picked = self.picked or (mark, i, drawn)
            x = self._x_at(i, drawn[1], at) if at[0] in self.pages[i].bars[drawn[1]] else None
            if x is not None and self.picked:            # 图还没画好，先画上新的样子
                place = i, drawn[1]
                x0, x1 = self._sketch_line(end, x, shade(NOTES), ("cover", "cover{}-{}".format(*place)))
                drawn = *drawn[:3], x0, drawn[4], x1, drawn[6]
            self.picked = (new, i, drawn) if new and self.picked else None
            self._mark()

    def nudge_line(self, way):
        """Shift 加左右键：刚才拖过或点过的那一头，挪一个音。"""
        mark = self.picked[0]
        at = None if self.app.blocked else step_from(self.app.document, mark.part, getattr(mark, self.hand), way)
        low, high = limits(self.app.document, mark)
        if at is not None and low <= at <= high and (at < mark.end if self.hand == "start" else at > mark.start):
            self._set_end(self.hand, at)

    def pedal_here(self):
        """选中的一段音踩一个踏板，原来压着的让开。别的地方是自动踏板的，先整个写进谱子，不然只剩下这一个。"""
        names = list(self.selected)
        if not names or self.app.blocked:
            self.app.tell(t("先选中钢琴的一段音，再按 P"))
            return
        p = self.app.document.place[names[0]][0]
        self.app._settle()                   # 刚写的钢琴音也要认出来
        if p not in self.app._pianos():
            self.app.tell(t("先选中钢琴的一段音，再按 P"))
            return
        if p in {part for part, _ in self.unders.values()}:
            if self.app.own_pedal(Mark("pedal", "automatic", p, "1", (0, 0), (0, 0)), lambda d, _: add_line(d, names, "pedal")):
                self.select(names)
        else:
            self._edit(names, lambda d: add_line(d, names, "pedal"), sound=False)

    def delete_picked(self):
        mark = self.picked[0]
        self._unpick()
        if mark.text == "automatic":
            self.app.own_pedal(mark, delete_mark)
        elif mark.kind == "extend":
            self._edit([mark.text], lambda d: (d.extend(mark.text, False), [])[1], sound=False)
        else:
            self._edit([True], lambda d: delete_mark(d, mark), sound=False)

    # ---------- 单独一个音的力度 ----------
    def _show_force(self):
        """工具栏里显示选中的音单独写的力度。"""
        value = strength(self.app.document, self.selected) if self.selected else None
        text = str(value) if value else t("自动")
        if self.force.get() != text:
            self.force.delete(0, "end")
            self.force.insert(0, text)

    def _take_force(self):
        names, text = list(self.selected), self.force.get().strip()
        now = strength(self.app.document, names)
        if not names or text == (str(now) if now else t("自动")):
            self._show_force()
            return
        if text and text != t("自动") and not text.isdigit():
            self._show_force()
            self.app.tell(t("力度要填 1 到 127 的数字"))
            return
        value = min(max(int(text), 1), 127) if text.isdigit() else None
        self._edit(names, lambda d: set_strength(d, names, value), sound=False)
        self._show_force()

    def _nudge_force(self, step):
        text = self.force.get().strip()
        self.force.delete(0, "end")
        self.force.insert(0, str(min(max((int(text) if text.isdigit() else 80) + step, 1), 127)))
        return "break"

    # ---------- 谱头和换行 ----------
    def edit_heading(self):
        """打开窗口，改标题和作者。"""
        self.close_entry()
        document = self.app.document
        values = None if self.app.blocked else heading.ask(self.app, document)
        if values is not None:
            if values != heading.read(document.root):
                self._edit([True], lambda d: heading.write(d, values), sound=False)
            self.titles = None, []
            self._draw_heading()             # 字先换上，五线谱要不要挪随后就到
        self.canvas.focus_set()

    def _draw_heading(self):
        """在第一页最上面写标题和作者。"""
        c, document = self.canvas, self.app.document
        c.delete("title")
        if not self.pages:
            return
        page, f, n, air = self.pages[0], self.drawn, density(), self.app.spacing.air
        key = document.version, air, round(page.height / f), page.big
        if self.titles[0] != key:
            self.titles = key, heading.lines(document.root, air, page.height / f, page.big)
        self.heads, self.feet = [], []
        faces, drawn = {place: heading.font_of(place, self.app.fonts) for place in ("title", "people")}, {}
        for x, y, size, side, words, bold, place in heading.spots(self.titles[1], page.width / f, air[0] * page.big,
                                                                     lambda words, size: width_of(words, size, faces["people"])):
            self.heads.append(("text", (page.left + x * f, page.top + (y + .34 * size) * f), shade(NOTES), "", 0, (words, size * f, side, faces[place], bold)))
            key = words, size * f * n, faces[place], bold, shade(NOTES), shade(CARD)
            drawn[key] = self.headed.get(key) or Picture(picture_of(*key), c)
            c.create_image(page.left + x * f + {"start": -2, "end": 2}.get(side, 0), page.top + y * f, image=drawn[key], tags="title",
                           anchor={"start": "w", "middle": "center", "end": "e"}[side])
        for i, page in enumerate(self.pages):            # 每页上面角上的页数
            edge = min((s.left for s in page.systems), default=heading.SIDE * f) / f
            for x, y, size, side, words, bold, _ in heading.number(i, page.width / f, min(edge / heading.SIDE, 1.5 * page.big), page.big):
                self.feet.append(("text", (page.left + x * f, page.top + (y + .34 * size) * f), shade(NOTES), "", 0, (words, size * f, side, self.app.fonts, bold)))
                key = words, size * f * n, self.app.fonts, bold, shade(NOTES), shade(CARD)
                drawn[key] = self.headed.get(key) or Picture(picture_of(*key), c)
                c.create_image(page.left + x * f, page.top + y * f, image=drawn[key], tags="title", anchor={"start": "w", "end": "e"}[side])
        self.headed = drawn                  # 没变的下次不用再画

    def toggle_page(self):
        """选中的小节后面换到下一页，或者取消。"""
        name = self._one()
        if self._edit([name], lambda d: d.toggle_break(name, True), sound=False):
            m = self.app.document.place[name][1] + 1
            self.app.tell(t("第 {number} 小节从新的一页开始。同样再点一次就取消", number=self._number(m)) if m in self.app.document.xml.pages()
                          else t("第 {number} 小节前面的换页取消了", number=self._number(m)))

    def toggle_break(self):
        """选中的小节后面换到下一行，或者取消。"""
        name = self._one()
        if self._edit([name], lambda d: d.toggle_break(name), sound=False):
            m = self.app.document.place[name][1] + 1
            self.app.tell(t("第 {number} 小节从新的一行开始。再按一次回车就取消", number=self._number(m)) if m in self.app.document.xml.breaks()
                          else t("第 {number} 小节前面的换行取消了", number=self._number(m)))

    def _number(self, m):
        return self.app.document.measure(0, m).get("number", str(m + 1))

    def _draw_breaks(self):
        """自己加的换行，在行尾画一个小记号。"""
        c, g = self.canvas, self.gap
        c.delete("break")
        leaves = self.app.document.xml.pages() if self.breaks else ()
        for page in self.pages if self.breaks else ():
            for bars, system in zip(page.bars, page.systems):
                if bars and bars[-1] + 1 in self.breaks:
                    c.create_text(system.right + .3 * g, page.top + system.top - 1.6 * g, text="⇊" if bars[-1] + 1 in leaves else "↵", anchor="e", fill=shade(ACCENT),
                                  font=(FONT, -round(2.2 * g)), tags="break")

    def show_sung(self, results):
        """跟唱的结果画在谱子上。空的就是擦掉。"""
        self.sung = {r.note.ref: r.kind for r in results}
        self._draw_sung()
        self._explain_sung()

    def _explain_sung(self):
        """谱子上有跟唱的记号时，右上角写着每种是什么意思。"""
        if self.legend:
            self.legend.destroy()
            self.legend = None
        if self.sung:
            self.legend = tk.Label(self.canvas, borderwidth=0, highlightthickness=1, highlightbackground=shade(EDGE), background=shade(CARD), padx=8, pady=4)
            self.legend.photo = Picture(singalong.legend(self.s, CARD, t("按 Esc 收起")), self.legend)
            self.legend.configure(image=self.legend.photo)
            self.legend.place(relx=1, x=-round(12 * self.s), y=round(10 * self.s), anchor="ne")

    def _draw_sung(self):
        """五线谱上面一排记号：绿点是准，▲ 偏高，▼ 偏低，红叉是唱成了别的音，空心的圈是没唱到。"""
        c, g = self.canvas, self.gap
        c.delete("sung")
        for page in self.pages if self.sung else ():
            for name in self.sung.keys() & page.spots.keys():
                x, y, r = page.spots[name]
                staff = self._staff_of(page, r, y)
                x, y, kind = x + .6 * g, page.top + min(staff[0] if staff else y, y - .6 * g) - 1.7 * g, self.sung[name]
                color, w = shade(singalong.COLORS[kind]), .55 * g
                if kind in ("high", "low"):
                    up = 1 if kind == "high" else -1
                    c.create_polygon(x - w, y + .8 * w * up, x + w, y + .8 * w * up, x, y - .9 * w * up, fill=color, outline="", tags="sung")
                elif kind == "wrong":
                    for way in 1, -1:
                        c.create_line(x - .8 * w, y - .8 * w * way, x + .8 * w, y + .8 * w * way, fill=color, width=max(.28 * g, 1.5), tags="sung")
                else:
                    c.create_oval(x - .7 * w, y - .7 * w, x + .7 * w, y + .7 * w, fill=color if kind == "right" else "", outline=color, width=1.5 * self.s, tags="sung")

    def draw_pedal(self):
        """自动踏板不写在谱子里，用彩色的虚线画在钢琴下面，和谱子自己的踏板线分得清。"""
        c, g, color, wide = self.canvas, self.gap, shade(ACCENT), 1.3 * self.s
        c.delete("auto")
        self.unders, self.autos, self.autoed = {}, {}, set()
        if self.picked and self.picked[0].text == "automatic":
            self._unpick()                   # 位置可能变了
        if not self.pages or not self.app.score:
            return
        for row in self.app.rows:
            if not row.line.drawn or self.app._part_of(row) in showing.unseen(self.app):
                continue
            pieces = {}                      # 每一行谱上有哪几段：反复的地方只画一次
            for down, up in pressed(row.line):
                for i, r, x0, x1, first, last in self._pieces(down, up):
                    pieces.setdefault((i, r), {}).setdefault(round(x0), (x0, x1, first, last))
            part = self.app._part_of(row)
            for (i, r), spans in pieces.items():
                y = self._under(i, r, part)
                self.unders[i, r] = part, y - self.pages[i].top
                items = self.autos[i, r] = self.autos.get((i, r), [])
                for x0, x1, first, last in spans.values():
                    items.append(("line", (x0, y, x1, y), color, "", wide, (4, 3)))
                    items += [("line", (x, y, x, y - .9 * g), color, "", wide, ()) for x in [x0] * first + [x1] * last]
                size = max(round(1.5 * g), 8)
                items.append(("text", (min(spans.values())[0], y + .25 * g + size), color, "", 0, (t("自动踏板"), size, "start", None, False)))
        self._show_pedal()

    def _show_pedal(self):
        """自动踏板只把看得见的几页放到画布上：长的谱子有上千条线，全放上去，放大一下就要等一两秒。"""
        c, sight = self.canvas, self.autos and self._sight()
        for place in [place for place in self.autos if place not in self.autoed and self._in_sight(place[0], sight)]:
            self.autoed.add(place)
            for kind, spots, color, _, wide, more in self.autos[place]:
                if kind == "line":
                    c.create_line(*spots, fill=color, width=wide, dash=more, tags="auto")
                else:
                    c.create_text(spots[0], spots[1] - more[1], text=more[0], anchor="nw", fill=color, font=(FONT, -more[1]), tags="auto")

    def _pieces(self, down, up):
        """从 down 秒到 up 秒画在哪里：[(第几页, 第几行谱, 左, 右, 是不是开头, 是不是结尾)]，换行就分成几段。"""
        a, b, g = self._place_at(down), self._place_at(up - .01), self.gap
        if not a or not b or b < a:          # 反复回到了前面：画到这一行的最后
            b = a and (*a[:2], self.pages[a[0]].systems[a[1]].right)
        found, at = [], a and a[:2]
        while at and at <= b[:2]:
            i, r = at
            system = self.pages[i].systems[r]
            left = a[2] if at == a[:2] else min((x for _, pi, pr, x in self.path if (pi, pr) == at), default=system.left)
            right = b[2] - .2 * g if at == b[:2] else system.right
            if right - left > .5 * g:
                found.append((i, r, left, right, at == a[:2], at == b[:2]))
            at = (i, r + 1) if r + 1 < len(self.pages[i].systems) else (i + 1, 0) if i + 1 < len(self.pages) and self.pages[i + 1].systems else None
        return found

    def _under(self, i, r, part):
        """这一行谱上，第 part 个声部下面空着的地方有多高。"""
        page, g = self.pages[i], self.gap
        system = page.systems[r]
        table = [p for p, _ in self.table(system)]
        k = len(table) - 1 - table[::-1].index(part) if part in table and len(table) == len(system.staves) else len(system.staves) - 1
        bottom = system.staves[k][1]
        below = system.staves[k + 1][0] if k + 1 < len(system.staves) else None
        things = [y + .5 * g for x, y, row in page.spots.values() if row == r] + [m[6] for m in page.marks if m[1] == r and m[0] != "extend"]
        low = max([bottom + 1.5 * g] + [y for y in things if y > bottom and (below is None or y < below - 2 * g)]) + 1.6 * g
        return page.top + (low if below is None else min(low, below - 1.5 * g))

    # ---------- 跟唱练习 ----------
    def show_mine(self):
        """换了自己的声部：谱子重新涂一遍。"""
        self.mine = rehearse.parts(self.app) if self.app.score else set()
        if self.pages and not self.away:
            self._show(repaint=True)

    def _bands(self):
        """自己的声部在画布上占哪里：[(第几页, 第几行谱, 左, 右, [(上, 下)])]，没在排练是空的。"""
        if not self.mine or not self.app.score:
            return
        g, sight = self.gap, self._sight()
        for i, page in enumerate(self.pages):
            if not self.glide and not self._in_sight(i, sight):
                continue
            for r in range(len(page.systems)):
                found = rehearse.bands(page, r, [p for p, _ in self.table(page.systems[r])], self.mine, g)
                if found:
                    yield i, r, page.left + 1, page.left + page.width - 1, found

    def _bright(self, left, top, n=1):
        """自己的声部下面垫一条浅浅的颜色，给 paint 用。"""
        color = blend(shade(CARD), shade(ACCENT), .07)
        return [(*(round(v * n) for v in (x0 - left, self.pages[i].top + a - top, x1 - left, self.pages[i].top + b - top)), color, color)
                for i, _, x0, x1, found in self._bands() for a, b in found]

    def _veils(self, left, top, n=1):
        """别的声部上面蒙的纸色，给 paint 用。"""
        made = []
        for i, r, x0, x1, found in self._bands():
            down = self.pages[i].top - top
            for a, b, c, d in rehearse.veils(self.pages[i], r, found, self.gap):
                made.append((*(round(v * n) for v in (max(a, x0) - left, down + b, min(c, x1) - left, down + d)), shade(CARD), .62))
        return made

    # ---------- 小节、拍号和调号 ----------
    def add_measure(self):
        self._edit([self._one()], lambda d: d.add_measure(self._one()), sound=False)

    def delete_measure(self):
        name, block = self._one(), self.block
        if not block:
            self._edit([name], lambda d: d.delete_measure(name), sound=False)
            return

        def cut(document):
            chosen = []
            for _ in range(block[2], block[3] + 1):      # 后面的一个个补上来
                chosen = document.delete_measure(document.measure(0, block[2]).find("note").get("id"))
            return chosen
        self._edit([name], cut, sound=False)

    def edit_pickup(self):
        """设置弱起和不完全的最后一小节。"""
        self.close_entry()
        found = pickup.ask(self.app, self.app.document)
        if found and found != pickup.lengths(self.app.document) and self._edit([True], lambda d: pickup.change(d, *found), sound=False, quick=False):
            self.app.tell(t("小节的长短改好了，不对的话按 Ctrl+Z 撤回"))
        self.canvas.focus_set()

    def change_sign(self, tag, there=None):
        """换调号（key）、拍号（time）或速度（tempo），或者整首移调（transpose）：弹出窗口选换成什么、从第几小节到第几小节。

        也可以写排练记号（rehearsal），there 是点了哪个时间的记号。"""
        self.close_entry()
        document = self.app.document
        chosen = [document.place[n] for n in self.selected if self._visible(n)]       # 选中的音早就翻过去了，就从看见的地方开始
        found = (ask_transpose(self.app, document) if tag == "transpose" else
                 ask_tempo(self.app, document, chosen, self._first_bar()) if tag == "tempo" else
                 ask_rehearsal(self.app, document, chosen, self._first_bar(), there) if tag == "rehearsal" else
                 ask_sign(self.app, document, tag, chosen, self._first_bar()))
        if found:
            words, name, action = found
            self.typing = False
            if self._edit([name], action, sound=False, quick=False):
                self.app.tell(words)
        self.canvas.focus_set()

    def line_empty(self, name):
        """这个音在的那一行谱里，它那个声部是不是从头到尾都空着。"""
        document, page = self.app.document, next((page for page in self.pages if name in page.spots), None)
        if not page or document.notes[name].find("pitch") is not None:
            return False
        row, part = page.spots[name][2], document.place[name][0]
        return not any(spot[2] == row and n in document.notes and document.place[n][0] == part and document.notes[n].find("pitch") is not None for n, spot in page.spots.items())

    def edit_sound(self):
        """改选中的音上那个字的读音。"""
        self.close_entry()
        self.app._settle()
        document, name = self.app.document, self._first()
        name = document.sung_at(name) if name and document.notes[name].find("pitch") is not None and document.notes[name].find("grace") is None else None
        line = next((line for line in self.app.score.lines if not line.piano and any(n.ref == name for n in line.notes)), None)
        if not name or not line:
            self.app.tell(t("先点选一个有歌词的音"))
            return
        (written, joined) = document.lyric(name)
        new = sayas.ask(self.app, line, name, written)
        if new is not None and new != written:
            self._edit([name], lambda d: d.set_lyric(name, new, joined), sound=False)
        self.canvas.focus_set()

    def edit_words(self, mark=None):
        """改谱子上的一处文字，或者在选中的音上面写新的。"""
        self.close_entry()
        names = list(self.selected)
        if not mark and self.texts.chosen and self.texts.chosen.kind == "words":
            self.texts.edit()
            return
        if not mark and not names:
            self._place_words(True)
            return
        text = ask_words(self.app, mark.text if mark else None)
        if text is not None and text != (mark.text if mark else ""):
            self._edit([True] if mark else names, lambda d: set_words(d, mark, text) if mark else add_words(d, names, text), sound=False)
        self.canvas.focus_set()

    def edit_chord(self, mark=None):
        """改谱子上的一个和弦，或者在选中的音上面写新的。"""
        self.close_entry()
        names, document = list(self.selected), self.app.document
        if not mark and self.texts.chosen and self.texts.chosen.kind == "chord":
            self.texts.edit()
            return
        if not mark and not names:
            self.app.tell(t("请先点选一个音符或休止符，和弦写在它上面"))
            return
        if not mark:                         # 选中的音上面已经有了，就是改它
            p, staff, at, _ = marks_span(document, names)
            mark = next((m for m in self._marks(p) if m.kind == "chord" and m.start == at and m.staff == staff), None)
        text = chords.ask(self.app, mark.text if mark else "")
        if text is not None and text != (mark.text if mark else ""):
            self._edit(names or [True], lambda d: chords.set_chord(d, names, text, mark), sound=False)
        self.canvas.focus_set()

    def guess_chords(self):
        if self._edit([True], lambda d: chords.write_all(d) or self.selected, sound=False) is not None:
            self.app.tell(t("和弦写好了，双击可以改。不想要就按 Ctrl+Z 撤回"))

    def clear_chords(self):
        self._edit([True], lambda d: chords.clear(d) or self.selected, sound=False)

    def _place_words(self, on):
        """没选中音就要写文字：等用户点一个音。"""
        self.placing = on
        self.canvas.configure(cursor="crosshair" if on else "")
        self.app.tell(t("现在点一个音，文字就写在它上面。不写了按 Esc") if on else "")

    def _first_bar(self):
        """画面里最上面那一行从第几小节开始。"""
        top = self.canvas.canvasy(0)
        return next((page.bars[r][0] for page in self.pages for r, system in enumerate(page.systems)
                     if page.top + system.top >= top - self.gap and page.bars[r]), 0)

    # ---------- 歌词 ----------
    def write_words(self, verse=1):
        """直接在谱子上写选中的音的第 verse 段歌词。"""
        self.close_entry()
        document, name = self.app.document, self._first()
        if not name or document.notes[name].find("pitch") is None:
            self.app.tell(t("请先点选一个音符"))
            return
        try:
            name = document.event(name)[3].notes[0].get("id")      # 和弦的歌词写在第一个音上
            words, joined = document.lyric(name, verse)
            words = words or self._guess(name) * (not document.verses(name))         # 猜的歌词也可以接着改；没改就还是猜的
        except EditError as e:
            self.app.tell(t(str(e)))
            return
        i = self._page_of(name)
        if i is None:
            return
        self.typing = False
        self.select([name], show=True)
        x, y, size = self._word_place(i, name, verse)
        words += "_" * document.extended(name, verse)
        face = fonts.face(self.app.fonts, words), -size
        measure = tkfont.Font(self.canvas, face).measure
        typed = tk.StringVar(self.canvas, words)
        entry = field(self.canvas, typed, face, self.s)
        entry.select_range(0, "end")
        entry.icursor("end")
        old = measure(words)
        frame = Frame(self.canvas, (x, y - .6 * size, x + old, y + .6 * size), size, self.s)
        box = self.canvas.create_window(x, y, window=entry, anchor="w", tags="entry")

        def fit(*_):
            """框跟着字变宽。"""
            wide = round(max(measure(typed.get()), .8 * size)) + 3
            self.canvas.itemconfigure(box, width=wide)
            frame.fit(x, y, wide)
        typed.trace_add("write", fit)
        entry.typed = typed
        fit()
        self.canvas.update_idletasks()       # 框真的放上去了才接得住键盘；不然打得快的人，前几个字母会变成写音的命令
        entry.focus_set()
        self.entry = entry, name, words, joined, verse
        go = lambda step, joined=False: (self._next_word(step, joined), "break")[1]
        entry.bind("<Return>", lambda e: go(1))
        entry.bind("<Tab>", lambda e: go(1))
        entry.bind("<Shift-Tab>", lambda e: go(-1, None))
        whole = lambda: entry.selection_present() and entry.index("sel.first") == 0 and entry.index("sel.last") == entry.index("end")

        def marked(event):
            """还没动过的字后面直接打标点，就加在后面（前引号加在前面），不会把字换掉。"""
            sign = event.char
            if words and whole() and len(sign) == 1 and (unicodedata.category(sign)[0] == "P" or sign in "=＝~～"):
                entry.selection_clear()
                front = unicodedata.category(sign) in ("Ps", "Pi")
                entry.insert(0 if front else len(entry.get().rstrip("_")) if sign != "_" else "end", sign)
                entry.icursor("end")
                return "break"

        def key(step, joined, plain):
            """空格和减号。Windows 上用输入法打的字，Tk 只看编号的后半截认是哪个键，“鼠”（9F20）就成了空格（20），所以要看打出来的到底是什么。"""
            return lambda event: marked(event) if event.char not in ("", plain) else go(step, joined)
        entry.bind("<Key>", marked)
        entry.bind("<space>", key(1, False, " "))
        entry.bind("<minus>", key(1, True, "-"))

        def arrow(step):
            """字还没改（全选着），或者光标已经到头了，左右方向键就去旁边的歌词；不然在字里面移动。"""
            if whole() or not entry.selection_present() and entry.index("insert") == (entry.index("end") if step > 0 else 0):
                return go(step, None)

        def pasted(event):
            """粘贴一整段歌词：一个音一个字。只有一个字就照常粘贴。"""
            try:
                if len(syllables(self.canvas.clipboard_get())) > 1:
                    self.paste_words()
                    return "break"
            except tk.TclError:
                return "break"
        entry.bind("<Right>", lambda e: arrow(1))
        entry.bind("<Left>", lambda e: arrow(-1))
        entry.bind("<Down>", lambda e: (self._other_verse(1), "break")[1])
        entry.bind("<Up>", lambda e: (self._other_verse(-1), "break")[1])
        entry.bind("<<Paste>>", pasted)
        entry.bind("<Escape>", lambda e: (self.close_entry(save=not words), self.app.tell(self.app._hint()), "break")[-1])         # 新写的字留下；改原来的字，就不改了
        entry.bind("<FocusOut>", lambda e: self.close_entry())
        self.app.tell(t("空格或右箭头到下一个音，左箭头回到上一个，减号表示同一个单词的下一个音节，末尾加下划线 _ 画延长线，下箭头写第二段，Ctrl+V 粘贴一整段，Esc 结束") if verse == 1 else
                      t("正在写第 {number} 段歌词，反复到第 {number} 遍时唱。空格到下一个音，上箭头回到上一段，Esc 结束", number=verse))

    def _words_beside(self, name, among=None):
        """和这个音的歌词在同一行的歌词都是哪些音的；给了 among 就只要里面有的。这个音自己不在里面，就是空的。"""
        document, page = self.app.document, self.pages[self._page_of(name)]
        line = lambda n: (page.spots[n][2], document.place[n][0], staff_of(document.notes[n]))
        heads = {document.event(n)[3].notes[0].get("id") for n in among if not document.is_grace(n)} if among else page.words
        found = [n for n in page.words if n in heads and n in page.spots and n in document.notes and document.verses(n) and line(n) == line(name)]
        return found if name in found else []

    def _drag_words(self, event):
        """上下拖歌词：先画出松手以后的样子。"""
        (name, verse), begun, names, _ = self.word
        if self.app.blocked or not self.app.document.verses(name) or abs(event.y - begun) < 4 * self.s and not self.word[3]:
            return
        now = word_down(self.app.document.event(name)[3].notes[0].find("lyric"))
        there = round((now + (event.y - begun) / self.gap) * 4) / 4         # 四分之一格一停
        by, before = (0 if abs(there) < .3 else min(max(there, -12), 12)) - now or 1e-9, self.word[3]
        self.word = self.word[0], begun, names, by
        if before:
            self.canvas.move("pulled", 0, (by - before) * self.gap)
        else:
            self._draw_words(("pull", "pulled"), shade(ACCENT))

    def _draw_words(self, tag, color):
        """正在挪的歌词画到新的地方，原来的盖掉。"""
        _, _, names, by = self.word
        c, document = self.canvas, self.app.document
        i = self._page_of(names[0])
        spots = [(*self._word_place(i, n, verse), document.lyric(n, verse)[0].partition("=")[0]) for n in names for verse in document.verses(n)]
        for x, y, size, words in spots:
            wide = tkfont.Font(c, (fonts.face(self.app.fonts, words), -size)).measure(words)
            c.create_rectangle(x - 1, y - .6 * size, x + wide + 1, y + .6 * size, fill=shade(CARD), width=0, tags=tag[0])
        for x, y, size, words in spots:
            c.create_text(x, y + by * self.gap, text=words, anchor="w", font=(fonts.face(self.app.fonts, words), -size), fill=color, tags=tag)

    def _drop_words(self):
        (name, verse), _, names, by = self.word
        self.canvas.delete("pull")
        if not by:                           # 没有拖：选中这个字，双击才改
            self.word = None
            self.texts.pick(self.texts.lyric(name, verse))
            return
        several = len(self.selected) > 1
        if abs(by) > .01 and self._edit(names, lambda d: d.shift_words([name] + [n for n in names if n != name], by), sound=False):
            self._draw_words(("fresh",), shade(NOTES))            # 谱子重画要一小会儿
            self.app.tell(t("选中的音的歌词挪好了，按 Ctrl+Z 撤回") if several else
                          t("这一行的歌词一起挪了，按 Ctrl+Z 撤回。只想挪几个字：先按住 Shift 选中那几个音，再拖它们的歌词"))
        self.word = None

    def _other_verse(self, step):
        """写同一个音的下一段或者上一段歌词。"""
        name, verse = self.entry[1], self.entry[4] + step
        if 1 <= verse <= 9:
            self.close_entry()
            self.select([name])
            self.write_words(verse)

    def _word_place(self, i, name, verse=1):
        """一个音的歌词写在哪里：(左边, 中间的高度, 字的大小)，单位是画布上的像素。"""
        page = self.pages[i]
        x, y, row = page.spots[name]
        staff = self._staff_of(page, row, y)
        beside = [wy for other, (_, wy) in page.words.items() if other in page.spots and page.spots[other][2] == row
                  and staff and staff[1] < wy < staff[1] + 9 * self.gap]
        first = (self.app.document.verses(name) or [1])[0] if name in page.words else 1
        x, y = page.words.get(name) or (x, min(beside) if beside else (staff[1] if staff else y) + 4 * self.gap)
        y += (verse - first) * self.app.spacing.verse * self.words_big * self.gap
        size = max(round(LYRIC * self.app.spacing.lyric / 100 * self.words_big * self.drawn), 8)
        return x, page.top + y - .335 * size, size

    def paste_words(self):
        """把剪贴板里的一段歌词从选中的音开始，一个音一个字地写上。"""
        verse, name = self.entry[4] if self.entry else 1, self.entry[1] if self.entry else self._first()
        text = self._words_copied()
        if not syllables(text):
            self.app.tell(t("先在别的地方复制一段歌词，再点第一个音，按 Ctrl+V"))
        elif name:
            self.close_entry(save=False)
            cut = syllab.hyphened(text) if self.app.latin_way == "english" and settings.get("syllables") is not False else text
            self._fill_words(name, cut, verse, cut != text)
        else:
            self.app.tell(t("请先点选一个音符"))

    def copy_all_words(self):
        """整首的歌词抄成文字，放进剪贴板。"""
        self.close_entry()
        text = wordsheet.text(self.app.document)
        if not text:
            self.app.tell(t("这份谱子没有歌词"))
            return
        self.app.clipboard_clear()
        self.app.clipboard_append(text)
        self.app.tell(t("整首歌词已经复制成文字，到别的软件里粘贴就行"))

    def hum(self):
        """选中的一段写上 ooh、ah、mm。"""
        self.close_entry()
        names, block = list(self.selected), self.block
        if not names:
            self.app.tell(t("先选中一段音（点第一个，再按住 Shift 点最后一个）"))
            return
        found = humming.ask(self.app)
        if found and self._edit(names, lambda d: humming.fill(d, names, *found), sound=False) and block:
            self.select_bars((block[0], block[2]), (block[1], block[3]))
        self.canvas.focus_set()

    def toggle_syllables(self):
        """粘贴英文歌词时分不分音节。"""
        on = settings.get("syllables") is False
        settings.put("syllables", on)
        self.app.tell(t("粘贴英文歌词时，会按音节分开") if on else t("粘贴英文歌词时，一个单词写在一个音上"))

    def _fill_words(self, name, text, verse, cut=False):
        """依次写上，返回写到了哪个音。"""
        result = []

        def fill(document):
            result[:] = document.fill_lyrics(name, text, verse)
            if not result[0]:
                raise EditError(Text("后面没有音符可以写歌词了"))
            return result[0][-1:]
        if not self._edit([name], fill, sound=False):
            return None
        filled, left = result
        self.app.tell(t("歌词比音符多，还剩 {count} 个字没有地方放", count=left) if left else
                      t("英文单词按音节分开写上了，一个音唱一节。不对的话按 Ctrl+Z 撤回，在“歌词”菜单里可以关掉分音节") if cut else
                      t("给 {count} 个音写上了歌词，不对的话按 Ctrl+Z 撤回", count=len(filled)))
        return filled[-1]

    def close_entry(self, save=True, joined=None):
        """收起输入框，歌词有变化就写进谱子。一次写了好几个汉字，就分给后面的音。"""
        self.texts.close(save)
        if not self.entry:
            return
        (entry, name, words, was_joined, verse), self.entry = self.entry, None
        text = entry.get().strip()
        self.canvas.delete("entry")
        entry.destroy()
        self.canvas.focus_set()
        joined = was_joined if joined is None else joined
        if save and name in self.app.document.notes and len(SINGLE.findall(text)) > 1 >= len(SINGLE.findall(words)) and len(syllables(text)) > 1:
            return self._fill_words(name, text, verse)
        extend, text = text.endswith("_"), text.rstrip("_")
        if save and name in self.app.document.notes and (text + "_" * extend, joined and bool(text)) != (words, was_joined):
            if self._edit([name], lambda d: d.set_lyric(name, text, joined, extend, verse), sound=False):
                self._write_over(name, words, text, verse)

    def _write_over(self, name, old, new, verse):
        """谱子重画要一小会儿，新的歌词先直接写上去。"""
        i = self._page_of(name)
        if i is None:
            return
        c, (x, y, size) = self.canvas, self._word_place(i, name, verse)
        face = fonts.face(self.app.fonts, new), -size
        wide = tkfont.Font(c, face).measure(old)
        c.create_rectangle(x - 1, y - .6 * size, x + wide + 1, y + .6 * size, fill=shade(CARD), width=0, tags="fresh")
        c.create_text(x, y, text=new.replace("＝", "=").partition("=")[0], anchor="w", font=face, fill=shade(NOTES), tags="fresh")

    def _next_word(self, step, joined):
        name, verse = self.entry[1], self.entry[4]
        name = self.close_entry(joined=joined) or name       # 一次写了好几个字，就从最后一个接着写
        document = self.app.document
        while name := document.around(name, step):
            note = document.notes[name]
            if note.find("pitch") is not None and not any(x.get("type") == "stop" for x in note.findall("tie")):
                self.select([name], show=True)
                self.write_words(verse)
                return

    # ---------- 排版 ----------
    @property
    def gap(self):
        """两条线之间的距离，单位是像素。"""
        return SCALE * self.drawn * GAP

    @property
    def words_big(self):
        """自动排版把歌词比谱子多放大了几倍。"""
        return words_larger(self.pages[0].big) if self.pages else 1

    @property
    def look(self):
        gone = showing.unseen(self.app)
        unseen = frozenset(name for p, name in enumerate(showing.ids(self.app.document)) if p in gone) if gone else None
        return self.app.spacing.options + (("hints", self.hints()), ("guesses", self.guesses()), ("solfege", self.sung_names()), ("unseen", unseen), ("hidden", showing.condensed(self.app)), ("courtesy", self.app.courtesy), ("fit", self.fit if self.app.paper.auto else (100, 100))), shade(NOTES), shade(CARD), self.app.fonts, self.app.paper.units

    def hints(self):
        """歌词下面要写的发音提示：{音: 怎么读}，没打开就是空的。改了谱子才重新查。"""
        if not self.app.hinting or not self.app.score:
            return {}
        key = id(self.app.score), self.app.latin_way     # 旋律重新读过才重新查
        if self.hinted[0] != key:
            self.hinted = key, hints.of_score(self.app.score, self.app.latin_way), self.app.score
        return self.hinted[1]

    def guesses(self):
        """谱上没写歌词、软件猜着唱的字：{音: 唱什么}。"""
        return guess.of_score(self.app.score) if self.app.score else {}

    def _guess(self, name):
        """这个音（或者它所在的和弦）猜着唱什么，没有就是空的。"""
        found = self.guesses()
        return next((found[n.get("id")] for n in self.app.document.event(name)[3].notes if n.get("id") in found), "")

    def keep_guesses(self):
        """把猜的歌词真的写进谱子，以后就和自己写的一样，可以改，也可以撤回。"""
        self.close_entry()
        self.app._settle()
        found = {}
        for line in self.app.score.lines:
            for n in line.notes:
                if n.guessed and n.lyric and n.ref not in found:
                    found[n.ref] = n.lyric, n.joined
        if not found:
            self.app.tell(t("没有猜的歌词：每个要唱的音都写着歌词"))
            return

        names, count = [next(iter(found))], []

        def write(document):
            count.append(guess.write(document, found))
            return names
        if self._edit(names, write, sound=False):
            self.app.tell(t("写进谱子了：{count} 个字。不想要就撤回", count=count[-1]))

    def sung_names(self):
        """音符下面要写的唱名：{音: do}，没打开就是空的。"""
        if not self.app.naming or not self.app.score:
            return {}
        key = self.app.document, self.app.document.version
        if self.named[0] != key:
            self.named = key, solfege.of_score(self.app.score, self.app.document)
        return self.named[1]

    def _resized(self, event):
        if self.glide and self.zoom is not None:             # 正在缩放，滚动条出来或者收起来了：动画自己照新的大小接着画
            self.shown_width = event.width
            return
        if event.width != self.shown_width:
            first, self.shown_width = not self.shown_width, event.width
            if self.away:
                return
            if first and self.pages:
                self._stand()
                return
            if first:
                self._fit()
                self.drawn = self.scale
                self.engrave_soon(1)
        elif self.pages and not self.away and not self.zooming and not self.sideways:       # 只是变高变矮：纸的大小没变，不用重画
            c = self.canvas
            left, _, right, _ = map(float, c.cget("scrollregion").split())
            c.configure(scrollregion=(left, 0, right, max(self.pages[-1].top + self.pages[-1].height + MARGIN * self.s, event.height)))
            self._show()
            return
        self._fit((event.width / 2, 0))      # 窗口变大变小，画面最上面的一行不动

    def _fit(self, at=None):
        """没有自己调过大小时，一页纸正好和窗口一样宽。at 是画面里不动的那一点。"""
        if self.zoom is None and self.shown_width > 50:
            self._zoom_to(self._fitting(self.pages[0].width / self.drawn if self.pages else self.app.paper.units[0] * SCALE / 100), at)
        elif self.zoom is not None:
            self._zoom_to(self.zoom * self.s, at)

    def set_sideways(self, on):
        """纸从左往右摆，一次看见整页，播放时像翻书一样翻；或者还是从上往下摆。"""
        if on == self.sideways:
            return
        self.close_entry()
        self._land()
        held = self._one() or self._middle()
        self.sideways = on
        settings.put("sideways", on)
        self.zoom = self.app.staff_zoom = None
        if self.zooming:
            self.canvas.after_cancel(self.zooming)
            self.zooming = None
        self._fit()
        if not self.pages or self.away:
            return
        self._land()
        if self.zooming:
            self.canvas.after_cancel(self.zooming)
        self._rescale(self.zoom_at)
        if held and self._page_of(held) is not None:
            i = self._page_of(held)
            self._go_to_system(i, self.pages[i].spots[held][2])

    def _fitting(self, width):
        """宽 width 的纸放大多少，正好和窗口一样宽。窗口很宽时，也不会比 A4 纸的 1.3 倍还大。"""
        most = min(self.shown_width - 2 * MARGIN * self.s, 1.3 * self.s * max(width, 1239)) / width
        if self.sideways:                    # 横着摆：一整页从上到下都看得见
            across, down = self.app.paper.units
            most = min(most, max(self.canvas.winfo_height() - 2 * MARGIN * self.s, 100) / (width * down / across))
        return most

    @property
    def away(self):
        """收起来了，眼前是别的谱子：这时不能排，拿到的会是那一份。"""
        return self.app.staff is not self or not self.app.score

    def fit_again(self, fresh=False):
        """重新挑最合适的大小和疏密。fresh 是不管以前挑过的。"""
        if fresh:
            settings.put("fits", {})
            self.app.document.number_size.clear()
        self.unfit = True
        self.engrave_soon()

    def _print_of(self, look):
        """这份谱子加上排版的要求，缩成一小串字。"""
        options = [x for x in look[0] if x[0] not in ("fit", "guesses")]
        return hashlib.md5("".join([self.app.document.xml.head, *(bar for _, bars in self.app.document.xml.parts for bar in bars), repr((options, look[3:]))]).encode()).hexdigest()[:16]

    def keep_fit(self):
        """记住这份谱子排成多大，下次打开不用再挑，也不会变样子。"""
        if self.app.paper.auto and self.pages:
            fits = {k: v for k, v in (settings.get("fits") or {}).items()}
            fits.pop(key := self._print_of(self.look), None)
            settings.put("fits", dict([*fits.items(), (key, self.fit)][-80:]))

    def engrave_soon(self, wait=1):
        if self.waiting:
            self.canvas.after_cancel(self.waiting)
        self.waiting = self.canvas.after(wait, self.engrave)

    def engrave(self):
        """重新排整份谱子。排好以前，画面上还是原来的样子。"""
        self.waiting = None
        if self.away:                        # 换回来时会重新排
            return
        self.breaks = self.app.document.xml.breaks()
        look = self.look
        if self.app.paper.auto and self.unfit:       # 第一次排，或者说了要重新排：由排版进程挑最合适的大小
            known = (settings.get("fits") or {}).get(self._print_of(look))
            look = (*look[0], ("fit", tuple(known) if known else None)), *look[1:]
        self.whole = self.engraver.ask(self.app.document.xml, look)
        if not self.pages:
            self._message(t("正在排五线谱……"))

    def changed(self, bars, began=None, old=None):
        """谱子改了：重排第 bars 小节所在的那几行，别的地方不动。小节数也变了时，bars 是 None，要排整份：长谱子要两秒，
        所以先照 old（改以前的样子）看是哪一行多了小节，把那一行画出来。began 是什么时候开始改的。"""
        document = self.app.document
        if bars is None and old is not None and self.pages:
            self._grow(old)
        if bars == set():
            return
        if bars and self.app.courtesy:       # 后面一小节的提醒升降号跟着变
            bars = bars | {m + 1 for m in bars if m + 1 < len(document.parts[0].findall("measure"))}
        if bars and any("<wedge" in part[m] or "<pedal" in part[m] or "<octave-shift" in part[m] for _, part in document.xml.parts for m in bars if m < len(part)):
            bars = set(range(min(bars), max(bars) + 1))      # 线拉长了，中间经过的几行也要画
        places = [((i, r), here) for i, page in enumerate(self.pages) for r, here in enumerate(page.bars) if bars and here and bars & set(here)]
        shown = {m for _, here in places for m in here}
        quick = places and len(places) <= 4 and bars <= shown and document.xml.breaks() == self.breaks
        for place, here in reversed(places) if quick else ():        # 最后要的最先排
            self.latest = self.engraver.ask_system(document.xml, self.look, self.layout, place, min(here), max(here))
            self.heights[self.latest] = self._looks()
            self.app.speed.asked(self.latest, began or time.time())
        self.heights = {k: v for k, v in self.heights.items() if k > self.latest - 40}
        if not quick or self.whole > self.layout:            # 正在排的整份已经旧了，也要重排
            self.engrave_soon()

    def _grow(self, old):
        """多了或者少了几个小节：先重排那一行；小节线两边的音连着，旁边一行也变了，就一起排。"""
        found = self.app.document.xml.grown(old)
        if not found or abs(found[2]) > 4 or [m for page in self.pages for here in page.bars for m in here] != list(range(len(old.parts[0][1]))):
            return                           # 最后一样：上一次多了小节，还没有排好
        first, end, more = found
        changed = set(range(first, end)) or {max(first - 1, 0)}
        rows = [((i, r), here) for i, page in enumerate(self.pages) for r, here in enumerate(page.bars) if changed & set(here)]
        if not 0 < len(rows) < 4 or len(rows[0][1]) + more < 1:
            return
        (i, r), here = rows[0]
        for k, page in enumerate(self.pages):                # 后面每一行的小节往后数
            page.bars = [[m + more for m in bars] if (k, row) > (i, r) else bars for row, bars in enumerate(page.bars)]
        self.pages[i].bars[r] = list(range(here[0], here[-1] + more + 1))            # 多出来的都算在第一行里
        for (k, row), _ in reversed(rows):   # 最后要的最先排
            here = self.pages[k].bars[row]
            self.latest = self.engraver.ask_system(self.app.document.xml, self.look, self.layout, (k, row), here[0], here[-1])
            self.heights[self.latest] = self._looks()
        self.beats = {}

    def print_out(self, done, joined=False, hidden=False, clip=None, units=None, only=None):
        """重新排一份黑字白纸的。joined 是分谱上连着休止的小节合成一条，hidden 是一行里整条都空着的谱表不印，猜的歌词也不印，units 是换一种大小的纸，only 是只排哪几个声部。排好了调用 done([(Page, 每一行怎么画)])，排不出来是 done(None)。"""
        unseen = None if only is None else frozenset(name for p, name in enumerate(showing.ids(self.app.document)) if p not in only)
        look = (tuple(x for x in self.look[0] if x[0] != "guesses") + (("joined", joined), ("hidden", hidden), ("unseen", unseen), ("clip", clip), *([("fit", (100, 100) if units or clip else None)] if self.app.paper.auto and (units or clip or only is not None) else [])), "#000000", "#FFFFFF", self.look[3], units or self.look[4])
        self.printing = self.engraver.ask_print(self.app.document.xml, look), done

    def _printed(self, pages):
        (_, done), self.printing = self.printing, (None, None)
        self._name_staves(pages or ())
        done(pages)

    def _name_staves(self, pages):
        """空着的谱表没印的时候，看上面的音是谁的，记下每一行谱印出来的是第几条。"""
        document = self.app.document
        table = {x: i for i, x in enumerate(document.table())}
        for page, _ in pages:
            seen = [[Counter() for _ in system.staves] for system in page.systems]
            for name, (_, y, r) in page.spots.items():
                note = document.notes.get(name)
                if note is not None and note.find("pitch") is not None and len(seen[r]) < len(table):
                    staff = min(range(len(seen[r])), key=lambda k: abs(sum(page.systems[r].staves[k]) / 2 - y))
                    seen[r][staff][table.get((document.place[name][0], staff_of(note)), -1)] += 1
            for system, found in zip(page.systems, seen):
                which = [x.most_common(1)[0][0] if x else -1 for x in found]
                if which and -1 not in which and which == sorted(set(which)):
                    system.which = which

    # ---------- 换到别的谱子，再换回来 ----------
    def park(self):
        """收起来。返回现在的样子，换回来时交给 unpark。"""
        self._land()
        if self.zooming:                     # 排着队的缩放现在做完，不然轮到它时看的已经是别的谱子
            self.canvas.after_cancel(self.zooming)
            self._rescale(self.zoom_at)
        self.close_marks()
        self._unpick()
        if self.waiting:
            self.canvas.after_cancel(self.waiting)
            self.waiting = None
        return dict(pages=self.pages, rows=self.rows, drawn=self.drawn, selected=list(self.selected), anchor=self.anchor,
                    corner=(self.canvas.canvasx(0), self.canvas.canvasy(0)))

    def unpark(self, view):
        """先照原样摆出来，同时重新排一遍：这期间换过纸、字体或者深浅色，随后就对了。"""
        self.asked, self.heights, self.zoom, self.whole = set(), {}, self.app.staff_zoom, 0
        if not view or not view["pages"]:    # 上次还没排好就换走了
            if self.shown_width:
                self._fit()
                self.drawn = self.scale
                self.engrave_soon()
            return
        self.pages, self.rows, self.drawn, self.corner = view["pages"], view["rows"], view["drawn"], view["corner"]
        self.layout = -1                     # 不是现在这个排版进程编号的，改了谱子就排整份
        self._trace()
        self.select([n for n in view["selected"] if n in self.app.document.notes], anchor=view["anchor"])
        if self.shown_width:                 # 窗口已经摆好了；没有的话，摆好的时候会来叫
            self._stand()

    def _stand(self):
        """翻到离开时的地方。"""
        self._stack()
        self._look_at(*self.corner)
        self._fit()
        self.engrave_soon(200)

    @property
    def busy(self):
        """是不是在等排好的结果。"""
        return bool(self.asked or self.whole > self.layout or self.heights)

    def poll(self):
        """收下排好的结果。"""
        if self.engraver.broken:
            self.engraver.close()
            self.asked, self.heights = set(), {}
            if self.restarts < 2:            # 再试一次
                self.restarts += 1
                self.engrave_soon()
                return
            self._message(t("五线谱没有排出来。可以先用“音轨”界面，播放和演唱不受影响"))
        for kind, number, *result in self.engraver.results():
            if kind == "whole":
                if number == self.whole:
                    self._put_pages(number, *result)
            elif kind == "print":
                if number == self.printing[0]:
                    self._printed(*result)
            elif kind == "failed":
                if number == self.printing[0]:
                    self._printed(None)
                    continue
                self.app.speed.note(f"engraving failed: {result[0]}")
                self.heights.pop(number, None)
                if not self.pages:
                    self._message(t("五线谱没有排出来。可以先用“音轨”界面，播放和演唱不受影响"))
                elif number > self.layout and number != self.whole:
                    self.engrave_soon()
            elif result[0] == self.layout:
                if kind == "system":
                    self._put_system(*result[1:], self.heights.get(number, {}))
                    self.app.speed.shown(number, self.engraver.steps.pop(number, ()), self.scale)
                else:
                    self._put_row(*result[1:])
            self.heights = {k: v for k, v in self.heights.items() if k > number or kind != "system"}

    def _message(self, words):
        self.canvas.delete("message")
        self.canvas.create_text(self.canvas.canvasx(self.canvas.winfo_width() / 2), 120 * self.s, text=words, fill=shade(SOFT),
                                font=(FONT, 12), tags="message")

    def _put_pages(self, number, pages, fit):
        """整份谱子排好了：一次全部换上，正在看的地方留在原处。fit 是照多大排的。"""
        self.fit = fit
        c, place = self.canvas, self.app.document.place
        held = self._held()
        kept = {tuple(bars): self.rows.get((i, r)) for i, page in enumerate(self.pages) for r, bars in enumerate(page.bars)}
        self.layout, self.rows, self.asked, self.beats = number, {}, set(), {}
        if self.zoom is None and self.shown_width > 50 and not self.zooming:      # 可能换了一张大小不同的纸
            self.scale = self.drawn = self._fitting(pages[0].width)
        crowded = any(page.systems and page.systems[-1].bottom > page.height for page in pages)
        for i, page in enumerate(pages):
            page.resize(self.drawn)
            rows = [set() for _ in page.systems]
            for name, spot in page.spots.items():
                if name in place:
                    rows[spot[2]].add(place[name][1])
            page.bars = [sorted(row) for row in rows]
            for r, bars in enumerate(page.bars):
                if kept.get(tuple(bars)):    # 新的画法拿到以前，先用原来的
                    self.rows[i, r] = kept[tuple(bars)]
        if not self.pages:
            self.app.speed.note(f"score drawn, {len(pages)} pages")
        self.pages, self.crowd = pages, {}
        if self.unfit:                       # 要等 pages 有了才记：头一次打开也要记住
            self.unfit = False
            self.keep_fit()
        if self.picked and self.picked[0].kind in ("dynamics", *LINES) and self.picked[0].text != "automatic":
            self._find_picked()
        else:
            self.picked = None
        c.delete("fresh")
        self._uncover()
        c.delete("message")
        self._stack()
        if held and (i := self._page_of(held[0])) is not None:
            page = self.pages[i]
            self._look_at(self._spread(i) if self.sideways else None, page.top + page.spots[held[0]][1] - held[1])
        self._trace()
        for i, page in enumerate(pages):     # 一次全要来，翻页时就不用等；看得见的先要
            for r in range(len(page.systems)):
                self.asked.add((i, r))
        for place in sorted(self.asked, key=self._away):
            self.engraver.ask_row(self.layout, place)
        self._show(fresh=True)
        if crowded:
            self.app.tell(t("一行谱比纸还高，下面会被切掉。请到“谱子 → 页面设置”把谱子改小，或者换大一点的纸"))

    def _away(self, place):
        """这一行离现在的画面有多远。"""
        page, c = self.pages[place[0]], self.canvas
        return abs(page.top + page.systems[place[1]].top - c.canvasy(c.winfo_height() / 3))

    def _held(self):
        """重排以后要留在原处的音：(编号, 它在画面里的高度)。先看选中的，再看画面中间的。"""
        c, notes = self.canvas, self.app.document.notes
        name = self._one()
        if name is None or name not in notes or not self._visible(name):
            middle = c.canvasy(c.winfo_height() / 2)
            i = self._middle_page()
            name = min((n for n in self.pages[i].spots if n in notes), default=None,
                       key=lambda n: abs(self.pages[i].top + self.pages[i].spots[n][1] - middle)) if i is not None else None
        i = self._page_of(name) if name else None
        return (name, self.pages[i].top + self.pages[i].spots[name][1] - c.canvasy(0)) if i is not None else None

    def _middle_page(self):
        """画面中间是第几页，没有就是 None。"""
        c = self.canvas
        return self._page_at(c.canvasy(c.winfo_height() / 2), c.canvasx(c.winfo_width() / 2 - MARGIN * self.s))

    def _middle(self):
        """画面中间那一页最上面看得见的一个音。"""
        i, notes = self._middle_page() if self.pages else None, self.app.document.notes if self.app.document else {}
        spots = self.pages[i].spots if i is not None else {}
        low = self.canvas.canvasy(0) - self.pages[i].top if spots else 0
        return min((n for n in spots if n in notes and spots[n][1] >= low), key=lambda n: spots[n][1:0:-1] + (spots[n][0],), default=None)

    def _abreast(self, width=None):
        """横着摆的时候，窗口里并排放得下几页。"""
        margin = MARGIN * self.s
        return max(int((self.canvas.winfo_width() - margin + 1) // ((width or self.pages[0].width) + margin)), 1)

    def _spread(self, i):
        """横着摆的时候，要看第 i 页，画面的左边在哪里。并排的几页一起翻，像翻书一样。"""
        return self._spreads(self.pages[0].width, self._abreast(), i)

    def _spreads(self, width, n, i):
        step, wide = width + MARGIN * self.s, self.canvas.winfo_width()
        most = min(n, len(self.pages))       # 只有一页的谱子放在正中间
        return i // n * n * step - max((wide - most * step + MARGIN * self.s) / 2, MARGIN * self.s)

    def _span(self, width):
        """横着摆的时候，所有的纸从哪里到哪里（连两边的空）。"""
        n = self._abreast(width)
        first, last = self._spreads(width, n, 0), self._spreads(width, n, max(len(self.pages) - 1, 0))
        return first, max(last + self.canvas.winfo_width(), len(self.pages) * (width + MARGIN * self.s))

    def _lay_across(self):
        """把纸从左往右摆好。"""
        c, margin = self.canvas, MARGIN * self.s
        high, width = c.winfo_height(), self.pages[0].width
        for k, page in enumerate(self.pages):
            page.slide(k * (width + margin))
            page.top = max((high - page.height) / 2, margin)
        left, right = self._span(width)
        c.configure(scrollregion=(left, 0, right, max(high, self.pages[0].height + 2 * margin)))
        if right - left > c.winfo_width() + 1:
            self.across.grid(row=2, column=0, sticky="ew", padx=(12, 0))
        else:
            self.across.grid_forget()
        self.shown = None

    def _stack(self):
        """把一页一页的纸从上往下摆好，或者从左往右摆好。"""
        self._stop_turning()
        before = [page.left for page in self.pages]
        if self.sideways and self.pages:
            self._lay_across()
        else:
            for page in self.pages:
                page.slide(0)
            self._lay_down()
        moved = [page.left - left for page, left in zip(self.pages, before)]
        if any(moved):
            self.path = [(when, p, r, x + (moved[p] if p < len(moved) else 0)) for when, p, r, x in self.path]
            self.beats = {}
            if self.picked and self.picked[1] < len(moved):
                mark, i, drawn = self.picked
                d = moved[i]
                self.picked = mark, i, (*drawn[:3], drawn[3] + d, drawn[4], drawn[5] + d, drawn[6])

    def _lay_down(self):
        c, margin = self.canvas, MARGIN * self.s
        at = margin
        for page in self.pages:
            page.top = at
            at += page.height + margin
        sheet = self.pages[0].width if self.pages else 0
        wide = max(c.winfo_width(), sheet + 2 * margin)      # 窗口比纸宽，纸就放在中间
        c.configure(scrollregion=((sheet - wide) / 2, 0, (sheet + wide) / 2, max(at, c.winfo_height())))
        if wide > c.winfo_width() + 1:
            self.across.grid(row=2, column=0, sticky="ew", padx=(12, 0))
        else:
            self.across.grid_forget()
        self.shown = None

    def _look_at(self, x=None, y=None):
        """让画布上的这个位置到画面的左上角。"""
        left, top, right, bottom = map(float, self.canvas.cget("scrollregion").split())
        if x is not None:
            self.canvas.xview_moveto(max(0, x - left) / max(right - left, 1))
        if y is not None:
            self.canvas.yview_moveto(max(0, y - top) / max(bottom - top, 1))

    def _put_system(self, place, new, drawing, down, heights):
        """换上改过的那一行。"""
        r, page = place[1], self.pages[place[0]]
        placed = self.app.document.place
        if {placed[n][1] for n in new.spots if n in placed} - set(page.bars[r]):         # 挤进了旁边一行的小节：要整份重排
            self.engrave_soon()
            return
        if new.systems[0].rows != page.systems[r].rows:      # 有的谱表变空了，或者不空了：各行的高度都要变
            self.engrave_soon()
            return
        page.replace(r, new.resize(page.scale).slide(page.left))
        self.beats = {}
        self._find_picked()
        self.rows[place] = drawing, page.systems[r].top / page.scale - down
        self.asked.discard(place)
        self.canvas.delete("fresh")
        self._uncover(place)
        self._trace()
        self._lift({n: h for n, h in heights.items() if n in new.spots})     # 排版这期间又改了
        self._show(fresh=True)
        self._mark(self.drag[1] if self.drag else 0)
        # 这一行长高了压到下一行，或者音多了很多挤不下：再重排整份
        notes = sum(spot[2] == r for spot in page.spots.values())
        if self.whole > self.layout:         # 整份已经在排了
            self.crowd.pop(place, None)
        elif notes > 1.6 * self.crowd.setdefault(place, notes) or page.systems[r].bottom > page.floor(r):
            self.engrave_soon(1500)

    def _put_row(self, place, drawing, down):
        """知道一行怎么画了。"""
        if place in self.asked:              # 不在的话，是这期间改过，已经有更新的了
            self.asked.discard(place)
            page = self.pages[place[0]]
            self.rows[place] = drawing, page.systems[place[1]].top / page.scale - down
            if self._in_sight(place[0]):
                self._show(fresh=True)

    def _sight(self):
        """画布上现在看得见哪一块：(左, 上, 右, 下)。"""
        c = self.canvas
        return c.canvasx(0), c.canvasy(0), c.canvasx(c.winfo_width()), c.canvasy(c.winfo_height())

    def _in_sight(self, i, sight=None):
        """第 i 页看不看得见。要问很多页的时候，先问一次 _sight()。"""
        page, (left, top, right, bottom) = self.pages[i], sight or self._sight()
        return page.top < bottom and page.top + page.height > top and (not self.sideways or page.left < right and page.left + page.width > left)

    def _show(self, fresh=False, spare=0, repaint=False):
        """把看得见的那一块画出来。翻到别处、改了大小或者谱子变了（fresh）才要重画。spare 是下面多画多高。"""
        c = self.canvas
        if self.zooming or not self.pages:
            return
        wide, high = c.winfo_width(), c.winfo_height() + spare
        view = left, top, *_ = round(c.canvasx(0)), round(c.canvasy(0)), wide, high
        if fresh or repaint or not self.shown or view[:3] != self.shown[:3] or high > self.shown[3]:
            sheets, rows, sight = [], [], self._sight()
            for i, page in enumerate(self.pages):
                if not self._in_sight(i, sight):
                    continue
                x, y = page.left - left, page.top - top
                sheets.append((round(x), round(y), round(x + page.width), round(y + page.height), shade(CARD), shade(EDGE)))
                for r, system in enumerate(page.systems):
                    if (i, r) in self.rows and y + system.top - 90 * self.drawn < high and y + system.bottom + 150 * self.drawn > 0:
                        drawing, begin = self.rows[i, r]
                        rows.append((drawing, x, y + system.top - begin * self.drawn, self.drawn))
            n = density()                    # 高清屏上，一个点要画 n 个像素
            picture = paint((wide * n, high * n), shade(PAGE), [(*(v * n for v in box), *colors) for *box, colors in
                                                               ((*sheet[:4], sheet[4:]) for sheet in sheets)] + self._tinted_sheets(left, top, n),
                            [(drawing, x * n, y * n, scale * n) for drawing, x, y, scale in rows], self.app.fonts, veils=self._veils(left, top, n))
            if self.photo is None or self.photo.size != picture.size:
                self.photo = Picture(picture, c)
                c.delete("sheet")
                c.create_image(left, top, image=self.photo, anchor="nw", tags="sheet")
                c.tag_lower("sheet")
            else:
                self.photo.paste(picture)
                c.coords("sheet", left, top)
            self.shown = view
            if not fresh:
                self._show_pedal()
            if not spare:
                self._prepare()
        if fresh:
            self.texts.hover(None)
            self._draw_heading()
            self._draw_breaks()
            self.draw_pedal()
            self._draw_sung()
            self._mark(self.drag[1] if self.drag else 0)
        self.move_to(self.app.timeline.position)

    def ready(self):
        """马上要藏起底栏了：后面那一段要是还没有画好，现在就画。"""
        hidden = self.app.under_bottom()
        if self.shown and not self.away and self.shown[3] < self.canvas.winfo_height() + hidden:
            self._show(spare=hidden)

    def _prepare(self):
        """闲下来时，把底栏后面的那一段也先画好：藏起底栏的时候，谱子马上就在那里。"""
        if self.ahead:
            self.canvas.after_cancel(self.ahead)

        def draw():
            self.ahead = None
            hidden = self.app.under_bottom()
            if hidden and not self.away and not self.drag and not self.app.sounding:
                self._show(spare=hidden)
        self.ahead = self.canvas.after(600, draw)

    def _recolor(self):
        self.canvas.configure(background=shade(PAGE))
        self._explain_sung()
        self.engrave_soon()
        opened = self.close_marks()          # 面板上的字是画上去的，换颜色要重新开
        if opened:
            self.canvas.after_idle(self.open_repeats if opened == "repeats" else self.open_marks)

    def _turn(self, notches, at):
        """按着 Ctrl 转滚轮。画面还没跟上时最多先算两格：卡住的时候人会接着转，积下来的一起算，就一下子放得太大。"""
        left = 2 - self.turns
        if left > 0:
            notches = max(-left, min(notches, left))
            self.turns += abs(notches)
            self.set_zoom(1.15 ** notches, at)

    def set_zoom(self, factor, at=None):
        """放大或缩小。at 是画面里不动的那一点，没有就是中间。"""
        self.close_entry()
        self.texts.hover(None)
        self.zoom = self.app.staff_zoom = min(max(self.scale / self.s * factor, .3), 3)
        self._glide_to(self.zoom * self.s, at)
        if not self.glide:
            self._tell_zoom()

    def _tell_zoom(self):
        """动画停下来再说：写一句话要改好几个部件，正在演唱的时候会让第一帧晚出来。"""
        if self.zoom:
            self.app.tell(t("大小 {percent}", percent=f"{self.zoom:.0%}"))

    def fit_width(self):
        """恢复成一页纸和窗口一样宽。"""
        self.close_entry()
        self.zoom = self.app.staff_zoom = None
        self._fit()

    # ---------- 放大缩小的动画 ----------
    def _glide_to(self, scale, at=None):
        """一帧一帧地放大或缩小到 scale。滚轮接着转，就接着往新的大小走，不会一格一格地跳。"""
        self.scale, c = scale, self.canvas
        at = at or (c.winfo_width() / 2, c.winfo_height() / 2)
        if not self.pages or self.away or not c.winfo_viewable():
            self._zoom_to(scale, at)
            return
        if self.glide:                       # 还没停下来
            if at != self.glide.at:
                self.glide.at = self.glide.move(at)
            if not self.zooming:             # 万一断了，接着走
                self.zooming = c.after(1, self._glide_on)
            return
        self._stop_turning()
        if self.zooming:
            c.after_cancel(self.zooming)
        began = time.perf_counter()
        self.glide = Glide(self, at)
        self.glide.asked, self.glide.prepared = began, time.perf_counter() - began
        self.zooming = c.after(1, self._glide_on)

    def _glide_on(self):
        glide, self.turns, began = self.glide, 0.0, time.perf_counter()
        self.zooming = None
        going = False
        try:
            going = glide is not None and self.app.staff is self and bool(self.pages) and glide.step()
        finally:                             # 画的时候出了错也要停好，不能把画到一半的样子留在那里
            if not going:
                self._land()
        if not going:
            return
        self.canvas.update_idletasks()
        now = time.perf_counter()
        if not glide.rested:
            glide.took.append(now - began)
        if glide.waited is None:
            glide.waited = now - glide.asked
        self.zooming = self.canvas.after(max(1, round(1000 * (glide.last + FRAME - time.perf_counter()))), self._glide_on)

    def _land(self):
        """动画停下来：按最后的大小把所有东西摆好。"""
        glide, self.glide = self.glide, None
        if glide is None:
            return
        if self.zooming:
            self.canvas.after_cancel(self.zooming)
        self.zooming, began = None, time.perf_counter()
        try:
            self._rescale(glide.at, glide.anchor)
            self._tell_zoom()
            if self.canvas.find_withtag("playhead"):
                self.move_to(self.app.live_time())
        finally:
            glide.close()
            self.canvas.update_idletasks()
            if glide.took:
                self.app.speed.zoomed(glide.waited, glide.prepared, glide.took, time.perf_counter() - began, glide.size)

    def _items(self):
        """画布上除了谱子以外的东西（标题、选中的蓝色、踏板线……），给 copied 用。"""
        c, found = self.canvas, self.heads + self.feet + [item for items in self.autos.values() for item in items]
        drawn = {tag: set(c.find_withtag(tag)) for tag in ("sheet", "ghost", "glide", "playhead", "auto")}
        for item in sorted(set(c.find_all()).difference(*drawn.values())):
            kind = c.type(item)
            if kind not in ("polygon", "line", "oval", "text"):
                continue
            spots = c.coords(item)
            fill = c.itemcget(item, "fill")
            if kind == "text":
                left, top, right, bottom = c.bbox(item)
                found.append((kind, (left, bottom - .24 * (bottom - top)), fill, "", 0, (c.itemcget(item, "text"), .75 * (bottom - top), "start", None, False)))
                continue
            dash = [int(v) for v in c.itemcget(item, "dash").split()] if kind == "line" else []
            found.append((kind, spots, fill, "" if kind == "line" else c.itemcget(item, "outline"), float(c.itemcget(item, "width")), dash))
        return found

    def _zoom_to(self, scale, at=None):
        self.scale = scale
        if self.zooming:                     # 滚轮转得很快时，几步合成一步
            self.canvas.after_cancel(self.zooming)
        at = at or (self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)
        self.zooming, self.zoom_at = self.canvas.after(1, lambda: self._rescale(at)), at

    def _rescale(self, at, anchor=None):
        """缩放只是把同一张纸拿近或拿远：先把现有的图片拉大或缩小，清楚的随后就到。"""
        if self.glide:                       # 动画还没走完就要按别的大小摆：由它停下来
            self._land()
            return
        self.zooming, self.turns, c = None, 0.0, self.canvas
        if self.app.staff is not self or not self.app.document:      # 刚刚换到别的谱子了，回来时会重新算大小
            self.scale = self.drawn
            return
        factor, self.drawn = self.scale / self.drawn, self.scale
        if not self.pages:
            return
        i, x, y = anchor or self._anchor(at)
        i, x, y = min(i, len(self.pages) - 1), x * factor, y * factor
        whole = self.sideways and self.zoom is None          # 正好看见整页：总是停在一页的开头
        if factor != 1:
            for page in self.pages:
                page.resize(self.scale)
            self.path = [(when, p, r, px * factor) for when, p, r, px in self.path]
            self.beats = {}
            if self.picked:
                mark, page, drawn = self.picked
                self.picked = mark, page, (*drawn[:3], *(v * factor for v in drawn[3:]))
            c.delete("fresh")
            self._uncover()
        self._stack()
        self._look_at(self._spread(i) if whole else self.pages[i].left + x - at[0], self.pages[i].top + y - at[1])
        self._show(fresh=True)

    def _anchor(self, at):
        """画面里的 at 那一点在哪一页、那一页的哪里：(第几页, x, 从纸边往下多远)。"""
        c = self.canvas
        x, y = c.canvasx(at[0]), c.canvasy(at[1])
        i = self._page_at(y, x)
        if i is None:
            i = min(range(len(self.pages)), key=lambda i: abs(self.pages[i].left + self.pages[i].width / 2 - x) if self.sideways else abs(self.pages[i].top - y))
        return i, x - self.pages[i].left, y - self.pages[i].top

    # ---------- 位置 ----------
    def _page_at(self, y, x):
        return next((i for i, p in enumerate(self.pages) if p.top <= y < p.top + p.height and (not self.sideways or p.left <= x < p.left + p.width)), None)

    def _page_of(self, name):
        return next((i for i, p in enumerate(self.pages) if name in p.spots), None)

    def _stop_turning(self):
        if self.turning:
            self.canvas.after_cancel(self.turning[0])
            self.turning = None

    def _turn_to(self, x):
        """横着翻到 x：纸滑过去，像翻书一样。"""
        c = self.canvas
        if self.turning and abs(self.turning[1] - x) < 1:
            return
        self._stop_turning()
        begin, since = c.canvasx(0), time.perf_counter()
        if abs(begin - x) < 1:
            return

        def go():
            part = min((time.perf_counter() - since) / TURN, 1)
            self._look_at(x=begin + (x - begin) * (1 - (1 - part) ** 3))
            self.turning = (c.after(max(round(1000 * FRAME) - 6, 1), go), x) if part < 1 else None
            self._show()
        go()

    def turn(self, step):
        """往后（1）或往前（-1）翻一次。竖着摆就是上下滚一屏。"""
        if not self.sideways or not self.pages:
            self._scroll("scroll", step * (self.canvas.winfo_height() - 60), "units")
            return
        self._land()
        self.following = False
        at, n = self.turning[1] if self.turning else self.canvas.canvasx(0), self._abreast()
        stops = [self._spread(i) for i in range(0, len(self.pages), n)]
        ahead = [s for s in stops if (s - at) * step > 2]
        if ahead:
            self._turn_to(min(ahead) if step > 0 else max(ahead))

    def _wheel(self, amount):
        """滚轮：竖着摆是上下滚；横着摆、整页都看得见的时候是左右滚。"""
        flat = self.sideways and self.pages and self.pages[0].height + 2 * MARGIN * self.s <= self.canvas.winfo_height() + 1
        (self._scroll_across if flat else self._scroll)("scroll", amount, "units")

    def _to_end(self, last):
        if self.sideways and self.pages:
            self._land()
            self._turn_to(self._spread(len(self.pages) - 1 if last else 0))
            self.following = False
        else:
            self._scroll("moveto", last)

    def _scroll_across(self, *args):
        self._land()
        self._stop_turning()
        self.canvas.xview(*args)
        self._show()
        self.following = False

    def _scroll(self, *args):
        self._land()
        self.canvas.yview(*args)
        self._show()
        self.following = False               # 自己翻的时候不要拉回去；播放到看得见的地方再接着跟

    def _visible(self, name):
        i = self._page_of(name)
        if i is None:
            return False
        y = self.pages[i].top + self.pages[i].spots[name][1]
        return self.canvas.canvasy(0) <= y <= self.canvas.canvasy(self.canvas.winfo_height()) and self._beside(i)

    def _beside(self, i):
        """横着摆的时候，第 i 页是不是左右都看得见；页比窗口还宽，看得见一点就行。"""
        if not self.sideways:
            return True
        page, c = self.pages[i], self.canvas
        left, right = c.canvasx(0), c.canvasx(c.winfo_width())
        if page.width > right - left:
            return page.left < right and page.left + page.width > left
        return page.left >= left - 2 and page.left + page.width <= right + 2

    def _reveal(self, name):
        self._land()
        i = self._page_of(name)
        if i is None:                        # 在空着没画的谱表里：翻到那一小节
            bar = self.app.document.place[name][1] if name in self.app.document.place else None
            found = next(((k, r) for k, page in enumerate(self.pages) for r, bars in enumerate(page.bars) if bar in bars), None)
            if found:
                self._go_to_system(*found)
            return
        x, _, row = self.pages[i].spots[name]
        if not self._visible(name):
            self._go_to_system(i, row)
        self._look_across(x)

    def find_playhead(self):
        """回到光标：翻到播放到的地方，接着跟着它走。没在播放时光标是藏着的，亮一下给人看。"""
        self._land()
        place = self._place_at(self.app.timeline.position) if self.pages else None
        if not place:
            return
        i, r, x = place
        page, g, c = self.pages[i], self.gap, self.canvas
        self.following = True
        system = page.systems[r]
        top, bottom = page.top + system.top - 1.5 * g, page.top + system.bottom + 1.5 * g
        if not c.canvasy(0) <= top or not bottom <= c.canvasy(c.winfo_height()):
            self._go_to_system(i, r)
        self._look_across(x)
        if not self.app.sounding:
            c.delete("glimpse")
            c.create_line(x + .5 * g, top, x + .5 * g, bottom, fill=shade(ACCENT), width=2 * self.s, tags="glimpse")
            c.after(1500, lambda: c.winfo_exists() and c.delete("glimpse"))

    def _look_across(self, x):
        """纸比窗口宽的时候，左右翻到看得见 x 的地方。"""
        c, wide = self.canvas, self.canvas.winfo_width()
        if self.sideways and self.pages[0].width <= wide:
            return                           # 整页都看得见
        if not c.canvasx(.04 * wide) <= x <= c.canvasx(.92 * wide):
            self._look_at(x=x - .15 * wide)
            self._show()

    def _go_to_system(self, i, r):
        page = self.pages[i]
        if self.sideways:
            self._stop_turning()
            self._look_at(x=self._spread(i))
        self._look_at(y=page.top + page.systems[r].top - 5 * self.gap)
        self._show()

    # ---------- 播放光标 ----------
    def retime(self):
        """旋律重新读过了，光标走的路也要重新算。"""
        if self.pages:
            self._trace()
            self.draw_pedal()
            self._draw_sung()

    def _trace(self):
        """每个时刻光标应该在哪里。"""
        self.mine = rehearse.parts(self.app)
        self.path = playhead.trace(self.pages, self.app.score.times, silent=self.app.document.silent())
        self.starts = [p[0] for p in self.path]

    def _place_at(self, seconds):
        return self.app.score and playhead.place_at(self.path, self.starts, self.pages, self.app.score.end, seconds)

    def _time_at(self, i, r, x):
        """点在一行谱的 x 位置，是第几秒。"""
        spots = [(at, px) for at, pi, pr, px in self.path if (pi, pr) == (i, r)]
        if not spots:
            return None
        before = [s for s in spots if s[1] <= x]
        return max(before, key=lambda s: s[1])[0] if before else spots[0][0]

    def move_to(self, seconds, follow=False):
        """移动播放光标；follow 时画面跟着翻。只有播放的时候才画出来。"""
        if self.glide:                       # 正在缩放：动画自己画光标，停下来再摆好
            return
        place = self._place_at(seconds)
        c = self.canvas
        if not self.app.sounding or not place or not self.pages[place[0]]:
            c.delete("playhead")
            return
        i, r, x = place
        page, g = self.pages[i], self.gap
        system = page.systems[r]
        box = x + .5 * g, page.top + system.top - 1.5 * g, x + .5 * g, page.top + system.bottom + 1.5 * g
        if c.find_withtag("playhead"):
            c.coords("playhead", *box)
        else:
            c.create_line(*box, fill=shade(ACCENT), width=2 * self.s, tags="playhead")
        if not follow or self.entry or self.drag:
            return
        fits = box[1] >= c.canvasy(0) and box[3] <= c.canvasy(c.winfo_height())
        if self.sideways and not self._beside(i):
            if self.following:               # 唱到下一页了：翻过去
                if not fits:
                    self._look_at(y=page.top + system.top - 5 * g)
                self._turn_to(self._spread(i))
            return
        if fits:
            self.following = True
        elif self.following and not (box[1] >= c.canvasy(0) and box[1] < c.canvasy(4 * g)):
            self._go_to_system(i, r)
        if self.following:
            self._look_across(x)

    def focus(self):
        self.canvas.focus_set()


class Glide:
    """放大缩小的动画。每一帧都按那时的大小重新画，字和线一直是清楚的；画布上原来的东西先盖住，停下来再摆好。"""

    def __init__(self, view, at):
        self.view, self.at, self.scale = view, at, view.drawn
        self.anchor, self.begun, self.last = view._anchor(at), view.drawn, time.perf_counter()
        self.over = copied(view._items(), view.app.fonts)
        self.tops = [page.top for page in view.pages]
        self.lefts = [0] * len(view.pages)
        self.n, self.photo = density(), None
        self.direct = sys.platform == "win32"
        self.rested = None                   # 什么时候到了要的大小
        self.asked, self.prepared, self.waited, self.took = self.last, 0, None, []               # 计时，见 speedlog.zoomed
        self.measure()

    def measure(self):
        """窗口现在多大。"""
        c = self.view.canvas
        self.size = c.winfo_width(), c.winfo_height()
        self.room = np.empty((self.size[1] * self.n, self.size[0] * self.n, 4), np.uint8)

    def layout(self):
        """现在这么大时，画面左上角在哪里、每一页从哪里开始。和 _stack、_look_at 摆出来的一样。"""
        view, k = self.view, self.scale / self.begun
        (wide, high), margin, tops = self.size, MARGIN * view.s, []
        at, sheet, (i, x, y) = margin, view.pages[0].width * k, self.anchor
        if view.sideways:
            tall = view.pages[0].height * k
            tops = [max((high - page.height * k) / 2, margin) for page in view.pages]
            self.lefts = [p * (sheet + margin) for p in range(len(tops))]
            first, last = view._span(sheet)
            left = view._spreads(sheet, view._abreast(sheet), i) if view.zoom is None else min(max(self.lefts[i] + x * k - self.at[0], first), last - wide)
            return round(left), round(min(max(tops[i] + y * k - self.at[1], 0), max(tall + 2 * margin - high, 0))), tops
        for page in view.pages:
            tops.append(at)
            at += page.height * k + margin
        room = max(wide, sheet + 2 * margin)
        left = min(max(x * k - self.at[0], (sheet - room) / 2), (sheet + room) / 2 - wide)
        return round(left), round(min(max(tops[i] + y * k - self.at[1], 0), max(at - high, 0))), tops

    def move(self, at):
        """鼠标挪了地方再接着转滚轮：从那里看见的一点重新算起。"""
        left, top, tops = self.layout()
        k = self.scale / self.begun
        x, y = left + at[0], top + at[1]
        i = max((i for i, begin in enumerate(self.lefts if self.view.sideways else tops) if begin <= (x if self.view.sideways else y)), default=0)
        self.anchor = i, (x - self.lefts[i]) / k, (y - tops[i]) / k
        return at

    def step(self):
        """画下一帧。已经到了就返回 False。"""
        view, now = self.view, time.perf_counter()
        passed, self.last = min(now - self.last, .5), now     # 照真的时间走：画得慢的电脑上，帧数少一些，但一样快到
        if self.size != (view.canvas.winfo_width(), view.canvas.winfo_height()):
            self.measure()
        if len(self.tops) != len(view.pages) or view.drawn != self.begun:
            return False
        away = log(view.scale / self.scale)
        if abs(away) < .0006:
            self.rested = self.rested or now
            if self.view.app.sounding:       # 光标还要接着走
                self.draw()
            return now - self.rested < REST
        self.rested = None
        self.scale = view.scale * exp(-away * exp(-max(passed, .008) / EASE))
        self.draw()
        return True

    def draw(self):
        view, c, n = self.view, self.view.canvas, self.n
        k, (left, top, tops), (wide, high) = self.scale / self.begun, self.layout(), self.size
        sheets, rows, i = [], [], self.anchor[0]
        for p, (page, at) in enumerate(zip(view.pages, tops)):
            x, y = self.lefts[p] - left, at - top
            if y > high or y + page.height * k < 0 or x > wide or x + page.width * k < 0:
                continue
            sheets.append((*(round(v * n) for v in (x, y, x + page.width * k, y + page.height * k)), shade(CARD), shade(EDGE)))
            for r, system in enumerate(page.systems):
                if (p, r) in view.rows and y + system.top * k - 90 * self.scale < high and y + system.bottom * k + 150 * self.scale > 0:
                    drawing, begin = view.rows[p, r]
                    plain, blue = view.blue.get((p, r), (None, None))
                    drawing = blue if plain is drawing else drawing
                    rows.append((drawing, x * n, (y + system.top * k - begin * self.scale) * n, self.scale * n))
        def placed(x0, y0, x1, y1):
            """画布上的一块地方，这一帧画在哪里。"""
            p = max((p for p, page in enumerate(view.pages) if (page.left <= x0 if view.sideways else page.top <= y0)), default=0)
            down, side = tops[p] - top - view.pages[p].top * k, self.lefts[p] - left - view.pages[p].left * k
            return tuple(round(v * n) for v in (x0 * k + side, y0 * k + down, x1 * k + side, y1 * k + down))
        tint = blend(shade(CARD), shade(ACCENT), .14)
        sheets += [(*placed(*box), *colors) for *box, a, b in view._bright(0, 0) for colors in [(a, b)]]
        for x0, y0, x1, y1 in view._tints(0, 0):
            sheets.append((*placed(x0, y0, x1, y1), tint, tint))
        picture = paint((wide * n, high * n), shade(PAGE), sheets, rows, view.app.fonts,
                        (self.over, (self.lefts[i] - left - view.pages[i].left * k) * n, (tops[i] - top - view.pages[i].top * k) * n, k * n), self.room, [(*placed(*box), color, part) for *box, color, part in view._veils(0, 0)], self.direct)
        self._playhead(left, top, tops, k)
        if self.direct:                      # 不行的话，下一帧起照老办法
            self.direct = put_pixels(c, self.room)
            return
        if self.photo is None or self.photo.size != picture.size:
            self.photo = Picture(picture, c)
            c.delete("glide")
            c.create_image(c.canvasx(0), c.canvasy(0), image=self.photo, anchor="nw", tags="glide")
        else:
            self.photo.paste(picture)
            c.coords("glide", c.canvasx(0), c.canvasy(0))

    def _playhead(self, left, top, tops, k):
        """播放光标每一帧都画在声音唱到的地方，不会停在开始缩放的时候。"""
        view, n = self.view, self.n
        place = view._place_at(view.app.live_time()) if view.app.sounding else None
        if not place or not view.pages[place[0]]:
            return
        p, r, x = place
        g, system = GAP * self.begun, view.pages[p].systems[r]
        begin = tops[p] - top
        y0, y1 = (max(round((begin + y * k) * n), 0) for y in (system.top - 1.5 * g, system.bottom + 1.5 * g))
        middle, half = ((x + .5 * g - view.pages[p].left) * k + self.lefts[p] - left) * n, view.s * n
        for column in range(max(int(middle - half) - 1, 0), min(int(middle + half) + 2, self.room.shape[1])):
            cover = min(column + 1, middle + half) - max(column, middle - half)          # 盖住这一列的多少：慢慢走的时候才不会一格一格地跳
            if cover > 0:
                spot = self.room[y0:y1, column, :3]
                spot[:] = spot * (1 - cover) + np.array(_rgb(shade(ACCENT))[::-1 if self.direct else 1]) * cover

    def close(self):
        self.view.canvas.delete("glide")


def _both(pad):
    """左右各留多宽。Tk 给的可能是一个数，也可能是两个。"""
    return pad if isinstance(pad, tuple) else (pad, pad)


def _x_of(points, at):
    """points 是 [(第几拍, x)]，算出第 at 拍在哪里。"""
    return next((a[1] + (b[1] - a[1]) * float((at - a[0]) / (b[0] - a[0])) for a, b in zip(points, points[1:]) if at < b[0]), points[-1][1])


HEAD = ((0, .17), (.03, .32), (.13, .44), (.26, .51), (.42, .53), (.57, .52), (.72, .49), (.86, .43), (.99, .35), (1.11, .25), (1.21, .13), (1.27, -.01),
        (1.3, -.16), (1.27, -.31), (1.17, -.43), (1.04, -.5), (.88, -.53), (.73, -.52), (.58, -.48), (.44, -.42), (.31, -.34), (.19, -.24), (.09, -.12), (.03, .02))


def _head(x, y, g):
    """符头的样子，和谱子上的一样。x 是左边，g 是五线谱两条线之间的距离。"""
    return [v for dx, dy in HEAD for v in (x + dx * g, y + dy * g)]


LINES = "pedal", "wedge", "octave"           # 两头能拖的记号
LINE_CURSOR = dict.fromkeys(LINES, "sb_h_double_arrow")


class NoteKey(tk.Label):
    """工具栏上画着音符的按钮。"""

    FLAG = "M{x} {y}c.6 3.4 5.6 4.6 5.2 10.2c-.9-3.2-3-4.5-5.2-4.9z"

    def __init__(self, parent, kind, command, s, paper=CARD, size=36):
        super().__init__(parent, borderwidth=0, highlightthickness=0, padx=0, pady=0, cursor="hand2")
        self.kind, self.s, self.paper, self.size = kind, s, paper, size
        self.pressed, self.over, self.usable = False, False, True
        self.bind("<Button-1>", lambda e: self.usable and command())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        on_recolor(self, self.redraw)
        self.redraw()

    def _hover(self, over):
        self.over = over
        self.redraw()

    def press(self, on):
        if bool(on) != self.pressed:
            self.pressed = bool(on)
            self.redraw()

    def enable(self, on):
        if on != self.usable:
            self.usable = on
            self.redraw()

    def draw(self, kind):
        """换一个图案，比如播放换成暂停。"""
        self.kind = kind
        self.redraw()

    def redraw(self):
        ink = shade(CARD if self.pressed else INK if self.usable else EDGE)
        back = shade(ACCENT if self.pressed else QUIET_PRESSED if self.over and self.usable else QUIET)
        size = round(self.size * self.s) * density()
        self.image = Picture(_draw_key(self.kind, ink, back, shade(self.paper), size), self)
        self.configure(image=self.image, background=shade(self.paper))


# 播放按钮上的图案
SHAPES = {
    "play": '<path d="M13 9.5v17L27 18z"/>', "pause": '<path d="M12 10h4.2v16H12zM19.8 10H24v16h-4.2z"/>',
    "first": '<path d="M10 11h2.6v14H10zM26 11v14L14.5 18z"/>', "back": '<path d="M17.5 11.5v13L8 18zM27.5 11.5v13L18 18z"/>',
    "find": '<circle cx="18" cy="18" r="6.2" fill="none" stroke-width="2.2"/><circle cx="18" cy="18" r="2"/>'
            '<path d="M18 7.5v5M18 23.5v5M7.5 18h5M23.5 18h5" fill="none" stroke-width="2.2"/>',
    "click": '<path d="M14.6 8.5h6.8L25.5 27h-15z" fill="none" stroke-width="2.2" stroke-linejoin="round"/>'
             '<path d="M18 22.5L26.5 11M12 22.5h12" fill="none" stroke-width="2.2" stroke-linecap="round"/>',
    "next": '<path d="M8.5 11.5v13L18 18zM18.5 11.5v13L28 18z"/>',
    "loop": '<path d="M11 19v-2.5a3.5 3.5 0 0 1 3.5-3.5H23" fill="none" stroke-width="2.2"/><path d="M22 8.6v8.8L27.4 13z" stroke="none"/>'
            '<path d="M25 17v2.5a3.5 3.5 0 0 1-3.5 3.5H13" fill="none" stroke-width="2.2"/><path d="M14 18.6v8.8L8.6 23z" stroke="none"/>',
}


@lru_cache(256)
def _draw_key(kind, ink, back, paper, size):
    """按钮的图片。"""
    if kind in SHAPES:
        shape = f'<g fill="{ink}" stroke="{ink}" stroke-width="0">{SHAPES[kind]}</g>'
    elif kind == "staccato":
        shape = (f'<ellipse cx="17" cy="22" rx="5.3" ry="3.8" transform="rotate(-22 17 22)" fill="{ink}"/>'
                 f'<path d="M21.4 20.5V5.5" stroke="{ink}" stroke-width="1.5"/><circle cx="17" cy="30.5" r="2.1" fill="{ink}"/>')
    elif kind == "tie":
        shape = f'<path d="M8 15q10 10 20 0q-10 14-20 0z" fill="{ink}" stroke="{ink}"/>'
    else:
        flags, y = FLAGS.get(kind, 0), 18 if kind == "whole" else 26
        x = 14 if flags or kind == "dot" else 18
        hollow = kind in ("whole", "half")
        shape = (f'<ellipse cx="{x}" cy="{y}" rx="{4.4 if hollow else 5.3}" ry="{2.7 if hollow else 3.8}" transform="rotate(-22 {x} {y})" '
                 f'stroke="{ink}" stroke-width="{1.7 if hollow else 0}" fill="{"none" if hollow else ink}"/>')
        if kind != "whole":
            shape += f'<path d="M{x + 4.4} {y - 1.5}V7.5" stroke="{ink}" stroke-width="1.5"/>'
        shape += "".join(f'<path d="{NoteKey.FLAG.format(x=x + 4.4, y=7.5 + 5 * k)}" fill="{ink}" stroke="{ink}" stroke-width=".5"/>'
                         for k in range(flags))
        if kind == "dot":
            shape += f'<circle cx="{x + 11}" cy="{y}" r="2" fill="{ink}"/>'
    return Image.open(BytesIO(bytes(resvg_py.svg_to_bytes(
        svg_string=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 36 36">'
                   f'<rect width="36" height="36" rx="8" fill="{back}"/>{shape}</svg>', background=paper, skip_system_fonts=True)))).convert("RGB")
