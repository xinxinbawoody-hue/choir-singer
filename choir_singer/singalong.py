"""跟唱打分的那一块，放在“跟唱练习”窗口里：要唱的音一格一格走过来，自己唱的画成一条线，唱完有分数。

声音只用来听音高，不录下来，也不上传。
"""
import tkinter as tk
from bisect import bisect_right
from functools import lru_cache

import customtkinter as ctk
import numpy as np
import skia

from . import pastsings, pitch, settings
from .drawing import _image, _rgb
from .i18n import t
from .system import Picture, density
from .theme import ACCENT, CARD, EDGE, FONT, INK, PAGE, PRESSED, QUIET, SOFT, on_recolor, shade

COLORS = {"right": ("#2E9E5B", "#54C784"), "high": ("#D9822B", "#F0A65A"), "low": ("#3B7DD8", "#79ACF2"), "wrong": ("#CF3F4F", "#F07A87"),
          "missed": ("#8A94A6", "#97A2B5")}
NAMES = {"right": "准", "high": "偏高", "low": "偏低", "wrong": "唱成了别的音", "missed": "没唱到"}
WIDE, HIGH = 400, 140                        # 画着音的那一块多大
PACE, LINE = 72, .28                         # 一秒走多远；现在唱到的地方在左边几分之几
FRAME = 40                                   # 隔几毫秒画一次


# ---------- 画 ----------
@lru_cache
def _font(size, bold=False):
    return skia.Font(skia.Typeface(FONT, skia.FontStyle.Bold() if bold else skia.FontStyle.Normal()), size)


def _ink(color, part=1.0, **more):
    return skia.Paint(AntiAlias=True, Color=skia.ColorSetA(skia.Color(*_rgb(color)), round(255 * part)), **more)


def _board(s):
    """一块空的画面，坐标按 WIDE × HIGH 算。"""
    k = s * density()
    pixels = np.empty((round(HIGH * s) * density(), round(WIDE * s) * density(), 4), np.uint8)
    canvas = skia.Surface(pixels, colorType=skia.kRGBA_8888_ColorType).getCanvas()
    canvas.clear(skia.Color(*_rgb(shade(CARD))))
    canvas.scale(k, k)
    canvas.drawRoundRect(skia.Rect(0, 0, WIDE, HIGH), 8, 8, _ink(shade(PAGE)))
    canvas.clipRRect(skia.RRect.MakeRectXY(skia.Rect(0, 0, WIDE, HIGH), 8, 8), True)
    return pixels, canvas


def _said(canvas, words, x, y, size, color, bold=False, middle=True):
    font = _font(size, bold)
    canvas.drawString(words, x - font.measureText(words) / 2 if middle else x, y, font, _ink(color))


def _shape(c, kind, x, y, w):
    """谱子上唱过的音是哪个样子：绿点、朝上朝下的三角、叉、空心的圈。"""
    color = shade(COLORS[kind])
    if kind in ("high", "low"):
        up, path = 1 if kind == "high" else -1, skia.Path()
        path.addPoly([skia.Point(x - w, y + .8 * w * up), skia.Point(x + w, y + .8 * w * up), skia.Point(x, y - .9 * w * up)], True)
        c.drawPath(path, _ink(color))
    elif kind == "wrong":
        for way in 1, -1:
            c.drawLine(x - .8 * w, y - .8 * w * way, x + .8 * w, y + .8 * w * way, _ink(color, StrokeWidth=.5 * w, StrokeCap=skia.Paint.kRound_Cap))
    elif kind == "right":
        c.drawCircle(x, y, .8 * w, _ink(color))
    else:
        c.drawCircle(x, y, .75 * w, _ink(color, Style=skia.Paint.kStroke_Style, StrokeWidth=1.6))


def legend(s, ground, more=""):
    """图例：每种记号是什么意思，排成一行。ground 是底色，more 是最后再说一句。"""
    font, k, said = _font(12), s * density(), [(kind, t(NAMES[kind])) for kind in pitch.KINDS]
    wide = sum(18 + font.measureText(words) + 14 for _, words in said) - 14 + (font.measureText(more) + 18 if more else 0) + 2
    pixels = np.empty((round(22 * s) * density(), round(wide * s) * density(), 4), np.uint8)
    c = skia.Surface(pixels, colorType=skia.kRGBA_8888_ColorType).getCanvas()
    c.clear(skia.Color(*_rgb(shade(ground))))
    c.scale(k, k)
    x = 1
    for kind, words in said:
        _shape(c, kind, x + 6, 11, 5.5)
        _said(c, words, x + 18, 15.5, 12, shade(INK), middle=False)
        x += 18 + font.measureText(words) + 14
    if more:
        _said(c, more, x + 4, 15.5, 12, shade(SOFT), middle=False)
    return _image(pixels)


def view_of(notes, now, before=None):
    """画面里看得见哪些音，和高低的范围 (中间, 多宽)。before 是上一次的范围：慢慢地移，不会一下跳过去。"""
    seen = [n for n in notes if n.end > now - LINE * WIDE / PACE - 1 and n.start < now + (1 - LINE) * WIDE / PACE + 1]
    if not seen:
        return [], before
    low, high = min(n.midi for n in seen), max(n.midi for n in seen)
    want = (low + high) / 2, max(high - low, 7) + 5
    return seen, tuple(a + (b - a) * .12 for a, b in zip(before, want)) if before else want


def lane(s, notes, now, reach, kinds, frames=(), late=0.0):
    """要唱的音和自己的声音。reach 是 view_of 给的范围，kinds 是 {音的 id: 唱得怎么样}。"""
    pixels, c = _board(s)
    if not notes and not reach:
        _said(c, t("先在上面选你唱哪个声部"), WIDE / 2, HIGH / 2 + 5, 13, shade(SOFT))
    if not reach:
        return _image(pixels)
    step = min((HIGH - 22) / reach[1], 15)
    x, y = lambda at: LINE * WIDE + (at - now) * PACE, lambda midi: HIGH / 2 - 7 - (midi - reach[0]) * step
    tall = max(min(1.1 * step, 14), 7)
    for midi in range(int(reach[0] - reach[1]), int(reach[0] + reach[1]) + 1):
        if midi % 12 in (0, 2, 4, 5, 7, 9, 11):
            c.drawLine(0, y(midi), WIDE, y(midi), _ink(shade(EDGE), .55))
    for n in notes:
        kind, left = kinds.get(id(n)), x(n.start) + 1
        wide = max(x(n.end) - left - 1, 4)
        paint = _ink(shade(COLORS[kind]), .5) if kind else _ink(shade(ACCENT), .8 if n.start <= now < n.end else .35)
        c.drawRoundRect(skia.Rect.MakeXYWH(left, y(n.midi) - tall / 2, wide, tall), tall / 2, tall / 2, paint)
        if n.lyric:
            _said(c, n.lyric, left + min(wide / 2, 24), y(n.midi) + tall / 2 + 13, 12, shade(INK))
    c.drawLine(LINE * WIDE, 6, LINE * WIDE, HIGH - 6, _ink(shade(ACCENT), StrokeWidth=1.8))
    before = None
    for at, midi, _ in frames:
        at -= late
        if midi is None or at > now + .3:
            before = None
            continue
        want = next((n for n in notes if n.start <= at < n.end), None)
        near = want.midi if want else reach[0]
        off = pitch.folded(midi - near)
        spot = x(at), y(near + off)
        if before and 0 < spot[0] - before[0] < PACE / 4:
            c.drawLine(*before, *spot, _ink(shade(COLORS[kind_of(off) if want else "missed"]), StrokeWidth=3.2, StrokeCap=skia.Paint.kRound_Cap))
        before = spot
    if before:
        c.drawCircle(*before, 4.5, _ink(shade(INK)))
    return _image(pixels)


def kind_of(off):
    """差 off 个半音算什么。"""
    return "right" if abs(off) <= pitch.RIGHT else "wrong" if abs(off) > pitch.WRONG else "high" if off > 0 else "low"


def report(s, results, past=None):
    """唱完了：左边一个圈里是分数，右边是准的、偏高偏低的各有多少。past 是以前存下来的那一次。"""
    pixels, c = _board(s)
    score = past["total"] if past else pitch.total(results)
    color = shade(COLORS["right" if score >= 80 else "high" if score >= 60 else "wrong"])
    ring = skia.Rect.MakeXYWH(20, 22, 96, 96)
    c.drawOval(ring, _ink(shade(EDGE), Style=skia.Paint.kStroke_Style, StrokeWidth=9))
    c.drawArc(ring, -90, 3.6 * score, False, _ink(color, Style=skia.Paint.kStroke_Style, StrokeWidth=9, StrokeCap=skia.Paint.kRound_Cap))
    _said(c, str(score), 68, 79, 30, shade(INK), True)
    _said(c, t("分"), 68, 95, 11, shade(SOFT))
    kinds = [x[4] for x in past["notes"]] if past else [r.kind for r in results]
    count = {kind: kinds.count(kind) for kind in pitch.KINDS}
    count = {kind: n for kind, n in count.items() if n}
    left, wide = 142, WIDE - 142 - 20
    lean = past["lean"] if past else pitch.lean(results)
    said = abs(lean) >= 15
    top = 22 if said else 32
    c.save()
    c.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(left, top, wide, 11), 5.5, 5.5), True)
    at = left
    for kind, n in count.items():
        size = wide * n / len(kinds)
        c.drawRect(skia.Rect.MakeXYWH(at, top, size - 1.5, 11), _ink(shade(COLORS[kind])))
        at += size
    c.restore()
    for k, (kind, n) in enumerate(count.items()):
        x, y = left + k % 2 * wide / 2, top + 34 + k // 2 * 21
        _shape(c, kind, x + 5, y - 4.5, 5.5)
        _said(c, f"{t(NAMES[kind])} {n}", x + 16, y, 12.5, shade(INK), middle=False)
    if said:
        _said(c, (t("整体偏高 {cents} 音分", cents=lean) if lean > 0 else t("整体偏低 {cents} 音分", cents=-lean)), left, HIGH - 12, 12, shade(SOFT), middle=False)
    return _image(pixels)


def when(past, short=False):
    """这次是哪天几点唱的。"""
    year, month, day, clock = pastsings.when(past)
    said = t("{month} 月 {day} 日 {clock}", month=month, day=day, clock=clock)
    return said if short else t("{when}，{part}。", when=said, part=past["part"])


# ---------- 界面 ----------
class Scorer(ctk.CTkFrame):
    """跟唱打分的那一块。panel 是它所在的排练窗口：唱哪一条线问它要。"""

    def __init__(self, parent, app, panel):
        super().__init__(parent, fg_color=CARD, corner_radius=12)
        self.app, self.work, self.panel, self.ear, self.results = app, app.work, panel, None, []
        self.late = settings.get("late")
        self.late = self.late if isinstance(self.late, float) and -.1 < self.late < .8 else pitch.LATE
        self.seen, self.tries, self.waiting, self.reach, self.drawn, self.gone, self.photo = 0, 1, 0, None, None, False, None
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(10, 8))
        app._label(top, t("听我唱得准不准"), 14, True).pack(side="left")
        self.names, self.mic = [t("电脑默认的")], settings.get("microphone")
        self.mics = app._menu(top, self.names, 0, 200, self._listen_to)
        self.mics.pack(side="right")
        app._label(top, t("麦克风"), 12, color=SOFT).pack(side="right", padx=(0, 8))
        self.s = ctk.ScalingTracker.get_window_scaling(self)
        self.board = tk.Label(self, borderwidth=0, highlightthickness=0, background=shade(CARD))
        self.board.pack(padx=14)
        self.legend = tk.Label(self, borderwidth=0, highlightthickness=0, background=shade(CARD))
        self.legend.pack(anchor="w", padx=14, pady=(8, 0))
        self._explain()
        self.words = app._label(self, t("请戴耳机，不然麦克风会把伴奏也听进去。声音只用来听音高，不会录下来，也不会上传。"), 12, color=SOFT, wraplength=WIDE, justify="left")
        self.words.pack(anchor="w", padx=14, pady=(8, 0))
        self.places = ctk.CTkFrame(self, fg_color="transparent", width=1, height=1)
        self.places.pack(anchor="w", padx=11)
        line = ctk.CTkFrame(self, fg_color="transparent")
        line.pack(fill="x", padx=14, pady=(10, 14))
        self.button = app._button(line, t("开始跟唱"), self.toggle, main=True, width=130)
        self.button.pack(side="left")
        app._button(line, t("从头开始"), self.again, width=90).pack(side="left", padx=10)
        self.guide = ctk.CTkCheckBox(line, text=t("小声放我的声部"), font=app._font(12), text_color=INK, border_color=EDGE, fg_color=ACCENT, hover_color=PRESSED,
                                     checkbox_width=18, checkbox_height=18, corner_radius=5, border_width=2, command=self._guide)
        self.guide.pack(side="right")
        if settings.get("guide"):
            self.guide.select()
        on_recolor(self.board, self._recolor)
        self._show()
        self.heard = []                      # 找麦克风要一会儿：在后台找，界面不用等
        app.player._do(lambda: self.heard.append(pitch.microphones()))
        self.after(50, self._found)
        self.after(FRAME, self._tick)

    def _found(self):
        if not self.heard:
            self.after(100, self._found)
            return
        self.names = [t("电脑默认的")] + [name for _, name in self.heard[0]]
        self.mic = self.mic if self.mic in self.names[1:] else None
        self.mics.configure(values=self.names, command=lambda value: self._listen_to(self.names.index(value)))
        self.mics.set(self.mic or self.names[0])

    @property
    def row(self):
        """唱的是哪一条线：一个人一次只能唱一条。"""
        keys = self.work.mine
        return next((row for row in self.app.rows if row.line.key in keys and not row.line.piano and row.line.notes), None) if self.app.work is self.work else None

    @property
    def notes(self):
        row = self.row
        return [n for n in row.line.notes if not n.spoken] if row else []

    def _listen_to(self, i):
        self.stop()
        self.mic = self.names[i] if i else None
        settings.put("microphone", self.mic)

    def _guide(self):
        settings.put("guide", bool(self.guide.get()))
        if self.ear:
            self._hush()

    def _hush(self):
        """自己的声部不放，或者小声放；别的声部照常。"""
        self.work.hush = .3 if self.guide.get() else 0.0
        self.panel.level_out()

    # ---------- 开始和停下 ----------
    def toggle(self):
        self.stop() if self.ear else self.start()

    def again(self):
        """从头唱一遍。"""
        self.stop()
        self.app._seek(0)
        self.start()

    def clear(self):
        """换了声部，或者要重新唱：上次的分数收起来。"""
        self.results, self.drawn, self.reach = [], None, None
        for old in self.places.winfo_children():
            old.destroy()
        self.places.configure(width=1, height=1)
        self.app.staff.show_sung([])
        self.panel.after(1, self.panel.grow)

    def start(self):
        app, player = self.app, self.app.player
        if app.work is not self.work or app.silent or not app.mixer.tracks:
            return
        if not self.panel.one():
            self.panel.remind()
            return
        if player.playing or player.starting:
            player.pause()

        def now():
            """现在播放到第几秒、放多快；还没开始，或者在数拍子，就是 None。"""
            return (player.seconds, player.speed) if player.playing and not player.counting else None
        self.panel.calm()
        self.clear()
        self.ear = ear = pitch.Ear(now)
        self.seen, self.tries, self.waiting = 0, 1, 0
        self._hush()
        if app.view != "staff":              # 记号画在五线谱上
            app.show_view("staff")
        self.words.configure(text=t("正在听……唱高或唱低一个八度都可以。"))
        self.button.configure(text=t("停下来看分数"))
        app.toggle()                         # 声卡先打开，再打开麦克风：都在播放的那个后台线程里，按顺序来
        player._do(lambda: ear.open(self.mic))

    def stop(self):
        ear, self.ear = self.ear, None
        if not ear:
            return
        app = self.app
        ear.closed.set()
        app.player._do(ear.close)            # 关麦克风也在那个后台线程里，界面不用等
        if app.player.playing or app.player.starting:
            app.player.pause()
        self.work.hush = None
        if app.work is self.work:
            self.panel.level_out()
        self.results, frames, notes = [], list(ear.frames), self.notes
        if notes:
            self._late(notes, frames)
            self.results = pitch.judge(notes, frames, self.late * app.player.speed)
            app.staff.show_sung(self.results)
            if pastsings.save(app.document, app.path.stem, self.row.line, self.results):
                app.tell(t("成绩存好了，记号留在谱子上，按 Esc 收起。想再看，点“以前的成绩”"))
        if self.gone:                        # 窗口已经关掉了：不用再写分数
            return
        self.button.configure(text=t("开始跟唱"))
        self._report()

    def look_back(self, past):
        """看以前的一次：分数、该练的地方，记号画到谱子上。"""
        self.stop()
        rows = [row for row in self.app.rows if not row.line.piano and row.line.name == past["part"]]
        if not rows:
            self.words.configure(text=t("现在的谱子里没有“{part}”这个声部了", part=past["part"]))
            return
        self.panel.be(rows[0].line.key)
        self.clear()
        self.results = pastsings.again(self.app.document, rows[0].line, past)
        if self.app.view != "staff":
            self.app.show_view("staff")
        self.app.staff.show_sung(self.results)
        self._report(past)

    def _late(self, notes, frames):
        """听出来晚多少，下次一开始就用。谱子上的时间放慢了，晚的也跟着变少。"""
        late = pitch.lateness(notes, frames)
        if late is not None:
            self.late = late / self.app.player.speed
            settings.put("late", self.late)

    def destroy(self):
        self.gone = True
        self.stop()                          # 记号留在谱子上，按 Esc 收起
        super().destroy()

    def _tick(self):
        if self.gone or not self.winfo_exists():
            return
        if self.ear:
            self._listen()
        if not self.results or self.ear:     # 分数留在那里，直到下一次开始
            self._show()
        self.after(FRAME, self._tick)

    def _listen(self):
        """正在听：看看有没有出毛病，刚唱过的音画上记号。"""
        ear, player = self.ear, self.app.player
        if self.app.work is not self.work or not self.row:       # 换到别的谱子去了，或者这个声部没有了
            self.stop()
            return
        if ear.trouble or ear.stalled:
            self.stop()
            self.words.configure(text=t("麦克风没有声音。请看看它插好没有，电脑的隐私设置里有没有允许使用麦克风。"))
            return
        self.waiting += 1
        if not player.playing and not player.starting and self.waiting > 500 / FRAME or player.trouble:
            self.stop()                      # 放完了，或者按了暂停
            return
        if len(ear.frames) - self.seen > 20:
            self.seen, frames, notes = len(ear.frames), list(ear.frames), self.notes
            if len(frames) > 100 * self.tries:               # 每台电脑、每副耳机晚多少都不一样：边唱边量
                self.tries += 1
                self._late(notes, frames)
            late = self.late * player.speed
            self.results = pitch.judge([n for n in notes if n.end < frames[-1][0] - late], frames, late)
            self.app.staff.show_sung(self.results)

    # ---------- 看得见的 ----------
    def _explain(self):
        self.legend.photo = Picture(legend(self.s, CARD), self.legend)
        self.legend.configure(image=self.legend.photo, background=shade(CARD))

    def _recolor(self):
        self.board.configure(background=shade(CARD))
        self._explain()
        self.drawn = None
        if self.results and not self.ear:
            self._put(report(self.s, self.results))

    def _show(self):
        """现在的这一帧。没有在动就不用重画。"""
        app = self.app
        if app.work is not self.work or not app.score:
            return
        now, ear = app.live_time(), self.ear
        notes = self.notes
        seen, reach = view_of(notes, now, self.reach if app.sounding else None)
        key = now, len(notes), app.document.version, bool(ear)
        if key == self.drawn and not ear:
            return
        self.reach, self.drawn = reach, key
        frames, late = (), self.late * app.player.speed
        if ear:
            frames = list(ear.frames)
            frames = frames[bisect_right([at for at, *_ in frames[-260:]], now - 3) + max(len(frames) - 260, 0):]
        self._put(lane(self.s, seen, now, reach, {id(r.note): r.kind for r in self.results}, frames, late))

    def _put(self, picture):
        if self.photo is None or self.photo.size != picture.size:
            self.photo = Picture(picture, self.board)
            self.board.configure(image=self.photo)
        else:
            self.photo.paste(picture)

    def _report(self, past=None):
        """唱完了：分数，和最该练的几个地方。past 是以前存下来的那一次。"""
        results = self.results
        if past and not results:
            self._put(report(self.s, results, past))
            self.words.configure(text=when(past) + t("谱子改过了，那次的记号对不上，只剩分数。"))
            self.panel.after(1, self.panel.grow)
            return
        if not results:
            self.words.configure(text=t("还没有听到你唱的音。跟着放出来的声音唱久一点再停。"))
            self.drawn = None
            return
        self._put(report(self.s, results, past))
        bars = {}                            # 每小节丢了多少分
        for r in results:
            if r.kind != "right":
                bars.setdefault(self.app.document.place.get(r.note.ref, (0, -1))[1], []).append(r)
        worst = sorted((m for m in bars if m >= 0), key=lambda m: -sum((1 - r.points) * min(r.note.end - r.note.start, 2) for r in bars[m]))[:4]
        self.words.configure(text=(when(past) if past else "") + (t("先练这几个地方（点一下就翻过去）：") if worst else t("每个音都准！")))
        for k, m in enumerate(sorted(worst)):
            kinds = [r.kind for r in bars[m]]
            most = max(set(kinds), key=kinds.count)
            note = bars[m][0].note
            ctk.CTkButton(self.places, text="●  " + t("第 {number} 小节：{what}", number=self.app.score.bars[self.app._bar_at(note.start)][1], what=t(NAMES[most])), height=30,
                          width=194, corner_radius=8, anchor="w", fg_color=QUIET, hover_color=EDGE, text_color=COLORS[most], font=self.app._font(12),
                          command=lambda note=note: self.app.go_to(note.start, note.ref)).grid(row=k // 2, column=k % 2, padx=3, pady=(6, 0))
        self.panel.after(1, self.panel.grow)
