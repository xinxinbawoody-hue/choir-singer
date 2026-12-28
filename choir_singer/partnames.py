"""改声部名字的窗口：所有声部列在一起。"""
import customtkinter as ctk

from .i18n import t
from .popup import Dialog
from .theme import CARD, EDGE, INK, SOFT


def ask(app, document, chosen=0):
    """chosen 是先选中第几个声部。返回新的名字 {第几个声部: 名字}，只有改过的；取消就返回 None。"""
    box, answer = Dialog(app), []
    box.title(t("声部名称"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=26, pady=22)
    many = len(document.parts) > 10
    holder = ctk.CTkScrollableFrame(page, width=360, height=430, fg_color="transparent") if many else ctk.CTkFrame(page, fg_color="transparent")
    holder.pack(fill="x")
    fields = []
    for p in range(len(document.parts)):
        app._label(holder, str(p + 1), color=SOFT).grid(row=p, column=0, sticky="e", padx=(0, 12), pady=4)
        field = ctk.CTkEntry(holder, width=300, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD, border_color=EDGE, text_color=INK)
        field.insert(0, document.title(p))
        field.grid(row=p, column=1, pady=4)
        fields.append(field)
    app._label(page, t("谱子左边写的就是这些名字，改了马上跟着变。"), 12, color=SOFT).pack(anchor="w", pady=(8, 0))

    def finish():
        answer.append({p: name for p, field in enumerate(fields) if (name := " ".join(field.get().split())) and name != document.title(p)})
        box.destroy()
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(16, 0))
    app._button(buttons, t("好"), finish, main=True, width=110).pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    box.bind("<Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    fields[chosen].focus_set()
    fields[chosen].select_range(0, "end")
    app.wait_window(box)
    return answer[0] if answer else None
