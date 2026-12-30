"""合唱排练：选“我是男低音”，自己的声部在谱子上突出、听着清楚，别的声部变淡变轻。只影响看和听，不改谱子，也不进导出的音频。"""
import customtkinter as ctk
import numpy as np

from . import draft, piano, settings, showing
from .i18n import t
from .mixer import SR
from .popup import Dialog, close
from .theme import ACCENT, EDGE, INK, PRESSED, SOFT

SOFTER = .35                                 # 别的声部先放多响
SPEEDS = 50, 100


def choices(app):
    """可以选哪些声部：[(名字, 有哪几行)]。一个声部分成几条线的，可以选全部，也可以只选一条。"""
    parts = {}
    for row in app.rows:
        if not row.line.piano:
            parts.setdefault(app._part_of(row), []).append(row)
    found = []
    for p, rows in parts.items():
        found.append((app.document.title(p), tuple(row.line.key for row in rows)))
        if len(rows) > 1:
            found += [("    " + row.line.name, (row.line.key,)) for row in rows]
    return found


def mine(app, row):
    """这一行是不是自己的声部。没有在排练时都算。"""
    keys = app.work.mine
    return not keys or row.line.key in keys


def parts(app):
    """自己的声部是谱子里第几个：要在谱子上突出的。没在排练是空的。"""
    return {app._part_of(row) for row in app.rows if row.line.key in app.work.mine} if app.work.mine else set()


def refresh(app):
    """选的声部或者音量变了。"""
    level = settings.get("others")
    level = level if isinstance(level, (int, float)) and 0 <= level <= 1 else SOFTER
    for row in app.rows:
        own, others = (1, level) if app.work.hush is None else (app.work.hush, 1)           # 跟唱打分：自己唱，别的声部照常
        row.back = own if mine(app, row) else others
        row.apply()


def reach(page, r, g):
    """第 r 行谱的音符和挂在下面的记号，从多高到多低。最上面的速度和排练号不算：那是大家都要看的。"""
    system = page.systems[r]
    notes = [y for _, y, k in page.spots.values() if k == r]
    hung = system.hems + [m[6] for m in page.marks if m[1] == r]
    return min(notes + [system.top - .5 * g]) - g, max(notes + hung + [system.bottom + 3 * g]) + g


def bands(page, r, table, chosen, g):
    """自己的声部在这一行谱上占哪些高度：[(上, 下)]。g 是两条线之间的距离。"""
    system, (high, low) = page.systems[r], reach(page, r, g)
    if len(system.staves) != len(table):     # 有的行没有印出来，对不上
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
        if keys is not None and 0 <= midi - piano.LOWEST < len(keys):
            wave = keys[midi - piano.LOWEST][:count].astype(np.float32)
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
        self.app, self.work = app, app.work
        self.title(t("合唱排练"))
        self.transient(app)
        self.resizable(False, False)
        self.geometry(f"+{app.winfo_rootx() + max(app.winfo_width() - 560, 40)}+{app.winfo_rooty() + 90}")
        page = ctk.CTkFrame(self, fg_color="transparent")
        page.pack(padx=26, pady=20)
        self.found = [(t("还没选"), ())] + choices(app)
        now = next((i for i, (_, keys) in enumerate(self.found) if keys == app.work.mine), 0)
        app._label(page, t("我是"), 14, True).grid(row=0, column=0, sticky="e", padx=(0, 12), pady=7)
        self.who = app._menu(page, [name for name, _ in self.found], now, 230, lambda i: app.rehearse(self.found[i][1]))
        self.who.grid(row=0, column=1, columnspan=2, sticky="w")
        self.level = self._slider(page, 1, t("别的声部多响"), 0, 100, 20, self._others)
        self.pace = self._slider(page, 2, t("放多快"), *SPEEDS, 10, self._speed)
        self.ticks = []
        for k, (words, on, change) in enumerate((
                (t("谱子上只看自己的声部和钢琴"), lambda: bool(showing.unseen(app)), app.toggle_alone),
                (t("循环选中的一段"), lambda: app.looping, app.toggle_loop),
                (t("播放以前给起音"), lambda: app.pitching, app.toggle_pitching),
                (t("播放以前先数一小节"), lambda: app.counting, app.toggle_counting),
                (t("节拍器"), lambda: app.clicking, app.toggle_clicks),
                (t("横着一页一页翻（像翻书）"), lambda: app.staff.sideways, lambda: app.staff.set_sideways(not app.staff.sideways)))):
            box = ctk.CTkCheckBox(page, text=words, font=app._font(), text_color=INK, border_color=EDGE, fg_color=ACCENT, hover_color=PRESSED,
                                  checkbox_width=20, checkbox_height=20, corner_radius=5, border_width=2, command=lambda change=change: (change(), self.refresh()))
            box.grid(row=3 + k, column=1, columnspan=2, sticky="w", pady=5)
            self.ticks.append((box, on))
        app._label(page, t("要循环几小节：先在谱子上点第一个音，按住 Shift 点最后一个音，再勾上“循环”。这里的设置只影响看和听，不改谱子。"), 12, color=SOFT,
                   wraplength=390, justify="left").grid(row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))
        buttons = ctk.CTkFrame(page, fg_color="transparent")
        buttons.grid(row=10, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        app._button(buttons, t("播放或暂停"), app.toggle, main=True, width=120).pack(side="right")
        app._button(buttons, t("结束排练"), self._leave, width=100).pack(side="right", padx=10)
        app._button(buttons, t("跟唱打分"), app.open_singalong, width=100).pack(side="left", padx=(0, 10))
        self.bind("<Escape>", lambda e: close(app) or self.destroy())
        self.bind("<space>", lambda e: (app.toggle(), "break")[1])
        self.refresh()

    def _slider(self, page, row, words, low, high, steps, command):
        self.app._label(page, words).grid(row=row, column=0, sticky="e", padx=(0, 12), pady=7)
        slider = ctk.CTkSlider(page, from_=low, to=high, number_of_steps=steps, width=230, height=16, progress_color=ACCENT, fg_color=EDGE,
                               button_color=ACCENT, button_hover_color=PRESSED, command=command)
        slider.grid(row=row, column=1)
        number = self.app._label(page, "", 12, color=SOFT, width=48, anchor="e")
        number.grid(row=row, column=2, padx=(8, 0))
        return slider, number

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
        level = settings.get("others")
        level = round(100 * (level if isinstance(level, (int, float)) else SOFTER))
        for (slider, number), value in ((self.level, level), (self.pace, round(self.app.player.speed * 100))):
            slider.set(value)
            number.configure(text=f"{value}%")
        for box, on in self.ticks:
            box.select() if on() else box.deselect()

    def _leave(self):
        """什么都恢复原样。"""
        self.app.rehearse(())
        if self.app.player.speed != 1:
            self.app.set_speed(100)
        if self.app.looping:
            self.app.toggle_loop()
        self.destroy()
