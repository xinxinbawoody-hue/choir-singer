"""弹出来的小面板：顶端菜单、力度记号的选择都用它。放在窗口里面，点别处或按 Esc 就收起。"""
import tkinter as tk

import customtkinter as ctk

from .theme import ACCENT, CARD, EDGE, FONT, INK, ON_ACCENT, QUIET, SOFT, shade


class Popup(tk.Frame):
    def __init__(self, app, owner=None):
        """owner 是点了哪里弹出来的；点它自己不算点了别处。"""
        close(app)
        super().__init__(app, background=shade(CARD), highlightthickness=1, highlightbackground=shade(EDGE), highlightcolor=shade(EDGE))
        self.app, self.owner = app, owner
        self.s = ctk.ScalingTracker.get_widget_scaling(app)
        self.on_close = lambda: None
        app.popup = self

    def show(self, x, y):
        """x 和 y 是屏幕上的位置；靠边放不下就往里挪。"""
        self.update_idletasks()
        x, y = x - self.app.winfo_rootx(), y - self.app.winfo_rooty()
        x = max(min(x, self.app.winfo_width() - self.winfo_reqwidth() - 4), 4)
        y = max(min(y, self.app.winfo_height() - self.winfo_reqheight() - 4), 4)
        self.place(x=x, y=y)
        tk.Misc.tkraise(self)

    def font(self, size=13, **kw):
        return FONT, -round(size * self.s), *kw.get("style", ())

    def rows(self, items):
        """一行一个选项。items 是 (文字, 快捷键, 做什么)，None 是分隔线，只有文字的是小标题。

        做什么是 None 就点不了；文字前面有 ✓ 的是现在的选择。"""
        px = lambda n: round(n * self.s)
        tk.Frame(self, background=shade(CARD), height=px(5)).pack(fill="x")
        for item in items:
            if item is None:
                tk.Frame(self, background=shade(EDGE), height=1).pack(fill="x", padx=px(12), pady=px(5))
                continue
            if isinstance(item, str):
                tk.Label(self, text=item, font=self.font(11), background=shade(CARD), foreground=shade(SOFT), anchor="w").pack(
                    fill="x", padx=px(14), pady=(px(3), 0))
                continue
            words, key, action = item
            row = tk.Frame(self, background=shade(CARD), cursor="hand2" if action else "")
            row.pack(fill="x", padx=px(5))
            picked = words.startswith("✓")
            mark = tk.Label(row, text="✓" if picked else "", width=2, font=self.font(12), foreground=shade(ACCENT))
            label = tk.Label(row, text=words.lstrip("✓"), font=self.font(), anchor="w", foreground=shade(INK if action else EDGE))
            short = tk.Label(row, text=key, font=self.font(12), anchor="e", foreground=shade(SOFT if action else EDGE))
            mark.pack(side="left", ipady=px(5))
            label.pack(side="left", padx=(0, px(36)))
            short.pack(side="right", padx=(0, px(12)))
            parts = row, mark, label, short

            def paint(color, parts=parts):
                for part in parts:
                    part.configure(background=shade(color))
            paint(CARD)
            if action:
                row.bind("<Enter>", lambda e, paint=paint: paint(QUIET))
                row.bind("<Leave>", lambda e, paint=paint: paint(CARD))
                for part in parts:
                    part.bind("<ButtonRelease-1>", lambda e, action=action: self.choose(action))
        tk.Frame(self, background=shade(CARD), height=px(5)).pack(fill="x")

    def grid_of(self, items, columns, title="", picked=None, plain=False):
        """一格一个选项，像 pp p mp mf。items 是 (文字, 做什么)。plain 是普通的字，不是谱上的斜体。"""
        px = lambda n: round(n * self.s)
        if title:
            tk.Label(self, text=title, font=self.font(11), background=shade(CARD), foreground=shade(SOFT), anchor="w").pack(
                fill="x", padx=px(12), pady=(px(8), 0))
        box = tk.Frame(self, background=shade(CARD))
        box.pack(padx=px(8), pady=px(6))
        for i, (words, action) in enumerate(items):
            on = words == picked
            look = dict(background=shade(ACCENT if on else QUIET), foreground=shade(ON_ACCENT if on else INK))
            cell = tk.Label(box, text=words, width=0 if plain else 4, cursor="hand2",
                            font=self.font(13) if plain else ("Times New Roman", -px(18), "bold italic"), **look)
            cell.grid(row=i // columns, column=i % columns, padx=px(3), pady=px(3), ipady=px(4 if plain else 2), ipadx=px(8 if plain else 0),
                      sticky="ew")
            if not on:
                cell.bind("<Enter>", lambda e, cell=cell: cell.configure(background=shade(EDGE)))
                cell.bind("<Leave>", lambda e, cell=cell: cell.configure(background=shade(QUIET)))
            cell.bind("<ButtonRelease-1>", lambda e, action=action: self.choose(action))

    def choose(self, action):
        close(self.app)
        action()

    def inside(self, widget):
        while widget is not None:
            if widget in (self, self.owner):
                return True
            widget = getattr(widget, "master", None)
        return False


def close(app, event=None):
    """收起弹出来的面板。点在面板里面不算。返回刚才是不是开着。"""
    popup = getattr(app, "popup", None)
    if popup is None or event is not None and popup.inside(event.widget):
        return False
    app.popup = None
    popup.on_close()
    popup.destroy()
    return True
