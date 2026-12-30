"""查找歌词：不管一个词分成几个音唱，都找得到；字数一样就能直接换掉。"""
import unicodedata

import customtkinter as ctk

from .document import EditError, syllables, voice_of
from .i18n import Text, t
from .popup import Dialog
from .theme import CARD, EDGE, INK, SOFT


def _plain(text):
    """比较的时候不管大小写、空格、减号和标点。"""
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if unicodedata.category(c)[0] in "LMN")


def find(document, text):
    """找到的每一处：[((第几个声部, 第几小节, 第几段), [唱这几个字的音])]，按谱子的先后排好。"""
    wanted, found = _plain(text), []
    if not wanted:
        return found
    for p, part in enumerate(document.parts):
        lines = {}
        for m, measure in enumerate(part.findall("measure")):
            for note in measure.findall("note"):
                for lyric in note.findall("lyric"):
                    verse = int(lyric.get("number")) if (lyric.get("number") or "").isdigit() else 1
                    words = _plain("".join(x.text or "" for x in lyric.findall("text")))
                    lines.setdefault((verse, voice_of(note)), []).append((m, note.get("id"), words))
        for (verse, _), line in lines.items():
            whole, owner = "", []
            for k, (_, _, words) in enumerate(line):
                whole += words
                owner += [k] * len(words)
            at = whole.find(wanted)
            while at >= 0:
                picked = range(owner[at], owner[at + len(wanted) - 1] + 1)
                found.append(((p, line[picked[0]][0], verse), [line[k][1] for k in picked]))
                at = whole.find(wanted, at + len(wanted))
    return sorted(found, key=lambda x: (x[0][1], x[0][0], x[0][2]))


def replace(document, places, text):
    """把找到的几处换成 text。一个音一个字，数目要对得上。"""
    words = syllables(text)
    for (_, _, verse), names in places:
        if len(words) != len(names):
            raise EditError(Text("原来是 {old} 个音唱的，新的歌词分成了 {new} 个。英文单词中间用减号分开，例如 fu-ture", old=len(names), new=len(words)))
        for k, (name, (word, joined)) in enumerate(zip(names, words)):
            last = k + 1 == len(names)
            document.set_lyric(name, word, document.lyric(name, verse)[1] if last else joined, verse=verse)
    return [n for _, names in places for n in names]


def show(app):
    """查找的窗口，不挡着谱子。返回这个窗口。"""
    box = Dialog(app)
    box.title(t("查找歌词"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + max(app.winfo_width() - 560, 40)}+{app.winfo_rooty() + 90}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=20, pady=16)
    now = [-1]

    def entry(row, label):
        app._label(page, label).grid(row=row, column=0, sticky="e", padx=(0, 10), pady=5)
        field = ctk.CTkEntry(page, width=250, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD, border_color=EDGE, text_color=INK)
        field.grid(row=row, column=1, columnspan=2, sticky="w", pady=5)
        return field
    words, new = entry(0, t("找")), entry(1, t("换成"))
    said = app._label(page, " ", 12, color=SOFT, anchor="w")
    said.grid(row=2, column=1, columnspan=2, sticky="w")

    def look():
        return find(app.document, words.get()) if app.score else []

    def go(step):
        found = look()
        if not found:
            now[0] = -1
            said.configure(text=t("没有找到") if words.get().strip() else " ")
            return
        now[0] = (now[0] + step) % len(found) if now[0] >= 0 else 0 if step >= 0 else len(found) - 1
        (p, m, _), names = found[now[0]]
        if app.view != "staff":
            app.show_view("staff")
        app.staff.close_entry()
        app.staff.select(names, show=True)
        said.configure(text=t("第 {now} 处，一共 {count} 处：{name}，第 {number} 小节", now=now[0] + 1, count=len(found), name=app.document.title(p), number=app.document.measure(p, m).get("number")))

    def change(every):
        found = look()
        if not found or now[0] < 0:
            return go(0)
        places = found if every else [found[min(now[0], len(found) - 1)]]
        text = new.get()
        if app.edit(lambda d: replace(d, places, text)) is None:
            said.configure(text=app.status.cget("text"))
            return
        app.staff.select(places[0][1], show=True)
        said.configure(text=t("换了 {count} 处，不对的话按 Ctrl+Z 撤回", count=len(places)))
        now[0] -= not every
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=3, column=0, columnspan=3, sticky="e", pady=(12, 0))
    for text, command in ((t("上一处"), lambda: go(-1)), (t("下一处"), lambda: go(1)), (t("换这一处"), lambda: change(False)), (t("全部换"), lambda: change(True))):
        app._button(buttons, text, command, width=84).pack(side="left", padx=(8, 0))
    typed = ctk.StringVar(box)               # 看字变没变，不看按键：用输入法打中文时，按键和字对不上
    words.configure(textvariable=typed)
    typed.trace_add("write", lambda *_: (now.__setitem__(0, -1), go(0)))
    words.bind("<Return>", lambda e: go(-1 if e.state & 1 else 1))
    new.bind("<Return>", lambda e: change(False))
    box.bind("<Escape>", lambda e: box.destroy())
    box.after(150, words.focus_set)
    return box
