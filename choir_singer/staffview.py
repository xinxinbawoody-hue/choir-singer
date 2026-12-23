"""五线谱界面：看谱、选音、改音高和长短、写歌词。画面由 engraving 排好，这里负责显示和操作。"""
import tkinter as tk
from bisect import bisect_right
from fractions import Fraction
from functools import lru_cache
from io import BytesIO
from math import cos, pi, sin

import customtkinter as ctk
import resvg_py
from PIL import Image

from .document import FLAGS, STEPS, VALUES, EditError, pitch_of, staff_of
from .i18n import t
from .signdialog import ask_sign
from .theme import ACCENT, CARD, EDGE, FONT, INK, ON_ACCENT, PRESSED, QUIET, QUIET_PRESSED, SOFT, blend, shade

SCALE = 38                                   # 100% 时 Verovio 的大小
SPACES = {"紧凑": 1.2, "适中": 2.2, "宽": 3.5, "很宽": 5.0}      # 歌词间距：名字 -> Verovio 的 lyricWordSpace
GAP = .18                                    # 五线谱两条线的距离，是大小的几倍
LENGTHS = ["whole", "half", "quarter", "eighth", "16th", "32nd"]
NAMES = {"whole": "全音符", "half": "二分音符", "quarter": "四分音符", "eighth": "八分音符", "16th": "十六分音符", "32nd": "三十二分音符"}
KEYS = {"7": "whole", "6": "half", "5": "quarter", "4": "eighth", "3": "16th", "2": "32nd"}        # 和 MuseScore 一样
LETTERS = "ABCDEFG"
REDRAW = 2000                                # 停手多久以后重排整份（毫秒）；改过的那几行马上就排
SIGNS = {-2: "𝄫", -1: "♭", 0: "", 1: "♯", 2: "×"}


class StaffView:
    """app 提供：document、score、edit()、tell()、seek()、sound()、playing 和 position。"""

    def __init__(self, parent, app):
        self.app, self.s = app, ctk.ScalingTracker.get_widget_scaling(parent)
        self.engraver, self.zoom = app.engraver, app.staff_zoom
        self.pages, self.images, self.patches = [], {}, {}
        self.whole = self.latest = 0         # 最近一次排整份、最近一次排任何东西的号码
        self.selected, self.anchor, self.typing = [], None, False
        self.writing = False                 # 正在用鼠标写音
        self.heights = {}                    # 第几次排版 -> 那时选中的音有多高
        self.beats = {}                      # 小节里每个时间的位置，见 _beats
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
        self.write_button = self.app._button(tools, t("写音"), self.toggle_writing, width=60)
        self._explain(self.write_button, t("先选长短，再在五线谱上点，点哪里就写在哪里"), "N").pack(side="left", padx=(8, 0))
        self._explain(self.app._button(tools, t("怎么写谱"), self.app.show_help, width=80), t("写音、改音和写歌词的方法"), "F1").pack(side="right")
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
        c.bind("<Motion>", self._hover)
        c.bind("<Leave>", lambda e: c.delete("ghost"))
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
            "<Control-Home>": lambda: self._scroll("moveto", 0), "<Control-End>": lambda: self._scroll("moveto", 1),
            "<Delete>": self.delete, "<BackSpace>": self.delete, "<period>": self.toggle_dot, "<Key-t>": self.tie,
            "<Control-l>": self.write_words, "<Control-c>": self.copy, "<Control-x>": self.cut, "<Control-v>": self.paste,
            "<Escape>": self._escape, "<Key-n>": self.toggle_writing, "<Key-N>": self.toggle_writing,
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

    def _escape(self):
        """先退出写音，再按一次取消选择。"""
        if self.writing:
            self.toggle_writing()
        else:
            self.select([])

    # ---------- 用鼠标写音 ----------
    def toggle_writing(self):
        self.writing = not self.writing
        self.canvas.delete("ghost")
        self.canvas.configure(cursor="")
        self.write_button.configure(fg_color=ACCENT if self.writing else QUIET, hover_color=PRESSED if self.writing else QUIET_PRESSED,
                                    text_color=ON_ACCENT if self.writing else INK)
        self.app.tell(t("在五线谱上点一下就写一个音。上面可以换长短，按 Esc 或再点“写音”结束") if self.writing else self.app._hint())

    def _staff_at(self, i, row, y):
        """画面里这个高度最近的五线谱：(第几个声部, 声部里第几条, 上边, 下边)。"""
        document, staves = self.app.document, self.pages[i].systems[row].staves
        table = [(p, str(k + 1)) for p in range(len(document.parts)) for k in range(document.staves(p))]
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
            self.beats = {key: points + [(longest, max(right, points[-1][1] + 1))]}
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
        at_x = lambda at: next((a[1] + (b[1] - a[1]) * float((at - a[0]) / (b[0] - a[0])) for a, b in zip(points, points[1:]) if at < b[0]), points[-1][1])
        # 可以写的位置：每一拍（写短音时是每半拍、四分之一拍），还有原来有音的地方
        unit, step = document.divisions(p, m), min(VALUES[self.value], Fraction(1))
        events = document.events(measure, voice)
        inside = lambda at: any(e.tuplet and e.start < at * unit < e.end for e in events)
        length = min(points[-1][0], Fraction(events[-1].end, unit)) if events else 0
        grid = {k * step for k in range(int(length / step) + 1) if k * step < length and not inside(k * step)}
        grid |= {Fraction(e.start, unit) for e in events}
        at = min(grid, key=lambda at: abs(at_x(at) - x), default=None)
        if at is None:
            return None
        place = document.clef(p, m, number) + round((bottom - y) / (self.gap / 2))
        line = bottom - (place - document.clef(p, m, number)) * self.gap / 2
        return p, m, number, at, place, at_x(at), line + page.top, top + page.top, bottom + page.top

    def _hover(self, event):
        """写音时，鼠标下面先显示音符会写在哪里；指着歌词时换成输入文字的光标。"""
        c = self.canvas
        c.delete("ghost")
        if not self.writing:
            c.configure(cursor="xterm" if self._word_at(event) else "")
            return
        target = None if self.app.working else self._target(event)
        if target:
            *_, x, y, top, bottom = target
            color, g = blend(shade(ACCENT), shade(CARD), .35), self.gap
            c.create_polygon(_ellipse(x + .59 * g, y, .68 * g, .47 * g), fill="" if self.value in ("whole", "half") else color,
                             outline=color, width=2 * self.s, tags="ghost")
            self._short_lines(x, y, top, bottom, color, "ghost")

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
        if self._edit([None, True], lambda d: d.write_at(p, m, staff, at, place, value, dots)):
            self.value, self.dots, self.typing = value, dots, True
            self._describe_length()

    def _word_at(self, event):
        """鼠标下面的歌词属于哪个音。"""
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        i = self._page_at(y)
        if i is None:
            return None
        page, g = self.pages[i], self.gap
        near = [(abs(wx + g - x), name) for name, (wx, wy) in page.words.items()
                if -1.2 * g < y - page.top - wy < .5 * g and -.8 * g < x - wx < 4 * g and name in self.app.document.notes]
        return min(near)[1] if near else None

    def _press(self, event, extend=False):
        self.close_entry()
        self.canvas.focus_set()
        if self.writing:
            self._write_here(event)
            return
        word = self._word_at(event)
        if word:                             # 点歌词就改歌词
            self.select([word])
            self.write_words()
            return
        name, i, row = self._spot_at(event)
        self.typing = False
        if not name and row is not None:
            name = self._empty_at(event, i, row)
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
            if row is not None and not self.app.player.playing:
                at = self._time_at(i, row, self.canvas.canvasx(event.x))
                if at is not None:
                    self.app._seek(at, show=False)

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
        name = None if self.writing or self.entry else self._spot_at(event)[0]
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
        document, name, words = self.app.document, self._one(), t("点音符改音，点歌词改歌词")
        tied = False
        if name:
            note, (p, m) = document.notes[name], document.place[name]
            part = document.parts[p].get("id")
            title = next((x.findtext("part-name") for x in document.root.iter("score-part") if x.get("id") == part), "") or ""
            what = t("休止符：按 A 到 G 写音，或者点“写音”用鼠标写")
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
            staff = self._staff_of(page, row, page.spots[name][1])
            if staff:                        # 拖到五线谱外面时补上短线
                self._short_lines(x, y - steps * g / 2, staff[0] + page.top, staff[1] + page.top, color, "mark")
        c.tag_raise("mark")
        c.tag_raise("playhead")
        c.tag_raise("entry")

    @staticmethod
    def _staff_of(page, row, y):
        """y 最近的那一条五线谱：(上边, 下边)。"""
        return min(page.systems[row].staves, key=lambda s: abs((s[0] + s[1]) / 2 - y), default=None)

    # ---------- 修改 ----------
    def _edit(self, names, action, sound=True, quick=True):
        """改谱子：action 收到可以修改的谱子，返回改完以后选中哪些音。"""
        if not names or names == [None]:
            self.app.tell(t("请先点选一个音符或休止符"))
            return None
        chosen = self.app.edit(action, quick)
        if chosen is None:
            return None
        self.select(chosen, show=True)
        if sound and not self.app.player.playing:
            self.app.sound(chosen)
        return chosen

    def move(self, **how):
        self.typing = False
        names, anchor, before = list(self.selected), self.anchor, self._heights()
        if self._edit(names, lambda d: d.move(names, **how)):
            self.anchor = anchor
            self._lift(before)               # 谱子重画要一会儿，选中的音先动起来
            self._mark()

    def _heights(self):
        """选中的音各有多高（音名和八度）。"""
        notes = self.app.document.notes
        return {n: STEPS.index(step) + 7 * octave for n in self.selected if n in notes and notes[n].find("pitch") is not None
                for step, _, octave in (pitch_of(notes[n]),)}

    def _lift(self, before):
        """把选中的音从 before 里的高度挪到现在的高度。"""
        for name, height in self._heights().items():
            i = self._page_of(name)
            if i is not None and name in before:
                x, y, row = self.pages[i].spots[name]
                self.pages[i].spots[name] = x, y - (height - before[name]) * self.gap / 2, row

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

    # ---------- 小节、拍号和调号 ----------
    def add_measure(self):
        self._edit([self._one()], lambda d: d.add_measure(self._one()), sound=False, quick=False)

    def delete_measure(self):
        self._edit([self._one()], lambda d: d.delete_measure(self._one()), sound=False, quick=False)

    def change_sign(self, tag):
        """换调号（key）或拍号（time）：弹出窗口选换成什么、从第几小节到第几小节。"""
        self.close_entry()
        document = self.app.document
        chosen = [document.place[n] for n in self.selected if self._visible(n)]       # 选中的音早就翻过去了，就从看见的地方开始
        found = ask_sign(self.app, document, tag, chosen, self._first_bar())
        if found:
            words, name, action = found
            self.typing = False
            if self._edit([name], action, sound=False, quick=False):
                self.app.tell(words)
        self.canvas.focus_set()

    def _first_bar(self):
        """画面里最上面那一行从第几小节开始。"""
        top = self.canvas.canvasy(0)
        return next((page.bars[r][0] for page in self.pages if page for r, system in enumerate(page.systems)
                     if page.top + system.top >= top - self.gap and page.bars[r]), 0)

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
            middle = self.canvas.canvasy(self.canvas.winfo_height() / 2)       # 画面中间的那个音，排完还在原处
            i, notes = self._page_at(middle), self.app.document.notes
            look_at = min((n for n in self.pages[i].spots if n in notes), default=None,
                          key=lambda n: abs(self.pages[i].top + self.pages[i].spots[n][1] - middle)) if i is not None else None
        if look_at not in self.app.document.notes:
            look_at = None
        i = self._page_of(look_at) if look_at else None
        if i is not None:
            y = self.pages[i].top + self.pages[i].spots[look_at][1] - self.canvas.canvasy(0)
            self.keep = look_at, min(max(y, 0), self.canvas.winfo_height())
        self.whole = self.latest = self.engraver.ask(self.app.document.xml, self.look, look_at)
        if not self.pages:
            self._message(t("正在排五线谱……"))

    def changed(self, bars):
        """谱子改了：马上重排第 bars 小节所在的那几行，过一会儿再排整份。小节数也变了时，bars 是 None。"""
        document = self.app.document
        if bars == set():
            return
        places = [((i, r), here) for i, page in enumerate(self.pages) if page
                  for r, here in enumerate(page.bars) if bars and here and bars & set(here)]
        shown = {m for _, here in places for m in here}
        if places and len(places) <= 4 and bars <= shown and all(self.pages[i].look == self.look for (i, _), _ in places):
            for place, here in reversed(places):         # 最后要的最先排
                self.latest = self.engraver.ask_system(document.xml, self.look, place, min(here), max(here))
                self.heights[self.latest] = self._heights()
            self.heights = {k: v for k, v in self.heights.items() if k > self.latest - 40}
            self.engrave_soon(REDRAW)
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
                    self._put_system(*result, self.heights.get(number, {}))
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

    def _put_system(self, place, new, heights):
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
        old.bottom, old.measures = new.systems[0].bottom + down, new.systems[0].measures
        self._lift({n: h for n, h in heights.items() if n in new.spots})     # 排版这期间又改了
        gap = 28 * self.look[1] / 36
        top = page.systems[r].top - gap if r else 0
        bottom = page.systems[r + 1].top - gap if r + 1 < len(page.systems) else page.height
        self.patches[place] = new.image, self._picture(new.image), top, bottom, down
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
                self.images[i] = self._picture(page.image, page.stretch)
            c.delete(f"page{i}")
            c.create_image(0, page.top, image=self.images[i], anchor="nw", tags=f"page{i}")
            for (p, _), (_, image, top, bottom, down) in self.patches.items():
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
        if zoom == self.zoom:
            return
        factor, self.zoom = zoom / self.zoom, zoom
        self.app.staff_zoom = zoom
        self.close_entry()
        c, middle = self.canvas, self.canvas.winfo_height() / 2
        # 重新排版要一两秒，先把现在的图片拉大或缩小，画面中间的地方不动
        center, at = (c.canvasy(0) + middle) * factor, 0
        for i, page in enumerate(self.pages):
            if page:
                page.resize(factor)
                page.top = at
                at += page.height
        self.patches = {place: (data, self._picture(data, self.pages[place[0]].stretch), top * factor, bottom * factor, down * factor)
                        for place, (data, _, top, bottom, down) in self.patches.items() if self.pages[place[0]]}
        self.images.clear()
        if at:
            self.keep, self.beats = None, {}
            c.configure(scrollregion=(0, 0, self.look[0], at))
            c.yview_moveto(max(0, center - middle) / at)
            self._trace()
            self._show(fresh=True)
        self.engrave_soon(250)
        self.app.tell(t("大小 {percent}", percent=f"{zoom:.0%}"))

    def _picture(self, data, stretch=1):
        """画布上用的图片。"""
        if stretch == 1:
            return tk.PhotoImage(master=self.canvas, data=data)
        picture, ready = Image.open(BytesIO(data)).convert("RGB"), BytesIO()
        picture.resize((max(round(picture.width * stretch), 1), max(round(picture.height * stretch), 1)), Image.Resampling.BILINEAR).save(ready, "PPM")
        return tk.PhotoImage(master=self.canvas, data=ready.getvalue(), format="ppm")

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
        self.following = False               # 自己翻的时候不要拉回去；播放到看得见的地方再接着跟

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
    def retime(self):
        """旋律重新读过了，光标走的路也要重新算。"""
        if self.pages:
            self._trace()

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

    def move_to(self, seconds, follow=False):
        """移动播放光标；follow 时画面跟着翻。只有播放的时候才画出来。"""
        place = self._place_at(seconds)
        c = self.canvas
        if not self.app.player.playing or not place or not self.pages[place[0]]:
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

    def __init__(self, parent, kind, command, s, paper=CARD, size=36):
        super().__init__(parent, borderwidth=0, highlightthickness=0, padx=0, pady=0, cursor="hand2")
        self.kind, self.s, self.paper, self.size = kind, s, paper, size
        self.pressed, self.over, self.usable = False, False, True
        self.bind("<Button-1>", lambda e: self.usable and command())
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
        size = round(self.size * self.s)
        self.image = tk.PhotoImage(master=self, data=_draw_key(self.kind, ink, back, shade(self.paper), size))
        self.configure(image=self.image, background=shade(self.paper))


# 播放按钮上的图案
SHAPES = {
    "play": '<path d="M13 9.5v17L27 18z"/>', "pause": '<path d="M12 10h4.2v16H12zM19.8 10H24v16h-4.2z"/>',
    "first": '<path d="M10 11h2.6v14H10zM26 11v14L14.5 18z"/>', "back": '<path d="M17.5 11.5v13L8 18zM27.5 11.5v13L18 18z"/>',
    "next": '<path d="M8.5 11.5v13L18 18zM18.5 11.5v13L28 18z"/>',
    "loop": '<path d="M11 19v-2.5a3.5 3.5 0 0 1 3.5-3.5H23" fill="none" stroke-width="2.2"/><path d="M22 8.6v8.8L27.4 13z" stroke="none"/>'
            '<path d="M25 17v2.5a3.5 3.5 0 0 1-3.5 3.5H13" fill="none" stroke-width="2.2"/><path d="M14 18.6v8.8L8.6 23z" stroke="none"/>',
}


@lru_cache(256)
def _draw_key(kind, ink, back, paper, size):
    """按钮的图片（PNG）。"""
    if kind in SHAPES:
        shape = f'<g fill="{ink}" stroke="{ink}" stroke-width="0">{SHAPES[kind]}</g>'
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
    return bytes(resvg_py.svg_to_bytes(
        svg_string=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 36 36">'
                   f'<rect width="36" height="36" rx="8" fill="{back}"/>{shape}</svg>', background=paper, skip_system_fonts=True))
