"""声部的窗口：所有声部列在一起，可以改名、加、删、换先后。"""
import customtkinter as ctk

from .document import _short
from .i18n import t
from .parts import KINDS, free_name
from .popup import Dialog
from .theme import CARD, EDGE, INK, SOFT

HIGH = 430                                   # 声部再多，单子也不超过这么高


def ask(app, document, chosen=0):
    """chosen 是先选中第几个声部。返回 ({第几个声部: 新名字}, 新的先后, {第几个声部: 新的简称})，先后见 parts.arrange；没改或者取消就返回 None。"""
    box, answer = Dialog(app), []
    box.title(t("声部"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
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
        for sign, command in (("↑", lambda: move(item, -1)), ("↓", lambda: move(item, 1)), ("✕", lambda: remove(item))):
            app._button(row, sign, command, width=34).pack(side="left", padx=(6, 0))
        rows.append(item)
        return item

    def show():
        for k, (_, _, row, number, _) in enumerate(rows):
            row.pack_forget()
            row.pack(anchor="w", pady=3)
            number.configure(text=str(k + 1))
            buttons = [x for x in row.winfo_children() if isinstance(x, ctk.CTkButton)]
            for button, usable in zip(buttons, (k > 0, k + 1 < len(rows), len(rows) > 1)):
                button.configure(state="normal" if usable else "disabled")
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

    def more():
        kind = kinds[new[0]]
        item = add((KINDS[kind],), free_name(t(kind).capitalize(), {field.get().strip() for _, field, *_ in rows}))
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
    box.wait_visibility()
    box.grab_set()
    rows[chosen][1].focus_set()
    rows[chosen][1].select_range(0, "end")
    app.wait_window(box)
    return answer[0] if answer else None
