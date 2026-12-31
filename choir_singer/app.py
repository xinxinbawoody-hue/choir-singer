"""窗口界面。耗时的工作（下载、合成）放在后台线程，界面通过队列收消息，所以不会卡住。"""
import copy
import ctypes
import gc
import json
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
import webbrowser
import xml.etree.ElementTree as ET
from bisect import bisect_right
from dataclasses import dataclass, replace
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
import numpy as np
from tkinterdnd2 import DND_FILES, TkinterDnD

from . import (about, accompany, advanced, backup, blank, breaths, check, draft, exporting, extract, find, finder, fonts, guess, guide, harmonize, heading, i18n, jianpu, link, menus, midi, midikeys, pack, paper, partnames, parts, pedal, piano, popup, reduce, rehearse,
               sendout, session, settings, showing, spacing, teams, video, voices, vowel, webpage)
from .choice import Choice
from .cache import Cache
from .clicks import Clicks, count_in
from .document import Document, EditError, midi_of
from .drawing import page_pictures, paint, save as save_picture, save_pdf, width_of
from .engraving import Engraver
from .feel import Style
from .headers import WIDTH, Headers, has_pedal
from .history import History
from .i18n import Text, t
from .lyrics import english_words, guess_reading, has_latin
from .mixer import SR, Practice, safe_name
from .numberview import Numbers
from .pianist import Pianist
from .palette import window_icon
from .player import BLOCK, Player
from .popup import Dialog
from .render import Cancelled, Countdown, Job, default_voice, positions, render
from .marks import strength
from .score import DRUMS, MIDIS, OTHERS, ScoreError, _find_musescore, band, level_at, load_tree, seats, velocity
from .singer import Bank
from .speedlog import SpeedLog
from .signdialog import low_high
from .speaker import Belt, Speaker
from .staffview import NoteKey, StaffView
from .system import CTRL, MAC, Curtain, dress, fill_back, in_front, keep_input_method_out, keep_still, no_black, open_path, reveal, sweep, turned
from .tabs import Tabs, Work, same_file
from .theme import (ACCENT, CARD, EDGE, FONT, INK, ON_ACCENT, ON_ACCENT_OFF, PAGE, PARTS, PIANO, PRESSED, QUIET,
                    QUIET_PRESSED, SOFT, fold, on_recolor, set_look, shade)
from .timeline import ROW, RULER, Timeline
from .turns import give_way, hurry

SKIP, SKIP_PIANO = "不唱", "不弹"            # 这几个表里的文字显示时再翻译
# 每条线叠几层声音、声音细节计算几步、其中几层是真的分别唱的（最费时间）
QUALITY = {"清晰（像一个人）": (1, 10, 1), "标准": (2, 10, 1), "厚实（像大合唱）": (3, 10, 1), "精细（慢一倍以上）": (2, 20, 2)}
LATIN = {"英文": "english", "汉语拼音": "pinyin", "拉丁文": "latin", "德文": "german", "意大利文": "italian"}
TUNING = {"自然": 0, "更准": .8}             # 音准往谱上的音靠多少
VIEWS = {"staff": "五线谱", "numbers": "简谱", "tracks": "音轨"}
BACKUP = 15                                  # 隔多少秒看一次要不要备份
# 每份谱子各有一套的界面，换到别的谱子时收起来，换回来马上就能用
WIDGETS = ("page", "language", "switch", "drop", "drop_text", "open_button", "reload_button", "undo_button", "redo_button", "title_label",
           "summary", "hint", "notes", "notice", "octave", "side", "side_top", "side_bar", "side_window", "tracks", "headers", "timeline", "staff", "numbers", "quality", "latin", "tuning",
           "go", "transport", "strips", "handle", "time", "folder_button", "save_button", "slider", "status", "bar")
PROJECT = ".choir"                           # 工程文件：谱子和所有设置
SCORES = (PROJECT, ".musicxml", ".mxl", ".xml", ".mscz", ".mscx")


class App(ctk.CTk, TkinterDnD.DnDWrapper):
    def __init__(self):
        super().__init__(fg_color=PAGE)
        self.TkdndVersion = TkinterDnD._require(self)
        room = self.winfo_screenheight() / ctk.ScalingTracker.get_window_scaling(self) - 110
        self.geometry(f"1120x{int(min(870, max(600, room)))}")
        self.minsize(900, 600)
        if sys.platform == "win32":
            dress(self)
        self.messages = queue.Queue()
        self.guide = None                    # 正在走的新手引导
        self.works = [Work()]                # 打开着的谱子
        self.work = self.works[0]            # 正在看的是哪一份；self.score、self.rows 这些说的都是它，见下面的 _of_work
        self.waiting, self.loading = [], False       # 等着打开的文件 [(位置, 备份)]；是不是正在读一份
        self.linked = False                  # 别的软件能不能请这个窗口打开谱子
        self.popup, self.tabs, self.clip, self.clip_words = None, None, [], ""        # clip：复制的音，可以贴到别的谱子里；clip_words：那时候剪贴板里的文字
        self.engraver, self.staff_zoom = Engraver(), None
        self.paper = paper.saved()
        self.fonts, self.speed = fonts.saved(), SpeedLog()
        self.spacing = spacing.saved()
        self.keep_wait = self.settle_wait = None         # 排着队的：保存设置、读出改过的旋律
        self.staff_busy = False
        self.checking = None                 # 检查结果的窗口
        self.finding = None                  # 查找歌词的窗口
        self.look = settings.get("look") or "system"
        set_look(self, self.look)
        self.view = settings.get("view") if settings.get("view") in VIEWS else "staff"
        self.side_open = settings.get("side") is not False
        self.shown = {k: settings.get(f"show_{k}") is not False for k in ("bottom", "effects", "words")}      # 整个底栏、效果那一行、最底下的说明
        self.flashing = None
        self.side_out, self.side_window = settings.get("side_out") is True, None         # 音量控制是不是单独一个小窗口
        self.told = 0                        # 上次在状态栏说话是什么时候
        self.live = self.live_wait = None    # 后台重唱：停止它的开关、排着队的下一次
        self.banks, self.bank_lock, self.bank_used = {}, threading.Lock(), 0
        self.sketches, self.patches, self.plays = Errands(), Errands(), Errands()
        self.hums, self.humming = {}, Errands()                       # 每个歌手唱好的“啊”，见 _vowel
        self.touches, self.again = {}, {}       # 每架钢琴单独弹每个键的声音，见 _keys；做坏了的什么时候可以再试
        self.play_turn, self.spare_wait, self.piano_box = 0, None, None            # 钢琴重弹：第几次、排着队的预备、高级选项的窗口
        piano.helper = Pianist()
        self.player, self.on_air = Player(self.mixer), self.work           # on_air：player 里放的是哪一份谱子，不一定是正在看的
        self.eager = settings.get("eager") is not False      # 写谱子的时候在后台唱
        self.clicking, self.counting = settings.get("clicks") is True, settings.get("count_in") is True
        self.seeking = None                  # 开着的“找功能”窗口
        self.still_waiting = False           # 导出在等声音准备好，见 _not_yet
        self.rehearsal = None                # 开着的“跟唱练习”窗口
        self.midi_keys = midikeys.Keys()
        guess.on = settings.get("guess") is not False            # 没写歌词的音，猜它唱什么
        self.hinting = settings.get("hints") is True             # 歌词下面写怎么读
        self.courtesy = settings.get("courtesy") is True        # 提醒升降号
        self.naming = settings.get("solfege") is True           # 音符下面写唱名
        self.pitching = settings.get("pitching") is True         # 开始前给起音
        self.was_playing = False
        self._build()
        self.drop_target_register(DND_FILES)
        self.dnd_bind("<<DropEnter>>", lambda e: self._highlight(True) or e.action)
        self.dnd_bind("<<DropLeave>>", lambda e: self._highlight(False) or e.action)
        self.dnd_bind("<<Drop>>", self._dropped)
        self.bind("<space>", self._space)
        self.bind("<Button-1>", lambda e: popup.close(self, e), add="+")
        self.bind("<Escape>", lambda e: popup.close(self))
        self.bind("<Configure>", self._moved, add="+")
        for keys, action in (("s", self.save_project), ("o", self.open_page), ("n", self.new_score), ("w", self.close_work), ("e", self.export_audio), ("p", self.export_pdf),
                             ("g", self.go_to_bar), ("f", self.find_words)):
            for key in keys, keys.upper():       # 大写的是开着大写锁定
                self.bind(f"<{CTRL}-{key}>", lambda e, action=action: action())
        if not MAC:                          # 苹果电脑上 ⌘M 是最小化
            for key in "mM":
                self.bind(f"<Control-{key}>", lambda e: self.score and self.view == "staff" and not self.blocked and self.staff.change_sign("rehearsal"))
        for keys, step in (("<Control-Tab>", 1), ("<Control-Shift-Tab>", -1), ("<Control-ISO_Left_Tab>", -1)):
            try:
                self.bind(keys, lambda e, step=step: (self.next_work(step), "break")[1])
            except tk.TclError:              # 最后一个只有 Linux 有
                pass
        for key in "fF":
            self.bind(f"<{CTRL}-Shift-{key}>", lambda e: (self.find_feature(), "break")[1])
        self.bind("<F1>", lambda e: self.show_help())
        self.bind("<F8>", lambda e: (self.set_sideways(not self.staff.sideways), "break")[1])
        self.bind("<F9>", lambda e: (self.toggle_shown("bottom"), "break")[1])
        self.bind("<F10>", lambda e: (self.toggle_side(), "break")[1])
        self.bind("<Home>", lambda e: isinstance(self.focus_widget(), tk.Entry) or self.play_from_start())
        self.protocol("WM_DELETE_WINDOW", self.leave)
        keep_input_method_out(self)
        self.bind("<Button-1>", lambda e: self.score and e.widget is not self.headers.canvas and self.headers.finish_typing(), add="+")
        for keys, step in ((f"<{CTRL}-z>", -1), (f"<{CTRL}-Z>", -1), (f"<{CTRL}-y>", 1), (f"<{CTRL}-Y>", 1), (f"<{CTRL}-Shift-Z>", 1), (f"<{CTRL}-Shift-z>", 1)):
            self.bind(keys, lambda e, step=step: self.undo(step))
        for keys, factor in (("plus", 1.5), ("equal", 1.5), ("KP_Add", 1.5), ("minus", 1 / 1.5), ("KP_Subtract", 1 / 1.5)):
            self.bind(f"<{keys}>", lambda e, factor=factor: isinstance(self.focus_widget(), tk.Entry) or self.zoom(factor))
        self.was = self.spot = self.whole = None
        if sys.platform == "win32":
            self.bind("<Configure>", self._grown, add="+")
            on_recolor(self, no_black(self, lambda: shade(PAGE)))
            keep_still(self)
            Curtain.watch(self)
        if MAC:
            fill_back(self)
            self._mac_menu()
        self.after(80, self._poll)
        self.after(200, self.engraver.warm_up)
        self.after(300, self.player.warm_up)
        if settings.get("midi_keys") is True:
            try:
                self.midi_keys.start()
            except (OSError, AttributeError):
                self.midi_keys.stop()
        self.after(33, self._follow)
        self.after(1500, self._watch)
        self.after(BACKUP * 1000, self._keep_backup)

    def _mac_menu(self):
        """苹果电脑屏幕最上面那一条：只留系统要的几项，别的菜单都在窗口里。"""
        bar = tk.Menu(self)
        bar.add_cascade(menu=tk.Menu(bar, name="apple", tearoff=False))
        bar.add_cascade(label=t("窗口"), menu=tk.Menu(bar, name="window", tearoff=False))
        self.configure(menu=bar)
        self.createcommand("tk::mac::Quit", self.leave)      # ⌘Q，或者在程序坞里退出
        self.createcommand("tk::mac::OpenDocument", lambda *files: self.open_files(files))

    def _moved(self, event):
        """窗口移动或者改了大小，菜单就收起来：它是单独的窗口，不会跟着走。"""
        if event.widget is self and self.spot != (spot := (event.x, event.y, event.width, event.height)):
            self.spot = spot
            popup.close(self)

    def _grown(self, event):
        """窗口一下子变大变小很多（最大化、还原）时，部件是一个一个画上去的，慢一点的电脑上要一秒。盖着，画完再一次换上。慢慢拖着边改大小的时候不用。"""
        if event.widget is not self or self.was == (event.width, event.height):
            return
        before, self.was, whole, self.whole = self.was, (event.width, event.height), self.whole, self.state() == "zoomed"
        if before and (whole != self.whole or abs(event.width - before[0]) >= 200 or abs(event.height - before[1]) >= 200) and self.winfo_viewable():
            Curtain.resized(self, shade(PAGE), lambda: not self.score or self.view != "staff" or not self.staff.zooming)

    # ---------- 小部件 ----------
    @staticmethod
    def _font(size=13, bold=False):
        return ctk.CTkFont(FONT, size, "bold" if bold else "normal")

    def _label(self, parent, text="", size=13, bold=False, color=INK, **kw):
        font = self._font(size, bold)
        if text and kw.get("wraplength") and i18n.current == "zh":
            text = fold(text, kw["wraplength"], font)
            kw["wraplength"] += 30
        return ctk.CTkLabel(parent, text=text, font=font, text_color=color, **kw)

    def _button(self, parent, text, command, main=False, **kw):
        look = (dict(fg_color=ACCENT, hover_color=PRESSED, text_color=ON_ACCENT, text_color_disabled=ON_ACCENT_OFF) if main
                else dict(fg_color=QUIET, hover_color=QUIET_PRESSED, text_color=INK, text_color_disabled=SOFT))
        return ctk.CTkButton(parent, text=text, command=command, corner_radius=8, height=44 if main else 36,
                             font=self._font(15 if main else 13, main), **look, **kw)

    def _menu(self, parent, values, index, width, command=lambda i: None):
        menu = ctk.CTkOptionMenu(
            parent, values=values, width=width, height=34, corner_radius=8, font=self._font(), dropdown_font=self._font(),
            fg_color=QUIET, button_color=QUIET, button_hover_color=QUIET_PRESSED, text_color=INK,
            dropdown_fg_color=CARD, dropdown_text_color=INK, dropdown_hover_color=QUIET,
            command=lambda value: command(values.index(value)))
        menu.set(values[index])
        return menu

    # ---------- 界面 ----------
    def _build(self):
        self.title(t("合唱谱演唱"))
        self._place_tabs()
        self.page = ctk.CTkFrame(self, fg_color="transparent")
        self.page.pack(fill="both", expand=True, padx=20, pady=(10, 16))
        self.page.columnconfigure(0, weight=1)
        self.page.rowconfigure(1, weight=1)
        header = ctk.CTkFrame(self.page, fg_color="transparent")
        header.grid(sticky="ew", pady=(0, 10))
        menus.build(self, header).pack(side="left")
        self.language = Choice(header, i18n.LANGUAGES.values(), self._switch_language, size=12, height=30)
        self.language.set(i18n.LANGUAGES[i18n.current])
        self.language.pack(side="right")
        if self.score:
            self.switch = Choice(header, [t(v) for v in VIEWS.values()], self._switch_view)
            self.switch.pack(side="right", padx=(0, 16))
        if self.score:
            self._build_score()
        else:
            self._build_welcome()

    def _place_tabs(self):
        """一排标签在窗口最上面。只开着一份谱子时不占地方。"""
        many = len(self.works) > 1
        if many and not self.tabs:
            self.tabs = Tabs(self, self)
            first = next((w for w in self.pack_slaves() if w is not self.tabs), None)
            self.tabs.pack(side="top", fill="x", padx=20, pady=(10, 0), **(dict(before=first) if first else {}))
        elif not many and self.tabs:
            self.tabs.destroy()
            self.tabs = None
        if self.tabs:
            self.tabs.refresh()

    def report_callback_exception(self, kind, value, trace):
        """界面里没料到的错：记下来，说一声，接着用。"""
        about.remember(kind, value, trace)
        try:
            self.tell(t("刚才那一步出了错，已经记下来了。谱子还在，可以接着用；“帮助 → 关于”里能打开记录"))
        except Exception:
            pass                             # 窗口正在关，说不了话

    def show_help(self):
        menus.show_help(self)

    def _build_welcome(self):
        """还没有谱子：整块区域都是放谱子的地方。"""
        self.drop = ctk.CTkFrame(self.page, fg_color=CARD, border_color=EDGE, border_width=2, corner_radius=14)
        self.drop.grid(row=1, sticky="nsew")
        middle = ctk.CTkFrame(self.drop, fg_color="transparent")
        middle.place(relx=.5, rely=.5, anchor="center")
        Staff(middle).pack(pady=(0, 22))
        self.drop_text = self._label(middle, t("把谱子拖到这里"), 20, True)
        self.drop_text.pack()
        self._label(middle, t("支持 MuseScore 文件（.mscz）、导出的 MusicXML、MIDI 和保存过的工程（.choir）"), color=SOFT).pack(pady=(6, 20))
        self.open_button = self._button(middle, t("选择文件"), self.choose_score, main=True, width=160)
        self.open_button.pack()
        self._button(middle, t("新建谱子"), self.new_score, width=160).pack(pady=(10, 0))
        recent, example = session.recent(), session.example()
        if example and not recent:           # 第一次用，手边可能还没有谱子
            self._button(middle, t("第一次用？跟着走一遍"), lambda: guide.start(self), width=160).pack(pady=(10, 0))
        for i, path in enumerate(recent):
            if not i:
                self._label(middle, t("最近打开"), 12, color=SOFT).pack(pady=(20, 2))
            name = path.name if len(path.name) < 50 else path.name[:48] + "…"
            link = self._label(middle, name, color=ACCENT, cursor="hand2", height=24)
            link.pack()
            link.bind("<Button-1>", lambda e, path=path: self.open_files([path]))
        self.status = self._label(middle, color=SOFT)
        self.status.pack(pady=(14, 0))

    def _build_score(self):
        self.drop = ctk.CTkFrame(self.page, fg_color=CARD, border_color=EDGE, border_width=1, corner_radius=14)
        self.drop.grid(row=1, sticky="nsew")
        self.drop.columnconfigure(0, weight=1)
        self.drop.rowconfigure(2, weight=1)

        top = ctk.CTkFrame(self.drop, fg_color="transparent")
        top.grid(row=0, columnspan=2, sticky="ew", padx=20, pady=(16, 6))
        self.open_button = self._button(top, t("打开谱子"), self.open_page, width=100)
        self.open_button.pack(side="right")
        self.reload_button = self._button(top, t("重新读谱"), self.reload, width=100)
        for text, factor in (("＋", 1.5), ("－", 1 / 1.5)):
            self._button(top, text, lambda f=factor: self.zoom(f), width=36).pack(side="right", padx=(0, 8))
        self.redo_button = self._button(top, t("重做"), lambda: self.undo(1), width=60)
        self.redo_button.pack(side="right", padx=(0, 20))
        self.undo_button = self._button(top, t("撤回"), lambda: self.undo(-1), width=60)
        self.undo_button.pack(side="right", padx=(0, 8))
        self.title_label = self._label(top, "", 16, True)
        self.title_label.pack(anchor="w")
        line = ctk.CTkFrame(top, fg_color="transparent")
        line.pack(anchor="w")
        self.summary = self._label(line, "", color=SOFT, height=20)
        self.summary.pack(side="left")
        self.hint = self._label(line, "", 12, color=ACCENT, height=20, cursor="hand2")
        self.hint.pack(side="left", padx=(16, 0))
        self.hint.bind("<Button-1>", lambda e: self._fold_notice())
        self._show_title()
        self.notes = ctk.CTkFrame(self.drop, fg_color="transparent")
        self.octave = self._label(self.notes, size=12, color=ACCENT, justify="left", height=0, wraplength=980, cursor="hand2")
        self.octave.bind("<Button-1>", lambda e: self.lower(check.too_high(self.document)))
        self._show_notice()

        self.side = ctk.CTkFrame(self.drop, fg_color="transparent")         # 五线谱右边的音量控制
        self.side.rowconfigure(1, weight=1)
        self.side.columnconfigure(0, minsize=round(WIDTH * ctk.ScalingTracker.get_widget_scaling(self.drop)))     # 换声部时不塌下去
        self.side_top = self._side_header(self.side, out=False)
        self.side_top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=(0, 6), pady=(0, 4))
        self.side_bar = ctk.CTkScrollbar(self.side, width=14, command=self._scroll_rows, button_color=EDGE, button_hover_color=SOFT)
        self.side_bar.grid(row=1, column=1, sticky="ns", padx=(4, 6))
        self.tracks = None
        self._build_tracks()
        self.staff, self.numbers = StaffView(self.drop, self), Numbers(self.drop, self)
        self.show_view(self.view)
        self._build_controls()

    def _build_tracks(self):
        """“音轨”界面：每个声部的声音、音量和力度。"""
        if self.tracks:
            self.headers.canvas.destroy()
            self.tracks.destroy()
        self._close_side_window()
        self.tracks = ctk.CTkFrame(self.drop, fg_color="transparent")
        self.tracks.columnconfigure(1, weight=1)
        self.tracks.rowconfigure(3, weight=1)
        ruler = ctk.CTkFrame(self.tracks, fg_color="transparent", height=RULER)
        ruler.grid(row=2, column=1, sticky="ew")
        self._make_headers(self.drop, self.side_bar)
        self.timeline = Timeline(ruler, self.tracks, self.score, self.rows, self._seek, self._edited)
        self.timeline.ruler.pack(fill="x")
        self.timeline.body.grid(row=3, column=1, sticky="nsew")
        down = ctk.CTkScrollbar(self.tracks, width=14, command=self._scroll_rows, button_color=EDGE, button_hover_color=SOFT)
        down.grid(row=3, column=2, sticky="ns", padx=(6, 6))
        self.timeline.body.configure(yscrollcommand=down.set)
        self._wheel(self.timeline.body)
        across = ctk.CTkScrollbar(self.tracks, orientation="horizontal", height=12, command=self.timeline.look,
                                  button_color=EDGE, button_hover_color=SOFT)
        across.grid(row=4, column=1, sticky="ew", pady=(2, 0))
        self.timeline.body.configure(xscrollcommand=across.set)

    def _make_headers(self, parent, bar):
        """每个声部的声音和音量那一栏，画在 parent 里。换地方就重新画一份，设置都在各行自己身上。"""
        self.headers = Headers(parent, self.rows, self._choose_voice, self._mix_changed, self._reset, self._remember,
                               self._pedal, self._lively, self.piano_options, self._title_of, self._rename, self.toggle,
                               lambda: self.document.fifths() if self.document else 0)
        self.headers.canvas.configure(yscrollcommand=bar.set)
        self._wheel(self.headers.canvas)

    def _wheel(self, canvas):
        canvas.configure(yscrollincrement=1)
        canvas.bind("<MouseWheel>", lambda e: self._scroll_rows("scroll", round(-turned(e) * .6), "units"))
        for button, step in ((4, -70), (5, 70)):          # Linux 的滚轮
            canvas.bind(f"<Button-{button}>", lambda e, step=step: self._scroll_rows("scroll", step, "units"))

    def set_sideways(self, on):
        """五线谱和简谱都换成横着一页一页翻，或者换回从上往下。"""
        if self.score and self.view in ("staff", "numbers"):
            self.staff.set_sideways(on)
            if self.view == "numbers":
                self.numbers.lay()

    def _side_header(self, parent, out):
        """音量控制顶上的一条：在右边栏里可以拖出来，单独放着时可以放回去。"""
        scale = ctk.ScalingTracker.get_widget_scaling(self)
        font, pad = (FONT, -round(12 * scale)), round(8 * scale)
        bar = tk.Frame(parent, background=shade(QUIET))
        name = tk.Label(bar, text=("" if out else "⠿  ") + t("音量控制"), font=font, background=shade(QUIET), foreground=shade(INK), cursor="" if out else "fleur")
        name.pack(side="left", padx=pad, pady=round(4 * scale))
        key = ctk.CTkButton(bar, text=t("放回右边栏") if out else t("拆成小窗口"), image=window_icon(out), command=lambda: self.after(1, self.move_side, not out), width=0, height=26, corner_radius=6,
                            border_width=1, border_color=EDGE, fg_color=CARD, bg_color=QUIET, hover_color=QUIET_PRESSED, text_color=ACCENT, font=self._font(12))
        key.pack(side="right", padx=round(5 * scale), pady=round(4 * scale))
        if not out:

            def pull(event):
                if abs(event.x_root - bar.held[0]) + abs(event.y_root - bar.held[1]) > 24 * scale:
                    self.move_side(True, (event.x_root, event.y_root))
            for part in (bar, name):
                part.bind("<Button-1>", lambda e: setattr(bar, "held", (e.x_root, e.y_root)))
                part.bind("<B1-Motion>", pull)

        def recolor():
            if bar.winfo_exists():
                bar.configure(background=shade(QUIET))
                name.configure(background=shade(QUIET), foreground=shade(INK))
        on_recolor(bar, recolor)
        return bar

    def move_side(self, out, at=None):
        """音量控制放成单独的小窗口（out），或者放回右边栏。at 是拖出来时鼠标在屏幕上的位置。"""
        if not self.score:
            return
        self.headers.finish_typing()
        self.side_out, self.side_open = out, True
        settings.put("side_out", out)
        settings.put("side", True)
        if at:
            popup.places["mixer"] = at[0] - self.winfo_rootx() - 60, at[1] - self.winfo_rooty() - 10
        if self.view == "staff":
            Curtain.over(self, self._place_headers)
        else:
            self.show_view("staff")

    def _open_side_window(self):
        window = self.side_window = popup.ToolWindow(self, t("音量控制"), "mixer", self.toggle_side, tall=True)
        inside, scale = window.inside, ctk.ScalingTracker.get_widget_scaling(self)
        inside.columnconfigure(0, weight=1)
        inside.rowconfigure(1, weight=1)
        self._side_header(inside, out=True).grid(row=0, column=0, columnspan=2, sticky="ew")
        bar = ctk.CTkScrollbar(inside, width=14, command=self._scroll_rows, button_color=EDGE, button_hover_color=SOFT)
        bar.grid(row=1, column=1, sticky="ns", padx=(4, 4))
        self.headers.canvas.destroy()
        self._make_headers(inside, bar)
        self.headers.canvas.grid(row=1, column=0, sticky="ns")
        window.minsize(1, round(240 * scale))
        window.show(self.winfo_width() - round(30 * scale), self.staff.frame.winfo_y() + round(90 * scale),
                    min(round((ROW * len(self.rows) + 34) * scale), round(self.winfo_height() * .75)))

    def _close_side_window(self):
        window, self.side_window = self.side_window, None
        if window is not None and window.winfo_exists():
            window.destroy()
            return True
        return False

    def _part_of(self, row):
        """这一行是谱子里第几个声部。"""
        part = row.line.key.split(" ")[0] if row.line.piano else row.line.part[0]
        return next(p for p, x in enumerate(self.document.parts) if x.get("id") == part)

    def _parts_of(self, row):
        """这一行的音写在谱子里第几个声部：Soprano 有时候写在 SA 那一行。"""
        return {self._part_of(row)} | {p for p, x in enumerate(self.document.parts) if x.get("id") in row.line.also}

    @property
    def _shares(self):
        """谱子里有没有几个声部合写的一行：四行和两行换着用，总有几行是空的。"""
        return any(row.line.also for row in self.rows)

    def _title_of(self, row):
        return row.line.named or self.document.title(self._part_of(row))

    def _rename(self, row, name):
        p = self._part_of(row)
        if self.edit(lambda d: d.rename(p, name), quick=False) is not None:
            self.tell(t("声部改名为“{name}”，不对的话按 Ctrl+Z 撤回", name=self.document.title(p)))

    def rename_part(self, p=None):
        """改声部名字的窗口。p 是先选中哪个声部；没说就是选中的音所在的。"""
        if not self.score or self.blocked:
            return
        self._settle()
        name = self.staff.selected[-1] if self.staff.selected else None
        found = partnames.ask(self, self.document, p if p is not None else self.document.place[name][0] if name in self.document.place else 0)
        if not found:
            return self.staff.canvas.focus_set()
        renamed, wanted, shorts = found
        moved = wanted != list(range(len(self.document.parts)))

        def change(document):
            for p, name in renamed.items():
                document.rename(p, name)
            for p, words in shorts.items():
                document.set_short(p, words)
            if moved:
                parts.arrange(document, wanted)
            return [n for n in self.staff.selected if n in document.notes]
        if moved:
            self.staff.select([])
        if self.edit(change, quick=False) is not None:
            self.tell(t("声部改好了，不对的话按 Ctrl+Z 撤回"))
        self.staff.canvas.focus_set()

    def _switch_view(self, name):
        self.show_view(next(k for k, v in VIEWS.items() if t(v) == name))

    def show_view(self, view):
        if not self.tracks.winfo_exists():   # 谱子都关掉了：记住就好，打开下一份时用
            self.view = view
            settings.put("view", view)
            return
        Curtain.over(self, lambda: self._show_view(view))

    def _show_view(self, view):
        self._settle()
        self.view = view
        settings.put("view", view)
        self.switch.set(t(VIEWS[view]))
        frames = {"staff": self.staff.frame, "numbers": self.numbers.frame, "tracks": self.tracks}
        if view == "staff":
            self.headers.finish_typing()
        else:
            self.staff.close_entry()
            self.staff.close_marks()
        for name, frame in frames.items():
            if name != view:
                frame.grid_forget()
        frames[view].grid(row=2, column=0, columnspan=1 if view == "staff" else 2, sticky="nsew", padx=3, pady=(0, 12))
        self._place_headers()
        if view == "staff":
            typing = self.focus_widget()
            if not (isinstance(typing, tk.Entry) and str(typing).startswith(str(self.staff.canvas))):        # 正在谱子上写歌词，别把光标抢走
                self.staff.focus()
            self.staff.move_to(self.timeline.position)
        elif view == "numbers":
            self.numbers.canvas.focus_set()
            self.numbers.refresh()
            self.numbers.following = True
            self.numbers.move_to(self.timeline.position, follow=True)
        if hasattr(self, "status") and self.status.winfo_exists():
            self._show_bottom()
            self.tell(self._hint())

    def _place_headers(self):
        """每个声部的声音和音量：在“音轨”界面里是左边一栏，在“五线谱”界面里放在右边，可以收起来。"""
        beside = self.view == "staff" and self.side_open
        if beside and self.side_out:
            self.side.grid_forget()
            if self.side_window is None:
                self._open_side_window()
            self.staff.show_side(True)
            return
        if self._close_side_window():        # 那一栏跟着小窗口关掉了，在主窗口里重新画
            self._make_headers(self.drop, self.side_bar)
        canvas = self.headers.canvas
        canvas.grid_forget()
        if beside:
            self.side.grid(row=2, column=1, sticky="ns", padx=(0, 3), pady=(0, 12))
            canvas.grid(in_=self.side, row=1, column=0, sticky="ns")
        else:
            self.side.grid_forget()
            if self.view == "tracks":
                canvas.grid(in_=self.tracks, row=3, column=0, sticky="ns", padx=(12, 0))
        tk.Misc.lift(canvas)
        self.staff.show_side(self.side_open)

    def toggle_side(self):
        """打开或收起五线谱右边的音量控制。"""
        if not self.score:
            return
        self.headers.finish_typing()
        self.side_open = not self.side_open or self.view != "staff"
        settings.put("side", self.side_open)
        if self.view == "staff":
            Curtain.over(self, self._place_headers)
        else:
            self.show_view("staff")

    def _hint(self):
        if self.view == "staff" and self.rows and not any(row.recipe for row in self.rows):
            return t("点左下角的“开始演唱”，合唱就会唱出来。要改谱子，直接点音符或歌词")
        return (t("点音符改音，双击歌词改歌词；要写新的音，点“写音”") if self.view == "staff" else
                t("点一个音，就从那里开始放；改谱子请回到五线谱，这里会跟着变") if self.view == "numbers" else
                t("点时间轴可以跳转；拖动力度曲线可以调强弱，右键删除一个点"))

    def _show_title(self):
        self.title_label.configure(text=self.work.name + (" *" if self.document.unsaved else ""))
        if self.tabs:
            self.tabs.refresh()
        self.summary.configure(text=t("{count} 个声部，{time}", count=max(len(self.score.lines), len(self.document.parts)), time=clock(self.score.end)) if self.rows else t("还没有写音"))

    def _build_controls(self):
        options = ctk.CTkFrame(self.page, fg_color="transparent")
        options.grid(row=2, sticky="ew", pady=(14, 0))
        self._label(options, t("效果"), color=SOFT).pack(side="left", padx=(0, 8))
        self.quality = self._menu(options, [t(q) for q in QUALITY], self.quality_choice, 240,
                                  lambda i: self._choose_effect("quality_choice", i))
        self.quality.pack(side="left")
        popup.Tip(self.quality, t("声音做得多厚、多细。换了要重新点“开始演唱”"), above=True)
        self._label(options, t("音准"), color=SOFT).pack(side="left", padx=(20, 8))
        self.tuning = self._menu(options, [t(k) for k in TUNING], self.tuning_choice, 110,
                                 lambda i: self._choose_effect("tuning_choice", i))
        self.tuning.pack(side="left")
        popup.Tip(self.tuning, t("“自然”像真人，会稍微偏一点；“更准”更贴着谱上的音"), above=True)
        self.latin = self._menu(options, [t(k) for k in LATIN], self.latin_choice, 110,
                                lambda i: self._choose_effect("latin_choice", i))
        if has_latin(self.score.lines):
            self._label(options, t("字母歌词按"), color=SOFT).pack(side="left", padx=(20, 8))
            self.latin.pack(side="left")
            popup.Tip(self.latin, t("用字母写的歌词是哪种语言，就按哪种语言读"), above=True)

        bottom = ctk.CTkFrame(self.page, fg_color="transparent")
        bottom.grid(row=3, sticky="ew", pady=(14, 0))
        self.go = self._button(bottom, t("开始演唱"), self.start, main=True, width=150)
        self.go.pack(side="left")
        keys = ctk.CTkFrame(bottom, fg_color="transparent")
        keys.pack(side="left", padx=(16, 0))
        scale = ctk.ScalingTracker.get_widget_scaling(keys)
        self.transport = {}
        for kind, command, words in (
                ("first", self.play_from_start, (t("从头播放"), t("快捷键 {press}", press="Home"))), ("back", lambda: self.skip_bar(-1), t("上一小节")),
                ("play", self.toggle, (t("播放或暂停"), t("快捷键 {press}", press=t("空格")))), ("next", lambda: self.skip_bar(1), t("下一小节")),
                ("find", self.find_playhead, (t("回到光标"), t("翻到正在播放的地方"))),
                ("loop", self.toggle_loop, (t("循环"), t("先选中一段：点第一个音，按住 Shift 点最后一个音，再点这里"))),
                ("click", self.toggle_clicks, (t("节拍器"), t("播放时打拍子，导出的音频里没有")))):
            key = self.transport[kind] = NoteKey(keys, kind, command, scale, PAGE, 40)
            popup.Tip(key, words, above=True)
            key.pack(side="left", padx=2)
        self.transport["click"].press(self.clicking)
        self.time = self._label(bottom, "", 13, width=170)
        self.time.pack(side="left", padx=(12, 8))
        self.folder_button = self._button(bottom, t("打开文件夹"), lambda: reveal(self.result), width=110)
        self.save_button = self._button(bottom, t("导出"), self.show_exports, width=110)
        self.save_button.pack(side="right")
        self.sliding = self.slide_wait = None            # 正在拖进度条：拖到了第几秒
        self.slider = ctk.CTkSlider(bottom, from_=0, to=1, height=18, command=self._slide, fg_color=EDGE, progress_color=ACCENT,
                                    button_color=ACCENT, button_hover_color=PRESSED)
        self.slider.pack(side="left", fill="x", expand=True, padx=(0, 16))
        self.slider.bind("<ButtonRelease-1>", lambda e: self._slid())
        middle = ctk.CTkFrame(self.page, fg_color="transparent")
        middle.grid(row=4, sticky="ew", pady=(10, 0))
        self.status = self._label(middle, anchor="w", height=20, size=12, color=SOFT,
                                  text=self._hint())
        self.status.pack(fill="x", pady=(14, 0))
        self.bar = ctk.CTkProgressBar(middle, height=6, progress_color=ACCENT, fg_color=QUIET)
        self.bar.set(0)
        self.strips = options, bottom, middle
        self.handle = self._label(self.page, t("▴ 显示底栏") + ("" if MAC else "  F9"), 12, color=ACCENT, height=20, cursor="hand2")
        self.handle.bind("<Button-1>", lambda e: self.toggle_shown("bottom"))
        plain = self.status.configure

        def said(**kw):
            plain(**kw)
            if kw.get("text"):
                self._flash()
        self.status.configure = said
        self._show_time()
        self._busy(self.working)
        self._show_bottom()

    def toggle_shown(self, what):
        """显示或藏起底栏的一部分：bottom 是整个底栏，effects 是效果那一行，words 是最底下的说明。"""
        if not self.score:
            return
        if what != "bottom" and not self.shown["bottom"]:        # 底栏藏着，点它就是想看见
            self.shown[what] = False
            self.toggle_shown("bottom")
        self.shown[what] = not self.shown[what]
        settings.put(f"show_{what}", self.shown[what])
        Curtain.over(self, self._show_bottom)

    def _show_bottom(self):
        """按选好的样子摆底栏。正在演唱时，进度总要看得见。"""
        on = self.shown["bottom"]
        rows = 1 if on else 3 if self.working else 4        # 藏起来：谱子一下盖到底栏上面，底栏再在下面悄悄拿走，不会留下旧的画面
        if rows > 1 and any(strip.winfo_manager() == "grid" for strip in self.strips[:2]):
            if self.view == "staff":
                self.staff.ready()
            self.drop.grid(rowspan=rows)
            tk.Misc.lift(self.drop)
            self.handle.grid(row=5, sticky="e", padx=0, pady=(4, 0))
            self.update_idletasks()
        for row, (strip, show) in enumerate(zip(self.strips, (on and self.shown["effects"], on, on and self.shown["words"] or self.working)), 2):
            if show:
                strip.place_forget()
                strip.grid(row=row, sticky="ew", pady=(0 if row == 4 else 14, 0))
            else:
                strip.grid_forget()
        self.drop.grid(rowspan=rows)
        self.staff.show_bottom(on)
        self.handle.configure(text=(t("▾ 收起底栏") if on else t("▴ 显示底栏")) + ("" if MAC else "  F9"))
        if on and self.strips[2].winfo_manager():        # 放在说明那一行的右边，不另外占地方
            self.handle.grid(row=4, sticky="ne", padx=0, pady=(14, 0))
            self.handle.lift()
        else:
            self.handle.grid(row=5, sticky="e", padx=0, pady=(4, 0))

    def under_bottom(self):
        """藏起底栏能多出来多高；已经藏着就是 0。"""
        return sum(strip.winfo_height() + 14 for strip in self.strips[:2] if strip.winfo_manager()) if self.shown["bottom"] and self.score else 0

    def _flash(self):
        """说明那一行藏着的时候，有话要说就在下面露出来几秒。"""
        strip = self.strips[2]
        if strip.winfo_manager() == "grid":
            return
        under = sum(w.winfo_reqheight() + 14 for w in self.strips[:2] if w.winfo_manager()) or 24
        strip.place(x=14, y=-under - 14, rely=1, anchor="sw")
        strip.lift()
        if self.flashing:
            self.after_cancel(self.flashing)

        def over():
            self.flashing = None
            if strip.winfo_exists() and strip.winfo_manager() == "place":
                strip.place_forget()
        self.flashing = self.after(5000, over)

    def _scroll_rows(self, *args):
        """左右两块画布一起上下滚动。"""
        self.headers.canvas.yview(*args)
        self.timeline.body.yview(*args)

    def _mix_changed(self):
        """静音或独奏变了。"""
        self._show_mix()
        self._remember()

    def _show_mix(self):
        teams.share(self.rows, self.score)
        for row in self.rows:
            row.hushed = any(x.solo for x in self.rows) and not row.solo
            row.apply()
            self.headers.refresh(row)
            self.timeline.refresh(row)

    def zoom(self, factor):
        if self.score and self.view == "staff":
            self.staff.set_zoom(1.15 if factor > 1 else 1 / 1.15)
        elif self.score and self.view == "numbers":
            self.numbers.set_zoom(1.15 if factor > 1 else 1 / 1.15)
        elif self.score:
            self.timeline.set_zoom(self.timeline.zoom * factor)

    # ---------- 撤回 ----------
    def _state(self):
        """可以撤回的一切：谱子是第几版，每个声部的设置。"""
        return self.document.version, dict(zip(keys(self.rows), (row.state for row in self.rows)))

    def _remember(self):
        """改完一步就记下来。"""
        self.history.add(self._state())
        self.document.forget({version for version, _ in self.history.states})
        self._show_history()
        self._keep_settings()

    def _keep_settings(self):
        """停手一会儿再写文件：连着改很多音时，不要每个音都写一次。"""
        if self.keep_wait:
            self.after_cancel(self.keep_wait)
        self._crowds()
        self.keep_wait = self.after(800, self._write_settings)

    def _write_settings(self):
        if self.keep_wait:
            self.after_cancel(self.keep_wait)
            self.keep_wait = None
        if self.score and not self.work.new:
            session.save(self.path, self.rows, **self.work.choices)

    def use_spacing(self, new):
        """换了间距或者歌词大小：谱子重新排。"""
        self.spacing = new
        spacing.save(new)
        if self.score:
            self.staff.close_entry()
            self.staff.engrave_soon()

    @property
    def latin_way(self):
        """字母歌词按什么读：english、pinyin、latin、german 或 italian。"""
        return list(LATIN.values())[self.latin_choice]

    def toggle_midi(self):
        """用 MIDI 键盘写音，开或者关。"""
        on = not self.midi_keys.system
        if not on:
            self.midi_keys.stop()
            self.tell(t("不再听 MIDI 键盘"))
        else:
            self.start_midi()
        settings.put("midi_keys", on)

    def start_midi(self):
        keys = self.midi_keys
        try:
            names = keys.start()
        except (OSError, AttributeError):    # 系统里没有 MIDI
            keys.stop()
            self.tell(t("这台电脑上用不了 MIDI 键盘"))
            return
        if names:
            self.tell(t("接上了 {names}：选中一个休止符，弹哪个键就写哪个音，几个键一起按就是和弦", names=", ".join(names)))
        elif keys.busy:
            self.tell(t("{names} 正被别的软件用着，关掉那个软件再试", names=", ".join(keys.busy)))
        else:
            self.tell(t("没有找到 MIDI 键盘。插上以后会自动接上"))

    def _hear_keys(self):
        """弹了 MIDI 键盘：选中了音就写上去，没有就只响一下。"""
        keys, had = self.midi_keys, self.midi_keys.names
        if not keys.system:
            return
        if keys.look() != had:
            self.tell(t("接上了 {names}：选中一个休止符，弹哪个键就写哪个音，几个键一起按就是和弦", names=", ".join(keys.names)) if keys.names else t("MIDI 键盘断开了"))
        for midi, together in keys.pressed():
            if self.score and self.view == "staff" and not self.blocked and in_front():      # 在别的软件里弹琴，不管
                self.staff.play_key(midi, together)

    def toggle_hints(self):
        """歌词下面写不写拼音和音标。"""
        self.hinting = not self.hinting
        settings.put("hints", self.hinting)
        self.staff.close_entry()
        self.staff.engrave_soon()
        self.tell(t("歌词下面写上了拼音和音标，软件就是照着它唱的") if self.hinting else t("不再写拼音和音标"))

    def toggle_guess(self):
        """没写歌词的音要不要猜。换了以后重新读旋律，谱子本身不变。"""
        self.staff.close_entry()
        self._settle()
        guess.on = not guess.on
        settings.put("guess", guess.on)
        try:
            self._take_score(self.document.score())
        except ScoreError as e:
            self.tell(t(str(e)))
            return
        count = len(self.staff.guesses())
        self.tell((t("猜了 {count} 个音的歌词，斜着的小字就是。谱子本身没有改", count=count) if count else t("没有猜的歌词：每个要唱的音都写着歌词"))
                  if guess.on else t("不猜了：没有歌词的音，接着唱前一个字"))

    def toggle_names(self):
        """音符下面写不写唱名。"""
        self.naming = not self.naming
        settings.put("solfege", self.naming)
        self.staff.close_entry()
        self.staff.engrave_soon()
        self.tell(t("音符下面写上了唱名：大调的主音是 do，小调的主音是 la") if self.naming else t("不再写唱名"))

    def toggle_courtesy(self):
        """要不要用括号提醒上一小节变过的音。"""
        self.courtesy = not self.courtesy
        settings.put("courtesy", self.courtesy)
        self.staff.close_entry()
        self.staff.engrave_soon()
        self.tell(t("上一小节升过或降过的音，这一小节还原时，会用括号写上提醒") if self.courtesy else t("不再写提醒升降号"))

    def choose_parts(self):
        """五线谱上只看几个声部。"""
        gone = showing.ask(self)
        if gone is not None and gone != showing.unseen(self):
            self.staff.show_parts(gone)

    def toggle_empty(self):
        """一行谱里整条都空着的谱表，收起来还是画出来。"""
        hide = not showing.condensed(self)
        self.work.hide_choice = 2 if hide else 1
        self._keep_settings()
        self.staff.close_entry()
        self.staff.engrave_soon()
        self.tell(t("每一行里整条都空着的谱表收起来了，第一行还会列出各个声部。要往空的谱表里写音，再点一次“视图 → 收起空着的谱表”") if hide else t("所有谱表都画出来了"))

    def hide_part(self, p):
        """把第 p 个声部从五线谱上收起来。"""
        self.staff.show_parts(showing.unseen(self) | {p})

    def toggle_alone(self):
        """排练时只看自己的声部和钢琴。"""
        if not self.work.mine:
            self.tell(t("先在上面选“我是”哪个声部"))
        else:
            self.staff.show_parts(set() if showing.unseen(self) else showing.alone(self))

    def choose_fonts(self):
        """给谱子上的中文和英文选字体。"""
        chosen = fonts.ask_fonts(self, self.fonts)
        if chosen and chosen != self.fonts:
            self.fonts = chosen
            fonts.save(*chosen)
            self.staff.engrave_soon()
            self.tell(t("正在换字体……"))
        self.staff.focus()

    def _choose_effect(self, name, i):
        setattr(self, name, i)
        self._keep_settings()
        if name == "latin_choice" and self.hinting:
            self.staff.engrave_soon()

    def _show_history(self):
        for button, can in ((self.undo_button, self.history.can_undo), (self.redo_button, self.history.can_redo)):
            button.configure(state="normal" if can and not self.blocked else "disabled")

    def undo(self, step):
        if not self.score or self.blocked or self.timeline.held or self.headers.held or self.staff.drag:
            return
        self.staff.close_entry()
        found = self.history.move(step)
        if found is None:
            return
        version, states = found
        before = self.document.version
        if version != before:
            self.document.go_to(version)
            self.staff.changed(self._bars_since(before), old=self.document.kept[before])
            self.document.chosen[before] = self.staff.selected
            self.staff.select(self.document.chosen.get(version, self.staff.selected))        # 选回当时选着的音，可以接着用键盘改
            if states == self._state()[1]:   # 只是谱子变了：先画，停手再读旋律
                self._settle_soon()
            else:
                if self.settle_wait:
                    self.after_cancel(self.settle_wait)
                    self.settle_wait = None
                self._take_score(self.document.score())
        for name, row in zip(keys(self.rows), self.rows):
            before, state = row.state, states.get(name)
            if state is None or state == before:
                continue
            row.state = state
            if self.piano_box and self.piano_box.winfo_exists():
                self.piano_box.refresh()
            if state[0] != before[0]:        # 换回原来的声音
                row.swap_track()
                self._sketch()
                self._refresh_mixer()
            if state[1:6] != before[1:6]:    # 恢复原来的力度、踏板或真人感
                self._replay(row)
        self._show_mix()
        self._show_history()
        self._keep_settings()

    def _show_notice(self):
        """谱子有什么要注意的：平时只在标题下面写一行简短的，点开才看全部，不占谱子的地方。"""
        texts, short = list(map(str, self.score.warnings)), []
        if self.lost:
            texts.append(t("谱子的强弱记号改过了，这些声部用回谱子上的力度：{names}", names=", ".join(self.lost)))
        if texts:
            short.append(t("{count} 条提醒", count=len(texts)))
        if self.unknown:
            texts.append(t("这些歌词不认识，读音是猜的：{words}。唱错了就在歌词后面写上读音，例如 read=red、地=de", words=", ".join(self.unknown[:20]) + ("……" if len(self.unknown) > 20 else "")))
            short.append(t("{count} 个词的读音是猜的", count=len(self.unknown)))
        count = len(guess.of_score(self.score))
        if count:
            texts.append(t("有 {count} 个音没写歌词，唱的是猜的：接着唱 doo，或者借同样节奏的声部的词，在谱子上是斜着的小字。写上歌词就用你写的；全部不要，点“歌词 → 自动猜空着的歌词”", count=count))
            short.append(t("{count} 个音的歌词是猜的", count=count))
        same, near = teams.together(self.rows)
        if same or near:
            texts.append((t("同一批人，分开时平分：{names}。", names=same) if same else "") + (t("只印一行时一起唱：{names}。", names=near) if near else "")
                         + t("不对的话，在“工具 → 人数怎么分”里改"))
            short.append(t("有声部分开又合起来"))
        self.notice = texts
        self.hint.configure(text="▸  " + " · ".join(short) if short else "")
        high = check.too_high(self.document)
        words = check.high_words(self.document, high) + t("点这里改成低八度") if high else ""
        if words != self.octave.cget("text"):
            self.octave.configure(text=words)
            self.octave.pack(anchor="w") if words else self.octave.pack_forget()
        if high:
            self.notes.grid(row=1, columnspan=2, sticky="w", padx=20, pady=(0, 4))
        else:
            self.notes.grid_forget()

    def _fold_notice(self):
        """展开或收起提示。它浮在谱子上面，不把下面的东西往下推：几十个按钮一起挪，慢一点的电脑上看得见它们一个一个重画。"""
        if self.popup and self.popup.owner is self.hint:
            popup.close(self)
            return
        popup.close(self)
        card = popup.Popup(self, self.hint)
        for words in self.notice:
            card.say(words, 620)
        turn = lambda sign: self.hint.winfo_exists() and self.hint.configure(text=sign + self.hint.cget("text")[1:])
        card.on_close = lambda: turn("▸")
        turn("▾")
        card.show(self.hint.winfo_rootx(), self.hint.winfo_rooty() + self.hint.winfo_height() + 4)

    def choose_look(self, look):
        """浅色、深色，或者跟着系统。"""
        self.look = look
        settings.put("look", look)
        set_look(self, look)

    def _switch_language(self, name):
        """换语言：重新画一遍界面，保留已经打开的谱子和做过的选择。"""
        chosen = {v: k for k, v in i18n.LANGUAGES.items()}[name]
        if chosen == i18n.current:
            return
        if self.score:
            self.staff.close_entry()
            self.headers.finish_typing()
            self._settle()                   # 刚改的先读好，画到一半时控件还没有齐
        i18n.use(chosen)
        i18n.save()
        for work in self.works:              # 别的谱子也要重新画一遍界面
            if work.widgets:
                work.widgets["page"].destroy()
                work.widgets = None
        if self.tabs:
            self.tabs.refresh(True)
        self.page.destroy()
        self._build()

    # ---------- 拖拽 ----------
    def _highlight(self, on):
        self.drop.configure(border_color=ACCENT if on else EDGE)
        self.status.configure(text=t("松开鼠标就打开") if on and not self.score else t("松开鼠标就打开，现在的谱子不会关掉") if on else
                              self._hint() if self.score and not self.working else "")

    def _dropped(self, event):
        self._highlight(False)
        paths = [Path(p) for p in self.tk.splitlist(event.data)]
        scores = [p for p in paths if p.suffix.lower() in (*SCORES, *MIDIS, *OTHERS, ".pdf")]
        if paths:
            if not scores:
                self.status.configure(text=t("这个打不开。请拖入 .choir、.mscz 或 MusicXML；用别的软件写的谱子，请先在那里导出成 MusicXML。"))
            if scores:
                self.after_idle(self.open_files, scores)     # 先让拖拽结束，不然资源管理器会等着
        return event.action

    # ---------- 操作 ----------
    def choose_score(self):
        self.open_files(filedialog.askopenfilenames(title=t("选择文件"), filetypes=[
            (t("乐谱"), " ".join("*" + s for s in (*SCORES, *MIDIS, *([".pdf"] if link.converter() else [])))),
            ("MIDI", " ".join("*" + s for s in MIDIS)), (t("别的软件的谱子（要装有 MuseScore）"), " ".join("*" + s for s in OTHERS)), (t("所有文件"), "*.*")]))

    # ---------- 同时打开几份 ----------
    def open_page(self):
        """打开谱子的页面：把文件拖进来，或者点“选择文件”、点最近打开过的。现在的谱子留在它自己的标签里。"""
        empty = next((work for work in self.works if not work.score), None)
        if empty is self.work:
            self.choose_score()
        elif self._may_switch():
            self.switch_to(empty or self._new_work())

    def _new_work(self):
        self.works.append(Work())
        return self.works[-1]

    def open_files(self, paths):
        """打开这几份谱子，每份一个标签。已经开着的就换过去。PDF 交给转谱软件。"""
        paths = [Path(path) for path in paths]
        for path in paths:
            if path.suffix.lower() == ".pdf":
                self.status.configure(text=t("已经交给 PDF 转谱软件。转好以后，在它的窗口里点一下就能用本软件打开") if link.convert(path) else
                                      t("PDF 不能直接打开。请先把它转成 MusicXML，再拖进来"))
        self.waiting += [(path, None) for path in paths if path.suffix.lower() != ".pdf"]
        self._open_next()

    def _open_next(self):
        while self.waiting and not self.loading:
            path, lost = self.waiting.pop(0)
            opened = next((work for work in self.works if work.path and not work.new and same_file(work.path, path)), None)
            if opened and not lost:
                self.switch_to(opened)
            else:
                self.load_score(path, lost)

    def _may_switch(self):
        """现在能不能去看别的谱子。正在演唱没关系，它会在后台接着唱。"""
        if self.working and not self.work.singing or self.score and self.staff.printing[1]:
            self.status.configure(text=t("正在忙，等一下再换"))
            return False
        return True

    def switch_to(self, work):
        """换到另一份谱子。"""
        if work is self.work or work not in self.works or not self._may_switch():
            return
        self._park()
        self._show_work(work)

    def _show_work(self, work):
        """把一份谱子摆出来。看过的，界面还留着，马上就能换上。"""
        self.work = work
        if not (self.player.playing or self.player.starting):
            self._take_air()
        kept, work.widgets = work.widgets, None
        if kept:
            self.__dict__.update(kept)
            self._place_tabs()
            self.page.pack(fill="both", expand=True, padx=20, pady=(10, 16))
        else:
            self._build()
        self._resume()
        self._show_playing(self.player.playing)
        (self.staff.canvas if self.score and self.view == "staff" else self).focus_set()     # 键盘不能还留在上一份谱子上

    def _take_air(self):
        """以后放的是正在看的这一份。别的正在放就停下来。"""
        if self.on_air is self.work and self.player.mixer is self.mixer:
            return
        self.player.pause()
        self.player.set_loop()
        self.on_air.position = self.player.seconds           # 回到那一份时，光标在停下来的地方
        self.on_air, self.player.mixer = self.work, self.mixer
        if self.score:
            self.player.seek(self.timeline.position)
            if self.looping:
                self._set_loop()

    @property
    def sounding(self):
        """正在放的就是正在看的这一份。"""
        return self.player.playing and self.on_air is self.work

    @property
    def blocked(self):
        """正忙着，也不能播放。演唱的时候可以播放：没唱好的地方先放简单音色。"""
        return self.working and not self.work.singing

    @property
    def silent(self):
        """忙得连播放也不行，例如正在重新读谱。演唱和导出的时候都可以播放。"""
        return self.blocked and not self.work.exporting

    def next_work(self, step=1):
        if len(self.works) > 1:
            self.switch_to(self.works[(self.works.index(self.work) + step) % len(self.works)])

    def _park(self):
        """离开现在这一份：改动都读好、记好。正在播放的话接着放。"""
        popup.close(self)
        if self.rehearsal and self.rehearsal.winfo_exists():
            self.rehearsal.destroy()
        if self.checking:                    # 里面说的是这一份谱子
            self.checking.destroy()
            self.checking = None
        if not self.score:
            self.page.destroy()
            if len(self.works) > 1:          # 没用上的空白页不留着
                self.works.remove(self.work)
            return
        self.staff.close_entry()
        self.headers.finish_typing()
        if not self.blocked:
            self._settle()
            self._back_up()
        self._stop_live()
        self._write_settings()
        self.work.position, self.work.zoom, self.work.view = self.timeline.position, self.timeline.zoom, self.staff.park()
        if self.side_window:                 # 单独放的音量控制跟着关掉，回来时重新画
            self._close_side_window()
            self.page.destroy()
        else:
            self.page.pack_forget()
            self.work.widgets = {name: self.__dict__[name] for name in WIDGETS if name in self.__dict__}

    def _resume(self):
        """回到一份打开过的谱子：接着上次的样子。"""
        if not self.score:
            return
        work, news = self.work, self.work.news
        work.news = None
        self.show_view(self.view)
        self.staff.unpark(work.view)
        self._show_mix()
        self.timeline.set_zoom(work.zoom)
        if self.on_air is work:              # 离开以后它可能一直在放
            for view in (self.timeline, self.staff):
                view.move_to(min(self.player.seconds, self.score.end))
        else:
            self._seek(min(work.position, self.score.end), show=False)
        if self.looping:
            self.transport["loop"].press(True)
            if self.on_air is work and not self.player.playing:
                self._set_loop()
        if work.singing:
            self._working_look()
            self._show_progress()
        else:
            self.bar.place_forget()
            self._busy(False)
            for row in self.rows:
                row.fit(self._patch_soon)
                self.timeline.paint(row)
            self._show_notice()
            self._refresh_mixer()
            self._sketch()
            self._sing_soon()
        if self.tabs:
            self.tabs.refresh()
        if news:
            self.status.configure(text=news)

    def unsaved(self, work):
        """有没有要保存的改动。只动了音量这类设置不算：每份谱子的设置本来就会自动记住。"""
        return bool(work.document) and (work.document.unsaved or
                                        work.path.suffix.lower() == PROJECT and self._settings(work) != work.saved_state)

    def close_work(self, work=None):
        """关掉一份谱子。没保存会先问。最后一份关掉以后，回到打开谱子的页面。"""
        work = work or self.work
        if work not in self.works or work is self.work and not work.score and len(self.works) == 1:
            return
        if work is not self.work and work.score:
            self.switch_to(work)
        if work is not self.work and work.score or work is self.work and not self._may_switch():
            return
        if work.singing and not messagebox.askyesno(t("合唱谱演唱"), t("这份谱子正在演唱，关掉就会停下来。要关掉吗？")):
            return
        if work.score:
            self.staff.close_entry()
            if not self._may_leave():
                return
            self._park()
            if self.on_air is work:
                self.player.pause()
            work.backup.drop()
            if work.widgets:
                work.widgets["page"].destroy()
        elif work is self.work:
            self.page.destroy()
        work.stop.set()
        for errands in self.sketches, self.patches, self.plays:
            errands.forget(work.rows)
        i = self.works.index(work)
        self.works.remove(work)
        if work is self.work:
            self._show_work(self.works[min(i, len(self.works) - 1)] if self.works else self._new_work())
        else:
            self._place_tabs()
        gc.collect()                         # 唱好的声音很占内存

    # ---------- 自动备份 ----------
    def _keep_backup(self):
        self.speed.save()
        self._back_up()
        self.after(BACKUP * 1000, self._keep_backup)

    def _back_up(self, then=None):
        """改过还没保存，就在后台备份一份；存好以后做 then。"""
        if not self.score or self.blocked or not self._changed():
            return
        given = json.loads(self._settings())
        look = self.document.version, json.dumps(given)
        if look != self.backed:
            self.backed, keep, path, score = look, self.backup, self.path, self.document.xml
            threading.Thread(target=lambda: keep.write(path, score.text(), given) and then and then(), daemon=True).start()

    def _drop_backup(self):
        self.backup.drop()
        self.backup, self.backed = backup.Backup(), None

    def offer_backup(self):
        """上次没保存就关掉了：问要不要找回来。"""
        found = backup.lost()
        if not found or self.score or self.working:
            return
        if len(found) > 1:
            names = "\n".join(f"{original.name}（{time.strftime('%m-%d %H:%M', time.localtime(at))}）" for _, original, at in found[:12])
            if messagebox.askyesno(t("合唱谱演唱"), t("上次软件关掉时，这几份谱子有改动没保存：\n\n{names}\n\n要全部找回来吗？选“否”会删掉这些备份。", names=names)):
                self.waiting += [(original, file) for file, original, _ in reversed(found)]
                self._open_next()
            else:
                for file, *_ in found:
                    backup.remove(file)
            return
        file, original, at = found[0]
        when = time.strftime("%m-%d %H:%M", time.localtime(at))
        if messagebox.askyesno(t("合唱谱演唱"), t("上次软件关掉时，“{name}”有改动没保存。\n要找回来吗？（备份时间 {when}）\n\n选“否”会删掉这份备份。",
                                               name=original.name, when=when)):
            self.waiting.append((original, file))
            self._open_next()
        else:
            backup.remove(file)

    def new_score(self):
        """新建一份空白谱子，从头写。"""
        if self.loading or not self._may_switch():
            return
        found = blank.ask(self)
        if found:
            title, root = found
            beside = next(iter(session.recent(1)), None)
            folder = beside.parent if beside else Path.home() / "Documents"
            path = (folder if folder.is_dir() else Path.home()) / (blank.file_name(title) + ".musicxml")
            document = Document(root)
            self._open(path, document, document.score(), None, dict(parts={}), new=True)
            self.show_view("staff")
            self.staff.select([next(iter(document.notes))])          # 选中开头的休止符，马上就能写
            self.staff.focus()
            self.tell(t("新谱子建好了。选好长短，按 A 到 G 就能写音；写完按 Ctrl+S 保存"))

    def choose_teams(self):
        """哪些行是同一批人在唱。"""
        self._settle()
        chosen = teams.ask(self, self.rows)
        if chosen and chosen != tuple({teams.own(row.line): getattr(row, level) for row in self.rows if not row.line.piano} for level in ("team", "section")):
            before = {row.team: teams.mates(row, self.rows) for row in self.rows if not row.line.piano}
            for row in self.rows:
                if not row.line.piano:
                    row.team, row.section = (x[teams.own(row.line)] for x in chosen)
            counts = teams.people(self.rows, self.score)
            for row in self.rows:            # 没有变的那几批，人数留着用户定的
                if teams.mates(row, self.rows) not in before.values():
                    row.people = counts.get(row.team, row.people)
            self._show_mix()
            self._remember()
        self.staff.focus()

    def extract(self):
        """挑几个声部，单独做成一份新谱子。"""
        if self.loading or not self.score or not self._may_switch():
            return
        self.staff.close_entry()
        picked = extract.ask(self, self.document.root)
        if picked:
            called, document = extract.names(self.document.root), extract.take(self.document.root, picked)
            name = safe_name(self.path.stem + "_" + "_".join(called[i] for i in picked)[:60])
            self._open(self.path.with_name(name + ".musicxml"), document, document.score(), None, dict(parts={}), new=True)
            self.show_view("staff")
            self.tell(t("新谱子做好了。按 Ctrl+P 导出 PDF，按 Ctrl+S 保存"))

    def reload(self):
        """谱子在别处改过了，重新读一遍。"""
        if not self.score or self.working or self.work.new:
            return
        self._settle()
        if self._may_leave():
            self._write_settings()
            self._busy(True)
            if self.on_air is self.work:
                self.player.pause()
            self.load_score(self.path, again=self.work)

    def load_score(self, path, lost=None, again=None):
        """在后台读一份谱子，读好了交给 _open。lost 是它的备份文件：内容从备份里读。again 是重新读哪一份。"""
        path, self.loading = Path(path), True
        self.reading = path.name
        self.status.configure(text=t("正在读谱……"))
        stamp = modified(path)               # 先记时间再读：读的时候又改了，也能发现

        def work():
            saved = None
            if lost or path.suffix.lower() == PROJECT:
                try:
                    text, saved = session.open_project(lost or path)
                    root = ET.fromstring(text)
                except (ValueError, ET.ParseError) as e:
                    raise ScoreError(Text("这个工程文件打不开，可能已经损坏。")) from e
            else:
                root = load_tree(path)
            try:
                document = Document(root)
                score = document.score()
            except (ValueError, LookupError, TypeError, AttributeError, ArithmeticError) as e:       # 缺了音高、数字写成了别的……
                about.remember(*sys.exc_info())
                raise ScoreError(Text("这份谱子里有写错的内容，读不了。请用 MuseScore 打开它，重新导出成 MusicXML 再试。\n（{reason}）",
                                      reason=f"{type(e).__name__}: {e}")) from e
            if has_latin(score.lines):       # 等一下要猜是哪种语言：词典现在就在后台读好
                english_words()
            return "score", (path, document, score, stamp, saved, lost, again)
        self._work(work, "not read")

    def _not_read(self, again, reason):
        """有一份谱子没打开。"""
        self.loading = False
        if again and again is self.work:
            self._busy(False)
        self.status.configure(text=t("“{name}”没有打开", name=self.reading))
        messagebox.showerror(t("合唱谱演唱"), f"{self.reading}\n\n{reason}")
        self._open_next()

    def _watch(self):
        """谱子在 MuseScore 里改过并保存了，就给出“重新读谱”。"""
        if self.score and not self.working and not self.changed and not self.work.new:
            now = modified(self.path)
            if now and now != self.stamp:
                self.changed = True
                self._show_reload()
        # 几分钟没用声库就放开，它们很占内存
        if self.banks and not self.working and not (self.live and self.live.running) and time.monotonic() - self.bank_used > 600:
            self.banks.clear()
        if self.linked and (asked := link.take()):           # 别的软件请我打开的
            self.deiconify()
            self.lift()
            self.focus_force()
            self.open_files(asked)
        self.after(1500 if not self.linked else 500, self._watch)

    def _show_reload(self):
        if self.changed:
            self.reload_button.pack(side="right", padx=(0, 8), after=self.open_button)
            self.status.configure(text=t("谱子文件改过了。点“重新读谱”，设置会保留，只重唱改过的句子"))

    def _open(self, path, document, score, stamp, saved=None, lost=None, again=None, new=False):
        """换上读好的谱子，放回上次的设置。重新读同一份谱子时，没变的句子不用重唱。new 是刚新建的，还没有文件。"""
        self.loading = False
        fresh = not self.score or again
        if not fresh:                        # 读好的时候正忙着：等一下再换过去
            if self.working and not self.work.singing or self.staff.printing[1]:
                self.loading = True
                self.after(200, self._open, path, document, score, stamp, saved, lost)
                return
            self._park()
            self.work = self._new_work()
        self._drop_backup()
        old, place, zoom = (self.rows, self.timeline.position, self.timeline.zoom) if again else ([], 0, 1)
        self._stop_live()
        self.path, self.document, self.stamp, self.changed = path, document, stamp, False
        self.work.new = new
        self.working, self.unknown = False, []
        if not again:
            self.result = self.export_choice = None
        self._use_rows(score, {})
        choices, self.lost = session.restore(path, self.rows, self.score, saved)
        self.work.hide_choice = choices["hide"] if choices.get("hide") in (1, 2) else 0
        for name, table in (("quality", QUALITY), ("latin", LATIN), ("tuning", TUNING)):
            if isinstance(choices.get(name), int) and 0 <= choices[name] < len(table):
                setattr(self, name + "_choice", choices[name])
            elif name == "latin" and not again:
                self.latin_choice = list(LATIN.values()).index(guess_reading(score.lines))
        before = dict(zip(session.names(old), old))
        for name, row in zip(session.names(self.rows), self.rows):
            if name in before:
                row.base = before[name].base
                row.fit()
        self.history, self.saved_state = History(self._state()), self._settings()
        if lost:                             # 找回来的还没保存过；新的备份存好了才删旧的
            document.saved = None
            self._back_up(lambda: backup.remove(lost))
        if fresh:
            self.page.destroy()
        self._build()
        if not (self.player.playing or self.player.starting):
            self._take_air()
        self._show_playing(self.player.playing)
        self._show_mix()
        self.timeline.set_zoom(zoom)
        self._seek(min(place, score.end))
        self._keep_settings()
        self._sketch()
        self._sing_soon()
        self._open_next()

    def _use_rows(self, score, old):
        """给新读出来的谱子安排每一行；old 里同一条线的行接着用，设置都还在。"""
        singers = [line for line in score.lines if not line.piano]
        rows = []
        team, section = teams.guess(score)
        for line, pan, seat in zip(score.lines, positions(score.lines), seats(score.lines, section)):
            row = Row(line, PIANO if line.piano else PARTS[singers.index(line) % len(PARTS)])
            rows.append(row)
            row.pan, row.seat = pan, seat
            if not line.piano:
                row.team, row.section = (teams.own(line) if old else x[teams.own(line)] for x in (team, section))
        counts = teams.people(rows, score)
        for row in rows:
            row.people = counts.get(row.team, teams.PEOPLE)
        for i, name in enumerate(keys(rows)):
            if name in old:
                old[name].take_line(rows[i].line)
                old[name].color, old[name].pan, old[name].seat = rows[i].color, rows[i].pan, rows[i].seat
                rows[i] = old[name]
        self._split_rows(rows, old)
        self.score, self.rows = score, rows
        rehearse.refresh(self)

    def _split_rows(self, rows, old):
        """一个声部多了或少了一条线（比如写了和弦）：新的行沿用原来的声音和设置，唱过的不用从头再唱。"""
        known, came = {row.line.key for row in old.values() if row in rows}, {}
        for i, row in enumerate(rows):
            if row not in old.values() and row.line.part:
                came.setdefault(row.line.part, []).append(i)
        for part, places in came.items():
            gone = [row for row in old.values() if row.line.part == part and row.line.key not in known]
            if not gone:
                continue
            people, team, section = gone[0].people, gone[0].team, gone[0].section
            for n, i in enumerate(places):
                fresh, first = rows[i], gone[min(n, len(gone) - 1)]
                if n < len(gone):            # 原来的行接着用
                    rows[i] = first
                    first.take_line(fresh.line)
                    first.color, first.pan, first.seat = fresh.color, fresh.pan, fresh.seat
                else:
                    fresh.follow(first)
            for i in places:
                rows[i].people, rows[i].team, rows[i].section = people, team, section

    # ---------- 改谱子 ----------
    def edit(self, action, quick=True):
        """在五线谱上改了一步。返回改完以后选中的音；改不了就说明原因，返回 None。

        quick：不是换调号、拍号这样的大改动。这时谱子先画出来，停手一下再重新读旋律，连着改才跟得上。
        """
        if self.blocked:
            self.tell(t("正在忙，等一下或者先点“停止”再改"))
            return None
        if not quick:
            self._settle()
        before, began = self.document.version, time.time()
        try:
            chosen = self.document.change(action, self.document)
        except EditError as e:
            self.document.go_to(before)
            self.tell(t(str(e)))
            return None
        if self.document.version == before:
            return chosen
        self.document.chosen[before], self.work.eager = self.staff.selected, True
        changed = self._bars_since(before)
        self.staff.changed(changed, began, self.document.kept[before])   # 排版在别的进程里，和下面的读谱同时进行
        try:
            score = None if quick else self.document.score()
        except ScoreError as e:
            now = self.document.xml
            self.document.go_to(before)
            self.staff.changed(changed, old=now)
            self.tell(t(str(e)))
            return None
        if quick:
            self._settle_soon()
        else:
            self._take_score(score)
        self._remember()
        return chosen

    def _bars_since(self, version):
        """和 version 那一版比，哪些小节变了；小节数也变了就是 None。"""
        return self.document.kept[self.document.version].differs(self.document.kept[version])

    def _settle_soon(self):
        self._stop_live()
        if self.settle_wait:
            self.after_cancel(self.settle_wait)
        self.settle_wait = self.after(500, self._settle_quietly)

    def _settle_quietly(self):
        """谱子还没画出来就再等等。旋律在后台读，画面不会停。"""
        if self.staff.heights:
            self.settle_wait = self.after(60, self._settle_quietly)
            return
        document, version, xml = self.document, self.document.version, self.document.xml

        def work():
            try:
                self.messages.put(("read", (version, document.score(xml))))
            except ScoreError:
                self.messages.put(("read", (version, None)))
        threading.Thread(target=work, daemon=True).start()
        self.settle_wait = self.after(5000, self._settle)        # 平常早就读好了，用不到

    def _take_read(self, version, score):
        """后台读好了旋律。这段时间又改过，或者已经等不及先读了，就不要它。"""
        if self.settle_wait and self.document and version == self.document.version:
            self._settle(score)

    def _settle(self, score=None):
        """改过以后还没读出来的旋律，现在读。score 是已经在后台读好的。"""
        if self.settle_wait:
            self.after_cancel(self.settle_wait)
            self.settle_wait = None
            try:
                self._take_score(score or self.document.score())
                self.history.states[self.history.at] = self._state()         # 强弱记号改了，手动调过的力度曲线可能用不上了
            except ScoreError as e:          # 比如把最后一个音也删了：先唱原来的，写上新的音就好了
                self.tell(t(str(e)))

    def _take_score(self, score):
        """谱子改过了：换上新的旋律，声音先用改之前的，改过的地方换成简单音色。"""
        drawn_words = self.staff.hints(), self.staff.guesses()
        shape, place, zoom = [(row, row.line.name) for row in self.rows], self.timeline.position, self.timeline.zoom
        drawn = [row for row in self.rows if row.edited]
        self._use_rows(score, dict(zip(keys(self.rows), self.rows)))
        teams.share(self.rows, score)        # 多写了一行或者空出一行，人数跟着重新分
        lost = [row.line.name for row in drawn if row in self.rows and not row.edited]
        if lost:
            self.tell(t("谱子的强弱记号改过了，这些声部用回谱子上的力度：{names}", names=", ".join(lost)))
        if len(shape) == len(self.rows) and all(a is row and name == row.line.name for (a, name), row in zip(shape, self.rows)):
            self.timeline.score = score
            if self.view == "tracks":
                self.timeline.redraw()
        else:                                # 多了、少了或者换了一行
            self._build_tracks()
            self.timeline.set_zoom(zoom)
            self.show_view(self.view)
        for row in self.rows:
            row.fit(self._patch_soon)
            self.headers.refresh(row)
        self._refresh_mixer()
        self.timeline.move_to(min(place, score.end))
        self.staff.retime()
        if drawn_words != (self.staff.hints(), self.staff.guesses()):        # 读音和猜的歌词要等旋律读好才知道
            self.staff.engrave_soon()
        if self.clicking and self.on_air is self.work:
            self.player.set_clicks(Clicks(score))
        self._show_title()
        if self.hint.cget("text") or self.octave.cget("text"):         # 本来没有的，写着写着冒出来会把谱子往下推
            self._show_notice()
        self._show_time()
        self._sketch()
        self._sing_soon()

    def tell(self, words):
        """在下面的状态栏说一句话。正在演唱时，过几秒再接着显示进度。"""
        if not self.blocked:
            self.status.configure(text=words)
            self.told = time.monotonic()

    def sound(self, names):
        """点选或改了音，马上响一下。"""
        document = self.document
        found = sorted({(document.place[n][0], midi_of(document.notes[n])): n for n in names if document.notes[n].find("pitch") is not None}.items())[:6]
        if not found:
            return
        pianos = {self._part_of(row): self._keys(row) for row in self.rows if row.line.piano}
        singers = {p: self._vowel(row) for row in reversed(self.rows) if not row.line.piano for p in sorted(self._parts_of(row))}
        waves = []
        for (part, midi), name in found:
            keys, hard = pianos.get(part), self._strength(part, name)
            wave = keys.tone(midi, hard) if keys else None
            if wave is None:
                sung = singers[part].tone(midi, .5) if singers.get(part) else None
                loud = (.3 + (hard - 30) / 95) / .85        # 力度换回音量：和唱的时候一样
                wave = np.repeat((draft.tone(midi, .32) if sung is None else sung)[:, None], 2, 1) * min(max(loud, .1), 1.3)
            waves.append(wave)
        out = np.zeros((max(map(len, waves)), 2), np.float32)
        for wave in waves:
            out[:len(wave)] += wave
        self.player.ping(out * .5 / max(1, float(abs(out).max()) * .5))

    def _strength(self, part, name):
        """播放的时候这个音多大的力度（1 到 127）：单独写的、谱上的强弱、力度曲线都算上。"""
        lines = [row.line for row in self.rows if part in self._parts_of(row)]
        own = strength(self.document, [name])
        line, note = next(((line, n) for line in lines for n in line.notes if n.ref == name), (None, None))
        if note is None:                     # 刚写上去的，或者延音线后面的音
            at = next(iter(self.score.times.get(name, ())), None)
            line = lines[0] if lines else None
            hard = velocity(level_at(line.loudness, at)) if line and at is not None else piano.USUAL
        else:
            if line.piano:
                return piano.touch(line, note)
            level = lambda points: velocity(level_at(points, note.start), note.stressed)
            hard = level(line.loudness)
            if note.push is not None:        # 单独写的力度，再加上用户在力度曲线上的改动
                return min(max(round(note.push + hard - level(line.written)), 1), 127)
        return own or hard

    def _keys(self, row):
        """这架钢琴每个键的声音，点音符时用。还没准备好就在后台准备，先返回 None。"""
        try:
            file = str(sound_file(row.voice, row.line))
        except StopIteration:                # 钢琴的音源还没有下载
            file = band()
        if not file:
            return None
        tool = row.line.tool
        name = file, modified(file), tool

        def make():
            store = Cache(voices.app_folder() / "cache")
            kept = store.get(("keys", 2, *name))
            if kept is None:
                made = piano.keys(file, tool)
                store.put(("keys", 2, *name), 0, made.ravel())
            else:
                made = kept[1].reshape(len(piano.LAYERS), 88, -1, 2).astype(np.float16)
            return piano.Keys(made)
        return self._ready_later(self.touches, self.plays, name, make)

    def _ready_later(self, table, errands, name, make, tell=None):
        """table 里准备好的声音。还没有就在后台做，先返回 None。做坏了（例如正好内存不够）过半分钟可以再试，不会一直没有。"""
        if name not in table or table[name] is None and time.monotonic() > self.again.get(name, math.inf):
            table[name] = None
            self.again.pop(name, None)

            def work():
                try:
                    table[name] = make()
                    if tell:
                        self.messages.put((tell, None))
                except InterruptedError:     # 软件正在关
                    pass
                except Exception:
                    about.remember(*sys.exc_info())
                    self.again[name] = time.monotonic() + 30
            errands.do(name, work)
        return table[name]

    def _vowel(self, row):
        """这一行的歌手唱好的“啊”。还没有就在后台唱，先返回 None。声库没下载的也是 None。"""
        name = row.voice, vowel.is_low(row.voice, row.line)
        if row.line.piano or not row.voice or not voices.is_installed(row.voice):
            return None

        def make():
            store, recipe = Cache(voices.app_folder() / "cache"), ("vowel", 1, voices.VOICES.get(name[0]), *name)
            kept, keys = store.get(recipe), vowel.keys(*name)
            made = kept[1].reshape(len(keys), -1) if kept else vowel.sing(self._bank(name[0]), *name)
            if not kept:
                store.put(recipe, 0, made.ravel())
            return vowel.Vowel(keys, made)
        return self._ready_later(self.hums, self.humming, name, make, "vowel")

    # ---------- 边改边听 ----------
    def _sketch(self):
        """还没有声音的行，先在后台做一份简单音色，这样不用等演唱就能听。"""
        seconds = self.score.end + 2
        for row in self.rows:
            if row.line.piano:
                self._keys(row)
            hum = self._vowel(row)
            better = hum and row.base and not row.base.recipe and not row.base.hum       # 本来是电子音，现在歌手的“啊”准备好了
            if not row.voice or (row.track or row.base) and not better or row.sketching == row.voice:
                continue                     # 正在做的不用重来：做好以后，这期间改过的地方会补上
            row.sketching = row.voice
            self.sketches.do(row, lambda row=row, line=row.line, voice=row.voice, pan=row.pan, hum=hum: self.messages.put(
                ("sketch", (row, Base(line, voice, draft.track(line, seconds, pan, vowel=hum), None, bool(hum))))))

    def _patch_soon(self, row, *given):
        """在后台把改过的地方换成简单音色，界面不用等。连着改时只做最后一次。"""
        stamp, hum = row.stamp, self._vowel(row)
        self.patches.do(row, lambda: self.messages.put(("patched", (row, stamp, draft.patch(*given, vowel=hum)))))

    def _take_patch(self, row, stamp, track):
        if row in self.rows and stamp == row.stamp:
            row.track = track
            row.apply()
            self._refresh_mixer()

    def _recipe(self, row):
        """这一行该用什么声音和效果。只重新合成和这个对不上的。"""
        singers, steps, real = list(QUALITY.values())[self.quality_choice]
        return (row.voice,) if row.line.piano else (row.voice, singers, steps, real, list(LATIN.values())[self.latin_choice], self._steady,
                                                        *(["one"] if row.people == 1 and singers > 1 else []))

    def _crowds(self):
        """一个声部从几个人变成一个人，或者反过来：后台换成一个人的声音。唱过的句子都记着，不用重新唱。"""
        found = [row for row in self.rows if row.recipe and not row.line.piano and row.recipe != self._recipe(row) and row.recipe[:6] == self._recipe(row)[:6]]
        for row in found:
            row.recipe = None
        if found and not self.working:
            self._sing_soon()

    @property
    def _steady(self):
        return list(TUNING.values())[self.tuning_choice]

    def _bank(self, voice):
        """声库读一次要好几秒，边改边听时留着用。"""
        with self.bank_lock:
            self.bank_used = time.monotonic()
            if voice not in self.banks:
                self.banks[voice] = Bank(voice)
                gc.freeze()                  # 字典里有几十万个词，以后清理内存时不用每次都看一遍
            return self.banks[voice]

    def _stop_live(self):
        if self.live:
            self.live.set()
        if self.live_wait:
            self.after_cancel(self.live_wait)
            self.live_wait = None

    def _sing_soon(self):
        """停手一秒多以后，在后台唱：改过的句子重唱；正在写谱子的话，没唱过的也一起唱。"""
        self._stop_live()
        self.live_wait = self.after(1300, self._sing_live)

    @staticmethod
    def _at_hand(row):
        """这一行的声音已经在电脑里了。没下载过的，等用户点“开始演唱”时再问。"""
        return row.voice.startswith("sf2:") or bool(row.line.tool and band()) or voices.is_installed(row.voice)

    def toggle_eager(self):
        """写谱子的时候要不要在后台唱。"""
        self.eager = not self.eager
        settings.put("eager", self.eager)
        self._stop_live()
        if self.score and not self.working:
            self._sing_soon()
        self.tell(t("写谱子停手的时候，后台会接着唱") if self.eager else t("写谱子时不在后台唱了，要听就点“开始演唱”"))

    def _sing_live(self):
        self.live_wait = None
        known = lambda row: row.base and row.base.recipe and row.base.recipe[:6] == self._recipe(row)[:6]
        rows = [row for row in self.rows if row.voice and not row.recipe and (known(row) or self.eager and self.work.eager and self._at_hand(row))]
        if self.working or not rows:
            return
        if self.live and self.live.running:  # 上一次还没停下来
            self.live_wait = self.after(300, self._sing_live)
            return
        if any(work.singing for work in self.works):         # 另一份谱子正在唱，等它唱完
            self.live_wait = self.after(3000, self._sing_live)
            return
        stop = self.live = threading.Event()
        stop.running = True
        jobs = [Job(row.line, sound_file(row.voice, row.line) if row.line.piano else row.voice, row.pan, row.seat, row.people == 1) for row in rows]
        lines, recipes = [snapshot(row.line) if row.line.piano else row.line for row in rows], [self._recipe(row) for row in rows]
        singers, steps, real = list(QUALITY.values())[self.quality_choice]
        latin, seconds, steady = list(LATIN.values())[self.latin_choice], self.score.end, self._steady
        fresh = [row for row in rows if not known(row)]
        # 唱过的声部只要改过的那几句，没唱过的全都要
        spots = [None if row in fresh else draft.compare(row.base.line.notes, row.line.notes) for row in rows]
        wanted = lambda part, begin, end: rows[part] in fresh or spots[part] and begin <= spots[part][2] and end >= spots[part][0]
        now = self.score.times.get(self.staff._one()) if self.view == "staff" else None
        near = now[0] if now else self.timeline.position
        self.tell(t("正在后台演唱，可以继续写、继续听") if fresh else t("正在后台重唱改过的句子，可以继续改、继续听"))

        def work():
            finished = lambda part, track: self.messages.put(
                ("live", (rows[part], Base(lines[part], recipes[part][0], track, recipes[part]))))
            piece = lambda part, *sung: self.messages.put(("piece", (rows[part], jobs[part].line, *sung)))
            give_way()
            try:
                render(jobs, seconds, singers, steps, real, latin, cancelled=stop.is_set, load_bank=self._bank,
                       finished=finished, cache=Cache(voices.app_folder() / "cache"), most=2, steady=steady,      # 边改边唱，给界面留点力气
                       piece=piece, near=near, wanted=wanted)
                self.messages.put(("live done", None))
            except Cancelled:
                pass
            except Exception as e:           # 不打断用户；点“开始演唱”时会看到详细的原因
                self.messages.put(("live done", t("改过的句子没有唱好：{reason}", reason=t(str(e)))))
            finally:
                stop.running = False
        threading.Thread(target=work, daemon=True).start()

    # ---------- 保存谱子 ----------
    def save_project(self, choose=False):
        """存成工程文件，下次打开接着改。第一次（或者 choose）先选存到哪里，以后直接存。返回有没有存好。"""
        if not self.score or self.working and not self.work.singing:
            return False
        self.staff.close_entry()
        self._settle()
        path = self.path
        if choose or path.suffix.lower() != PROJECT:
            path = filedialog.asksaveasfilename(title=t("保存工程"), initialdir=str(self.path.parent), initialfile=self.path.stem + PROJECT,
                                                defaultextension=PROJECT, filetypes=[(t("合唱工程"), "*" + PROJECT)])
            if not path:
                return False
            path = Path(path)
            if path.suffix.lower() != PROJECT:
                path = path.with_name(path.name + PROJECT)
        try:
            session.save_project(path, self.document.text(), self.rows, **self.work.choices)
        except OSError as e:
            messagebox.showerror(t("合唱谱演唱"), t("没有存成。") + "\n\n" + about.explain(e))
            return False
        self.document.saved, self.saved_state = self.document.version, self._settings()
        self.staff.keep_fit()
        self._drop_backup()
        other = next((work for work in self.works if work is not self.work and work.path and same_file(work.path, path)), None)
        if other:                            # 盖掉了另一个标签里开着的那份：提醒它文件变了
            other.stamp = None
        self.path, self.stamp, self.changed, self.work.new = path, modified(path), False, False
        self.reload_button.pack_forget()
        self._show_title()
        self._keep_settings()
        self.tell(t("工程已保存成“{name}”，下次打开它就能接着改", name=path.name))
        return True

    def _settings(self, work=None):
        """工程文件里除了谱子以外的内容，用来看有没有改过。"""
        work = work or self.work
        return json.dumps(session.pack(work.rows, **work.choices))

    def save_score(self):
        """把谱子导出成 MusicXML，给别的打谱软件用。原来的谱子不动。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        ending = "_" + t("改")
        stem = self.path.stem if self.path.stem.endswith(ending) else self.path.stem + ending
        small, kind = t("压缩的 MusicXML（文件小，方便发送）"), tk.StringVar(self)
        path = filedialog.asksaveasfilename(title=t("导出 MusicXML"), typevariable=kind, initialdir=str(self.path.parent), initialfile=stem + ".musicxml",
                                            defaultextension=".musicxml", filetypes=[("MusicXML", "*.musicxml"), (small, "*.mxl")])
        if not path:
            return
        path = Path(path)
        if path.suffix.lower() not in (".musicxml", ".xml", ".mxl"):
            path = path.with_name(path.name + ".musicxml")
        if kind.get() == small and path.suffix.lower() != ".mxl":                # Windows 上换了文件类型，名字后面不会跟着换
            path = path.with_suffix(".mxl")
        if path == self.path and not path.stem.endswith(ending):
            messagebox.showinfo(t("合唱谱演唱"), t("为了保护原来的谱子，请换一个文件名。"))
            return
        try:
            self.document.export(path)
        except OSError as e:
            messagebox.showerror(t("合唱谱演唱"), t("没有存成。") + "\n\n" + about.explain(e))
            return
        if path == self.path:
            self.stamp = modified(path)
        self.exported(path)

    def export_midi(self, piano=False):
        """把谱子存成 MIDI，给 DAW 或者钢琴软件用。piano 是只要钢琴。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        self._settle()
        path = filedialog.asksaveasfilename(title=t("导出 MIDI"), initialdir=str(self.path.parent),
                                            initialfile=self.path.stem + ("_" + t("钢琴") if piano else "") + ".mid",
                                            defaultextension=".mid", filetypes=[("MIDI", "*.mid")])
        if not path:
            return
        path = Path(path) if path.lower().endswith((".mid", ".midi")) else Path(path + ".mid")
        try:
            path.write_bytes(midi.write(self.score, [row.line for row in self.rows if row.line.piano or not piano]))
        except OSError as e:
            messagebox.showerror(t("合唱谱演唱"), t("没有存成。") + "\n\n" + about.explain(e))
            return
        self.exported(path)

    def set_page(self):
        """页面设置：纸张、方向和谱子大小。"""
        if self.score and not self.blocked:
            self.staff.close_entry()
            if paper.ask(self, self._use_paper):
                self.export_pdf()
            self.staff.focus()

    def arrange_pages(self):
        """重新把谱子排得匀称：改了很多以后，或者自己选过大小、想换回自动的。"""
        if self.score and not self.blocked:
            self.staff.close_entry()
            self.paper = replace(self.paper, size=100, auto=True)
            paper.save(self.paper)
            self.staff.fit_again(fresh=True)
            self.numbers.key = None          # 简谱也重新挑
            if self.view == "numbers":
                self.numbers.refresh()
            self.tell(t("谱子的大小和疏密重新排好了。想自己定，用“谱子 → 页面设置”"))

    def _use_paper(self, new):
        self.paper = new
        paper.save(new)
        self.staff.fit_again()

    def _heads(self):
        """标题和作者写在第一页哪里，给导出用。返回一个函数：收到排好的几页，给出 save_pdf 要的 heads。"""
        root, air = self.document.root, self.spacing.air
        faces = {place: heading.font_of(place, self.fonts) for place in ("title", "people")}
        return lambda pages: [(*spot, faces[place]) for *spot, place in heading.spots(
            heading.lines(root, air, pages[0][0].height, pages[0][0].big), pages[0][0].width, air[0] * pages[0][0].big, lambda words, size: width_of(words, size, faces["people"]))]

    def export_pack(self):
        """练习包：每个声部的 MP3 和 PDF 一起导出。"""
        if not self.score or self.working:
            return
        self.staff.close_entry()
        self._settle()
        chosen = pack.ask(self)
        if not chosen:
            return
        folder, whole, picked, numbers, full = chosen
        files, names = pack.sounds(folder, whole, picked, self.rows, self._title_of), pack.names(picked, [True] * len(picked))
        song, size, faces, heads, document = self.work, self.paper.points, self.fonts, self._heads(), self.document
        picked = [(name, set().union(*(self._parts_of(row) for row in rows)), rows) for name, _, rows in picked]       # 要在谱子上突出哪几行
        numbered = [jianpu.of_app(self, mine=p) for _, p, _ in picked] if numbers else []
        printed, about = [], heading.read(document.root)

        def finish(pages):
            """五线谱排好了：先存每个声部的 PDF，再到后台存声音。"""
            if full and pages is not None and not printed:           # 完整的总谱和“导出 PDF”的一样，要另外排一份
                printed.append(pages)
                self.staff.print_out(finish, joined=True, hidden=self._leave_empty)
                self.staff.engrave_soon()
                return
            whole_score, pages = pages, printed[0] if printed and pages is not None else pages

            def work():
                give_way()
                folder.mkdir(parents=True, exist_ok=True)
                sheets = [folder / f"0_{t('总谱')}.pdf"] if full else []
                for path in sheets:
                    save_pdf(path, whole_score, size, heads(whole_score), faces, about["title"].replace("\n", " ") or song.path.stem, about["composer"].replace("\n", " "))
                for (name, p, _), (_, pdf) in zip(picked, names):
                    save_pdf(folder / pdf, pages, size, heads(pages), faces, f"{song.path.stem} {name}", marked=pack.marked(pages, document, p))
                for (name, *_), (_, pdf), drawn in zip(picked, names, numbered):
                    jianpu.save(folder / pdf.replace(".pdf", f"_{t('简谱')}.pdf"), drawn, f"{song.path.stem} {name}")
                if files:
                    mixer.export(files, lambda fraction: self.messages.put(("progress", (song, fraction, t("正在导出练习包……")))), song.stop.is_set)
                return "saved", sheets + [folder / pdf for _, pdf in names] + sorted(files, key=lambda path: path.name)
            if pages is None:
                self._busy(False)
                self.tell(t("五线谱没有排出来"))
                return
            self._work(work)
        mixer = self._exporting(t("正在导出练习包……"))
        files = mixer.still_files(files)
        self.staff.print_out(finish, hidden=self._shares)
        self.staff.engrave_soon()

    def _not_yet(self, then):
        """刚打开的谱子、刚加的声部还没有声音：说一声，等好了自己接着做 then，不要用户再点一次。要等就返回 True。"""
        ready = lambda: self.mixer.tracks and not any(row.voice and not row.track for row in self.rows)
        if ready():
            return False
        document, begun = self.document, time.monotonic()

        def look():
            self.still_waiting = False
            if self.document is not document or self.working or not self.score or time.monotonic() - begun > 60:
                return
            if ready():
                self.tell("")
                then()
            else:
                self.still_waiting = True
                self.after(150, look)
        if not self.still_waiting:           # 点了好几次，也只等一个
            self.still_waiting = True
            self.tell(t("声音正在准备，好了就会接着导出……"))
            self.after(150, look)
        return True

    def export_video(self):
        """练习视频：谱子跟着歌声走。"""
        if not self.score or self.working or self._not_yet(self.export_video):
            return
        self.staff.close_entry()
        self._settle()
        if self._not_yet(self.export_video):          # 刚加的声部
            return
        chosen = video.ask(self)
        if not chosen:
            return
        own = set().union(*(self._parts_of(row) for row in chosen[1][2])) if chosen[1] else set()
        (path, part), song, stop, heads, document, score, faces = chosen, self.work, self.stop, self._heads(), self.document, self.score, self.fonts

        def finish(pages):
            progress = lambda text: lambda fraction: self.messages.put(("progress", (song, fraction, t(text) + f" {fraction:.0%}")))

            def work():
                if not video.tool():
                    video.install(progress("正在下载 FFmpeg……"), stop.is_set)
                mixer.measure()
                if how:
                    mixer.balance(how)
                block = (lambda at: mixer.part(how, at, SR)) if how else (lambda at: mixer.block(at, SR))
                film = video.Film(pages, heads(pages), score.times, score.end, faces, pack.marked(pages, document, own) if part else (), silent=document.silent())
                give_way()
                video.make(path, film, block, mixer.length, progress("正在做视频……"), stop.is_set)
                return "saved", path
            if pages is None:
                self._busy(False)
                self.tell(t("五线谱没有排出来"))
                return
            self._work(work)
        mixer = self._exporting(t("正在做视频……"))
        how = Practice([mixer.twin(row.track) for row in part[2]]) if part else None
        self.staff.print_out(finish)
        self.staff.engrave_soon()

    def export_web(self):
        """练习网页：一个文件，团员用浏览器打开就能练。"""
        if not self.score or self.working or self._not_yet(self.export_web):
            return
        self.staff.close_entry()
        self._settle()
        if self._not_yet(self.export_web):          # 刚加的声部
            return
        found = webpage.parts(self)
        first = webpage.ask(self, found)
        if first is None:
            return
        path = filedialog.asksaveasfilename(title=t("导出练习网页"), initialdir=str(self.path.parent), initialfile=f"{self.path.stem}_{t('练习')}.html",
                                            defaultextension=".html", filetypes=[(t("网页"), "*.html")])
        if not path:
            return
        path = Path(path) if path.lower().endswith((".html", ".htm")) else Path(path + ".html")
        song, stop, document, score, faces = self.work, self.stop, self.document, self.score, self.fonts
        title = heading.read(document.root)["title"].replace("\n", " ") or self.path.stem

        # 总谱，再给每个声部单独排一份
        views, wanted = {}, [(name, wide) for name in ["all"] + list(dict.fromkeys(p for _, p, piano, _ in found if not piano)) for wide in (False, True)]
        also = {self._part_of(row): self._parts_of(row) for row in self.rows}
        shares, together = self._shares, {x for row in self.rows for x in row.line.also} | {row.line.part[0] for row in self.rows if row.line.named}
        together = {p for p, x in enumerate(document.parts) if x.get("id") in together}
        silent = document.silent()

        def ask():
            name, wide = wanted[len(views)]              # 竖版的和横版的各排一份
            size = (webpage.WIDE if wide else webpage.SHEET) if name == "all" else webpage.WIDE_OWN if wide else webpage.OWN
            self.staff.print_out(finish, units=paper.Paper("", width=size[0], height=size[1]).units, only=None if name == "all" else also[name], joined=name != "all",
                                 hidden=shares if name == "all" else len(also[name]) > 1)

        def finish(pages):
            if pages is None or self.document is not document:
                self._busy(False)
                self.tell(t("五线谱没有排出来"))
                return
            views[wanted[len(views)]] = pages
            if len(views) < len(wanted) and not stop.is_set():
                ask()
                return

            def work():
                give_way()
                mixer.measure()
                table = [p for p in range(len(document.parts)) for _ in range(document.staves(p))]
                tall, wide = ({name: pages for (name, x), pages in views.items() if x == on} for on in (False, True))
                webpage.write(path, title, tall, table, score, faces, found, also, {name for name, (p, *_) in document.place.items() if p in together}, mixer.length, mixer.master, lambda fraction: self.messages.put(
                    ("progress", (song, fraction, t("正在做练习网页……")))), stop.is_set, first, silent, wide)
                return "saved", path
            self._work(work)
        mixer = self._exporting(t("正在做练习网页……"))
        found = [(name, p, piano, [(said, mixer.twin(track)) for said, track in rows]) for name, p, piano, rows in found]
        ask()
        self.staff.engrave_soon()

    def stop_export(self):
        """不要这次导出的东西了。"""
        self.stop.set()
        self.status.configure(text=t("正在停止……"))

    def export_pdf(self):
        """把谱子导出成 PDF，每一页和窗口里看到的一样。"""
        if not self.score or self.working:
            return
        self.staff.close_entry()
        path = filedialog.asksaveasfilename(title=t("导出 PDF"), initialdir=str(self.path.parent), initialfile=self.path.stem + ".pdf",
                                            defaultextension=".pdf", filetypes=[("PDF", "*.pdf")])
        if not path:
            return
        self._make_pdf(Path(path) if path.lower().endswith(".pdf") else Path(path + ".pdf"),
                       lambda path, count: self.exported(path, t("一共 {count} 页", count=count)))
        self.tell(t("正在导出 PDF……"))

    def print_score(self):
        """打印：做成 PDF，用电脑里看 PDF 的软件打开，在那里选打印机。"""
        if not self.score or self.working:
            return
        self.staff.close_entry()
        folder = settings.app_folder() / "print"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.pdf"):     # 以前打印过的，用完了就不留；正开着的删不掉，换个名字
            try:
                old.unlink()
            except OSError:
                pass
        names = (folder / f"{self.path.stem}{k and f' ({k})' or ''}.pdf" for k in range(100))

        def show(path, count):
            open_path(path)
            self.tell(t("谱子已经在看 PDF 的软件里打开了，一共 {count} 页，在那里按 {keys} 打印", count=count, keys="⌘P" if MAC else "Ctrl+P"))
        self._make_pdf(next(name for name in names if not name.exists()), show)
        self.tell(t("正在准备打印……"))

    @property
    def _leave_empty(self):
        """印出来的总谱里，空着的谱表收不收起来。"""
        return settings.get("hide_empty") is True or showing.condensed(self)

    def _make_pdf(self, path, done):
        """排好整份谱子，存成 PDF，再叫 done(path, 几页)。"""
        size, chosen, words, heads = self.paper.points, self.fonts, heading.read(self.document.root), self._heads()

        def finish(pages):
            try:
                if pages is None:
                    raise OSError(t("五线谱没有排出来"))
                save_pdf(path, pages, size, heads(pages), chosen, words["title"].replace("\n", " ") or path.stem, words["composer"].replace("\n", " "))
            except OSError as e:             # 最常见的是同名的 PDF 正开着
                messagebox.showerror(t("合唱谱演唱"), t("PDF 没有存成。如果同名的 PDF 正开着，请先关掉它再试。") + f"\n\n{e}")
                return
            done(path, len(pages))
        self.staff.print_out(finish, joined=True, hidden=self._leave_empty)
        self.staff.engrave_soon()            # 只改过几行时别处没有重排，这里一起排新，两边就完全一样

    def _aside(self, job, done, failed):
        """在旁边做一件画图、存文件的事，窗口照常能用。做完叫 done(结果)，没做成叫 failed(原因)。"""
        found = []

        def run():
            try:
                found.append((done, job()))
            except Exception as e:
                if not isinstance(e, OSError):
                    about.remember(*sys.exc_info())
                found.append((failed, e))

        def look():
            if found:
                found[0][0](found[0][1])
            else:
                self.after(40, look)
        threading.Thread(target=run, daemon=True).start()
        look()

    def export_png(self):
        """把谱子存成图片，一页一张，可以直接发给别人看。"""
        if not self.score or self.working:
            return
        self.staff.close_entry()
        path = filedialog.asksaveasfilename(title=t("导出图片"), initialdir=str(self.path.parent), initialfile=self.path.stem + ".png",
                                            defaultextension=".png", filetypes=[(t("图片"), "*.png")])
        if not path:
            return
        path = Path(path) if path.lower().endswith(".png") else Path(path + ".png")
        chosen, heads = self.fonts, self._heads()

        def finish(pages):
            if pages is None:
                failed(t("五线谱没有排出来"))
                return
            names, tops = [path if len(pages) == 1 else path.with_name(f"{path.stem}-{k + 1}.png") for k in range(len(pages))], heads(pages)

            def draw():
                for name, picture in zip(names, page_pictures(pages, tops, chosen)):
                    save_picture(picture, name)
            self._aside(draw, lambda _: self.exported(names, t("一共 {count} 页", count=len(pages))), failed)

        def failed(reason):
            messagebox.showerror(t("合唱谱演唱"), t("图片没有存成。") + f"\n\n{reason}")
        self.tell(t("正在导出图片……"))
        self.staff.print_out(finish, joined=True, hidden=self._leave_empty)
        self.staff.engrave_soon()

    def export_numbers(self, pictures=False):
        """人声排成简谱，存成 PDF，或者一页一张图片。"""
        if not self.score or self.working:
            return
        self.staff.close_entry()
        pages = jianpu.of_app(self)
        if not pages:
            self.tell(t("这份谱子没有人声，没有简谱可以看"))
            return
        ending = ".png" if pictures else ".pdf"
        path = filedialog.asksaveasfilename(title=t("导出简谱"), initialdir=str(self.path.parent), initialfile=f"{self.path.stem} {t('简谱')}{ending}",
                                            defaultextension=ending, filetypes=[(t("图片"), "*.png") if pictures else ("PDF", "*.pdf")])
        if not path:
            return
        path = Path(path) if path.lower().endswith(ending) else Path(path + ending)
        title = heading.read(self.document.root)["title"].replace("\n", " ") or path.stem
        self.tell(t("正在导出图片……") if pictures else t("正在导出 PDF……"))
        self._aside(lambda: jianpu.save(path, pages, title), lambda names: self.exported(names, t("一共 {count} 页", count=len(pages))),
                    lambda e: messagebox.showerror(t("合唱谱演唱"), t("简谱没有存成。如果同名的文件正开着，请先关掉它再试。") + f"\n\n{e}"))

    def harmonize(self):
        """从旋律写出另外三个声部，得到四部合唱的草稿。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        self._settle()
        if not harmonize.singers(self.document):
            self.tell(t("先在一个声部里写好旋律，再来配和声"))
            return
        chosen = harmonize.ask(self)
        if not chosen:
            return
        low = harmonize.too_low(self.document, chosen[0])
        if self.edit(lambda d: harmonize.write(d, *chosen), quick=False) is None:
            return
        self.tell(t("另外三个声部写好了，是一份草稿，可以接着改；按 Ctrl+Z 撤回")
                  + (t("。旋律有点低，下面的声部挤在一起：把旋律移高几个音再配，会好听一些") if low else ""))

    def accompany(self):
        """照着和弦写一份简易的钢琴伴奏。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        self._settle()
        chosen, guessed = accompany.ask(self), []
        if not chosen:
            return

        def write(document):
            names, guess = accompany.write(document, *chosen)
            guessed.append(guess)
            return names
        if self.edit(write, quick=False) is None:
            return
        self.tell(t("伴奏写好了，和弦是从旋律猜的，写在谱子最上面。觉得不对就改和弦，撤回再写一次") if guessed[-1] else t("伴奏照着谱子上的和弦写好了，按 Ctrl+Z 撤回"))

    def reduce(self):
        """把合唱并成一个钢琴声部，加在最下面，排练的时候弹。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        title, lost = t("钢琴缩谱"), []
        if self.edit(lambda d: (lost.append(reduce.add(d, title)), list(self.staff.selected))[1], quick=False) is None:
            return
        for row in self.rows:                # 和唱的一样，两样一起响会很吵：先不响，要听就去掉 M
            if row.line.name == title:
                row.muted = True
                row.fit(self._patch_soon)
                self.headers.refresh(row)
        self.history.states[self.history.at] = self._state()
        self._show_mix()
        self._refresh_mixer()
        self.tell(t("钢琴缩谱加在最下面了，现在是静音的，想听就点掉它的 M。要单独印，用“抽出声部，做成分谱”")
                  + (t("。有 {count} 个小节节奏太复杂，只写了一部分音", count=lost[0]) if lost[0] else ""))

    def _changed(self):
        return self.unsaved(self.work)

    def _may_leave(self):
        """改过还没保存时问一下。返回可不可以继续。"""
        if not self._changed():
            return True
        answer = messagebox.askyesnocancel(t("合唱谱演唱"), t("“{name}”改过的内容还没有保存。要先存成工程文件吗？", name=self.work.name))
        return self.save_project() if answer else answer is False

    def leave(self):
        """关掉软件。每一份没保存的谱子都会翻到它再问。"""
        for work in [self.work, *(work for work in self.works if work is not self.work)]:
            if work is self.work and self.score:
                self.staff.close_entry()
            if self.unsaved(work):
                self.switch_to(work)
                if work is not self.work or not self._may_leave():
                    return
        for work in self.works:
            work.backup.drop()
        self.midi_keys.stop()
        self.destroy()

    def start(self):
        if self.score and not self.working:
            self._settle()
        if self.working:
            self.stop.set()
            self.status.configure(text=t("正在停止……"))
            return
        if not self.rows:
            self.status.configure(text=t("谱子里还没有音，先写几个再唱"))
            return
        if not any(row.voice for row in self.rows):
            self.status.configure(text=t("请至少给一个声部选声音。"))
            return
        other = next((work for work in self.works if work.singing), None)
        if other:
            self.status.configure(text=t("“{name}”正在唱，一次只能唱一份。等它唱完，或者先去那边停下来", name=other.name))
            return
        singers, steps, real = list(QUALITY.values())[self.quality_choice]
        latin, steady = list(LATIN.values())[self.latin_choice], self._steady
        # 只重新合成改过谱子、声音或效果的声部
        rows = [row for row in self.rows if row.voice and row.recipe != self._recipe(row)]
        recipes = [self._recipe(row) for row in rows]
        if not rows:
            self.status.configure(text=t("所有声部都已经是最新的"))
            return
        missing = [k for k in voices.VOICES if any(row.voice == k for row in rows) and not voices.is_installed(k)]
        if missing and not self._agree(missing):
            return
        self.stop.clear()
        self.staff.close_entry()
        self._stop_live()
        for row in rows:                     # 声音先留着：没唱好的地方放原来的，或者简单音色
            row.recipe, row.fraction, row.pieces = None, 0, []
            self.timeline.paint(row)
        song, stop = self.work, self.stop    # 唱的时候可以去看别的谱子，所以记下是哪一份
        song.singing, song.progress = True, (0, "")
        self._working_look()
        self._sketch()
        progress = lambda fraction, text: self.messages.put(("progress", (song, fraction, text)))
        singing = lambda part, fraction: self.messages.put(("singing", (rows[part], fraction)))
        seconds = self.score.end             # 唱的时候可以接着改谱子，所以唱的是现在这一份
        lines = [snapshot(row.line) if row.line.piano else row.line for row in rows]
        given = [(row.voice, row.pan, row.seat, row.people == 1) for row in rows]

        def work():
            for k in missing:
                name, left = t(voices.VOICES[k].name), Countdown()
                voices.install(k, lambda f: progress(f, t("正在下载 {name}：{percent}", name=name, percent=f"{f:.0%}") + left.left(f)),
                               stop.is_set)
            countdown = Countdown()
            singing_progress = lambda fraction, text: progress(fraction, text + countdown.left(fraction))
            jobs = [Job(line, sound_file(voice, line) if line.piano else voice, pan, seat, alone) for line, (voice, pan, seat, alone) in zip(lines, given)]
            finished = lambda part, track: self.messages.put(("part", (rows[part], lines[part], track, recipes[part])))
            piece = lambda part, *sung: self.messages.put(("piece", (rows[part], lines[part], *sung)))
            give_way()
            return "sung", render(jobs, seconds, singers, steps, real, latin, singing_progress, singing, stop.is_set,
                                       finished=finished, cache=Cache(voices.app_folder() / "cache"), load_bank=self._bank,
                                       steady=steady, piece=piece)[1]
        self._work(work)

    def _working_look(self):
        self.working = True
        self.bar.set(0)
        self.bar.place(x=0, y=4, relwidth=1)             # 放在本来就空着的地方，别的都不用挪，不会闪
        if self.tabs:
            self.tabs.refresh()
        self._busy(True)
        self.go.configure(text=t("停止"), state="normal")

    def _choose_voice(self, row, i):
        voice = row.choices()[i][0]
        if voice == "browse":
            path = filedialog.askopenfilename(title=t("选择钢琴音源"), filetypes=[(t("SF2 音源"), "*.sf2")])
            if path:
                if not row.line.tool:
                    settings.put("piano", path)
                voice = "sf2:" + path
            else:
                voice = row.voice
        if voice != row.voice:
            row.voice = voice
            row.swap_track()
            self._sketch()
            self._refresh_mixer()
            self._remember()
        self.headers.refresh(row)
        self.timeline.refresh(row)

    # ---------- 播放和调整 ----------
    def _refresh_mixer(self):
        self.mixer.tracks = [row.track for row in self.rows if row.track]
        ready = bool(self.mixer.tracks)
        for name, key in self.transport.items():
            key.enable(ready and not self.silent or name == "play" and self.player.playing)
        self.save_button.configure(state="normal" if self.score else "disabled")

    def toggle(self):
        """播放或暂停。别的谱子正在放的时候，先让它停下来。"""
        if self.player.playing or self.player.starting:
            self.player.pause()
            return
        if not self.score or not self.mixer.tracks or self.silent:
            return
        self._settle()
        self._take_air()
        self.timeline.following = self.staff.following = True
        if self.looping:
            self._set_loop()
        self.player.clicks = Clicks(self.score) if self.clicking else None
        self.player.play(self._lead())

    def _lead(self):
        """开始以前先响的：给起音、数一小节。都不要就是 None。"""
        begin, found = self._start_at(), []
        if self.pitching:
            keys = next((self._keys(row) for row in self.rows if row.line.piano), None)
            found.append(rehearse.pitches(rehearse.first_notes(self, begin), BLOCK, keys))
        if self.counting:
            found.append(count_in(self.score, begin, BLOCK, self.player.speed))
        return np.concatenate(found) if found else None

    def _start_at(self):
        """按下播放会从第几秒开始。"""
        player = self.player
        if player.loop and not player.loop[0] <= player.position < player.loop[1]:
            return player.loop[0] / SR
        return 0 if player.position >= self.mixer.length else player.seconds

    def toggle_clicks(self):
        """节拍器。"""
        self.clicking = not self.clicking
        settings.put("clicks", self.clicking)
        self.transport["click"].press(self.clicking)
        for work in self.works:              # 别的谱子收起来的按钮也跟着变
            if work.widgets:
                work.widgets["transport"]["click"].press(self.clicking)
        self.player.set_clicks(Clicks(self.on_air.score) if self.clicking and self.on_air.score else None)
        self.tell(t("播放时会打拍子") if self.clicking else t("节拍器关了"))

    def set_speed(self, percent):
        """放慢播放，音高不变。只影响听，不影响谱子和导出的音频。"""
        self.player.set_speed(percent / 100)
        self.tell(t("恢复原来的速度") if percent == 100 else t("放慢到 {percent}%，音高不变。导出的音频还是原来的速度", percent=percent))

    def toggle_counting(self):
        """开始前先数一小节。"""
        self.counting = not self.counting
        settings.put("count_in", self.counting)
        self.tell(t("开始播放前会先数一小节") if self.counting else t("不再数预备拍"))

    def toggle_pitching(self):
        """播放以前先给每个声部的第一个音。"""
        self.pitching = not self.pitching
        settings.put("pitching", self.pitching)
        self.tell(t("开始播放前会先给每个声部的第一个音") if self.pitching else t("不再给起音"))

    def open_rehearsal(self):
        """跟唱练习：选自己的声部、放慢、循环、跟唱打分。"""
        if self.score and not self.blocked:
            if rehearse.choices(self):
                rehearse.show(self)
            else:
                self.tell(t("这份谱子没有人声"))

    def rehearse(self, keys):
        """自己唱 keys 这几行：谱子上突出，播放时别的轻一些。空的就是结束练习。"""
        alone = self.work.mine and showing.unseen(self) == showing.alone(self) != set()
        self.work.mine = tuple(keys)
        rehearse.refresh(self)
        if alone:                            # 原来只看自己的声部：换了人就换，不排练了就都打开
            self.staff.show_parts(showing.alone(self))
        self.staff.show_mine()
        self.tell(t("自己的声部突出来了，别的声部轻一些") if keys else t("所有声部恢复原样"))

    def find_playhead(self):
        """翻到播放到的地方。"""
        self.timeline.following = True
        if self.view == "staff":
            self.staff.find_playhead()
        elif self.view == "numbers":
            self.numbers.following = True
            self.numbers.flash()
            self.numbers.move_to(self.timeline.position, follow=True)
        else:
            self.timeline.move_to(self.timeline.position, follow=True)

    def _space(self, event):
        if not isinstance(self.focus_widget(), tk.Entry):
            self.toggle()

    def keep_keys(self):
        """菜单收起来以后，键盘有时哪里都不在，按什么都没有反应（Windows 上点两下同一个菜单就会这样）。把它放回谱子上。"""
        if not self.tk.call("focus") and not self.grab_current() and in_front():
            (self.staff.canvas if self.score and self.view == "staff" else self).focus_force()

    def focus_widget(self):
        """键盘在哪个控件上。在系统画的下拉菜单上时，tkinter 认不出来，会出错。"""
        try:
            return self.focus_get()
        except KeyError:
            return None

    def _bar_at(self, seconds):
        """这个时间在第几小节（按演唱的顺序数，反复会数两遍）。"""
        return max(bisect_right([at for at, _ in self.score.bars], seconds + .01) - 1, 0)

    def play_from_here(self):
        """从选中的第一个音开始播放。"""
        names = [n for n in self.staff.selected if n in self.score.times] if self.score else []
        if names and self.mixer.tracks and not self.silent:
            self._take_air()
            self._seek(min(self.score.times[n][0] for n in names), show=False)
            if not (self.player.playing or self.player.starting):
                self.toggle()

    def play_from_start(self):
        if not self.score or self.silent or not self.mixer.tracks:
            return
        if self.looping:                     # 从头播放就是要听整首
            self.toggle_loop()
        self._take_air()                     # 别的谱子正在放，就换成放这一份
        self._seek(0)
        if not (self.player.playing or self.player.starting):
            self.toggle()

    def skip_bar(self, step):
        """跳到前一小节或后一小节的开头。刚过小节线时，往前就是再前一小节。"""
        if self.score and not self.silent:
            bars, now = self.score.bars, self.timeline.position
            i = self._bar_at(now)
            if step > 0 or now - bars[i][0] < .6:
                i += step
            self._seek(bars[min(max(i, 0), len(bars) - 1)][0])

    def toggle_loop(self):
        self.looping = not self.looping
        self.transport["loop"].press(self.looping)
        if not self.looping:
            if self.on_air is self.work:
                self.player.set_loop()
            self.tell(t("不再循环"))
        elif self.score:
            self._settle()
            self._set_loop(True)

    def _set_loop(self, show=False):
        """循环选中的那一段；只选了一个音或者没选，就循环整首。"""
        begin, end = 0, self.score.end
        times = [self.score.times[n][0] for n in self.staff.selected if self.score.times.get(n)] if self.view == "staff" else []
        if len(times) > 1:
            begin, last = min(times), max(times)
            starts = sorted({at for found in self.score.times.values() for at in found if at > last + .01})
            row = self.document.place[self.staff.selected[-1]][0]        # 到同一个声部的下一个音为止
            own = [self.score.times[n][0] for n, (p, _) in self.document.place.items()
                   if p == row and self.score.times.get(n) and self.score.times[n][0] > last + .01]
            end = min(own, default=starts[0] if starts else self.score.end)
        if self.on_air is self.work:
            self.player.set_loop(begin, end)
        if show:
            self.tell(t("循环播放选中的一段") if len(times) > 1 else t("循环播放整首；先选中一段音，就只循环那一段"))

    def _slide(self, fraction):
        """拖进度条：圆点和时间马上跟着鼠标走。翻谱子、换到那里去唱都慢，等手停一下或者松开再做，中间经过的地方跳过。"""
        self.sliding = fraction * self.score.end
        self._write_time(self.sliding)
        if self.slide_wait:
            self.after_cancel(self.slide_wait)
        self.slide_wait = self.after(150, self._slide_there)

    def _slide_there(self):
        if self.slide_wait:
            self.after_cancel(self.slide_wait)
            self.slide_wait = None
            if self.score and self.sliding is not None:
                self._seek(min(self.sliding, self.score.end))

    def _slid(self):
        """松开了。"""
        self._slide_there()
        self.sliding = None

    def go_to(self, seconds, name=None):
        """翻到某个时间；name 是那里要选中的音。"""
        if not self.score:
            return
        self._seek(min(seconds, self.score.end))
        if self.view == "staff":
            if name in self.document.notes:
                self.staff.select([name], show=True)
            else:
                self.staff.find_playhead()

    def find_feature(self):
        """找功能的窗口，只开一个。"""
        if self.seeking and self.seeking.winfo_exists():
            self.seeking.destroy()
        self.seeking = finder.show(self)

    def find_words(self):
        if not self.score or self.blocked:
            return
        if self.finding and self.finding.winfo_exists():
            self.finding.lift(), self.finding.focus_set()
        else:
            self.finding = find.show(self)

    def go_to_bar(self):
        """问要去第几小节。"""
        if not self.score:
            return
        number = check.ask_bar(self)
        if number:
            place = next((at for at, name in self.score.bars if name == number), None)
            self.go_to(place) if place is not None else self.tell(t("没有第 {number} 小节", number=number))

    def lower(self, parts):
        """这几个声部改成低八度唱。"""
        if parts and self.edit(lambda document: check.lower(document, parts), quick=False) is not None:
            self.tell(t("改好了，谱号下面多了一个小 8。不对的话按 Ctrl+Z 撤回"))

    def check(self):
        """检查谱子。结果的窗口只开一个。"""
        if self.score:
            if self.checking and self.checking.winfo_exists():
                self.checking.destroy()
            self.checking = check.show(self)

    def _seek(self, seconds, show=True):
        self.timeline.following = True
        self.staff.following = True
        self.timeline.move_to(seconds)
        self.staff.move_to(seconds, follow=show)
        self.numbers.following = True
        if self.view == "numbers":
            self.numbers.move_to(seconds, follow=show)
        if self.on_air is self.work:
            self.player.seek(seconds)
        self._show_time()

    def _show_time(self):
        now = self.timeline.position
        if self._write_time(now):
            self.slider.set(now / max(self.score.end, .1))

    def _write_time(self, now):
        """写上第几小节、几分几秒。返回变了没有。"""
        text = t("第 {number} 小节", number=self.score.bars[self._bar_at(now)][1]) + f"   {clock(now)} / {clock(self.score.end)}"
        if text == self.time.cget("text"):
            return False
        self.time.configure(text=text)
        return True

    def live_time(self):
        """正在看的谱子唱到第几秒。"""
        return min(self.player.seconds, self.score.end) if self.on_air is self.work and self.player.playing else self.timeline.position

    def _follow(self):
        """每秒约 30 次，让播放线跟着声音走。一次出了错，后面的还要接着走。"""
        try:
            self._keep_up()
        finally:
            self.after(33, self._follow)

    def _keep_up(self):
        self.speed.tick(self.player.starved)
        self._hear_keys()
        if self.popup and (not in_front() or self.state() == "iconic"):      # 换到别的软件去了，菜单不能还浮在上面
            popup.close(self)
        if self.player.trouble:
            trouble, self.player.trouble = self.player.trouble, None
            messagebox.showerror(t("合唱谱演唱"), str(trouble))
        if self.player.stalled:
            self.player.pause()
            self.status.configure(text=t("声音设备断开了。请再按一次播放"))
        playing = self.player.playing
        if self.score and self.on_air is self.work and (playing or self.was_playing) and self.sliding is None:       # 正在拖进度条的时候，不要把圆点拉回去
            for view in (self.timeline, self.staff, *([self.numbers] if self.view == "numbers" else [])):
                view.move_to(min(self.player.seconds, self.score.end), follow=playing)
            self._show_time()
        if self.score and self.view == "numbers":
            self.numbers.refresh()           # 撤回、改了字体这些：没变就什么都不做
        if playing != self.was_playing:
            self._show_playing(playing)
        self.was_playing = playing
        if self.piano_box and self.piano_box.winfo_exists():
            self.piano_box.show_playing()

    def _show_playing(self, playing):
        """播放键画成播放还是暂停；放的是别的谱子时，标签上看得出是哪一份，在这里也能暂停。"""
        if not self.score:
            if self.tabs:
                self.tabs.refresh()
            return
        self.transport["play"].draw("pause" if playing else "play")
        self._refresh_mixer()
        if self.tabs:
            self.tabs.refresh()

    def _edited(self, row):
        """力度曲线改过了。"""
        self._remember()
        self._replay(row)

    def _replay(self, row):
        """人声的力度马上生效；钢琴要重新弹一遍。弹过的留着，换回来马上就能听；没弹过的在后台弹，弹好以前先放原来的。"""
        self.headers.refresh(row)
        if row.line.piano:
            self.staff.draw_pedal()
        if self.piano_box and self.piano_box.winfo_exists():
            self.piano_box.refresh()
        if not row.line.piano or not row.track or self.working:
            return
        if not (row.base and row.base.recipe) or draft.compare(row.base.line.notes, row.line.notes):
            self._sing_soon()                # 谱子也改过，等一下一起重弹
            return
        self.play_turn += 1                  # 还没弹完的都不要了
        if take := row.take():
            self._swap_piano(row, take)
            return
        row.recipe = None
        self._refresh_mixer()
        self.tell(t("正在更新钢琴，可以接着听……"))
        self._play_piano(row, [snapshot(row.line)])

    def _play_piano(self, row, lines, spare=False):
        """在后台把一架钢琴按 lines 里的几种弹法各弹一遍。spare：先弹好放着，用户还没有选。"""
        turn, now, voice, track = self.play_turn, row.line, row.voice, row.base.track
        recipe, length = row.base.recipe, len(track.sound)

        def work():
            stale = lambda: turn != self.play_turn or self.working
            try:
                if stale():
                    return
                for line, sound in zip(lines, piano.play_all(lines, sound_file(voice, line=now), length, stale)):
                    self.messages.put(("played", (row, now, Base(line, voice, type(track)(line, sound, balance=track.balance), recipe), spare)))
            except InterruptedError:
                pass
            except piano.PianoError as e:
                if not spare:
                    self.messages.put(("live done", t(str(e))))
        self.plays.do(row, work)

    def _take_piano(self, row, line, base, spare):
        """后台弹好了一遍钢琴。这期间改过谱子、换过声音就不要了。"""
        if row not in self.rows or row.line is not line or row.voice != base.voice:
            return
        row.keep_take(base)
        if not spare and how(base.line) == how(row.line):
            self._swap_piano(row, base)

    def _swap_piano(self, row, base):
        """换上另一份弹好的钢琴。正在播放就接着放，两份之间的淡入淡出由 player 来做。"""
        row.base = base
        row.fit()
        self._refresh_mixer()
        self.timeline.paint(row)
        self.tell(t("钢琴换好了"))
        self._spare_soon()

    def _spare_soon(self):
        """闲下来时，把真人感和踏板的另外几种也先弹好，来回对比就不用等。"""
        if self.spare_wait:
            self.after_cancel(self.spare_wait)
        self.spare_wait = self.after(1500, self._spare)

    def _spare(self):
        self.spare_wait = None
        if self.working or not self.score or self.live and self.live.running:
            return
        for row in self.rows:
            if not (row.line.piano and row.recipe and row.base and has_pedal(row.line)):
                continue
            lines = []
            for change in ("lively",), ("pedalled",), ("lively", "pedalled"):
                line = snapshot(row.line)
                for name in change:
                    setattr(line, name, not getattr(line, name))
                if how(line) not in [how(x) for x in (row.line, *lines)] and not row.take(line):
                    lines.append(line)
            room = row.room_for_takes()
            if lines[:room]:
                self._play_piano(row, lines[:room], spare=True)

    def set_style(self, row, style):
        """高级选项调过了。调的那一样还关着，就顺便打开。"""
        old, line = row.line.style, row.line
        if style == old:
            return
        line.style = style
        if style != Style() and has_pedal(line):
            if style.hold != old.hold:
                line.pedalled = True
            else:
                line.lively = True
        self._edited(row)

    def piano_options(self, row=None):
        """打开“钢琴高级选项”。"""
        rows = [r for r in self.rows if has_pedal(r.line)]
        if row or rows:
            advanced.show(self, row or rows[0])

    def _pianos(self):
        """钢琴是第几个声部；一份谱子可能有两架钢琴。"""
        return sorted({self._part_of(row) for row in self.rows if row.line.piano and not row.line.tool})

    def auto_pedal(self):
        """按和声给钢琴加踏板线。在钢琴上选中了一段，就只加那一段。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        self._settle()
        document, pianos = self.document, self._pianos()
        if not pianos:
            self.tell(t("这份谱子里没有钢琴"))
            return
        chosen = {n for n in self.staff.selected if document.place[n][0] in pianos} if self.view == "staff" else set()
        chosen = chosen if len(chosen) > 1 else None
        replace = False
        if any(pedal.written(document, p, chosen) for p in pianos):
            replace = messagebox.askyesnocancel(t("自动加踏板"), t(
                "这里已经有踏板线了。要全部换成自动的吗？\n\n选“是”会换掉原来的，选“否”只补上没有踏板的地方。"))
            if replace is None:
                return
        added = []

        def add(document):
            for p in pianos:
                if chosen is None or any(document.place[n][0] == p for n in chosen):
                    added.append(pedal.add(document, p, chosen, replace))
            return list(self.staff.selected)
        if self.edit(add, quick=False) is None:
            return
        if not sum(added):
            self.tell(t("没有要加的踏板线：已经都有了，或者这里不适合踩踏板"))
            return
        for row in self.rows:
            if row.line.piano and not row.line.tool:
                row.line.pedalled = True
                row.line.use_auto(False)     # 写上去了，就按写的弹
                self.headers.refresh(row)
        self.staff.draw_pedal()
        self.tell(t("加了 {count} 条踏板线，不满意可以拖它的两头，或者按 Ctrl+Z 撤回", count=sum(added)))

    def auto_breaths(self):
        """给太长的句子写上换气记号。选中了一段，就只看那一段。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        self._settle()
        chosen = set(self.staff.selected) if self.view == "staff" and len(self.staff.selected) > 1 else None
        found = breaths.places(self.score, self.document, chosen)
        if not found:
            self.tell(t("没有要加的换气记号：每一句都不长，或者已经有地方换气了"))
        elif self.edit(lambda d: d.articulate(found, "breath-mark") and list(self.staff.selected), quick=False) is not None:
            self.tell(t("加了 {count} 个换气记号，唱的时候会在那里换气。不满意就按 Ctrl+Z 撤回，或者选中那个音再点“记号”里的“换气”", count=len(found)))

    def own_pedal(self, mark, action):
        """手动改自动踏板里的一段（mark）：先把自动踏板整个写进谱子，再对写好的这一段做 action(document, 这一段)。改好了返回 True。"""
        self._settle()
        rows = [row for row in self.rows if row.line.piano and not row.line.tool and self._part_of(row) == mark.part]
        over = [row.line.over for row in rows]

        def change(document):
            pedal.add(document, mark.part, None, True)
            action(document, replace(mark, text="pedal"))
            return []
        for row in rows:
            row.line.use_auto(False)         # 写上去了，就按写的弹
        if self.edit(change, quick=False) is None:
            for row, was in zip(rows, over):
                row.line.use_auto(was)
            return False
        if not pedal.written(self.document, mark.part):
            for row in rows:                 # 只有一段，又删掉了：别再自动补上
                row.line.pedalled = False
        self.staff.draw_pedal()
        self.tell(t("自动踏板写进谱子里了，每一段都可以改。按 Ctrl+Z 就变回自动的"))
        return True

    def auto_drawn(self):
        """哪几行钢琴现在踩的是自动踏板，谱子上画着蓝色虚线。"""
        return [row for row in self.rows if row.line.drawn and not row.line.tool]

    def keep_pedal(self):
        """把画着虚线的自动踏板写进谱子：以后和自己画的一样，能一段一段地改，存成 MusicXML、PDF 里都有。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        self._settle()
        rows = self.auto_drawn()
        if not rows:
            self.tell(t("现在没有自动踏板：在“播放”菜单里打开“钢琴踩踏板”，谱子上会先画出蓝色虚线"))
            return
        over, count = [row.line.over for row in rows], []
        for row in rows:
            row.line.use_auto(False)         # 写上去了，就按写的弹

        def change(document):
            count.extend(pedal.add(document, p, None, True) for p in {self._part_of(row) for row in rows})
            return list(self.staff.selected)
        if self.edit(change, quick=False) is None:
            for row, was in zip(rows, over):
                row.line.use_auto(was)
            return
        self.staff.draw_pedal()
        self.tell(t("自动踏板写进谱子里了：{count} 条踏板线，存成 MusicXML、PDF 里都有。按 Ctrl+Z 就变回自动的", count=sum(count)))

    def clear_pedal(self):
        """去掉钢琴的踏板线。"""
        if not self.score or self.blocked:
            return
        self.staff.close_entry()
        pianos = [p for p in self._pianos() if pedal.written(self.document, p)]
        if not pianos:
            self.tell(t("谱子上没有踏板线"))
            return

        def clear(document):
            for p in pianos:
                pedal.clear(document, p)
            return list(self.staff.selected)
        if self.edit(clear, quick=False) is not None:
            self.tell(t("踏板线都去掉了，不对的话按 Ctrl+Z 撤回"))

    def _pedal(self, row):
        row.line.pedalled = not row.line.pedalled
        self._edited(row)
        self.tell(t("踏板关掉了") if not row.line.pedalled else t(AUTO_PEDAL) if row.line.drawn else t("踏板打开了，照谱子上写的踩"))

    def _own_pedal(self, row, over):
        """谱子上写了踏板时，换成自动的，或者换回写的。"""
        if over == row.line.over and row.line.pedalled:
            return
        row.line.use_auto(over)
        row.line.pedalled = True
        self._edited(row)
        self.tell(t(AUTO_PEDAL) if over else t("踏板照谱子上写的踩"))

    def _lively(self, row):
        row.line.lively = not row.line.lively
        self._edited(row)
        self.tell(t("钢琴像真人那样弹，有起伏；谱子没有改") if row.line.lively else t("钢琴照着谱子弹，不另外加起伏"))

    def _reset(self, row):
        if not row.locked:
            row.line.loudness = list(row.original)
            self.timeline.refresh(row)
            self._edited(row)

    def show_exports(self):
        """右下角的“导出”，也在“文件”菜单里：所有能导出的都在一个窗口里，分好了类。"""
        popup.close(self)
        if self.score:
            sendout.show(self)

    def exported(self, files, about=""):
        """导出好了：说清楚存了什么、在哪里，可以马上打开。"""
        files = [files] if isinstance(files, Path) else list(files)
        self.result = files[0]
        self.folder_button.pack(side="right", padx=(0, 8), after=self.save_button)
        self.status.configure(text=t("已保存到“{folder}”文件夹", folder=files[0].parent.name))
        self.told = time.monotonic()
        sendout.done(self, files, about)

    def export_audio(self):
        if not self.score or self.working or not self.mixer.tracks:
            return
        self._settle()
        if any(row.voice and row.base and row.base.recipe and not row.recipe for row in self.rows):
            self.status.configure(text=t("改过的句子还没重唱完，请稍等，或者点“开始演唱”"))
            return
        folder, name = self.export_choice or (self.path.parent, f"{self.path.stem}_{t('演唱')}")
        files = exporting.ask(self, [row for row in self.rows if row.recipe], folder, name)
        if not files:
            return
        # 下次打开窗口时，还是这次的文件夹
        self.export_choice = next(iter(files)).parent, name
        mixer = self._exporting(t("正在导出……"))
        song, stop, taken = self.work, self.stop, mixer.still_files(files)

        def work():
            give_way()
            mixer.export(taken, lambda fraction: self.messages.put(("progress", (song, fraction, t("正在导出……")))), stop.is_set)
            return "saved", list(files)
        self._work(work)

    def _agree(self, missing):
        """第一次用某个声库时，说明使用条款并征得同意。"""
        box = Dialog(self)
        box.title(t("下载声音"))
        box.transient(self)
        box.resizable(False, False)
        page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
        page.pack(padx=26, pady=22)
        size = sum(voices.VOICES[k].size_mb for k in missing)
        self._label(page, t("第一次使用要下载声音，共约 {size} MB。它们由各自的作者免费提供，请先看使用条款：", size=size),
                    wraplength=480, justify="left").pack(anchor="w", pady=(0, 12))
        for k in missing:
            v = voices.VOICES[k]
            card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
            card.pack(fill="x", pady=5)
            self._label(card, t(v.name), 14, True).pack(anchor="w", padx=16, pady=(10, 0))
            self._label(card, t(v.terms), wraplength=450, justify="left").pack(anchor="w", padx=16)
            link = self._label(card, t("查看完整条款"), color=ACCENT, cursor="hand2")
            link.pack(anchor="w", padx=16, pady=(0, 8))
            link.bind("<Button-1>", lambda e, url=v.terms_url: webbrowser.open(url))
        buttons = ctk.CTkFrame(page, fg_color="transparent")
        buttons.pack(fill="x", pady=(16, 0))
        self._button(buttons, t("同意并下载"), lambda: (answer.append(1), box.destroy()), main=True).pack(side="right")
        self._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
        box.ask()
        return bool(answer)

    # ---------- 后台工作 ----------
    def _work(self, job, failed="error", song=None):
        """在后台做一件事。song 是为哪一份谱子做的，做完时它不一定还在眼前。"""
        song = song or self.work

        def run():
            try:
                kind, data = job()
                self.messages.put((kind, data) if kind == "score" else ("finished", (song, kind, data)))
            except (Cancelled, InterruptedError):
                self.messages.put(("finished", (song, "stopped", None)))
            except (ScoreError, piano.PianoError, voices.DownloadError) as e:
                fail(t(str(e)))
            except OSError as e:
                fail(about.explain(e))
            except Exception:
                about.remember(*sys.exc_info())
                fail(t("出错了，请把下面的内容发给开发者：") + "\n\n" + traceback.format_exc()[-1500:])
        fail = lambda reason: self.messages.put((failed, (song, reason)) if failed != "error" else ("finished", (song, "error", reason)))
        threading.Thread(target=run, daemon=True).start()

    def _exporting(self, words):
        """开始导出：不能改谱子，可以接着播放。返回这一刻的混音，导出的就是它。"""
        self.status.configure(text=words)
        self.stop.clear()
        self.work.exporting = True
        self._busy(True)
        return self.mixer.still()

    def _busy(self, busy):
        self.working, self.work.exporting = busy, busy and self.work.exporting
        state = "disabled" if busy else "normal"
        self.language.enable(not busy)
        if self.score:
            # 说明那一行藏着的时候，唱的时候才露出来：别的要让地方，盖着挪
            moves = self.page.winfo_viewable() and (busy or self.shown["bottom"] and self.shown["words"]) != (self.strips[2].winfo_manager() == "grid")
            Curtain.over(self, self._show_bottom) if moves else self._show_bottom()
            for w in (self.quality, self.latin, self.tuning, self.go):
                w.configure(state=state)
            for row in self.rows:
                row.locked = busy
                self.headers.refresh(row)
            self.go.configure(text=t("开始演唱"))
            self._refresh_mixer()
            self._show_history()
            if self.changed and not busy:
                self._show_reload()
            if self.result:                  # 唱的时候也留着：拿走的话，旁边的进度条会变长
                self.folder_button.pack(side="right", padx=(0, 8), after=self.save_button)
            else:
                self.folder_button.pack_forget()

    def _poll(self):
        sweep()
        until = time.monotonic() + .03       # 一下子来了很多，就分几次收，中间让界面动一动
        while not self.messages.empty() and time.monotonic() < until:
            kind, data = self.messages.get()
            if kind == "progress":
                song, *song.progress = data
                if song is self.work:
                    self._show_progress()
                if self.tabs:
                    self.tabs.refresh()
            elif kind == "part":
                self._keep(*data)
            elif kind == "piece":
                self._take_piece(*data)
            elif kind == "singing":
                data[0].fraction = data[1]
                if data[0] in self.rows:
                    self.timeline.paint(data[0])
            elif kind == "score":
                self._open(*data)
            elif kind in ("sketch", "live"):
                self._take_base(*data)
            elif kind == "vowel":
                if self.score:
                    self._sketch()
            elif kind == "read":
                self._take_read(*data)
            elif kind == "played":
                self._take_piano(*data)
            elif kind == "patched":
                self._take_patch(*data)
            elif kind == "live done":
                if not (self.live and self.live.is_set()):
                    self.tell(data or t("后台唱好了"))
                    if not data and not self.working and not self.player.playing and all(row.recipe or not row.voice for row in self.rows):
                        threading.Thread(target=self.mixer.measure, daemon=True).start()     # 整首量一遍音量
            elif kind == "not read":
                self._not_read(*data)
            else:
                self._finished(*data)
        if self.score:
            self.staff.poll()
            self.staff_busy = self.staff.busy
        self.after(80 if self.view != "staff" else 8 if self.staff_busy else 30, self._poll)

    def _show_progress(self):
        fraction, words = self.work.progress
        self.bar.set(fraction)
        if time.monotonic() - self.told > 3:
            self.status.configure(text=words)

    def _take_base(self, row, base):
        """收下后台做好的声音。这期间又改了谱子也没关系，不一样的地方换成简单音色。"""
        if not base.recipe and row.sketching == base.voice:
            row.sketching = None
        if row not in self.rows or base.voice != row.voice or row.recipe or not base.recipe and row.base and (row.base.recipe or row.base.hum or not base.hum):
            return
        row.base = base
        if row.line.piano and base.recipe:
            row.keep_take(base)
            self._spare_soon()
        row.fit(self._patch_soon)
        self.timeline.paint(row)
        self._refresh_mixer()

    def _take_piece(self, row, line, *piece):
        """后台唱好了一句：先放进这一行的声音里，不用等整个声部。这期间又改了谱子，改过的那几句就不要了。"""
        piece = None if row.recipe else row.now_at(line, piece)
        if piece:
            row.pieces = [x for x in row.pieces if not (x[0] < piece[1] and x[1] > piece[0])] + [piece]
            if row.track and row.filled is row.track:
                draft.fill(row.track, *piece)
            else:
                row.fill()
                self._mix_again(row)

    def _mix_again(self, row):
        """这一行换了一条音轨：正在放的也马上换过去。它不一定在正看着的那份谱子里。"""
        work = next((work for work in self.works if row in work.rows), None)
        if work is self.work:
            self._refresh_mixer()
        elif work:
            work.mixer.tracks = [x.track for x in work.rows if x.track]

    def _keep(self, row, line, track, recipe):
        """收下一个做好的声部。之后就算中途停止或出错，也不用重做它。line 是唱的时候的谱子，这期间可能又改过。"""
        row.base = Base(line, recipe[0], track, recipe)
        if row.line.piano:
            row.keep_take(row.base)
        row.fit(self._patch_soon if row in self.rows else None)
        self._mix_again(row)
        if row in self.rows:
            self.timeline.paint(row)

    def _finished(self, song, kind, data):
        if song not in self.works:           # 已经关掉了
            return
        if song is not self.work:
            self._finished_elsewhere(song, kind, data)
            return
        if self.score:
            self.bar.place_forget()
        if kind == "sung":
            unknown = data
            self.unknown = unknown
            self._show_notice()
            self._refresh_mixer()
            self._work(lambda: ("mixed", self.mixer.measure()))          # 整首量一遍音量，要几秒
            return
        elif kind == "mixed":
            left = [row for row in self.rows if row.voice and not row.recipe]
            self.status.configure(text=t("唱好了。唱的时候改过的地方，马上在后台补唱") if left else t("唱好了。按 ▶ 听，或者点“导出”保存成音频"))
            self._spare_soon()
        elif kind == "saved":
            saved = data
        elif kind == "stopped":
            self.status.configure(text=t("已停止"))
        else:
            self.status.configure(text=t("没有完成"))
            messagebox.showerror(t("合唱谱演唱"), data)
        for row in self.rows:
            if not row.recipe:               # 没唱完就停了：换回之前的声音
                row.fit(self._patch_soon)
                self.timeline.paint(row)
        song.singing = False
        self._busy(False)
        if kind == "saved":
            self.exported(saved)
        if kind == "mixed":
            self._sing_soon()
        if self.tabs:
            self.tabs.refresh()

    def _finished_elsewhere(self, song, kind, data):
        """在后台唱的那一份有结果了，用户正在看别的。"""
        if kind == "sung":
            song.unknown = data or []
            song.mixer.tracks = [row.track for row in song.rows if row.track]
            self._work(lambda: ("mixed", song.mixer.measure()), song=song)
            return
        if kind == "saved":                  # 切到别的谱子去了，也要告诉用户存在哪里
            song.result = data if isinstance(data, Path) else data[0]
            sendout.done(self, [data] if isinstance(data, Path) else data)
        song.news = {"saved": "", "mixed": t("唱好了。按 ▶ 听，或者点“导出”保存成音频"), "stopped": t("已停止")}.get(kind, t("没有完成") + "：" + str(data)[-300:])
        for row in song.rows:
            row.locked = False
            if not row.recipe:
                row.fit()
        song.mixer.tracks = [row.track for row in song.rows if row.track]
        song.singing = song.working = song.exporting = False
        self.tabs.refresh()
        if self.score and not self.working and kind != "saved":
            self.tell(t("“{name}”唱好了", name=song.name) if kind == "mixed" else t("“{name}”没有唱完", name=song.name))

    def destroy(self):
        for work in self.works:
            work.stop.set()
        self._stop_live()
        self._write_settings()
        self.speed.save()
        self.engraver.close()
        self.player.close()
        if piano.helper:
            piano.helper.close()
            piano.helper = None
        super().destroy()


def _of_work(name):
    """窗口上的 self.score、self.rows 这些，说的总是正在看的那一份谱子。"""
    return property(lambda self: getattr(self.work, name), lambda self, value: setattr(self.work, name, value))


for _name in ("path", "score", "rows", "result", "document", "unknown", "lost", "history", "saved_state", "export_choice", "stamp", "changed",
              "quality_choice", "latin_choice", "tuning_choice", "backup", "backed", "mixer", "stop", "working", "looping"):
    setattr(App, _name, _of_work(_name))


class Errands:
    """后台一件一件做的事。同一样东西又要做一次时，还没开始的那一次就不做了。"""

    def __init__(self):
        self.jobs, self.lock, self.running = {}, threading.Lock(), False

    def do(self, key, action):
        with self.lock:
            self.jobs.pop(key, None)
            self.jobs[key] = action
            if self.running:
                return
            self.running = True
        threading.Thread(target=self._work, daemon=True).start()

    def forget(self, keys):
        """这些不用做了：谱子已经关了。"""
        with self.lock:
            for key in keys:
                self.jobs.pop(key, None)

    def _work(self):
        give_way()
        while True:
            with self.lock:
                if not self.jobs:
                    self.running = False
                    return
                action = self.jobs.pop(next(iter(self.jobs)))
            try:
                action()
            except Exception:
                traceback.print_exc()


@dataclass
class Base:
    """最近一次做好的一整条声音，和它对应的旋律。改谱子以后在它上面修补。recipe 是 None 表示只是简单音色。"""
    line: object
    voice: str
    track: object
    recipe: tuple | None
    hum: bool = False                        # 简单音色用的是歌手唱好的“啊”


AUTO_PEDAL = "自动踏板打开了，谱子上用虚线标出来。想自己改，左右拖虚线就行"
TAKES = 500_000_000                          # 一架钢琴弹过的几份一共最多占多少内存


def how(line):
    """钢琴怎么弹：这些都一样，弹出来的声音就一样（谱子没有改的话）。关着的那一样，怎么调都没有区别。"""
    style = line.style if line.lively else Style(hold=line.style.hold)
    pedalled = line.pedalled and bool(line.pedal)
    return line.lively, pedalled, style if pedalled else replace(style, hold=1.0), tuple(line.loudness), tuple(line.pedal) if pedalled else ()


def snapshot(line):
    """记下现在怎么弹：以后用户再调，这一份不跟着变。"""
    line = copy.copy(line)
    line.loudness, line.pedal = list(line.loudness), list(line.pedal)
    return line


class Row:
    """一个声部的设置和合成好的声音。"""

    def __init__(self, line, color):
        self.line, self.color, self.original = line, color, list(line.loudness)
        self.volume, self.muted, self.solo, self.hushed, self.locked = 1.0, False, False, False, False
        self.back = 1.0                      # 跟唱练习时放多响，见 rehearse
        self.people = 4                      # 这一批一共几个人。只影响音量，不用重新唱
        self.team = self.section = teams.own(line)           # 和哪些行是同一批人、同一个大声部
        self.share = [(0.0, 1.0)]            # 每个时刻占这一批人的几分之几，由 teams.share 算
        self.base, self.pan, self.seat = None, 0.0, 0
        self.track = self.recipe = None      # recipe 记录这条音轨是用什么声音和效果合成的；修补过的是 None
        self.reverb, self.takes = 1.0, []    # 钢琴的混响；最近弹过的几种弹法 [Base]，改了谱子就作废
        self.pieces = []                     # 后台已经唱好的句子 [draft.fill 要的]，整个声部唱好以前先用
        self.moved = None, None, None        # 正在唱的谱子和现在的谱子差在哪里，算一次就够
        self.filled = self.filling = None    # 已经放进了哪条音轨，那条音轨是从哪个 Base 复制的
        self.spare = None                    # 换声音之前的音轨，换回来时直接用
        self.fraction = self.stamp = 0       # stamp：第几次准备音轨，后台做好的旧结果靠它认出来
        self.sketching = None                # 后台正在用哪个声音做简单音色
        self.voice = default_voice(line)     # 空字符串表示不唱
        saved = settings.get("piano")
        if line.piano and not (line.tool and band()) and saved and Path(saved).exists():
            self.voice = "sf2:" + saved

    def choices(self):
        """菜单里的选项：[(编号, 文字)]。"""
        if not self.line.piano:
            return [(k, t(v.name)) for k, v in voices.VOICES.items() if v.sings] + [("", t(SKIP))]
        files = {p for p in (settings.get("piano"), self.voice[4:] if self.voice.startswith("sf2:") else None) if p}
        return [("piano", t("MuseScore 的乐器声音") if self.line.tool and band() else t(voices.VOICES["piano"].name)), *(("sf2:" + p, Path(p).stem) for p in sorted(files)),
                ("browse", t("选择 SF2 音源…")), ("", t(SKIP_PIANO))]

    @property
    def voice_name(self):
        return dict(self.choices())[self.voice]

    def range(self, fifths=0):
        """从最低到最高的音，按这个调来写。"""
        return low_high(self.line, 0, fifths) if self.line.tool != DRUMS else ""

    @property
    def silent(self):
        return self.muted or self.hushed or not self.voice

    @property
    def edited(self):
        return list(self.line.loudness) != self.original

    def set_volume(self, volume):
        self.volume = volume
        self.apply()

    def fill(self):
        """把已经唱好的句子放进现在的音轨里。"""
        if self.track and self.pieces and not self.recipe and self.filled is not self.track:
            self.track = self.filled = draft.roomy(self.track)
            self.filling = self.base
            for piece in self.pieces:
                draft.fill(self.track, *piece)

    def now_at(self, line, piece):
        """照着 line 唱的一句，放到现在的谱子里在哪里：[draft.fill 要的]。那里后来又改过，就是 None。"""
        if self.line is not line:
            if self.moved[:2] != (line, self.line):
                self.moved = line, self.line, draft.compare(line.notes, self.line.notes)
            return next(iter(_after(self.moved[2], [piece])), None)
        return piece

    def _keep_pieces(self, changed):
        """谱子改过了：唱好的句子里，碰到改过的地方的不要，后面的跟着移动。changed 是 draft.compare 给的。"""
        if changed:
            self.filled, self.pieces = None, _after(changed, self.pieces)

    def apply(self):
        self.fill()
        if self.track:
            self.track.volume, self.track.people, self.track.share = self.volume, self.people, self.share
            self.track.muted, self.track.solo, self.track.reverb, self.track.back = self.muted, self.solo, self.reverb, self.back

    def set_people(self, people):
        self.people = people
        self.apply()

    @property
    def state(self):
        """可以撤回的设置。"""
        # 力度曲线没动过就记成 None：跟着谱子上的强弱记号走
        return self.voice, tuple(self.line.loudness) if self.edited else None, self.line.pedalled, self.line.over, self.line.lively, self.line.style, self.reverb, self.volume, self.people, self.muted, self.solo, self.team, self.section

    @state.setter
    def state(self, state):
        self.voice, loudness, self.line.pedalled, over, self.line.lively, self.line.style, self.reverb, self.volume, self.people, self.muted, self.solo, self.team, self.section = state
        self.line.use_auto(over)
        self.line.loudness = list(self.original if loudness is None else loudness)
        self.apply()

    def drop_track(self):
        self.track, self.recipe, self.fraction, self.pieces = None, None, 0, []

    def take_line(self, line):
        """谱子改过了，换上新的旋律。用户调过的力度还能用就留着。"""
        if self.edited and session.same_curve(self.line.written, line.written):
            line.loudness = self.line.loudness
        if line.pedal and self.line.pedal and line.guessed == self.line.guessed:       # 刚写上踏板线，就按写的来
            line.pedalled = self.line.pedalled
            line.use_auto(self.line.over)
        line.lively, line.style = self.line.lively, self.line.style
        changed = draft.compare(self.line.notes, line.notes)
        self._keep_pieces(changed)
        if changed:
            self.takes = []
        self.line, self.original = line, list(line.written)

    def follow(self, other):
        """从 other 分出来的一条线：声音和设置都一样，已经做好的声音也先拿来用。"""
        self.voice, self.volume, self.muted, self.solo, self.locked = other.voice, other.volume, other.muted, other.solo, other.locked
        if other.base:
            self.base = Base(other.base.line, other.base.voice, copy.copy(other.base.track), other.base.recipe, other.base.hum)

    def fit(self, later=None):
        """按现在的旋律准备音轨：没改过就直接用做好的，改过的地方先换成简单音色。

        给了 later 就让它在后台换，做好以前先放原来的。"""
        base = self.base
        self.stamp += 1
        if not base or base.voice != self.voice or not self.voice:
            self.drop_track()
            return
        a, b = base.line, self.line
        changed = draft.compare(a.notes, b.notes)
        self.fraction = 1 if base.recipe else 0
        if changed is None:
            if self.filled is None or self.filled is not self.track or self.filling is not base:
                self.track = base.track      # 不然就接着用：唱好的句子已经放在里面了
            self.recipe = base.recipe
            if base.recipe:
                self.track, self.pieces = base.track, []
            self.track.line = b
            # 钢琴的力度和踏板都弹在声音里，变了就要重弹
            if b.piano and base.recipe and how(a) != how(b):
                self.recipe = None
        elif later:
            self.track, self.recipe = self.track or base.track, None
            later(self, base.track, b, changed, self.pan)
        else:
            self.track, self.recipe = draft.patch(base.track, b, changed, self.pan), None
        self.apply()

    def take(self, line=None):
        """这种弹法弹过没有：有就给出弹好的那一份。"""
        wanted = how(line or self.line)
        return next((base for base in self.takes if base.voice == self.voice and how(base.line) == wanted), None)

    def keep_take(self, base):
        """留着最近弹过的几种。一份几十到一百多 MB，太长的曲子少留几份。"""
        kept = [base] + [x for x in self.takes if x.voice == base.voice and how(x.line) != how(base.line)]
        self.takes = sorted(kept, key=lambda x: how(x.line) != how(self.line))           # 正在用的排第一，不会被挤掉
        del self.takes[self._most_takes():]

    def _most_takes(self):
        return min(max(TAKES // max(self.takes[0].track.size, 1), 2), 5)

    def room_for_takes(self):
        """还能先弹好几份放着，不挤掉现在用的这一份。"""
        return self._most_takes() - 1 if self.takes else 0

    def swap_track(self):
        """声音换了：做好的声音收起来。上次收起来的正好是新选的声音，就直接拿来用。"""
        old, spare, self.takes = self.base, self.spare, []
        self.base = spare if spare and spare.voice == self.voice else None
        # 钢琴的力度弹在声音里，收起来以后可能会过时，所以不留
        self.spare = old if old and old.recipe and not self.line.piano else None
        self.fit()


class Staff(tk.Canvas):
    """欢迎页的图案：五线谱上的四条旋律，四种颜色对应四个声部。"""

    TUNES = ((0, 1, 2, 1.5, 1, .5), (2, 2.5, 3, 2.5, 3, 2.5), (4.5, 4, 3.8, 4, 4.5, 4), (6.5, 6, 5.5, 6, 6.8, 6))

    def __init__(self, parent):
        self.s = ctk.ScalingTracker.get_widget_scaling(parent)
        super().__init__(parent, highlightthickness=0, borderwidth=0, width=int(300 * self.s), height=int(104 * self.s))
        on_recolor(self, self.redraw)
        self.redraw()

    def redraw(self):
        self.delete("all")
        self.configure(background=shade(CARD))
        w, h, s = 300 * self.s, 104 * self.s, self.s
        for i in range(5):
            y = h * (i + 1) / 6
            self.create_line(0, y, w, y, fill=shade(EDGE), width=max(1, s))
        for tune, color in zip(self.TUNES, PARTS):
            for i, level in enumerate(tune):
                x, y = w * (i + .12) / 6, 6 * s + (h - 18 * s) * level / 7
                self.create_line(x, y, x + w / 6 * .72, y, fill=shade(color), width=7 * s, capstyle="round")


def _after(changed, pieces):
    """谱子改过以后，唱好的句子各在哪里；碰到改过的地方的不要。changed 是 draft.compare 给的。"""
    if not changed:
        return list(pieces)
    begin, old_end, _, shift = changed
    return [x if x[1] <= begin else (x[0] + shift, x[1] + shift, x[2] + shift, x[3]) for x in pieces
            if x[1] < begin - .01 or x[0] > old_end + .01]


def keys(rows):
    """改谱子前后用来对上同一行。用编号，不用名字，因为名字也能改。"""
    return [row.line.key for row in rows]


def modified(path):
    """文件最后一次修改的时间；文件正在被改写或者不在了就是 None。"""
    try:
        return Path(path).stat().st_mtime_ns
    except OSError:
        return None


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def sound_file(voice, line):
    """钢琴或者乐器的音源文件在哪里。"""
    if voice.startswith("sf2:"):
        return voice[4:]
    if line.tool and band():
        return band()
    return next((voices.voices_folder() / "piano" / "bank").rglob("*.sf2"))


def sing_without_window(path, out):
    """不开窗口直接唱完一份谱子，再排出第一页五线谱。自动检查打包好的软件时使用。"""
    document, engraver = Document(load_tree(path)), Engraver()
    score = document.score()
    asked = engraver.ask(document.xml, (spacing.Spacing().options, "#000000", "#FFFFFF", (None, None), paper.Paper().units))
    for k in {default_voice(line) for line in score.lines}:
        if not voices.is_installed(k):
            voices.install(k)
    jobs = [Job(line, sound_file("piano", line) if line.piano else default_voice(line), pan, seat)
            for line, pan, seat in zip(score.lines, positions(score.lines), seats(score.lines, teams.guess(score)[1]))]
    mixer = Work().mixer
    mixer.tracks, _ = render(jobs, score.end, singers=1, steps=4)
    (team, section), rows = teams.guess(score), [Row(line, "") for line in score.lines]
    for row, track in zip(rows, mixer.tracks):
        row.track, row.team, row.section = track, *(x.get(teams.own(row.line), row.team) for x in (team, section))
    counts = teams.people(rows, score)
    for row in rows:
        row.people = counts.get(row.team, row.people)
    teams.share(rows, score)
    mixer.save(out)
    pages = engraver.wait_for(asked)[2]
    rows = [engraver.wait_for(engraver.ask_row(asked, (0, r)))[4:] for r in range(len(pages[0].systems))]
    size = round(pages[0].width), round(pages[0].height)
    save_picture(paint(size, "#FFFFFF", [], [(drawing, 0, down, 1) for drawing, down in rows], (None, None)), Path(out) / "score.png")
    engraver.close()


def check_parts():
    """不下载声音，看打包好的软件里各个组件能不能用。自动检查苹果电脑版时使用。"""
    import onnxruntime
    import sounddevice
    import tinysoundfont
    from urllib.request import urlopen
    from .system import certificates
    try:
        onnxruntime.InferenceSession(b"not a model", providers=["CPUExecutionProvider"])
    except Exception as e:
        print("onnxruntime", onnxruntime.__version__, type(e).__name__)
    tinysoundfont.Synth(gain=0, samplerate=44100).generate(100)
    print("sounddevice", sounddevice.get_portaudio_version()[1], [d["name"] for d in sounddevice.query_devices()])
    try:                                     # 放声音的进程开不开得起来；自动检查的机器上可能没有声卡
        line = Speaker(Belt())
        line.open()
        print("speaker ok")
    except OSError as e:
        print("speaker", e)
    line.close()
    print("https", urlopen("https://github.com", timeout=30, context=certificates()).status)
    print("language", i18n.current, "musescore", _find_musescore(), "voices", voices.voices_folder())


def smooth():
    """后台忙着算的时候，界面也要跟手。

    Python 同一时间只有一个线程在跑，界面每画一笔都要等后台让出来，默认一次最多等 5 毫秒，画一屏就是几百毫秒。
    """
    if sys.platform == "win32":
        # 这里等的时间是按毫秒算的，不到 1 毫秒就变成一刻不停地抢：后台的线程排在后面，反而拿不到处理器来让，
        # 边演唱边打开一个窗口要好几秒。Windows 平时 15 毫秒才醒一次，要请它 1 毫秒醒一次
        ctypes.windll.winmm.timeBeginPeriod(1)
        sys.setswitchinterval(.001)
    else:
        sys.setswitchinterval(.0001)
    gc.set_threshold(20000, 20, 50)          # 清理内存时界面会停一下，少清理几次


def main():
    i18n.load()
    if sys.argv[1:2] == ["--render"]:
        sing_without_window(*sys.argv[2:4])
        return
    if sys.argv[1:] == ["--check"]:
        check_parts()
        return
    if sys.argv[1:] and link.hand_over(sys.argv[1:]):         # 已经开着一个窗口，它会打开
        return
    hurry()
    smooth()
    if sys.platform == "win32":              # 任务栏上用自己的图标，不和别的 Python 程序排在一起
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("xinxinbawoody-hue.ChoirSinger")
    app = App()
    app.linked = True
    link.announce()
    if len(sys.argv) > 1:                    # 把谱子拖到程序图标上也能打开
        app.open_files(sys.argv[1:])
    else:
        app.after(400, app.offer_backup)
    app.mainloop()
    os._exit(0)                              # 该存的都存好了；后台可能还在唱，不等它
