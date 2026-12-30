"""“导出”窗口：所有能导出的都在这里，分好了类；导出好了再说清楚存了什么、在哪里。"""
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk

from . import menus
from .i18n import t
from .popup import Dialog, keys
from .system import open_path, reveal
from .theme import CARD, FONT, INK, PAGE, QUIET, SOFT, shade

WIDE, TALL, GAP = 330, 34, 14                # 一栏多宽，一行多高，两栏之间空多少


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
    s = ctk.ScalingTracker.get_window_scaling(box)
    x = app.winfo_rootx() + (app.winfo_width() - box.winfo_reqwidth()) // 2
    y = app.winfo_rooty() + (app.winfo_height() - box.winfo_reqheight()) // 2
    box.geometry(f"+{max(x, 10)}+{max(min(y, app.winfo_screenheight() - box.winfo_reqheight() - round(80 * s)), 10)}")
    return box


class Board(tk.Canvas):
    """所有能导出的东西，分好类，整行都能点。

    画在一块画布上：以前每个字是一个部件，一共一百多个，后台正在演唱的时候要一两秒才打得开。
    """

    def __init__(self, app, box, groups):
        s = ctk.ScalingTracker.get_widget_scaling(app)
        px, font = lambda n: round(n * s), lambda size, *more: (FONT, -round(size * s), *more)
        super().__init__(box, background=shade(PAGE), highlightthickness=0, borderwidth=0)
        self.app, self.box, self.rows, self.lit = app, box, [], None         # rows：[(框, 名字, 做什么)]
        bold, low = tkfont.Font(self, font(13, "bold")), [GAP + 2, GAP + 2]
        for k, (name, items) in enumerate(groups):
            side = int(k in (2, 4))          # 左边是谱子和声音，右边是练唱和给别的软件的，两栏差不多高
            left, y = 24 + side * (WIDE + GAP), low[side]
            self.create_text(px(left + 4), px(y), text=name, font=font(12), fill=shade(SOFT), anchor="nw")
            y += 24
            self._round(px(left), px(y), px(left + WIDE), px(y + TALL * len(items) + 8), px(9), fill=shade(CARD))
            for i, (words, about, key, action) in enumerate(items):
                spot = px(left + 4), px(y + 4 + i * TALL), px(left + WIDE - 4), px(y + 4 + (i + 1) * TALL)
                middle = (spot[1] + spot[3]) // 2
                self._round(*spot, px(7), fill=shade(CARD), tags=f"row{len(self.rows)}")
                self.rows.append((spot, words, action))
                self.create_text(px(left + 16), middle, text=words, font=font(13, "bold"), fill=shade(INK if action else SOFT), anchor="w")
                self.create_text(px(left + 26) + bold.measure(words), middle, text=about, font=font(12), fill=shade(SOFT), anchor="w")
                self.create_text(px(left + WIDE - 16), middle, text=keys(key), font=font(12), fill=shade(SOFT), anchor="e")
            low[side] = y + TALL * len(items) + 8 + GAP
        self.configure(width=px(2 * 24 + 2 * WIDE + GAP), height=px(max(low) + 6))
        self.bind("<Motion>", lambda e: self._point(self._at(e.x, e.y)))
        self.bind("<Leave>", lambda e: self._point(None))
        self.bind("<ButtonRelease-1>", lambda e: self._go(self._at(e.x, e.y)))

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
    box.geometry(f"+{app.winfo_rootx() + 180}+{app.winfo_rooty() + 120}")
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
