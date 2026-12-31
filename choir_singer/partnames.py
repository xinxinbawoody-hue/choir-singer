"""声部的窗口：所有声部列在一起，可以改名、加、删、换先后。"""
import tkinter as tk

import customtkinter as ctk

from .document import _short
from . import i18n
from .i18n import ENGLISH, t
from .parts import KINDS, free_name
from .popup import Dialog
from .theme import CARD, EDGE, FONT, INK, PAGE, QUIET, QUIET_PRESSED, SOFT, blend, shade

HIGH = 430                                   # 声部再多，单子也不超过这么高


class Signs(tk.Canvas):
    """一排小方按钮，画在一块画布上：一个声部三个，一个一个地建，声部多的时候窗口要一秒才打得开。"""
    SIZE, GAP = 34, 6

    def __init__(self, parent, actions):
        self.s = s = ctk.ScalingTracker.get_widget_scaling(parent)
        self.actions, self.usable, self.over = list(actions.items()), [True] * len(actions), None
        super().__init__(parent, width=round((len(actions) * (self.SIZE + self.GAP) - self.GAP) * s), height=round(self.SIZE * s), background=shade(PAGE), highlightthickness=0, borderwidth=0)
        self.bind("<Motion>", lambda e: self._point(self._at(e)))
        self.bind("<Leave>", lambda e: self._point(None))
        self.bind("<ButtonRelease-1>", self._go)

    def allow(self, *usable):
        self.usable = usable
        self._draw()

    def _at(self, event):
        k, rest = divmod(event.x / self.s, self.SIZE + self.GAP)
        return int(k) if 0 <= k < len(self.actions) and rest < self.SIZE and self.usable[int(k)] else None

    def _point(self, k):
        if k != self.over:
            self.over = k
            self.configure(cursor="" if k is None else "hand2")
            self._draw()

    def _go(self, event):
        k = self._at(event)
        if k is not None:
            self.actions[k][1]()

    def _draw(self):
        self.delete("all")
        s, size = self.s, self.SIZE
        for k, (sign, _) in enumerate(self.actions):
            a, c, r = k * (size + self.GAP), k * (size + self.GAP) + size, 13
            spots = [v * s for v in (a + r, 0, a + r, 0, c - r, 0, c - r, 0, c, 0, c, r, c, r, c, size - r, c, size - r, c, size, c - r, size, c - r, size, a + r, size, a + r, size, a, size, a, size - r, a, size - r, a, r, a, r, a, 0)]
            self.create_polygon(spots, smooth=True, fill=shade(QUIET_PRESSED if k == self.over else QUIET))
            self.create_text((a + c) / 2 * s, size / 2 * s, text=sign, font=(FONT, -round(13 * s)), fill=shade(INK) if self.usable[k] else blend(shade(INK), shade(QUIET), .65))


def ask(app, document, chosen=0):
    """chosen 是先选中第几个声部。返回 ({第几个声部: 新名字}, 新的先后, {第几个声部: 新的简称})，先后见 parts.arrange；没改或者取消就返回 None。"""
    box, answer = Dialog(app), []
    box.title(t("声部"))
    box.transient(app)
    box.resizable(False, False)
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=26, pady=22)
    holder = ctk.CTkScrollableFrame(page, width=590, height=100, fg_color="transparent")
    holder._scrollbar.configure(height=0)
    holder.pack(fill="x")
    rows = []                                # [(原来第几个或者谱号, 名字的输入框, 这一行, 编号, 简称的输入框)]

    def add(what, name):
        row = ctk.CTkFrame(holder, fg_color="transparent")
        number = app._label(row, "", color=SOFT, width=24, anchor="e")
        number.pack(side="left", padx=(0, 12))
        field = ctk.CTkEntry(row, width=290, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD, border_color=EDGE, text_color=INK)
        field.insert(0, name)
        field.pack(side="left")
        brief = ctk.CTkEntry(row, width=90, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD, border_color=EDGE, text_color=INK)
        brief.insert(0, document.short(what) if isinstance(what, int) else _short(name))
        brief.pack(side="left", padx=(8, 0))
        was = [name]

        def follow(event):                   # 简称没有自己改过，就跟着名字变
            if brief.get().strip() == _short(was[0]):
                brief.delete(0, "end")
                brief.insert(0, _short(" ".join(field.get().split())))
            was[0] = " ".join(field.get().split())
        field.bind("<KeyRelease>", follow, add="+")
        item = (what, field, row, number, brief)
        row.signs = Signs(row, {"↑": lambda: move(item, -1), "↓": lambda: move(item, 1), "✕": lambda: remove(item)})
        row.signs.pack(side="left", padx=(6, 0))
        rows.append(item)
        return item

    def show():
        for k, (_, _, row, number, _) in enumerate(rows):
            row.pack_forget()
            row.pack(anchor="w", pady=3)
            number.configure(text=str(k + 1))
            row.signs.allow(k > 0, k + 1 < len(rows), len(rows) > 1)
        holder.configure(height=min(42 * len(rows), HIGH))
        holder._scrollbar.grid() if 42 * len(rows) > HIGH else holder._scrollbar.grid_remove()

    def move(item, step):
        k = rows.index(item)
        if 0 <= k + step < len(rows):
            rows.insert(k + step, rows.pop(k))
            show()

    def remove(item):
        if len(rows) > 1:
            rows.remove(item)
            item[2].destroy()
            show()

    def english():
        """别的声部都写着英文名字，新加的也写英文；反过来也一样。还看不出来就跟着界面的语言。"""
        names = "".join(field.get() for _, field, *_ in rows)
        return names.isascii() if names else i18n.current == "en"

    def more():
        kind = kinds[new[0]]
        item = add((KINDS[kind],), free_name((ENGLISH[kind] if english() else kind).capitalize(), {field.get().strip() for _, field, *_ in rows}))
        voices = [x for x in rows[:-1] if x[0] != (None,) and (not isinstance(x[0], int) or document.staves(x[0]) < 2)]
        if KINDS[kind] and voices:           # 人声加在最后一个人声下面，不要跑到钢琴下面去
            rows.insert(rows.index(voices[-1]) + 1, rows.pop())
        show()
        item[1].focus_set()
        item[1].select_range(0, "end")

    for p in range(len(document.parts)):
        add(p, document.title(p))
    line = ctk.CTkFrame(page, fg_color="transparent")
    line.pack(fill="x", pady=(10, 0))
    kinds, new = list(KINDS), [0]
    app._label(line, t("加一个声部")).pack(side="left", padx=(36, 10))
    app._menu(line, [t(kind).capitalize() for kind in kinds], 0, 130, lambda i: new.__setitem__(0, i)).pack(side="left")
    app._button(line, t("加上"), more, width=70).pack(side="left", padx=8)
    app._label(page, t("第一行谱左边写名字，后面几行写右边的简称，空着就不写。删掉的声部按 Ctrl+Z 能找回来。"), 12, color=SOFT).pack(anchor="w", pady=(10, 0))

    def finish():
        words = lambda field: " ".join(field.get().split())
        renamed = {what: words(field) for what, field, *_ in rows if isinstance(what, int) and words(field) and words(field) != document.title(what)}
        wanted = [what if isinstance(what, int) else (words(field) or t("声部"), what[0]) for what, field, *_ in rows]
        shorts = {what: words(brief) for what, field, _, _, brief in rows if isinstance(what, int)
                  and words(brief) != (_short(renamed[what]) if what in renamed else document.short(what))}
        if renamed or shorts or wanted != list(range(len(document.parts))):
            answer.append((renamed, wanted, shorts))
        box.destroy()
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(16, 0))
    app._button(buttons, t("好"), finish, main=True, width=110).pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    show()
    box.bind("<Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.ask(rows[chosen][1], whole=True)
    return answer[0] if answer else None
