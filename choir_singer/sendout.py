"""“导出”窗口：所有能导出的都在这里，分好了类；导出好了再说清楚存了什么、在哪里。"""
import customtkinter as ctk

from . import menus
from .i18n import t
from .popup import Dialog, keys
from .system import open_path, reveal
from .theme import CARD, INK, QUIET, SOFT

WIDE = 350                                   # 一栏多宽


def show(app):
    """打开“导出”窗口；已经开着就再开一次，里面能不能用是现在的。"""
    old = getattr(app, "sending", None)
    if old and old.winfo_exists():
        old.destroy()
    app.sending = box = Dialog(app)
    box.title(t("导出"))
    box.transient(app)
    box.resizable(False, False)
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=20, pady=(16, 18))
    making = app.working and not app.work.singing
    if making:                               # 视频和网页要做一会儿，可以不要了
        line = ctk.CTkFrame(page, fg_color="transparent")
        line.grid(row=0, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 10))
        app._label(line, t("正在导出，做好了会告诉你。"), color=SOFT).pack(side="left")
        app._button(line, t("停止导出"), lambda: (box.destroy(), app.stop_export()), width=100).pack(side="right")
    columns = [ctk.CTkFrame(page, fg_color="transparent") for _ in range(2)]
    for k, column in enumerate(columns):
        column.grid(row=1, column=k, sticky="n", padx=6)
    groups = menus.exports(app)
    for k, (name, items) in enumerate(groups):
        parent = columns[k in (2, 4)]        # 左边是谱子和声音，右边是练唱和给别的软件的，两栏差不多高
        app._label(parent, name, 12, color=SOFT).pack(anchor="w", padx=4, pady=(0 if k in (0, 2) else 12, 4))
        card = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=10)
        card.pack(fill="x")
        for i, item in enumerate(items):
            _row(app, box, card, *item).pack(padx=5, pady=(5 if not i else 0, 5))
    box.bind("<Escape>", lambda e: box.destroy())
    box.update_idletasks()
    s = ctk.ScalingTracker.get_window_scaling(box)
    x = app.winfo_rootx() + (app.winfo_width() - box.winfo_reqwidth()) // 2
    y = app.winfo_rooty() + (app.winfo_height() - box.winfo_reqheight()) // 2
    box.geometry(f"+{max(x, 10)}+{max(min(y, app.winfo_screenheight() - box.winfo_reqheight() - round(80 * s)), 10)}")
    return box


def _row(app, box, parent, name, about, key, action):
    """一样东西：名字，下面一行小字说它是什么。整行都能点。"""
    row = ctk.CTkFrame(parent, width=WIDE, height=52, corner_radius=7, fg_color="transparent")
    row.pack_propagate(False)
    row.grid_propagate(False)
    row.columnconfigure(0, weight=1)
    words = app._label(row, name, 13, True, color=INK if action else SOFT, height=20)
    words.grid(row=0, column=0, sticky="w", padx=12, pady=(5, 0))
    small = app._label(row, about, 12, color=SOFT, height=18)
    small.grid(row=1, column=0, columnspan=2, sticky="w", padx=12)
    parts = [row, words, small]
    if key:
        parts.append(app._label(row, keys(key), 12, color=SOFT, height=20))
        parts[-1].grid(row=0, column=1, sticky="e", padx=12, pady=(5, 0))
    row.name, row.action = name, action

    def go(event):
        box.destroy()
        app.after(30, action)                # 等这个窗口真的收起来，再打开选文件的窗口
    if action:
        for part in parts:
            part.configure(cursor="hand2")
            part.bind("<Enter>", lambda e: row.configure(fg_color=QUIET), add="+")
            part.bind("<Leave>", lambda e: row.configure(fg_color="transparent"), add="+")
            part.bind("<ButtonRelease-1>", go, add="+")
    return row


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
