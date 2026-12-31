"""“导出”窗口：所有能导出的都在这里，分好了类；导出好了再说清楚存了什么、在哪里。"""
import tkinter as tk

import customtkinter as ctk

from . import menus
from .i18n import t
from .icons import icon
from .popup import Dialog, keys
from .system import open_path, reveal
from .theme import ACCENT, CARD, EDGE, FONT, INK, PAGE, QUIET, SOFT, blend, shade

COLUMN, ROW, BIG, GAP, SIDE = 232, 46, 76, 12, 22           # 一栏多宽，一行多高，大的多高，中间和四周空多少


def show(app):
    """打开“导出”窗口；已经开着就再开一次，里面能不能用是现在的。"""
    old = getattr(app, "sending", None)
    if old and old.winfo_exists():
        old.destroy()
    app.sending = box = Dialog(app)
    box.title(t("导出"))
    box.transient(app)
    box.resizable(False, False)
    making = app.working and not app.work.singing
    if making:                               # 视频和网页要做一会儿，可以不要了
        line = ctk.CTkFrame(box, fg_color="transparent")
        line.pack(fill="x", padx=24, pady=(14, 0))
        app._label(line, t("正在导出，做好了会告诉你。"), color=SOFT).pack(side="left")
        app._button(line, t("停止导出"), lambda: (box.destroy(), app.stop_export()), width=100).pack(side="right")
    box.board = Board(app, box, menus.exports(app))
    box.board.pack()
    box.bind("<Escape>", lambda e: box.destroy())
    box.update_idletasks()
    return box


class Board(tk.Canvas):
    """所有能导出的东西：最常用的三样是大的，其余的分成三栏，整块都能点。

    画在一块画布上：以前每个字是一个部件，一共一百多个，后台正在演唱的时候要一两秒才打得开。
    """

    def __init__(self, app, box, groups):
        self.s = s = ctk.ScalingTracker.get_widget_scaling(app)
        px, font = lambda n: round(n * s), lambda size, *more: (FONT, -round(size * s), *more)
        super().__init__(box, background=shade(PAGE), highlightthickness=0, borderwidth=0)
        self.drawn = []                   # 要画的先攒着，一次交给 Tk
        self.app, self.box, self.rows, self.lit, self.icons = app, box, [], None, []         # rows：[(框, 名字, 做什么)]

        def item(spot, round_, words, about, action, picture, size, middle):
            """一样：图标，名字，下面一行小字。"""
            self._round(*spot, px(round_), fill=shade(CARD), tags=f"row{len(self.rows)}")
            self.rows.append((spot, words, action))
            on, x = bool(action), spot[0] + px(12)
            self.icons.append(icon(self, picture, px(size), shade(ACCENT if on else SOFT)))
            if size > 22:
                self._round(x, middle - px(20), x + px(40), middle + px(20), px(9), fill=blend(shade(ACCENT if on else SOFT), shade(CARD), .9))
                x += px(20) - px(size) // 2
            self.create_image(x, middle, image=self.icons[-1], anchor="w")
            x = spot[0] + px(12 + (52 if size > 22 else size + 10))
            self.create_text(x, middle - px(9), text=words, font=font(14 if size > 22 else 13, "bold"), fill=shade(INK if on else SOFT), anchor="w")
            self.create_text(x, middle + px(9), text=about, font=font(11), fill=shade(SOFT), anchor="w")

        across = 3 * COLUMN + 2 * GAP
        for k, (words, about, key, action, picture, _) in enumerate(x for _, items in groups for x in items if x[5]):
            left = SIDE + k * (COLUMN + GAP)
            spot = px(left), px(SIDE), px(left + COLUMN), px(SIDE + BIG)
            item(spot, 10, words, about, action, picture, 24, (spot[1] + spot[3]) // 2)
            self.create_text(spot[2] - px(12), spot[1] + px(10), text=keys(key), font=font(11), fill=shade(SOFT), anchor="ne")
        rest = [(name, [x for x in items if not x[5]]) for name, items in groups]
        columns = [[*rest[0][1], *rest[1][1]], rest[2][1], rest[4][1]]       # 谱子，练唱，给别的软件
        top, high = SIDE + BIG + GAP, 34 + ROW * max(map(len, columns)) + 8
        self._round(px(SIDE), px(top), px(SIDE + across), px(top + high), px(10), fill=shade(CARD))
        for k, (name, items) in enumerate(zip((t("谱子"), rest[2][0], rest[4][0]), columns)):
            left = SIDE + k * (COLUMN + GAP)
            if k:
                self.create_line(px(left - GAP / 2), px(top + 14), px(left - GAP / 2), px(top + high - 14), fill=shade(EDGE))
            self.create_text(px(left + 16), px(top + 12), text=name, font=font(12), fill=shade(SOFT), anchor="nw")
            for i, (words, about, key, action, picture, _) in enumerate(items):
                y = top + 34 + i * ROW
                spot = px(left + 5), px(y), px(left + COLUMN - 5), px(y + ROW)
                item(spot, 8, words, about, action, picture, 20, (spot[1] + spot[3]) // 2)
        self.tk.eval("\n".join(self.drawn))
        self.drawn = None
        self.configure(width=px(across + 2 * SIDE), height=px(top + high + SIDE))
        self.bind("<Motion>", lambda e: self._point(self._at(e.x, e.y)))
        self.bind("<Leave>", lambda e: self._point(None))
        self.bind("<ButtonRelease-1>", lambda e: self._go(self._at(e.x, e.y)))

    def _create(self, kind, args, kw):
        """后台在唱的时候，每叫一次 Tk 都要排一次队，六十样东西分开画会停一下。"""
        if self.drawn is None:
            return super()._create(kind, args, kw)
        self.drawn.append(tk._join((self._w, "create", kind, *tk._flatten(args), *self._options({}, kw))))

    def _round(self, x0, y0, x1, y1, r, **look):
        """圆角的方块：每个角的点写两遍，直的边就不会弯。"""
        spots = [(x0 + r, y0), (x1 - r, y0), (x1, y0), (x1, y0 + r), (x1, y1 - r), (x1, y1), (x1 - r, y1), (x0 + r, y1), (x0, y1), (x0, y1 - r), (x0, y0 + r), (x0, y0)]
        self.create_polygon([p for i, p in enumerate(spots) for p in ((p,) if i % 3 == 2 else (p, p))], smooth=True, **look)

    def _at(self, x, y):
        return next((k for k, ((a, b, c, d), _, action) in enumerate(self.rows) if action and a <= x < c and b <= y < d), None)

    def _point(self, k):
        if k != self.lit:
            for which, look in (self.lit, CARD), (k, QUIET):
                if which is not None:
                    self.itemconfigure(f"row{which}", fill=shade(look))
            self.lit = k
            self.configure(cursor="" if k is None else "hand2")

    def _go(self, k):
        if k is not None:
            action = self.rows[k][2]
            self.box.destroy()
            self.app.after(30, action)       # 等这个窗口真的收起来，再打开选文件的窗口


def done(app, files, about=""):
    """导出好了：存了哪几个文件、在哪个文件夹里，可以马上打开。"""
    old = getattr(app, "sent", None)
    if old and old.winfo_exists():
        old.destroy()
    app.sent = box = Dialog(app)
    box.title(t("导出"))
    box.transient(app)
    box.resizable(False, False)
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=26, pady=20)
    app._label(page, t("导出好了，{about}", about=about) if about else t("导出好了"), 17, True).pack(anchor="w", pady=(0, 10))
    card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
    card.pack(fill="x")
    shown = files if len(files) <= 6 else files[:5]
    for k, path in enumerate(shown):
        app._label(card, path.name, 13, wraplength=400, justify="left").pack(anchor="w", padx=14, pady=(10 if not k else 0, 4))
    if len(files) > len(shown):
        app._label(card, t("……一共 {count} 个文件", count=len(files)), 12, color=SOFT).pack(anchor="w", padx=14)
    app._label(card, t("在这个文件夹里：") + "\n" + str(files[0].parent), 12, color=SOFT, wraplength=400, justify="left").pack(anchor="w", padx=14, pady=(4, 10))
    if files[0].suffix.lower() in (".html", ".htm"):
        app._label(page, t("它在文件夹里是浏览器的图标，双击就用浏览器打开。把这一个文件发给团员就行。"), 12, color=SOFT, wraplength=410, justify="left").pack(anchor="w", pady=(8, 0))
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(16, 0))
    app._button(buttons, t("好"), box.destroy, width=80).pack(side="right")
    app._button(buttons, t("在文件夹里看"), lambda: reveal(files[0]), main=len(files) > 1, width=130).pack(side="right", padx=10)
    if len(files) == 1 and files[0].suffix.lower() not in (".musicxml", ".xml", ".mxl", ".mid", ".midi"):
        app._button(buttons, t("打开"), lambda: open_path(files[0]), main=True, width=110).pack(side="right")
    box.bind("<Escape>", lambda e: box.destroy())
    return box
