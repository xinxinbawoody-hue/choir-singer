"""跟唱打分：戴上耳机跟着唱自己的声部，谱子上马上看得见哪里偏高、偏低，唱完有分数。声音只用来听音高，不录下来，也不上传。"""
import tkinter as tk

import customtkinter as ctk

from . import pitch, rehearse, settings
from .document import pitch_name
from .i18n import t
from .popup import Dialog, close
from .theme import ACCENT, CARD, EDGE, FONT, INK, PRESSED, SOFT, shade

COLORS = {"right": ("#2E9E5B", "#54C784"), "high": ("#D9822B", "#F0A65A"), "low": ("#3B7DD8", "#79ACF2"), "wrong": ("#CF3F4F", "#F07A87"),
          "missed": ("#8A94A6", "#97A2B5")}
NAMES = {"right": "准", "high": "偏高", "low": "偏低", "wrong": "唱成了别的音", "missed": "没唱到"}
WIDE, HIGH = 330, 54                         # 指针那一条多大


def choices(app):
    """能选哪些声部：[(名字, 唱哪一行)]。同时有几条线的声部要分开选，一个人只能唱一条。"""
    return [(row.line.name, row.line.key) for row in app.rows if not row.line.piano and row.line.notes]


def show(app):
    old = getattr(app, "singalong", None)
    if old and old.winfo_exists():
        old.lift()
        old.focus_set()
        return old
    app.singalong = Panel(app)
    return app.singalong


class Panel(Dialog):
    def __init__(self, app):
        super().__init__(app)
        self.app, self.work, self.ear, self.results, self.late = app, app.work, None, [], settings.get("late")
        self.late = self.late if isinstance(self.late, float) and -.1 < self.late < .8 else pitch.LATE
        self.seen, self.waiting, self.before = 0, 0, app.work.mine
        self.gone, self.fifths = False, app.document.fifths()
        self.title(t("跟唱打分"))
        self.transient(app)
        self.resizable(False, False)
        self.geometry(f"+{app.winfo_rootx() + max(app.winfo_width() - 520, 40)}+{app.winfo_rooty() + 90}")
        page = ctk.CTkFrame(self, fg_color="transparent")
        page.pack(padx=26, pady=20)
        self.found = choices(app)
        mine = next((i for i, (_, key) in enumerate(self.found) if key in app.work.mine), 0)
        self.who = app._menu(page, [name for name, _ in self.found], mine, 230, lambda i: self._pick(i))
        self.pick = mine
        app._label(page, t("我唱"), 14, True).grid(row=0, column=0, sticky="e", padx=(0, 12), pady=7)
        self.who.grid(row=0, column=1, sticky="w")
        self.microphones = [t("电脑默认的")] + [name for _, name in pitch.microphones()]
        last = settings.get("microphone")
        self.mic = last if last in self.microphones[1:] else None
        app._label(page, t("麦克风")).grid(row=1, column=0, sticky="e", padx=(0, 12), pady=7)
        app._menu(page, self.microphones, self.microphones.index(self.mic) if self.mic else 0, 230, self._listen_to).grid(row=1, column=1, sticky="w")
        self.guide = ctk.CTkCheckBox(page, text=t("我的声部也小声放出来"), font=app._font(), text_color=INK, border_color=EDGE, fg_color=ACCENT,
                                     hover_color=PRESSED, checkbox_width=20, checkbox_height=20, corner_radius=5, border_width=2, command=self._guide)
        self.guide.grid(row=2, column=1, sticky="w", pady=5)
        if settings.get("guide"):
            self.guide.select()
        k = ctk.ScalingTracker.get_window_scaling(self)
        self.k = k
        self.meter = tk.Canvas(page, width=round(WIDE * k), height=round(HIGH * k), highlightthickness=0, borderwidth=0, background=shade(CARD))
        self.meter.grid(row=3, column=0, columnspan=2, pady=(10, 4))
        self.score = app._label(page, "", 13, wraplength=360, justify="left")
        self.score.grid(row=4, column=0, columnspan=2, sticky="w")
        self.places = ctk.CTkFrame(page, fg_color="transparent", width=1, height=1)
        self.places.grid(row=5, column=0, columnspan=2, sticky="w")
        app._label(page, t("请戴耳机，不然麦克风会把伴奏也听进去。唱高或唱低一个八度都可以。声音只用来听音高，不会录下来，也不会上传。"), 12, color=SOFT,
                   wraplength=360, justify="left").grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))
        buttons = ctk.CTkFrame(page, fg_color="transparent")
        buttons.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        self.button = app._button(buttons, t("开始跟唱"), self.toggle, main=True, width=120)
        self.button.pack(side="right")
        app._button(buttons, t("从头开始"), self.again, width=100).pack(side="right", padx=10)
        self.bind("<Escape>", lambda e: close(app) or self.destroy())
        self.bind("<space>", lambda e: (self.toggle(), "break")[1])
        self.bind("<Destroy>", lambda e: e.widget is self and self._leave(), add="+")
        self._draw()

    @property
    def row(self):
        key = self.found[self.pick][1]
        return next((row for row in self.app.rows if row.line.key == key), None)

    def _pick(self, i):
        self.stop()
        self.pick = i

    def _listen_to(self, i):
        self.stop()
        self.mic = self.microphones[i] if i else None
        settings.put("microphone", self.mic)

    def _guide(self):
        settings.put("guide", bool(self.guide.get()))
        if self.ear:
            self._hush()

    def _hush(self):
        """自己的声部不放，或者小声放；别的声部照常。"""
        self.app.work.hush = .3 if self.guide.get() else 0.0
        self.app.rehearse((self.found[self.pick][1],))

    # ---------- 开始和停下 ----------
    def toggle(self):
        self.stop() if self.ear else self.start()

    def again(self):
        """从头唱一遍。"""
        self.stop()
        self.app._seek(0)
        self.start()

    def start(self):
        app, player = self.app, self.app.player
        if app.work is not self.work or not self.row or app.blocked or not app.mixer.tracks:
            return
        if player.playing or player.starting:
            player.pause()

        def now():
            """现在播放到第几秒、放多快；还没开始，或者在数拍子，就是 None。"""
            return (player.seconds, player.speed) if player.playing and not len(player.lead) else None
        self.ear = ear = pitch.Ear(now)
        self.results, self.seen, self.waiting, self.before = [], 0, 0, self.work.mine
        app.staff.show_sung([])
        self._hush()
        if app.view != "staff":              # 记号画在五线谱上
            app.show_view("staff")
        for old in self.places.winfo_children():
            old.destroy()
        self.score.configure(text=t("正在听……"))
        self.button.configure(text=t("停下来看分数"))
        app.toggle()                         # 声卡先打开，再打开麦克风：都在播放的那个后台线程里，按顺序来
        player._do(lambda: ear.open(self.mic))
        self._tick()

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
            app.rehearse(self.before)
        else:
            self.work.mine = self.before
        if self.gone:                        # 窗口已经关掉了：不用再写分数
            return
        self.button.configure(text=t("开始跟唱"))
        row = self.row if app.work is self.work else None
        if row:
            late = pitch.lateness(row.line.notes, ear.frames)
            if late is not None:             # 这次听出来晚多少，下次一开始就用。谱子上的时间放慢了，晚的也跟着变少
                self.late = late / app.player.speed
                settings.put("late", self.late)
            self.results = pitch.judge(row.line.notes, ear.frames, self.late * app.player.speed)
            app.staff.show_sung(self.results)
            self._report()
        self._draw()

    def _leave(self):
        self.gone = True
        self.stop()
        if self.app.winfo_exists() and self.app.score and self.app.work is self.work:
            self.app.staff.show_sung([])

    def _tick(self):
        """每秒十次：移动指针，刚唱过的音画上记号。"""
        ear = self.ear
        if not ear or not self.winfo_exists():
            return
        if self.app.work is not self.work or not self.row:       # 换到别的谱子去了，或者这个声部没有了
            self.stop()
            return
        if ear.trouble or ear.stalled:
            self.stop()
            self.score.configure(text=t("麦克风没有声音。请看看它插好没有，电脑的隐私设置里有没有允许使用麦克风。"))
            return
        player = self.app.player
        self.waiting += 1
        if not player.playing and not player.starting and self.waiting > 5 or player.trouble:
            self.stop()                      # 放完了，或者按了暂停
            return
        self._draw()
        if len(ear.frames) - self.seen > 20:
            self.seen = len(ear.frames)
            late = self.late * player.speed
            done = ear.frames[-1][0] - late
            notes = [n for n in self.row.line.notes if n.end < done]
            self.results = pitch.judge(notes, list(ear.frames), late)
            self.app.staff.show_sung(self.results)
        self.after(100, self._tick)

    # ---------- 看得见的 ----------
    def _draw(self):
        """指针：中间是准，往左偏低，往右偏高。"""
        c, k = self.meter, self.k
        c.delete("all")
        wide, high = WIDE * k, HIGH * k
        middle, line, reach = wide / 2, high * .72, wide * .42
        c.create_line(middle - reach, line, middle + reach, line, fill=shade(EDGE), width=2 * k)
        c.create_line(middle - pitch.RIGHT * reach, line, middle + pitch.RIGHT * reach, line, fill=shade(COLORS["right"]), width=5 * k)
        font = lambda size: (FONT, round(-size * k))
        c.create_text(middle - reach, line - 14 * k, text=t("偏低"), fill=shade(SOFT), font=font(11))
        c.create_text(middle + reach, line - 14 * k, text=t("偏高"), fill=shade(SOFT), font=font(11))
        ear = self.ear
        midi = ear.latest[0] if ear else None
        want = None
        if ear and self.row:
            at = self.app.player.seconds - self.late * self.app.player.speed
            want = next((n.midi for n in self.row.line.notes if n.start <= at < n.end and not n.spoken), None)
        words = "  ".join(filter(None, [t("要唱 {name}", name=pitch_name(want, self.fifths)) if want is not None else "", t("你唱 {name}", name=pitch_name(round(midi), self.fifths)) if midi is not None else ""]))
        c.create_text(middle, line - 24 * k, text=words, fill=shade(INK), font=font(14))
        if midi is not None and want is not None:
            off = pitch.folded(midi - want)
            x = middle + max(-1, min(off, 1)) * reach
            color = shade(COLORS["right" if abs(off) <= pitch.RIGHT else "wrong" if abs(off) > pitch.WRONG else "high" if off > 0 else "low"])
            c.create_oval(x - 7 * k, line - 7 * k, x + 7 * k, line + 7 * k, fill=color, outline=shade(CARD), width=2 * k)

    def _report(self):
        """唱完了：分数，和最该练的几个地方。"""
        results = self.results
        if not results:
            self.score.configure(text=t("还没有听到能打分的音。跟着放出来的声音唱久一点再停。"))
            return
        count = {kind: sum(r.kind == kind for r in results) for kind in pitch.KINDS}
        words = t("{score} 分（一共 {count} 个音）", score=pitch.total(results), count=len(results)) + "\n" + "  ".join(
            f"{t(NAMES[kind])} {n}" for kind, n in count.items() if n)
        lean = pitch.lean(results)
        if abs(lean) >= 15:
            words += "\n" + (t("整体偏高 {cents} 音分（100 音分是一个半音）", cents=lean) if lean > 0 else t("整体偏低 {cents} 音分（100 音分是一个半音）", cents=-lean))
        self.score.configure(text=words)
        bars = {}                            # 每小节丢了多少分
        for r in results:
            if r.kind != "right":
                bars.setdefault(self.app.document.place.get(r.note.ref, (0, -1))[1], []).append(r)
        worst = sorted((m for m in bars if m >= 0), key=lambda m: -sum((1 - r.points) * min(r.note.end - r.note.start, 2) for r in bars[m]))[:5]
        if worst:
            self.app._label(self.places, t("先练这几个地方（点一下就翻过去）："), 12, color=SOFT).pack(anchor="w", pady=(6, 2))
        for m in sorted(worst):
            kinds = [r.kind for r in bars[m]]
            most = max(set(kinds), key=kinds.count)
            note = bars[m][0].note
            self.app._button(self.places, t("第 {number} 小节：{what}", number=self.app.score.bars[self.app._bar_at(note.start)][1], what=t(NAMES[most])),
                             lambda note=note: self.app.go_to(note.start, note.ref), width=180).pack(anchor="w", pady=2)
