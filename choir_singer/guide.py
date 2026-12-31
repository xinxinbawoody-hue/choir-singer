"""新手引导：打开示范曲，五步走一遍。每一步在要点的按钮旁边说一句，照着点了就自己到下一步，随时可以关掉。"""
import tkinter as tk

import customtkinter as ctk

from . import session
from .i18n import t
from .system import veil
from .theme import ACCENT, CARD, SOFT, shade

WIDE = 300                                   # 小卡片里的字多宽
RING = 3                                     # 按钮四周的框多粗


def steps(app):
    """[(标题, 说明, 指着哪里, 做好了没有)]。界面会重建（换语言、换谱子），所以每次都现找。"""
    row = lambda key: app.transport[key]
    return [
        (t("让合唱唱起来"), t("点“开始演唱”，软件就照着歌词和音符唱。第一次会先下载声音，要等一会儿。"), lambda: app.go, lambda: app.working or any(r.recipe for r in app.rows)),
        (t("边唱边听"), t("唱好一句就能听一句。空格键播放和暂停；点谱子上的一个音，就从那里放。"), lambda: row("play"), lambda: app.player.playing),
        (t("选你的声部，跟着唱"), t("点这里选你唱哪个声部：它会突出来，还能放慢、循环，用麦克风听你唱得准不准。"), lambda: app.staff.rehearse_button, lambda: bool(app.work.mine)),
        (t("直接在谱子上改"), t("点一个音，按 ↑ ↓ 改高低；双击歌词就能改字。改错了按 Ctrl+Z。"), lambda: app.staff.canvas, None),
        (t("发给大家"), t("PDF、音频、给团员练唱的网页，都从这里导出。以后想再看一遍：“帮助 → 新手引导”。"), lambda: app.save_button, None)]


def start(app):
    """开始引导。还没有谱子就先打开示范曲。"""
    stop(app)
    if app.score:
        app.guide = Guide(app)
        return
    example = session.example()
    if example:
        app.open_files([example])
        app.after(100, _wait, app, 150)


def _wait(app, tries):
    if app.score and app.view == "staff" and app.staff.pages:
        app.guide = Guide(app)
    elif tries and not app.guide:
        app.after(100, _wait, app, tries - 1)


def stop(app):
    if app.guide:
        app.guide.close()


class Guide:
    def __init__(self, app):
        self.app, self.k, self.box, self.ring, self.spot, self.timer = app, 0, None, [], None, None
        self.before = [bool(done and done()) for *_, done in steps(app)]           # 一开始就是好的，不能算刚做好
        if app.view != "staff":
            app.show_view("staff")
        if not app.shown["bottom"]:
            app.toggle_shown("bottom")
        app.bind("<Configure>", self._place, add="+")
        self._show()
        self._watch()

    def close(self):
        if self.timer:
            self.app.after_cancel(self.timer)
        self._clear()
        self.app.guide = None

    def _clear(self):
        for x in [self.box, *self.ring]:
            if x is not None and x.winfo_exists():
                x.destroy()
        self.box, self.ring, self.spot = None, [], None

    def go(self, step):
        self.k += step
        self._clear()
        if self.k < len(steps(self.app)):
            self._show()
        else:
            self.close()

    def _show(self):
        app, all_ = self.app, steps(self.app)
        title, words, _, _ = all_[self.k]
        box = self.box = tk.Toplevel(app, background=shade(ACCENT))
        box.withdraw()
        box.overrideredirect(True)
        box.transient(app)
        s = ctk.ScalingTracker.get_widget_scaling(app)
        inside = tk.Frame(box, background=shade(CARD))
        inside.pack(padx=round(2 * s), pady=round(2 * s))
        page = ctk.CTkFrame(inside, fg_color=CARD, corner_radius=0)
        page.pack(padx=round(16 * s), pady=round(13 * s))
        top = ctk.CTkFrame(page, fg_color="transparent")
        top.pack(fill="x")
        app._label(top, title, 15, True).pack(side="left")
        leave = app._label(top, "✕", 13, color=SOFT, cursor="hand2", width=20)
        leave.pack(side="right")
        leave.bind("<Button-1>", lambda e: self.close())
        app._label(page, words, 13, justify="left", anchor="w", wraplength=WIDE).pack(anchor="w", pady=(6, 12))
        bottom = ctk.CTkFrame(page, fg_color="transparent", width=WIDE)
        bottom.pack(fill="x")
        app._label(bottom, f"{self.k + 1} / {len(all_)}", 12, color=SOFT).pack(side="left", padx=(0, 90))
        last = self.k + 1 == len(all_)
        app._button(bottom, t("完成") if last else t("下一步"), lambda: self.go(1), main=True, width=84).pack(side="right")
        if self.k:
            app._button(bottom, t("上一步"), lambda: self.go(-1), width=72).pack(side="right", padx=8)
        box.bind("<Escape>", lambda e: self.close())
        box.update_idletasks()
        self._place()
        veil(box, fade=True)
        box.deiconify()

    def _target(self):
        """指着的东西在窗口里哪里：(左, 上, 宽, 高)。看不见的时候是 None。"""
        try:
            widget = steps(self.app)[self.k][2]()
            if widget.winfo_viewable():
                return widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height()
        except (tk.TclError, AttributeError, KeyError):
            pass                             # 正在换一份谱子
        return None

    def _place(self, event=None):
        """卡片放在按钮旁边，不盖住它；按钮四周画一圈。窗口挪动、按钮换了地方都跟着。"""
        app, box = self.app, self.box
        if box is None or not box.winfo_exists() or event and event.widget is not app:
            return
        spot, edge = self._target(), (app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height())
        if (spot, edge) == self.spot:
            return
        self.spot = spot, edge
        wide, high, gap = box.winfo_reqwidth(), box.winfo_reqheight(), round(12 * app.staff.s)
        for x in self.ring:
            x.destroy()
        self.ring = []
        if spot is None or spot[3] > edge[3] / 3:                # 没有按钮，或者说的是整张谱子：放在谱子右上角
            left, top, across, _ = spot or edge
            x, y = left + across - wide - 3 * gap, top + 3 * gap
        else:
            left, top, across, tall = spot
            x = min(max(left + (across - wide) // 2, edge[0] + gap), edge[0] + edge[2] - wide - gap)
            y = top - high - gap if top - edge[1] > edge[3] / 2 else top + tall + gap
            a, b, r = left - edge[0] - 2 * RING, top - edge[1] - 2 * RING, RING
            c, d = across + 4 * RING, tall + 4 * RING
            for place in ((a, b, c, r), (a, b + d - r, c, r), (a, b, r, d), (a + c - r, b, r, d)):
                bar = tk.Frame(app, background=shade(ACCENT))
                tk.Frame.place(bar, x=place[0], y=place[1], width=place[2], height=place[3])
                tk.Misc.lift(bar)
                self.ring.append(bar)
        box.geometry(f"+{x}+{y}")

    def _watch(self):
        """照着做了，就到下一步。"""
        app = self.app
        if not app.score or not app.winfo_exists():
            self.close()
            return
        done = steps(app)[self.k][3]
        if done and done() and not self.before[self.k]:
            self.before[self.k] = True
            self.go(1)
        self._place()
        self.timer = app.after(250, self._watch)
