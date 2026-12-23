"""五线谱界面：看谱、选音、改音高和长短、写歌词。画面由 engraving 排好，这里负责显示和操作。"""
import tkinter as tk
from bisect import bisect_right
from functools import lru_cache
from math import cos, pi, sin

import customtkinter as ctk
import resvg_py

from .document import FLAGS, EditError, pitch_of
from .i18n import t
from .signatures import KEY_NAMES, METERS, fifths_at, set_key, set_time
from .theme import ACCENT, CARD, EDGE, FONT, INK, QUIET, QUIET_PRESSED, SOFT, shade

SCALE = 38                                   # 100% 时 Verovio 的大小
SPACES = {"紧凑": 1.2, "适中": 2.2, "宽": 3.5, "很宽": 5.0}      # 歌词间距：名字 -> Verovio 的 lyricWordSpace
GAP = .18                                    # 五线谱两条线的距离，是大小的几倍
LENGTHS = ["whole", "half", "quarter", "eighth", "16th", "32nd"]
NAMES = {"whole": "全音符", "half": "二分音符", "quarter": "四分音符", "eighth": "八分音符", "16th": "十六分音符", "32nd": "三十二分音符"}
KEYS = {"7": "whole", "6": "half", "5": "quarter", "4": "eighth", "3": "16th", "2": "32nd"}        # 和 MuseScore 一样
LETTERS = "ABCDEFG"
SIGNS = {-2: "𝄫", -1: "♭", 0: "", 1: "♯", 2: "×"}


class StaffView:
    """app 提供：document、score、edit()、tell()、seek()、sound()、playing 和 position。"""

    def __init__(self, parent, app):
        self.app, self.s = app, ctk.ScalingTracker.get_widget_scaling(parent)
        self.engraver, self.zoom = app.engraver, app.staff_zoom
        self.pages, self.images, self.patches = [], {}, {}
        self.whole = self.latest = 0         # 最近一次排整份、最近一次排任何东西的号码
        self.selected, self.anchor, self.typing = [], None, False
        self.value, self.dots, self.clip = "quarter", 0, []
        self.waiting = self.entry = self.drag = None
        self.shown_width, self.following = 0, True
        self.bar_count, self.tops = 0, []
        self.keep = None                     # 重排以后要留在原处的音：(编号, 在画面里的高度)
        self.path, self.starts = [], []      # 播放光标走的路：[(秒, 页, 行, x)]

        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(1, weight=1)
        self._build_tools()
        self.canvas = tk.Canvas(self.frame, highlightthickness=0, borderwidth=0, width=200, height=10, yscrollincrement=1,
                                background=shade(CARD), takefocus=1)
        self.canvas.grid(row=1, column=0, sticky="nsew", padx=(12, 0))
        bar = ctk.CTkScrollbar(self.frame, width=14, command=self._scroll, button_color=EDGE, button_hover_color=SOFT)
        bar.grid(row=1, column=1, sticky="ns", padx=6)
        self.canvas.configure(yscrollcommand=bar.set)
        self._bind()
        ctk.AppearanceModeTracker.add(lambda mode: self.canvas.winfo_exists() and self._recolor(), self.canvas)

    # ---------- 工具栏 ----------
    def _build_tools(self):
        tools = ctk.CTkFrame(self.frame, fg_color="transparent")
        tools.grid(row=0, columnspan=2, sticky="ew", padx=17, pady=(2, 8))
        self.keys = {}
        for value in LENGTHS[:5]:
            key = next(k for k, v in KEYS.items() if v == value)
            self.keys[value] = self._note_key(tools, value, lambda v=value: self.set_length(v), t(NAMES[value]), key)
        self.keys["dot"] = self._note_key(tools, "dot", self.toggle_dot, t("附点"), ".")
        self.keys["tie"] = self._note_key(tools, "tie", self.tie, t("延音线：和后面同样高的音连成一个长音"), "T")
        for text, command, about, key in (
                (t("歌词"), self.write_words, t("写歌词。空格或回车到下一个音，减号表示同一个单词的下一个音节"), "Ctrl+L"),
                (t("删除"), self.delete, t("删掉选中的音，变成休止符"), "Delete"),
                (t("加小节"), lambda: self._edit([self._one()], lambda d: d.add_measure(self._one()), sound=False), t("在选中的小节后面加一个空小节"), ""),
                (t("删小节"), lambda: self._edit([self._one()], lambda d: d.delete_measure(self._one()), sound=False), t("删掉选中的小节，所有声部一起删"), "")):
            self._explain(self.app._button(tools, text, command, width=60), about, key).pack(side="left", padx=(8, 0))
        for text, command, about in (
                (t("拍号"), self.choose_time, t("从选中的小节开始换拍号，小节线会重新划，唱出来的音不变")),
                (t("调号"), self.choose_key, t("从选中的小节开始换调号，音高不变，升降号会重新标"))):
            button = self.app._button(tools, text, None, width=60)
            button.configure(command=lambda command=command, button=button: command(button))
            self._explain(button, about, "").pack(side="left", padx=(8, 0))
        save = self.app._button(tools, t("另存谱子"), self.app.save_score, width=90)
        self._explain(save, t("把改好的谱子存成新文件，原来的谱子不会变"), "Ctrl+S").pack(side="right")
        self.about = ctk.CTkLabel(tools, text="", font=self.app._font(12), text_color=SOFT, anchor="w")
        self.about.pack(side="left", padx=(14, 8), fill="x", expand=True)

    def _note_key(self, parent, kind, command, about, key):
        button = NoteKey(parent, kind, command, self.s)
        self._explain(button, about, key).pack(side="left", padx=(0, 4))
        return button

    def _explain(self, widget, about, key):
        """鼠标放上去时，在下面说明这个按钮是做什么的、快捷键是什么。"""
        words = about + (t("（快捷键 {shortcut}）", shortcut=key) if key else "")
        widget.bind("<Enter>", lambda e: self.app.tell(words), add="+")
        return widget

    # ---------- 键盘和鼠标 ----------
    def _bind(self):
        c = self.canvas
        c.bind("<Configure>", self._resized)
        c.bind("<Button-1>", self._press)
        c.bind("<Shift-Button-1>", lambda e: self._press(e, extend=True))
        c.bind("<B1-Motion>", self._drag_note)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Double-Button-1>", self._double)
        c.bind("<MouseWheel>", lambda e: self._scroll("scroll", round(-e.delta * .8), "units"))
        c.bind("<Control-MouseWheel>", lambda e: self.set_zoom(1.15 if e.delta > 0 else 1 / 1.15))
        for button, step in ((4, -90), (5, 90)):
            c.bind(f"<Button-{button}>", lambda e, step=step: self._scroll("scroll", step, "units"))
        for keys, action in {
            "<Up>": lambda: self.move(semitones=1), "<Down>": lambda: self.move(semitones=-1),
            "<Control-Up>": lambda: self.move(octaves=1), "<Control-Down>": lambda: self.move(octaves=-1),
            "<Left>": lambda: self.step(-1), "<Right>": lambda: self.step(1),
            "<Shift-Left>": lambda: self.step(-1, True), "<Shift-Right>": lambda: self.step(1, True),
            "<Prior>": lambda: self._scroll("scroll", -self.canvas.winfo_height() + 60, "units"),
            "<Next>": lambda: self._scroll("scroll", self.canvas.winfo_height() - 60, "units"),
            "<Home>": lambda: self._scroll("moveto", 0), "<End>": lambda: self._scroll("moveto", 1),
            "<Delete>": self.delete, "<BackSpace>": self.delete, "<period>": self.toggle_dot, "<Key-t>": self.tie,
            "<Control-l>": self.write_words, "<Control-c>": self.copy, "<Control-x>": self.cut, "<Control-v>": self.paste,
            "<Escape>": lambda: self.select([]),
        }.items():
            c.bind(keys, lambda e, action=action: (action(), "break")[1])
        for key, value in KEYS.items():
            c.bind(f"<Key-{key}>", lambda e, value=value: (self.set_length(value), "break")[1])
        for letter in LETTERS:
            c.bind(f"<Key-{letter.lower()}>", lambda e, letter=letter: (self.write(letter), "break")[1])
            c.bind(f"<Key-{letter}>", lambda e, letter=letter: (self.write(letter), "break")[1])

    def _spot_at(self, event):
        """鼠标下面的音：编号，没有就是 None。同时返回点在哪一页、哪一行。"""
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        i = self._page_at(y)
        if i is None:
            return None, None, None
        page, y = self.pages[i], y - self.pages[i].top
        row = next((r for r, s in enumerate(page.systems) if s.top - 5 * self.gap <= y <= s.bottom + 5 * self.gap), None)
        near = [(abs(px - x) + 1.6 * abs(py - y), name) for name, (px, py, _) in page.spots.items()
                if abs(px - x) < 1.6 * self.gap and abs(py - y) < 1.1 * self.gap]
        return min(near)[1] if near else None, i, row

    def _press(self, event, extend=False):
        self.close_entry()
        self.canvas.focus_set()
        name, i, row = self._spot_at(event)
        self.typing = False
        if name and extend and self.anchor in self.app.document.notes:
            self.select(self.app.document.between(self.anchor, name), anchor=self.anchor)
        elif name:
            if name not in self.selected or len(self.selected) < 2:
                self.select([name])
            self.drag = event.y, 0
            if not self.app.player.playing:
                self.app.sound(self.selected if name in self.selected else [name])
                times = self.app.score.times.get(name)
                if times:                    # 从选中的音开始播放
                    self.app._seek(times[0], show=False)
        else:
            self.select([])
            if row is not None:
                at = self._time_at(i, row, self.canvas.canvasx(event.x))
                if at is not None:
                    self.app._seek(at, show=False)

    def _drag_note(self, event):
        """上下拖动音符。松开鼠标才真的改。"""
        if not self.drag or self.app.working:
            return
        steps = round((self.drag[0] - event.y) / (self.gap / 2))
        if steps != self.drag[1]:
            self.drag = self.drag[0], steps
            self._mark(steps)

    def _release(self, event):
        steps, self.drag = self.drag[1] if self.drag else 0, None
        if steps:
            self.move(steps=steps)
            self._mark()

    def _double(self, event):
        name = self._spot_at(event)[0]
        if name and self.app.document.notes[name].find("pitch") is not None:
            self.drag = None
            self.write_words()

    # ---------- 选择 ----------
    def _one(self):
        return self.selected[-1] if self.selected else None

    def select(self, names, anchor=None, show=False):
        notes = self.app.document.notes
        self.selected = [n for n in names if n in notes]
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
        try:
            beside = self.app.document.around(self._one() if direction > 0 or extend else self.selected[0], direction)
            if beside and extend:
                self.select(self.app.document.between(self.anchor, beside), anchor=self.anchor, show=True)
                if self._one() != beside and beside in self.selected:      # 最后一个是刚走到的
                    self.selected.remove(beside)
                    self.selected.append(beside)
            elif beside:
                self.select([beside], show=True)
                if not self.app.player.playing:
                    self.app.sound([beside])
        except EditError as e:
            self.app.tell(t(str(e)))

    def _describe(self):
        """说明选中了什么，并在工具栏上标出它的长短。"""
        document, name, words = self.app.document, self._one(), t("点一个音符开始修改；点空白处从那里播放")
        tied = False
        if name:
            note, (p, m) = document.notes[name], document.place[name]
            part = document.parts[p].get("id")
            title = next((x.findtext("part-name") for x in document.root.iter("score-part") if x.get("id") == part), "") or ""
            what = t("休止符，按 A 到 G 写音")
            if len(self.selected) > 1:
                what = t("选中 {count} 个音", count=len(self.selected))
            elif note.find("pitch") is not None:
                step, alter, octave = pitch_of(note)
                kind = note.findtext("type")
                what = f"{step}{SIGNS.get(alter, '')}{octave}" + (f" {t(NAMES[kind])}" if kind in NAMES else "")
                tied = any(x.get("type") == "start" for x in note.findall("tie"))
            words = t("{part}，第 {number} 小节，{what}", part=title.strip(), what=what,
                      number=document.measure(p, m).get("number", str(m + 1)))
        self.about.configure(text=words)
        for value, key in self.keys.items():
            key.press({"dot": self.dots, "tie": tied}.get(value, value == self.value) if name else False)

    def _mark(self, steps=0):
        """给选中的音涂上颜色。steps 是正在拖动时移了几格。"""
        c = self.canvas
        c.delete("mark")
        color, g = shade(ACCENT), self.gap
        for name in self.selected:
            i = self._page_of(name)
            if i is None:
                continue
            page = self.pages[i]
            x, y, row = page.spots[name]
            y += page.top
            if self.app.document.notes[name].find("pitch") is None:
                c.create_rectangle(x - .9 * g, y - 1.3 * g, x + .9 * g + .6 * g, y + 1.3 * g, outline=color, width=1.5 * self.s, tags="mark")
                continue
            for lift in {0, steps}:
                moved = y - lift * g / 2
                points = _ellipse(x + .59 * g, moved, .68 * g, .47 * g)
                hollow = name in page.hollow or (steps and not lift)
                c.create_polygon(points, fill="" if hollow else color, outline=color, width=2 * self.s if hollow else 1, tags="mark")
            if steps:                        # 拖到五线谱外面时补上短线
                staff = self._staff_of(page, row, page.spots[name][1])
                if staff:
                    at = staff[1] + page.top + g
                    while at <= y - steps * g / 2 + 1:
                        c.create_line(x - .4 * g, at, x + 1.6 * g, at, fill=color, width=self.s, tags="mark")
                        at += g
                    at = staff[0] + page.top - g
                    while at >= y - steps * g / 2 - 1:
                        c.create_line(x - .4 * g, at, x + 1.6 * g, at, fill=color, width=self.s, tags="mark")
                        at -= g
        c.tag_raise("mark")
        c.tag_raise("playhead")
        c.tag_raise("entry")

    @staticmethod
    def _staff_of(page, row, y):
        """y 最近的那一条五线谱：(上边, 下边)。"""
        return min(page.systems[row].staves, key=lambda s: abs((s[0] + s[1]) / 2 - y), default=None)

    # ---------- 修改 ----------
    def _edit(self, names, action, sound=True):
        """改谱子：action 收到可以修改的谱子，返回改完以后选中哪些音。"""
        if not names or names == [None]:
            self.app.tell(t("请先点选一个音符或休止符"))
            return None
        chosen = self.app.edit(action)
        if chosen is None:
            return None
        self.select(chosen, show=True)
        if sound and not self.app.player.playing:
            self.app.sound(chosen)
        return chosen

    def move(self, **how):
        self.typing = False
        names, anchor = list(self.selected), self.anchor
        if self._edit(names, lambda d: d.move(names, **how)):
            self.anchor = anchor

    def set_length(self, value):
        self.value = value
        self._apply_length()

    def toggle_dot(self):
        self.dots = 0 if self.dots else 1
        self._apply_length()

    def _apply_length(self):
        """选中的是音符就改它；选中休止符只是定下接着要写的长短。"""
        value, dots, name = self.value, self.dots, self._one()
        if name and self.app.document.notes[name].find("pitch") is not None and not self.typing:
            self._edit([name], lambda d: d.set_length(name, value, dots), sound=False)
        self.value, self.dots = value, dots
        self._describe_length()

    def _describe_length(self):
        for value in LENGTHS[:5]:
            self.keys[value].press(value == self.value)
        self.keys["dot"].press(self.dots)

    def write(self, letter):
        """按音名：选中音符就改音高；选中休止符就写上去，接着按会一个一个往后写。"""
        document, name = self.app.document, self._one()
        value, dots = self.value, self.dots
        if name and self.typing:
            name = document.around(name, 1)
            if name is None:
                self.app.tell(t("后面没有小节了，请先加一个小节"))
                return
        if name and (self.typing or document.notes[name].find("pitch") is None):
            if self._edit([name], lambda d: d.write_note(name, letter, value, dots)):
                self.typing = True
        else:
            names = list(self.selected)
            self._edit(names, lambda d: d.name_pitch(names, letter))

    def tie(self):
        self.typing = False
        name = self._one()
        self._edit([name], lambda d: d.tie(name), sound=False)

    def delete(self):
        self.typing = False
        names = list(self.selected)
        self._edit(names, lambda d: d.delete(names), sound=False)

    def copy(self):
        if self.selected:
            try:
                self.clip = self.app.document.copy(self.selected)
                self.app.tell(t("复制了 {count} 个音，选好位置按 Ctrl+V 粘贴", count=len(self.clip)))
                return True
            except EditError as e:
                self.app.tell(t(str(e)))

    def cut(self):
        if self.copy():
            self.delete()

    def paste(self):
        self.typing = False
        if self.clip and self.selected:
            name = self.selected[0]
            self._edit([name], lambda d: d.paste(name, self.clip), sound=False)

    # ---------- 拍号和调号 ----------
    def _pop_up(self, button, choices, now, choose):
        """在按钮下面弹出菜单，现在用的那一项打着勾。choices 是 [(值, 文字)]。"""
        menu = tk.Menu(self.canvas, tearoff=0, font=(FONT, 10), background=shade(CARD), foreground=shade(INK),
                       activebackground=shade(ACCENT), activeforeground=shade(CARD), selectcolor=shade(INK), borderwidth=1)
        self.picked = tk.StringVar(self.canvas, str(now))    # 要留着，不然勾会消失
        for value, words in choices:
            menu.add_radiobutton(label=words, value=str(value), variable=self.picked, command=lambda value=value: choose(value))
        menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height() + 4)
        return menu

    def _from_here(self):
        """从哪里开始换：选中的音；什么都没选就是整份谱子。"""
        self.close_entry()
        return self._one() or next(iter(self.app.document.notes))

    def choose_time(self, button):
        name = self._from_here()
        now = self.app.document.meter(*self.app.document.place[name])
        return self._pop_up(button, [(m, f"{m[0]}/{m[1]}") for m in METERS], now, lambda meter: self._sign(
            name, lambda d: set_time(d, name, *meter), f"{meter[0]}/{meter[1]}"))

    def choose_key(self, button):
        name = self._from_here()
        words = {k: t("{major} 大调 / {minor} 小调", major=major, minor=minor) for k, (major, minor) in KEY_NAMES.items()}
        for k in words:
            words[k] += t("（{count} 个升号）", count=k) if k > 0 else t("（{count} 个降号）", count=-k) if k < 0 else ""
        return self._pop_up(button, [(k, words[k]) for k in sorted(words)], fifths_at(self.app.document, *self.app.document.place[name]),
                            lambda k: self._sign(name, lambda d: set_key(d, name, k), t("{major} 大调 / {minor} 小调", major=KEY_NAMES[k][0], minor=KEY_NAMES[k][1])))

    def _sign(self, name, action, words):
        self.typing, self.bar_count = False, 0               # 后面的谱子都会变，整份重排
        document = self.app.document
        p, m = document.place[name]
        number = document.measure(p, m).get("number", str(m + 1))
        if self._edit([name], action, sound=False):
            self.app.tell(t("从第 {number} 小节开始改成了 {what}，到下一个同类记号为止", number=number, what=words))

    # ---------- 歌词 ----------
    def write_words(self):
        """在选中的音下面打开一个小输入框。"""
        self.close_entry()
        document, name = self.app.document, self._one()
        if not name or document.notes[name].find("pitch") is None:
            self.app.tell(t("请先点选一个音符"))
            return
        try:
            name = document.event(name)[3].notes[0].get("id")      # 和弦的歌词写在第一个音上
            words, joined = document.lyric(name)
        except EditError as e:
            self.app.tell(t(str(e)))
            return
        i = self._page_of(name)
        if i is None:
            return
        self.typing = False
        self.select([name], show=True)
        page = self.pages[i]
        x, y, row = page.spots[name]
        staff = self._staff_of(page, row, y)
        beside = [wy for other, (_, wy) in page.words.items() if other in page.spots and page.spots[other][2] == row
                  and staff and staff[1] < wy < staff[1] + 9 * self.gap]
        y = page.words.get(name, (0, None))[1] or (min(beside) if beside else (staff[1] if staff else y) + 4 * self.gap)
        entry = tk.Entry(self.canvas, width=max(6, len(words) + 3), font=(FONT, max(9, round(10 * self.zoom))), relief="solid",
                         borderwidth=1, justify="center", background=shade(CARD), foreground=shade(INK),
                         insertbackground=shade(INK), highlightthickness=1, highlightcolor=shade(ACCENT),
                         highlightbackground=shade(ACCENT))
        entry.insert(0, words)
        entry.select_range(0, "end")
        self.canvas.create_window(x + .6 * self.gap, page.top + y - .5 * self.gap, window=entry, tags="entry")
        entry.focus_set()
        self.entry = entry, name, words, joined
        go = lambda step, joined=False: (self._next_word(step, joined), "break")[1]
        entry.bind("<Return>", lambda e: go(1))
        entry.bind("<Tab>", lambda e: go(1))
        entry.bind("<space>", lambda e: go(1))
        entry.bind("<minus>", lambda e: go(1, True))
        entry.bind("<Escape>", lambda e: (self.close_entry(save=False), "break")[1])
        entry.bind("<FocusOut>", lambda e: self.close_entry())
        self.app.tell(t("空格或回车到下一个音，减号表示同一个单词的下一个音节，Esc 取消"))

    def close_entry(self, save=True, joined=None):
        """收起输入框，歌词有变化就写进谱子。"""
        if not self.entry:
            return
        (entry, name, words, was_joined), self.entry = self.entry, None
        text = entry.get().strip()
        self.canvas.delete("entry")
        entry.destroy()
        self.canvas.focus_set()
        joined = was_joined if joined is None else joined
        if save and name in self.app.document.notes and (text, joined and bool(text)) != (words, was_joined):
            self._edit([name], lambda d: d.set_lyric(name, text, joined), sound=False)

    def _next_word(self, step, joined):
        name = self.entry[1]
        self.close_entry(joined=joined)
        document = self.app.document
        while name := document.around(name, step):
            note = document.notes[name]
            if note.find("pitch") is not None and not any(x.get("type") == "stop" for x in note.findall("tie")):
                self.select([name], show=True)
                self.write_words()
                return

    # ---------- 排版 ----------
    @property
    def gap(self):
        """两条线之间的距离，单位是像素。"""
        return SCALE * self.zoom * self.s * GAP

    @property
    def look(self):
        return max(self.canvas.winfo_width(), 300), round(SCALE * self.zoom * self.s), shade(INK), shade(CARD), list(SPACES.values())[self.app.space_choice]

    def _resized(self, event):
        if event.width != self.shown_width:
            first, self.shown_width = not self.shown_width, event.width
            self.engrave_soon(1 if first else 350)

    def engrave_soon(self, wait=900):
        if self.waiting:
            self.canvas.after_cancel(self.waiting)
        self.waiting = self.canvas.after(wait, self.engrave)

    def engrave(self):
        """重新排整份谱子，先排正在看的那一页。"""
        self.waiting, self.bar_count = None, len(self.app.document.parts[0].findall("measure"))
        if self.canvas.winfo_width() < 50:   # 还没显示出来
            return
        look_at = self._one()
        if look_at is None or not self._visible(look_at):
            i = self._page_at(self.canvas.canvasy(self.canvas.winfo_height() / 3))
            look_at = next(iter(self.pages[i].spots), None) if i is not None else None
        if look_at not in self.app.document.notes:
            look_at = None
        i = self._page_of(look_at) if look_at else None
        if i is not None:
            y = self.pages[i].top + self.pages[i].spots[look_at][1] - self.canvas.canvasy(0)
            self.keep = look_at, min(max(y, 0), self.canvas.winfo_height())
        self.whole = self.latest = self.engraver.ask(self.app.document.xml, self.look, look_at)
        if not self.pages:
            self._message(t("正在排五线谱……"))

    def changed(self, name):
        """谱子改了：马上重排 name 所在的那一行，过一会儿再排整份。"""
        place = next(((i, p.spots[name][2]) for i, p in enumerate(self.pages) if p and name in p.spots), None) if name else None
        document = self.app.document
        if place and self.pages[place[0]].look == self.look:
            page = self.pages[place[0]]
            bars = [m for m in page.bars[place[1]] if m < len(document.parts[0].findall("measure"))]
            if bars and self.bar_count == len(document.parts[0].findall("measure")):
                self.latest = self.engraver.ask_system(document.xml, self.look, place, min(bars), max(bars))
                self.engrave_soon()
                return
        self.latest = 10 ** 9                # 旧的结果都不要了
        self.engrave_soon(1)

    def poll(self):
        """收下排好的结果。"""
        if self.engraver.broken:
            self.engraver.close()
            self._message(t("五线谱没有排出来。可以先用“音轨”界面，播放和演唱不受影响"))
        for kind, number, *result in self.engraver.results():
            if kind == "system":
                if number > self.whole:
                    self._put_system(*result)
            elif kind == "failed":
                if number == self.whole and not self.pages:
                    self._message(t("五线谱没有排出来。可以先用“音轨”界面，播放和演唱不受影响"))
            elif number == self.whole == self.latest:
                if kind == "size":
                    self.pages = self.pages[:result[0]] + [None] * (result[0] - len(self.pages))
                else:
                    self._put_page(*result)

    def _message(self, words):
        self.canvas.delete("message")
        self.canvas.create_text(self.canvas.winfo_width() / 2, 120 * self.s, text=words, fill=shade(SOFT), font=(FONT, 12), tags="message")

    def _put_page(self, i, page):
        c, place = self.canvas, self.app.document.place
        top, inside = self._view_anchor()
        page.look = self.look
        page.bars = [sorted({place[n][1] for n, spot in page.spots.items() if spot[2] == r and n in place}) for r in range(len(page.systems))]
        self.pages[i] = page
        self.images.pop(i, None)
        for key in [k for k in self.patches if k[0] == i]:
            del self.patches[key]
        # 还没排好的页先按差不多的高度留出位置
        known = [p.height for p in self.pages if p]
        at = 0
        self.tops = []
        for p in self.pages:
            self.tops.append(at)
            if p:
                p.top = at
            at += p.height if p else round(sum(known) / len(known))
        c.configure(scrollregion=(0, 0, self.look[0], at))
        c.delete("message")
        i = self._page_of(self.keep[0]) if self.keep else None
        if i is not None:
            c.yview_moveto(max(0, self.pages[i].top + self.pages[i].spots[self.keep[0]][1] - self.keep[1]) / max(at, 1))
        elif top is not None and top < len(self.tops):
            c.yview_moveto(max(0, self.tops[top] + inside) / max(at, 1))
        self._trace()
        self._show(fresh=True)

    def _put_system(self, place, new):
        """把改过的那一行盖在原来的位置上。"""
        i, r = place
        if i >= len(self.pages) or not self.pages[i] or r >= len(self.pages[i].systems):
            return
        page = self.pages[i]
        old, down = page.systems[r], page.systems[r].top - new.systems[0].top
        page.spots = {n: s for n, s in page.spots.items() if s[2] != r} | {n: (x, y + down, r) for n, (x, y, _) in new.spots.items()}
        page.words |= {n: (x, y + down) for n, (x, y) in new.words.items()}
        page.hollow = page.hollow - set(new.spots) | new.hollow
        old.staves = [(a + down, b + down) for a, b in new.systems[0].staves]
        old.bottom = new.systems[0].bottom + down
        gap = 28 * self.look[1] / 36
        top = page.systems[r].top - gap if r else 0
        bottom = page.systems[r + 1].top - gap if r + 1 < len(page.systems) else page.height
        self.patches[place] = tk.PhotoImage(master=self.canvas, data=new.image), top, bottom, down
        self._trace()
        self._show(fresh=True)

    def _show(self, fresh=False):
        """只把看得见的几页放上画布，省内存。"""
        c = self.canvas
        above, below = c.canvasy(0) - 200, c.canvasy(c.winfo_height()) + 200
        for i, page in enumerate(self.pages):
            if not page:
                continue
            near = page.top < below and page.top + page.height > above
            if not near:
                self.images.pop(i, None)
                c.delete(f"page{i}")
                continue
            if i in self.images and not fresh:
                continue
            if i not in self.images:
                self.images[i] = tk.PhotoImage(master=c, data=page.image)
            c.delete(f"page{i}")
            c.create_image(0, page.top, image=self.images[i], anchor="nw", tags=f"page{i}")
            for (p, _), (image, top, bottom, down) in self.patches.items():
                if p == i:
                    c.create_rectangle(0, page.top + top, page.width, page.top + bottom, width=0, fill=shade(CARD), tags=f"page{i}")
                    c.create_image(0, page.top + down, image=image, anchor="nw", tags=f"page{i}")
        for i in [i for i in self.images if i >= len(self.pages)]:
            del self.images[i]
            c.delete(f"page{i}")
        self._mark(self.drag[1] if self.drag else 0)
        self.move_to(self.app.timeline.position)

    def _recolor(self):
        self.canvas.configure(background=shade(CARD))
        for key in self.keys.values():
            key.redraw()
        self.engrave_soon(1)

    def set_zoom(self, factor):
        zoom = min(max(self.zoom * factor, .5), 2.5)
        if zoom != self.zoom:
            self.zoom = self.app.staff_zoom = zoom
            self.engrave_soon(150)

    # ---------- 位置 ----------
    def _page_at(self, y):
        return next((i for i, p in enumerate(self.pages) if p and p.top <= y < p.top + p.height), None)

    def _page_of(self, name):
        return next((i for i, p in enumerate(self.pages) if p and name in p.spots), None)

    def _view_anchor(self):
        """现在画面最上面是第几页的哪里。"""
        y = self.canvas.canvasy(0)
        i = self._page_at(y)
        return (i, y - self.pages[i].top) if i is not None else (None, 0)

    def _scroll(self, *args):
        self.keep = None
        self.canvas.yview(*args)
        self._show()
        self.following = self._sees_playhead()

    def _visible(self, name):
        i = self._page_of(name)
        if i is None:
            return False
        y = self.pages[i].top + self.pages[i].spots[name][1]
        return self.canvas.canvasy(0) <= y <= self.canvas.canvasy(self.canvas.winfo_height())

    def _reveal(self, name):
        i = self._page_of(name)
        if i is not None and not self._visible(name):
            self._go_to_system(i, self.pages[i].spots[name][2])

    def _go_to_system(self, i, r):
        page = self.pages[i]
        self.keep = None
        total = float(self.canvas.cget("scrollregion").split()[3])
        self.canvas.yview_moveto(max(0, page.top + page.systems[r].top - 5 * self.gap) / total)
        self._show()

    # ---------- 播放光标 ----------
    def _trace(self):
        """每个时刻光标应该在哪里。"""
        times, first = self.app.score.times, {}
        for i, page in enumerate(self.pages):
            for name, (x, _, r) in page.spots.items() if page else ():
                for at in times.get(name, ()):
                    key = round(at, 3), i, r
                    first[key] = min(x, first.get(key, x))
        self.path = []
        for (at, i, r), x in sorted(first.items()):
            if self.path and self.path[-1][0] == at:
                continue
            self.path.append((at, i, r, x))
        self.starts = [p[0] for p in self.path]

    def _place_at(self, seconds):
        k = bisect_right(self.starts, seconds + 1e-3) - 1
        if k < 0:
            return self.path[0][1:] if self.path else None
        at, i, r, x = self.path[k]
        after = self.path[k + 1] if k + 1 < len(self.path) else None
        end, until = (after[3], after[0]) if after and after[1:3] == (i, r) and after[3] > x else (
            self.pages[i].systems[r].right, after[0] if after else self.app.score.end)
        return i, r, x + (end - x) * min(max((seconds - at) / max(until - at, .01), 0), 1)

    def _time_at(self, i, r, x):
        """点在一行谱的 x 位置，是第几秒。"""
        spots = [(at, px) for at, pi, pr, px in self.path if (pi, pr) == (i, r)]
        if not spots:
            return None
        before = [s for s in spots if s[1] <= x]
        return max(before, key=lambda s: s[1])[0] if before else spots[0][0]

    def _sees_playhead(self):
        box = self.canvas.coords("playhead")
        return bool(box) and box[1] < self.canvas.canvasy(self.canvas.winfo_height()) and box[3] > self.canvas.canvasy(0)

    def move_to(self, seconds, follow=False):
        """移动播放光标；follow 时画面跟着翻。"""
        place = self._place_at(seconds)
        c = self.canvas
        if not place or not self.pages[place[0]]:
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
        if fits:
            self.following = True
        elif self.following and not (box[1] >= c.canvasy(0) and box[1] < c.canvasy(4 * g)):
            self._go_to_system(i, r)

    def focus(self):
        self.canvas.focus_set()


def _ellipse(x, y, a, b, tilt=-.35):
    """斜着的椭圆，就是符头的样子。"""
    points = []
    for k in range(20):
        u, v = a * cos(k * pi / 10), b * sin(k * pi / 10)
        points += [x + u * cos(tilt) - v * sin(tilt), y + u * sin(tilt) + v * cos(tilt)]
    return points


class NoteKey(tk.Label):
    """工具栏上画着音符的按钮。"""

    FLAG = "M{x} {y}c.6 3.4 5.6 4.6 5.2 10.2c-.9-3.2-3-4.5-5.2-4.9z"

    def __init__(self, parent, kind, command, s):
        super().__init__(parent, borderwidth=0, highlightthickness=0, padx=0, pady=0, cursor="hand2")
        self.kind, self.s, self.pressed, self.over = kind, s, False, False
        self.bind("<Button-1>", lambda e: command())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.redraw()

    def _hover(self, over):
        self.over = over
        self.redraw()

    def press(self, on):
        if bool(on) != self.pressed:
            self.pressed = bool(on)
            self.redraw()

    def redraw(self):
        ink = shade(CARD if self.pressed else INK)
        back = shade(ACCENT if self.pressed else QUIET_PRESSED if self.over else QUIET)
        size = round(36 * self.s)
        self.image = tk.PhotoImage(master=self, data=_draw_key(self.kind, ink, back, shade(CARD), size))
        self.configure(image=self.image, background=shade(CARD))


@lru_cache(256)
def _draw_key(kind, ink, back, paper, size):
    """按钮的图片（PNG）。"""
    if kind == "tie":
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
    return bytes(resvg_py.svg_to_bytes(
        svg_string=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 36 36">'
                   f'<rect width="36" height="36" rx="8" fill="{back}"/>{shape}</svg>', background=paper, skip_system_fonts=True))
