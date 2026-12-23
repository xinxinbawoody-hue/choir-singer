"""换调号、拍号和速度的窗口：换成什么、从第几小节开始、到哪里为止。"""
import re

import customtkinter as ctk

from .i18n import t
from .marks import set_tempo, tempo_at, tempos
from .signatures import KEY_NAMES, METERS, set_key, set_time, signs
from .theme import ACCENT, CARD, EDGE, INK, PAGE, PRESSED, SOFT


def key_words(fifths):
    """调号的名字，例如“A♭ 大调 / f 小调（4 个降号）”。"""
    major, minor = KEY_NAMES.get(fifths, ("?", "?"))
    count = t("（{count} 个升号）", count=fifths) if fifths > 0 else t("（{count} 个降号）", count=-fifths) if fifths < 0 else ""
    return t("{major} 大调 / {minor} 小调", major=major, minor=minor) + count


def read_meter(words):
    """“6/8”变成 (6, 8)；写得不对就是 None。"""
    found = re.fullmatch(r"\s*(\d{1,2})\s*/\s*(1|2|4|8|16)\s*", words)
    return (int(found[1]), int(found[2])) if found and 1 <= int(found[1]) <= 32 else None


def ask_sign(app, document, tag, chosen, first):
    """打开窗口。chosen 是选中的音在哪些 (声部, 小节)，没选就从 first 小节开始。

    返回 (改完以后说的话, 从哪个音开始, 怎么改)；取消就返回 None。
    """
    title = t("换调号") if tag == "key" else t("换拍号")
    words = key_words if tag == "key" else lambda meter: f"{meter[0]}/{meter[1]}"
    measures = document.parts[0].findall("measure")
    number = lambda m: measures[m].get("number", str(m + 1))
    index = {}
    for m in range(len(measures)):
        index.setdefault(number(m), m)
    bars = sorted({m for _, m in chosen}) or [first]
    now = signs(document, tag)

    box = ctk.CTkToplevel(app, fg_color=PAGE)
    box.title(title)
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
    page.pack(padx=26, pady=22)

    def entry(parent, value, width=64):
        field = ctk.CTkEntry(parent, width=width, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD,
                             border_color=EDGE, text_color=INK, justify="center")
        field.insert(0, value)
        field.bind("<KeyRelease>", lambda e: show())
        return field

    def line():
        frame = ctk.CTkFrame(page, fg_color="transparent")
        frame.pack(fill="x", pady=(0, 10))
        return frame

    def at(field):
        return index.get(field.get().strip())

    app._label(page, t("谱子里现在是："), 12, color=SOFT).pack(anchor="w")
    listed = [t("第 {number} 小节起：{what}", number=number(m), what=words(what)) for m, what in now]
    app._label(page, "\n".join(listed[:8] + ["……"] * (len(listed) > 8)), justify="left").pack(anchor="w", pady=(0, 14))

    row = line()
    app._label(row, t("换成")).pack(side="left", padx=(0, 10))
    current = next(what for m, what in reversed(now) if m <= bars[0])
    if tag == "key":
        choices = sorted(KEY_NAMES)
        picked = [current]
        app._menu(row, [key_words(k) for k in choices], choices.index(current) if current in choices else 7, 300,
                  lambda i: (picked.__setitem__(0, choices[i]), show())).pack(side="left")
        wanted = lambda: picked[0]
    else:
        field = ctk.CTkComboBox(row, values=[words(m) for m in METERS], width=110, height=34, corner_radius=8, font=app._font(),
                                dropdown_font=app._font(), fg_color=CARD, border_color=EDGE, border_width=1, button_color=EDGE,
                                text_color=INK, dropdown_fg_color=CARD, dropdown_text_color=INK, command=lambda value: show())
        field.set(words(current))
        field.pack(side="left")
        field.bind("<KeyRelease>", lambda e: show())
        app._label(row, t("也可以自己写，例如 7/4"), 12, color=SOFT).pack(side="left", padx=10)
        wanted = lambda: read_meter(field.get())

    row = line()
    app._label(row, t("从第")).pack(side="left", padx=(0, 6))
    begin = entry(row, number(bars[0]))
    begin.pack(side="left")
    app._label(row, t("小节开始")).pack(side="left", padx=6)

    reach = ctk.StringVar(box, "bar" if len(bars) > 1 else "next")

    def option(parent, value, text=""):
        button = ctk.CTkRadioButton(parent, text=text, value=value, variable=reach, command=lambda: show(), font=app._font(),
                                    text_color=INK, fg_color=ACCENT, hover_color=PRESSED, border_color=SOFT, radiobutton_width=20,
                                    radiobutton_height=20, width=24)
        button.pack(side="left" if parent is not page else "top", anchor="w", pady=(0, 10) if parent is page else 0)
        return button

    until_next = option(page, "next")
    row = line()
    option(row, "bar", t("只到第"))
    end = entry(row, number(bars[-1]))
    end.pack(side="left", padx=6)
    end.bind("<FocusIn>", lambda e: (reach.set("bar"), show()))
    app._label(row, t("小节")).pack(side="left")
    to_end = option(page, "end", t("一直到谱子结尾，后面的也都换掉"))
    problem = app._label(page, size=12, color=SOFT, wraplength=420, justify="left")
    problem.pack(anchor="w")

    def following():
        """选好的开头后面，下一次变化：(第几小节, 是什么)。"""
        start = at(begin)
        return next(((m, what) for m, what in now if start is not None and m > start), None)

    def show():
        after = following()
        until_next.configure(text=t("到第 {number} 小节之前（那里开始是 {what}）", number=number(after[0]), what=words(after[1]))
                             if after else t("一直到谱子结尾"))
        if after:
            to_end.pack(anchor="w", pady=(0, 10), before=problem)
        else:
            to_end.pack_forget()
            if reach.get() == "end":
                reach.set("next")
        start, stop, wrong = at(begin), at(end), ""
        if wanted() is None:
            wrong = t("拍号要写成 4/4 这样")
        elif start is None or reach.get() == "bar" and stop is None:
            wrong = t("没有这个小节，请看一下小节号")
        elif reach.get() == "bar" and stop < start:
            wrong = t("结束的小节要在开始的小节后面")
        problem.configure(text=wrong)
        go.configure(state="disabled" if wrong else "normal")
        return not wrong

    def finish():
        if not show():
            return
        start, what, after = at(begin), wanted(), following()
        last = {"next": after[0] - 1 if after else len(measures) - 1, "bar": at(end), "end": len(measures) - 1}[reach.get()]
        p = next((p for p, m in chosen if m == start), 0)
        name = next(n for n, place in document.place.items() if place == (p, start))
        change = (lambda d: set_key(d, name, what, last)) if tag == "key" else (lambda d: set_time(d, name, *what, last))
        answer.append((t("从第 {number} 小节开始换成了 {what}，不对的话按 Ctrl+Z 撤回", number=number(start), what=words(what)), name, change))
        box.destroy()

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(12, 0))
    go = app._button(buttons, t("换"), finish, main=True, width=120)
    go.pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    show()
    box.bind("<Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    app.wait_window(box)
    return answer[0] if answer else None


def ask_tempo(app, document, chosen, first):
    """换速度的窗口。返回的东西和 ask_sign 一样。"""
    measures = document.parts[0].findall("measure")
    number = lambda m: measures[m].get("number", str(m + 1))
    index = {}
    for m in range(len(measures)):
        index.setdefault(number(m), m)
    start, now = min((m for _, m in chosen), default=first), tempos(document)

    box = ctk.CTkToplevel(app, fg_color=PAGE)
    box.title(t("换速度"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
    page.pack(padx=26, pady=22)
    app._label(page, t("谱子里现在是："), 12, color=SOFT).pack(anchor="w")
    listed = [t("第 {number} 小节起：每分钟 {bpm} 拍", number=number(m), bpm=f"{bpm:g}") for (m, _), bpm in now.items()]
    app._label(page, "\n".join(listed[:8] + ["……"] * (len(listed) > 8)) or t("没有写速度，按每分钟 90 拍唱"), justify="left").pack(
        anchor="w", pady=(0, 14))

    def entry(parent, value, width):
        field = ctk.CTkEntry(parent, width=width, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD,
                             border_color=EDGE, text_color=INK, justify="center")
        field.insert(0, value)
        field.bind("<KeyRelease>", lambda e: show())
        field.pack(side="left")
        return field

    row = ctk.CTkFrame(page, fg_color="transparent")
    row.pack(fill="x", pady=(0, 10))
    app._label(row, t("从第")).pack(side="left", padx=(0, 6))
    begin = entry(row, number(start), 64)
    app._label(row, t("小节开始，每分钟")).pack(side="left", padx=6)
    speed = entry(row, f"{tempo_at(document, (start, 0)):g}", 70)
    app._label(row, t("拍（四分音符算一拍）")).pack(side="left", padx=6)
    app._label(page, t("一直管到下一个写着速度的地方。"), 12, color=SOFT).pack(anchor="w")
    problem = app._label(page, size=12, color=SOFT)
    problem.pack(anchor="w")

    def wanted():
        try:
            value = float(speed.get())
        except ValueError:
            return None
        return value if 20 <= value <= 400 else None

    def show():
        m = index.get(begin.get().strip())
        problem.configure(text=t("没有这个小节，请看一下小节号") if m is None else t("速度要在 20 到 400 之间") if wanted() is None else "")
        go.configure(state="normal" if m is not None and wanted() is not None else "disabled")
        clear.configure(state="normal" if m and (m, 0) in now else "disabled")          # 最开头的速度只能换，不能去掉
        return m if wanted() is not None else None

    def finish(bpm):
        m = index.get(begin.get().strip())
        name = next(n for n, place in document.place.items() if place == (0, m))
        words = (t("从第 {number} 小节起是每分钟 {bpm} 拍了，不对的话按 Ctrl+Z 撤回", number=number(m), bpm=f"{bpm:g}") if bpm else
                 t("第 {number} 小节的速度记号去掉了", number=number(m)))
        answer.append((words, name, lambda d: set_tempo(d, (m, 0), bpm) or [name]))
        box.destroy()

    def enter():
        if show() is not None:
            finish(wanted())

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(12, 0))
    go = app._button(buttons, t("换"), enter, main=True, width=120)
    go.pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    clear = app._button(buttons, t("去掉这里的速度"), lambda: finish(None), width=130)
    clear.pack(side="left")
    show()
    box.bind("<Return>", lambda e: enter())
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    speed.focus_set()
    speed.select_range(0, "end")
    app.wait_window(box)
    return answer[0] if answer else None
