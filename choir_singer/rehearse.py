"""跟唱练习：选“我是男低音”，自己的声部在谱子上突出，声音可以突出、只放自己的，或者不放自己的；同一个窗口里还能跟唱打分。

只影响看和听，不改谱子，也不进导出的音频。
"""
from tkinter import messagebox

import customtkinter as ctk
import numpy as np

from . import draft, pastsings, settings, showing, singalong
from .choice import Choice
from .i18n import t
from .mixer import SR
from .popup import Dialog, Popup, close
from .theme import ACCENT, EDGE, INK, ON_ACCENT, PRESSED, QUIET, QUIET_PRESSED, SOFT

SOFTER = .35                                 # 别的声部先放多响
SPEEDS = 50, 100
WAYS = {"mine": "突出我的", "only": "只听我的", "without": "不放我的"}      # 自己的声部怎么放


def choices(app):
    """可以选哪些声部：[(名字, 有哪几行)]。一个声部分成几条线的，可以选全部，也可以只选一条。"""
    found = []
    for name, _, rows in singers(app):
        found.append((name, tuple(row.line.key for row in rows)))
        if len(rows) > 1:
            found += [("    " + row.line.name, (row.line.key,)) for row in rows]
    return found


def singers(app):
    """唱歌的声部：[(名字, 谱子里第几个, 有哪几行)]。写成“SA”一行的，算 S 和 A 两个。"""
    parts = {}
    for row in app.rows:
        if not row.line.piano:
            parts.setdefault((app._part_of(row), row.line.named), []).append(row)
    return [(named or app.document.title(p), p, rows) for (p, named), rows in parts.items()]


def mine(app, row):
    """这一行是不是自己的声部。没有在排练时都算。"""
    keys = app.work.mine
    return not keys or row.line.key in keys


def parts(app):
    """自己的声部是谱子里第几个：要在谱子上突出的。没在排练是空的。"""
    return set().union(*(app._parts_of(row) for row in app.rows if row.line.key in app.work.mine))


def way():
    now = settings.get("own")
    return now if now in WAYS else "mine"


def level():
    """突出自己的时候，别的声部多响。"""
    now = settings.get("others")
    return now if isinstance(now, (int, float)) and .05 <= now <= 1 else SOFTER


def refresh(app):
    """选的声部、怎么放或者音量变了。"""
    own, others = {"mine": (1, level()), "only": (1, 0), "without": (0, 1)}[way()]
    if app.work.hush is not None:            # 跟唱打分：自己唱，别的声部照常
        own, others = app.work.hush, 1
    for row in app.rows:
        row.back = 1 if not app.work.mine else own if mine(app, row) else others
        row.apply()


def reach(page, r, g):
    """第 r 行谱的音符和挂在下面的记号，从多高到多低。最上面的速度和排练号不算：那是大家都要看的。"""
    system = page.systems[r]
    notes = [y for _, y, k in page.spots.values() if k == r]
    hung = system.hems + [m[6] for m in page.marks if m[1] == r]
    return min(notes + [system.top - .5 * g]) - g, max([max(y, min(y + 3.5 * g, page.floor(r))) for y in notes] + hung + [system.bottom + 3 * g]) + g       # 音符下面可能还有几个重音记号


SHARED = {"words", "metronome", "rehearsal", "chord", "number"}         # 写在最上面、大家都要看的字：速度、排练号、和弦、小节号


def crown(page, r, g):
    """最上面那条五线谱上面的一截怎么变淡：符杆、强弱、连线要淡，夹在中间的速度和排练号不能淡。

    返回 ([(左, 上, 右, 下)], 到多低为止)，再往下就可以整条变淡了。"""
    system, high = page.systems[r], reach(page, r, g)[0]
    mine = [m for m in page.marks if m[1] == r]
    clear = [(m[3] - .3 * g, m[4] - .2 * g, m[5] + .3 * g, min(m[6] + .1 * g, system.top)) for m in mine if m[0] in SHARED and m[4] < system.top]
    top = min([high - 2.5 * g] + [m[4] - .3 * g for m in mine if m[0] in ("dynamics", "wedge", "octave") and m[6] < system.top + g])
    top = max(top, reach(page, r - 1, g)[1] if r else 0)
    left, right = page.left, page.left + page.width
    cuts = sorted({left, right} | {min(max(x, left), right) for box in clear for x in (box[0], box[2])})
    made = []
    for a, b in zip(cuts, cuts[1:]):
        at = top
        for low, high in sorted((y0, y1) for x0, y0, x1, y1 in clear if x0 < b and x1 > a) + [(system.top, system.top)]:
            if low > at:
                made.append((a, at, b, low))
            at = max(at, high)
    return made, system.top


def veils(page, r, found, g):
    """别的声部上面蒙的纸色：[(左, 上, 右, 下)]。found 是 bands 给的。"""
    if not found:
        return []
    made, at = crown(page, r, g)
    if found[0][0] < at:                     # 自己就是最上面的
        made, at = [], found[0][0]
    for a, b in found + [(reach(page, r, g)[1],) * 2]:
        if a > at:
            made.append((page.left, at, page.left + page.width, a))
        at = max(at, b)
    return made


def bands(page, r, table, chosen, g):
    """自己的声部在这一行谱上占哪些高度：[(上, 下)]。g 是两条线之间的距离。"""
    system, (high, low) = page.systems[r], reach(page, r, g)
    if system.which:                         # 空着的谱表没印
        table = [table[i] for i in system.which]
    if len(system.staves) != len(table):     # 对不上
        return []
    edges = [high]
    for (_, under), hem, (over, _) in zip(system.staves, system.hems, system.staves[1:]):
        edges.append(min(hem + 1.1 * g if hem > under else (under + over) / 2, over - .8 * g))
    edges.append(low)
    found = []
    for k, part in enumerate(table):
        if part in chosen:
            if found and found[-1][1] == edges[k]:
                found[-1] = found[-1][0], edges[k + 1]
            else:
                found.append((edges[k], edges[k + 1]))
    return found


def first_notes(app, seconds):
    """从 seconds 开始唱，每个声部的第一个音，从低到高。选了自己的声部就只有自己的。"""
    found = set()
    for row in app.rows:
        if not row.line.piano and mine(app, row) and not row.muted:
            found |= {next((n.midi for n in row.line.notes if n.end > seconds + .05), None)}
    return sorted(found - {None})


def pitches(midis, block, keys=None):
    """给起音：从低到高一个一个响，最后一起响一次。凑成 block 的整数倍。keys 是钢琴每个键的声音。"""
    if not midis:
        return np.zeros((0, 2), np.float32)
    each, last = int(.75 * SR), int(1.7 * SR)

    def struck(midi, count):
        wave = keys.tone(midi) if keys else None
        if wave is not None:
            wave = wave[:count]
        else:
            wave = np.repeat(draft.tone(midi, count / SR - .1)[:count, None], 2, 1)
        fade = min(len(wave), int(.12 * SR))
        wave = wave.copy()
        wave[len(wave) - fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
        return wave
    alone = len(midis) == 1
    out = np.zeros((last if alone else each * len(midis) + last, 2), np.float32)
    for k, midi in enumerate(() if alone else midis):
        wave = struck(midi, each)
        out[k * each:k * each + len(wave)] += wave
    for midi in midis:
        wave = struck(midi, last)
        out[len(out) - last:len(out) - last + len(wave)] += wave / len(midis) ** .5
    out *= .5 / max(float(np.abs(out).max()), 1e-6)
    return np.concatenate([np.zeros((-len(out) % block, 2), np.float32), out])


def show(app):
    """打开排练的小窗口。开着它也能播放、翻谱。"""
    old = getattr(app, "rehearsal", None)
    if old and old.winfo_exists():
        old.lift()
        old.focus_set()
        return old
    app.rehearsal = Panel(app)
    return app.rehearsal


class Panel(Dialog):
    def __init__(self, app):
        super().__init__(app)
        self.dropped = None                  # 刚才删掉的那次成绩，还能放回去
        self.app, self.work = app, app.work
        self.title(t("跟唱练习"))
        self.transient(app)
        self.resizable(False, False)
        page = ctk.CTkFrame(self, fg_color="transparent")
        page.pack(padx=20, pady=16)
        self.found = [(t("还没选"), ())] + choices(app)
        self.asked = False                   # 没选声部就按了“开始跟唱”：选好就开始
        self.me = app._label(page, t("我是"), 14, True)
        self.me.grid(row=0, column=0, sticky="e", padx=(0, 12), pady=(0, 6))
        now = next((i for i, (_, keys) in enumerate(self.found) if keys == app.work.mine), 0)
        self.who = app._menu(page, [name for name, _ in self.found], now, 300, lambda i: self._pick(i))
        self.who.grid(row=0, column=1, columnspan=2, sticky="w", pady=(0, 6))
        self.calm()
        app._label(page, t("我的声部")).grid(row=1, column=0, sticky="e", padx=(0, 12), pady=5)
        self.ways = Choice(page, [t(x) for x in WAYS.values()], self._way)
        self.ways.grid(row=1, column=1, columnspan=2, sticky="w", pady=5)
        self.level = self._slider(page, 2, t("别的声部多响"), 10, 100, 18, self._others)
        self.pace = self._slider(page, 3, t("放多快"), *SPEEDS, 10, self._speed)
        self.scorer = singalong.Scorer(page, app, self)
        self.scorer.grid(row=4, column=0, columnspan=3, pady=(10, 8))
        ticks = self.options = ctk.CTkFrame(page, fg_color="transparent")
        ticks.grid(row=5, column=0, columnspan=3, sticky="ew")
        self.ticks = []
        for k, (words, on, change) in enumerate((
                (t("谱子上只看我的声部"), lambda: bool(showing.unseen(app)), app.toggle_alone),
                (t("循环选中的一段"), lambda: app.looping, app.toggle_loop),
                (t("开始前给起音"), lambda: app.pitching, app.toggle_pitching),
                (t("开始前先数一小节"), lambda: app.counting, app.toggle_counting),
                (t("节拍器"), lambda: app.clicking, app.toggle_clicks),
                (t("横着一页一页翻"), lambda: app.staff.sideways, lambda: app.set_sideways(not app.staff.sideways)))):
            box = ctk.CTkCheckBox(ticks, text=words, font=app._font(), text_color=INK, border_color=EDGE, fg_color=ACCENT, hover_color=PRESSED,
                                  checkbox_width=20, checkbox_height=20, corner_radius=5, border_width=2, command=lambda change=change: (change(), self.refresh()))
            box.grid(row=k // 2, column=k % 2, sticky="w", padx=(4, 18), pady=4)
            self.ticks.append((box, on))
        buttons = ctk.CTkFrame(page, fg_color="transparent")
        buttons.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        app._button(buttons, t("播放或暂停"), app.toggle, width=120).pack(side="right")
        app._button(buttons, t("结束练习"), self._leave, width=100).pack(side="left")
        self.past = app._button(buttons, t("以前的成绩"), self._past, width=110)
        self.past.pack(side="left", padx=10)
        self.bind("<Escape>", lambda e: close(app) or self.destroy())
        self.bind("<space>", lambda e: (app.toggle(), "break")[1])
        self.refresh()
        self.update_idletasks()
        room = app.winfo_screenheight() - self.winfo_reqheight() - 90          # 矮的屏幕也要看得到最下面的按钮
        self.geometry(f"+{app.winfo_rootx() + max(app.winfo_width() - self.winfo_reqwidth() - 30, 20)}+{max(min(app.winfo_rooty() + 60, room), 0)}")

    def grow(self):
        """分数出来了，里面变高：窗口跟着变高，下面的按钮不能切掉。屏幕放不下，就先收起那几个勾选框，再不够就往上挪。"""
        if not self.winfo_exists() or not self.shown:
            return
        self.update_idletasks()
        room = self.winfo_screenheight() - round(80 * ctk.ScalingTracker.get_window_scaling(self))     # 标题栏和任务栏
        extra = self.options.winfo_reqheight()
        tall = self.winfo_reqheight() + (0 if self.options.winfo_manager() else extra)
        if self.scorer.places.winfo_children() and tall > room:
            self.options.grid_remove()
        else:
            self.options.grid()
        self.update_idletasks()
        if self.winfo_height() != self.winfo_reqheight():
            self.tk.call("wm", "geometry", self, "")                 # Windows 上按屏幕放大以后，大小就定死了，要叫它重新跟着里面走
            self.update_idletasks()
        lowest = max(room - self.winfo_reqheight(), 0)
        if self.winfo_y() > lowest:
            self.tk.call("wm", "geometry", self, f"+{self.winfo_x()}+{lowest}")

    def _slider(self, page, row, words, low, high, steps, command):
        self.app._label(page, words).grid(row=row, column=0, sticky="e", padx=(0, 12), pady=5)
        slider = ctk.CTkSlider(page, from_=low, to=high, number_of_steps=steps, width=250, height=16, progress_color=ACCENT, fg_color=EDGE,
                               button_color=ACCENT, button_hover_color=PRESSED, command=command)
        slider.grid(row=row, column=1, sticky="w")
        number = self.app._label(page, "", 12, color=SOFT, width=44, anchor="e")
        number.grid(row=row, column=2, sticky="e")
        return slider, number

    def _pick(self, i):
        self.scorer.stop()
        self.who.set(self.found[i][0])
        self.app.rehearse(self.found[i][1])
        self.scorer.clear()
        self.refresh()
        asked, self.asked = self.asked, False
        self.calm()
        self.scorer.words.configure(text_color=SOFT, font=self.app._font(12))
        if asked and i:
            self.scorer.start()

    def be(self, key):
        """换成唱这条线的人。"""
        i = next((i for i, (_, keys) in enumerate(self.found) if keys == (key,)), None)
        if i is None:                        # 名单里只有几条线合在一起的
            self.scorer.stop()
            self.app.rehearse((key,))
            self.refresh()
        elif self.app.work.mine != (key,):
            self._pick(i)

    def _past(self):
        """以前的成绩：这份谱子最近的十几次，点一次就看那次的分数和记号。"""
        name, found = self.app.path.stem, pastsings.of(self.app.path.stem)
        gone = self.dropped and self.dropped["score"] == name
        if not found and not gone:
            self.scorer.words.configure(text=t("这份谱子还没有成绩。跟唱一次，停下来的时候会自动存好，关了软件也在。"))
            return

        def forget():
            if messagebox.askyesno(t("以前的成绩"), t("删掉这份谱子以前的 {count} 次成绩吗？删掉就找不回来了。", count=len(found)), parent=self):
                pastsings.forget(name)
                self.dropped = None

        def drop(past):                      # 删掉一次，单子还开着，可以接着删，也可以放回去
            pastsings.drop(past)
            self.dropped = past
            self._past()

        def back():
            pastsings.bring_back(self.dropped)
            self.dropped = None
            self._past()
        each = lambda action: [(singalong.when(x, True) + f"   {x['part']}", t("{score} 分", score=x["total"]), lambda x=x: action(x)) for x in found[:14]]
        menu = Popup(self.app, self.past)
        menu.rows(([(t("放回刚才删掉的那次"), t("{score} 分", score=self.dropped["total"]), back), None] if gone else []) + each(self.scorer.look_back)
                  + [None, (t("收起谱子上的记号"), "Esc", self.scorer.clear if self.app.staff.sung else None),
                     (t("删掉一次成绩"), "", each(drop) + [None, (t("全部删掉…"), "", forget)] if found else None)])
        menu.show(self.past.winfo_rootx(), self.past.winfo_rooty() + self.past.winfo_height() + 2)

    def calm(self):
        """“我是”那一行：还没选声部就是蓝的，看得出要先选它；选好了和别的一样。"""
        if not self.asked:
            on = not self.app.work.mine
            self.me.configure(text=t("我是"), text_color=ACCENT if on else INK)
            self.who.configure(fg_color=ACCENT if on else QUIET, button_color=ACCENT if on else QUIET, button_hover_color=PRESSED if on else QUIET_PRESSED,
                               text_color=ON_ACCENT if on else INK)

    def remind(self):
        """没选声部就要跟唱：“我是”那一行变红，闪两下，直接打开单子，选好马上开始。"""
        if len(self.found) == 2:             # 只有一个声部，不用问
            self.asked = True
            self._pick(1)
            return
        self.asked = True
        red = singalong.COLORS["wrong"]
        words = t("先选你唱哪个声部，选好就开始")
        self.scorer.words.configure(text=words, text_color=red, font=self.app._font(14, True))

        def flash(k):
            if self.winfo_exists() and self.asked:
                on = k % 2 == 0
                self.me.configure(text_color=red)
                self.who.configure(fg_color=red if on else QUIET, button_color=red if on else QUIET, button_hover_color=red, text_color=ON_ACCENT if on else INK)
                if k:
                    self.after(160, flash, k - 1)
                else:
                    self.update_idletasks()
                    self.who._open_dropdown_menu()
        flash(4)

    def one(self):
        """跟唱以前：一个人只能唱一条线。选的声部分成几条线，就先选第一条。返回选好了没有。"""
        keys = self.work.mine
        if len(keys) > 1:
            i = next(i for i, (_, own) in enumerate(self.found) if own == keys[:1])
            self._pick(i)
        return self.scorer.row is not None

    def level_out(self):
        """跟唱开始或者结束了。"""
        refresh(self.app)
        if self.winfo_exists() and not self.scorer.gone:
            self.refresh()

    def _way(self, words):
        settings.put("own", next(key for key, x in WAYS.items() if t(x) == words))
        refresh(self.app)
        self.refresh()

    def _others(self, value):
        settings.put("others", round(value) / 100)
        refresh(self.app)
        self.level[1].configure(text=f"{round(value)}%")

    def _speed(self, value):
        value = 5 * round(value / 5)
        if value != round(self.app.player.speed * 100):
            self.app.set_speed(value)
        self.pace[1].configure(text=f"{value}%")

    def refresh(self):
        singing, now = self.scorer.ear is not None, way()
        self.ways.enable(not singing)
        self.ways.set(t(WAYS["without" if singing else now]))
        usable = not singing and now == "mine"               # 只有突出自己的时候，才用得着调别的声部
        for (slider, number), value in ((self.level, round(100 * level())), (self.pace, round(self.app.player.speed * 100))):
            slider.configure(state="normal")
            slider.set(value)
            number.configure(text=f"{value}%")
        self.level[0].configure(state="normal" if usable else "disabled", progress_color=ACCENT if usable else EDGE, button_color=ACCENT if usable else EDGE)
        self.level[1].configure(text=self.level[1].cget("text") if usable else "–")
        for box, on in self.ticks:
            box.select() if on() else box.deselect()

    def _leave(self):
        """什么都恢复原样。"""
        self.scorer.stop()
        self.app.staff.show_sung([])
        self.app.rehearse(())
        if self.app.player.speed != 1:
            self.app.set_speed(100)
        if self.app.looping:
            self.app.toggle_loop()
        self.destroy()
