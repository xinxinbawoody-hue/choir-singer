"""简单的小窗口：几行选单和输入框，加上“好”和“取消”。"""
import customtkinter as ctk

from .i18n import t
from .popup import Dialog
from .theme import ACCENT, CARD, EDGE, INK, PRESSED, SOFT


class Form:
    """一行一行往上加，最后 ask() 打开：返回每一行填了什么，取消就是 None。"""

    def __init__(self, app, title, note=""):
        self.app, self.box, self.checks, self.gets, self.count = app, Dialog(app), [], [], 0
        self.box.title(title)
        self.box.transient(app)
        self.box.resizable(False, False)
        self.box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
        self.page = ctk.CTkFrame(self.box, fg_color="transparent")
        self.page.pack(padx=26, pady=22)
        self.rows = ctk.CTkFrame(self.page, fg_color="transparent")
        self.rows.pack(anchor="w")
        self.first = None
        if note:
            self.note(note)

    def _put(self, label, widget):
        if label:
            self.app._label(self.rows, label).grid(row=self.count, column=0, sticky="e", padx=(0, 12), pady=6)
        widget.grid(row=self.count, column=1, sticky="w", pady=6)
        self.count += 1

    def _keep(self, get):
        self.gets.append(get)
        return get

    def note(self, words):
        label = self.app._label(self.rows, words, 12, color=SOFT, wraplength=430, justify="left")
        label.grid(row=self.count, column=0, columnspan=2, sticky="w", pady=(0, 6))
        self.count += 1
        return label

    def menu(self, label, choices, index=0, width=290):
        """从 choices 里选一个，get 是选了第几个。"""
        picked = [index]
        self._put(label, self.app._menu(self.rows, choices, index, width, lambda i: (picked.__setitem__(0, i), self.check())))
        return self._keep(lambda: picked[0])

    def entry(self, label, value="", width=290, after=""):
        frame = ctk.CTkFrame(self.rows, fg_color="transparent")
        field = ctk.CTkEntry(frame, width=width, height=34, corner_radius=8, border_width=1, font=self.app._font(), fg_color=CARD,
                             border_color=EDGE, text_color=INK)
        field.insert(0, value)
        field.pack(side="left")
        if after:
            self.app._label(frame, after, 12, color=SOFT).pack(side="left", padx=10)
        field.bind("<KeyRelease>", lambda e: self.check())
        self._put(label, frame)
        self.first = self.first or field
        return self._keep(lambda: " ".join(field.get().split()))

    def tick(self, words, on=False):
        value = ctk.BooleanVar(self.box, on)
        self._put("", ctk.CTkCheckBox(self.rows, text=words, variable=value, command=self.check, font=self.app._font(), text_color=INK, fg_color=ACCENT,
                                      hover_color=PRESSED, border_color=SOFT, border_width=2, checkbox_width=20, checkbox_height=20, corner_radius=5))
        return self._keep(value.get)

    def check(self):
        """checks 里的每一个返回哪里不对，空的就是都对。"""
        wrong = next((str(words) for f in self.checks if (words := f())), "")
        self.problem.configure(text=wrong)
        self.go.configure(state="disabled" if wrong else "normal")
        return not wrong

    def ask(self, yes=None):
        answer = []

        def finish():
            if self.check():
                answer.append([get() for get in self.gets])
                self.box.destroy()
        self.problem = self.app._label(self.page, size=12, color=SOFT)
        self.problem.pack(anchor="w")
        buttons = ctk.CTkFrame(self.page, fg_color="transparent")
        buttons.pack(fill="x", pady=(10, 0))
        self.go = self.app._button(buttons, yes or t("好"), finish, main=True, width=110)
        self.go.pack(side="right")
        self.app._button(buttons, t("取消"), self.box.destroy, width=90).pack(side="right", padx=10)
        self.check()
        self.box.bind("<Return>", lambda e: finish())
        self.box.bind("<Escape>", lambda e: self.box.destroy())
        self.box.wait_visibility()
        self.box.grab_set()
        if self.first:
            self.first.focus_set()
            self.first.select_range(0, "end")
        else:
            self.box.focus_set()
        self.app.wait_window(self.box)
        return answer[0] if answer else None


def bar_index(document):
    """小节号 -> 第几个小节。"""
    found = {}
    for m, measure in enumerate(document.parts[0].findall("measure")):
        found.setdefault(measure.get("number", str(m + 1)), m)
    return found
