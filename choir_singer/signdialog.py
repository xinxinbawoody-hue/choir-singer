"""换调号、拍号和速度的窗口：换成什么、从第几小节开始、到哪里为止。"""
import re
import time

import customtkinter as ctk

from .check import best_shift, reach, too_high
from .document import pitch_name
from . import i18n
from .i18n import t
from .marks import next_rehearsal, pushed_rehearsals, rehearsals, set_rehearsal, set_tempo, tempo_at, tempos
from .popup import Dialog
from .signatures import KEY_NAMES, METERS, set_key, set_time, plain, shift, signs, transpose
from .theme import ACCENT, CARD, EDGE, INK, PRESSED, SOFT


INTERVALS = "小二度", "大二度", "小三度", "大三度", "纯四度", "增四度", "纯五度", "小六度", "大六度", "小七度", "大七度", "八度"


def key_words(fifths):
    """调号的名字，例如“A♭ 大调 / f 小调（4 个降号）”。"""
    major, minor = KEY_NAMES.get(fifths, ("?", "?"))
    count = t("（{count} 个升号）", count=fifths) if fifths > 0 else t("（{count} 个降号）", count=-fifths) if fifths < 0 else ""
    return t("{major} 大调 / {minor} 小调", major=major, minor=minor if i18n.current == "zh" else minor[0].upper() + minor[1:]) + count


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

    box = Dialog(app)
    box.title(title)
    box.transient(app)
    box.resizable(False, False)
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
    box.ask()
    return answer[0] if answer else None


def ask_transpose(app, document):
    """整首移调的窗口。返回 (改完以后说的话, 哪个音, 怎么改)；取消就返回 None。"""
    first = signs(document, "key")[0][1]
    steps = [*range(12, 0, -1), *range(-1, -13, -1)]
    singers = [row for row in app.rows if not row.line.piano][:8]
    box = Dialog(app)
    box.title(t("整首移调"))
    box.transient(app)
    box.resizable(False, False)
    page, answer, picked = ctk.CTkFrame(box, fg_color="transparent"), [], [steps.index(-1)]
    page.pack(padx=26, pady=22)
    app._label(page, t("现在是：{what}", what=key_words(first))).pack(anchor="w", pady=(0, 12))

    def after(n):
        return plain(first + shift(document, n))

    def show():
        n = steps[picked[0]]
        result.configure(text=t("移完是：{what}", what=key_words(after(n))))
        beyond = {id(line): (low, high) for line, low, high in reach([row.line for row in singers], n)}
        said = lambda line: "   ".join(t(words) for much, words in zip(beyond.get(id(line), (0, 0)), ("最低的音不好唱", "最高的音不好唱")) if much)
        ranges.configure(text="\n".join(f"{row.line.name}   {low_high(row.line, n, after(n))}   {said(row.line)}".rstrip() for row in singers))

    names = [t("升高 {count} 个半音（{interval}）" if n > 0 else "降低 {count} 个半音（{interval}）", count=abs(n), interval=t(INTERVALS[abs(n) - 1]))
             for n in steps]
    choice = app._menu(page, names, picked[0], 240, lambda i: (picked.__setitem__(0, i), show()))
    choice.pack(anchor="w")
    # 男声漏写了低八度的小 8 时算不准，不推荐
    best = 0 if (unsure := bool(too_high(document))) else best_shift([row.line for row in app.rows if not row.line.piano and row.line.notes])
    advice = app._label(page, t("现在这个调，每个声部都够得着，不用移") if not any(low or high for _, low, high in reach([row.line for row in singers])) else
                        t("算下来不用移：移了以后，唱不到的音不会更少") if not best else t("最好唱的是：{how}", how=names[steps.index(best)]), 12, color=SOFT)
    if singers and not unsure:
        advice.pack(anchor="w", pady=(8, 0))
    if best:
        picked[0] = steps.index(best)
        choice.set(names[picked[0]])
    result = app._label(page)
    result.pack(anchor="w", pady=(12, 6))
    ranges = app._label(page, size=12, color=SOFT, justify="left")
    if singers:
        app._label(page, t("移完以后，每个声部从最低到最高的音："), 12, color=SOFT).pack(anchor="w")
        ranges.pack(anchor="w")

    def finish():
        n = steps[picked[0]]
        answer.append((t("整首{how}了，现在是 {what}。不对的话按 Ctrl+Z 撤回", how=names[picked[0]], what=key_words(after(n))),
                       next(iter(document.notes)), lambda d: transpose(d, n)))
        box.destroy()

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(16, 0))
    app._button(buttons, t("移调"), finish, main=True, width=120).pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    show()
    box.bind("<Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.ask()
    return answer[0] if answer else None


def low_high(line, more=0, fifths=0):
    """一条线从最低到最高的音，例如 C4–G5。"""
    midis = [n.midi + more for n in line.notes]
    return f"{pitch_name(min(midis), fifths)}–{pitch_name(max(midis), fifths)}"


def ask_tempo(app, document, chosen, first):
    """换速度的窗口。返回的东西和 ask_sign 一样。"""
    measures = document.parts[0].findall("measure")
    number = lambda m: measures[m].get("number", str(m + 1))
    index = {}
    for m in range(len(measures)):
        index.setdefault(number(m), m)
    start, now = min((m for _, m in chosen), default=first), tempos(document)

    box = Dialog(app)
    box.title(t("换速度"))
    box.transient(app)
    box.resizable(False, False)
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
    taps = []

    def tap():
        """跟着心里的拍子点，按最近几下的间隔算速度。"""
        now = time.monotonic()
        if taps and now - taps[-1] > 3:
            taps.clear()
        taps.append(now)
        del taps[:-9]
        if len(taps) > 2:
            speed.delete(0, "end")
            speed.insert(0, f"{min(max(60 * (len(taps) - 1) / (taps[-1] - taps[0]), 20), 400):.0f}")
            show()

    beat = ctk.CTkFrame(page, fg_color="transparent")
    beat.pack(fill="x", pady=(0, 10))
    app._button(beat, t("跟着拍子点我"), tap, width=130).pack(side="left")
    app._label(beat, t("不知道是多少：心里唱着，一拍点一下，点四五下就算出来了"), 12, color=SOFT).pack(side="left", padx=10)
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
    box.ask(speed, whole=True)
    return answer[0] if answer else None


def ask_rehearsal(app, document, chosen, first, there=None):
    """写排练记号的窗口。there 是点中的记号在哪里，没点就是新加一个。返回的东西和 ask_sign 一样。"""
    measures, now = document.parts[0].findall("measure"), rehearsals(document)
    number = lambda m: measures[m].get("number", str(m + 1))
    index = {}
    for m in range(len(measures)):
        index.setdefault(number(m), m)

    box = Dialog(app)
    box.title(t("排练记号"))
    box.transient(app)
    box.resizable(False, False)
    page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
    page.pack(padx=26, pady=22)
    typed = ctk.StringVar(box)

    def entry(parent, width, **more):
        field = ctk.CTkEntry(parent, width=width, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD,
                             border_color=EDGE, text_color=INK, justify="center", **more)
        field.pack(side="left")
        return field

    row = ctk.CTkFrame(page, fg_color="transparent")
    row.pack(fill="x", pady=(0, 10))
    begin = None
    if there is None:
        app._label(row, t("第")).pack(side="left", padx=(0, 6))
        begin = entry(row, 64)
        begin.insert(0, number(min((m for _, m in chosen), default=first)))
        begin.bind("<KeyRelease>", lambda e: show())
        app._label(row, t("小节开头写")).pack(side="left", padx=6)
    else:
        app._label(row, t("第 {number} 小节的排练记号：", number=number(there[0]))).pack(side="left", padx=(0, 6))
    words = entry(row, 150, textvariable=typed)
    app._label(page, t("就是谱子上带方框的 A、B、C1，排练时说“从 B 开始”。也可以写“副歌”这样的字。"), 12, color=SOFT, wraplength=400, justify="left").pack(anchor="w")
    problem = app._label(page, size=12, color=SOFT)
    problem.pack(anchor="w")
    push = ctk.CTkCheckBox(page, font=app._font(), text_color=INK, border_color=EDGE, fg_color=ACCENT, hover_color=PRESSED, border_width=1,
                           checkbox_width=20, checkbox_height=20, corner_radius=5)
    push.select()
    filled = [None]

    def follow():
        """中间插进一个，后面有同名的：问要不要依次往后排。"""
        at = place()
        later = pushed_rehearsals(document, at, typed.get().strip()) if at else []
        if later:
            push.configure(text=t("后面的依次往后排：{first} 改成 {then}，一共改 {count} 个", first=typed.get().strip(), then=later[0][1], count=len(later)))
            push.pack(anchor="w", pady=(10, 0), before=problem)
        else:
            push.pack_forget()
        return later if push.get() else []

    def place():
        """记号在哪个时间：这个小节里已经有的那个，没有就是小节开头。"""
        m = there[0] if there else index.get(begin.get().strip())
        return there or (None if m is None else next((at for at in now if at[0] == m), (m, 0)))

    def show():
        at = place()
        if at and typed.get().strip() in ("", filled[0]):        # 自己还没写，就跟着小节换
            filled[0] = now.get(at) or next_rehearsal(document, at[0])
            typed.set(filled[0])
            words.select_range(0, "end")
        problem.configure(text="" if at else t("没有这个小节，请看一下小节号"))
        go.configure(state="normal" if at and typed.get().strip() else "disabled")
        follow()
        clear.configure(state="normal" if at in now else "disabled")

    def finish(text):
        at = place()
        if not at or text == "":
            return
        name = next(n for n, where in document.place.items() if where == (0, at[0]))
        said = (t("第 {number} 小节写上了排练记号 {text}，双击它可以改", number=number(at[0]), text=text) if text else
                t("第 {number} 小节的排练记号去掉了", number=number(at[0])))
        later = follow() if text else []
        answer.append((said, name, lambda d: [set_rehearsal(d, *each) for each in [(at, text), *later]] and [name]))
        box.destroy()

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(12, 0))
    go = app._button(buttons, t("好"), lambda: finish(typed.get().strip()), main=True, width=110)
    go.pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    clear = app._button(buttons, t("去掉这个记号"), lambda: finish(None), width=120)
    clear.pack(side="left")
    show()
    typed.trace_add("write", lambda *_: (go.configure(state="normal" if place() and typed.get().strip() else "disabled"), follow()))
    box.bind("<Return>", lambda e: finish(typed.get().strip()))
    box.bind("<Escape>", lambda e: box.destroy())
    box.ask(words, whole=True)
    return answer[0] if answer else None


def ask_words(app, now=None):
    """写谱子上的文字。now 是原来的字，没有就是新写。返回新的字，"" 是去掉，None 是不改。"""
    box, answer = Dialog(app), []
    box.title(t("谱子上的文字"))
    box.transient(app)
    box.resizable(False, False)
    page, typed = ctk.CTkFrame(box, fg_color="transparent"), ctk.StringVar(box, now or "")
    page.pack(padx=26, pady=22)
    words = ctk.CTkEntry(page, width=420, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD,
                         border_color=EDGE, text_color=INK, textvariable=typed)
    words.pack(fill="x", pady=(0, 10))
    app._label(page, t("例如 dolce、More intense、渐弱。写 rit.、accel.、a tempo、cresc.、dim.、Swing、Solo、Tutti 或者 Andante 这样的速度，唱的时候会照着做；别的字只显示在谱子上。"),
               12, color=SOFT, wraplength=420, justify="left").pack(anchor="w")

    def finish(text):
        if text or now:
            answer.append(text)
            box.destroy()
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(16, 0))
    enter = lambda: typed.get().strip() and finish(" ".join(typed.get().split()))
    app._button(buttons, t("好"), enter, main=True, width=110).pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    if now:
        app._button(buttons, t("去掉这些字"), lambda: finish(""), width=120).pack(side="left")
    box.bind("<Return>", lambda e: enter())
    box.bind("<Escape>", lambda e: box.destroy())
    box.ask(words, whole=True)
    return answer[0] if answer else None
