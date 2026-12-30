"""抽出声部：从一份谱子里挑几个声部，单独做成一份新谱子，可以印给一个声部的人看。"""
import copy
import xml.etree.ElementTree as ET

import customtkinter as ctk

from . import heading
from .document import Document
from .i18n import t
from .marks import place, timed
from .popup import Dialog
from .score import bend_of, signposts, swing_of, tempo_of
from .theme import ACCENT, CARD, INK, PRESSED, SOFT


def names(root):
    """每个声部叫什么，按谱子上的先后。"""
    written = {p.get("id"): " ".join((p.findtext("part-name") or p.get("id")).split()) for p in root.iter("score-part")}
    return [written.get(part.get("id")) or part.get("id") for part in root.findall("part")]


def _for_all(direction):
    """速度、排练号、跳转记号常常只写在第一个声部上，其实是写给大家的。"""
    measure = ET.Element("measure")
    measure.append(direction)
    return (bool(tempo_of(direction)) or bool(bend_of(direction)) or bool(swing_of(direction)) or signposts(measure) or
            any(direction.find(f"direction-type/{kind}") is not None for kind in ("metronome", "rehearsal")))


def _same(direction):
    """用来比较两个记号是不是一样的，不管画在哪里。"""
    return [(x.tag, "".join(x.itertext())) for x in direction.findall("direction-type/*")]


def _barlines(source, target):
    """反复和结尾也可能只写在一个声部上。"""
    for old, new in zip(source.findall("measure"), target.findall("measure")):
        have = {line.get("location", "right") for line in new.findall("barline")}
        for line in old.findall("barline"):
            where = line.get("location", "right")
            if where not in have and (line.find("repeat") is not None or line.find("ending") is not None):
                new.insert(next((i for i, x in enumerate(new) if x.tag != "print"), 0) if where == "left" else len(new), copy.deepcopy(line))


def _groups(listed):
    """括号里剩不到两个声部，就不用括号了。"""
    opened = {}
    for item in list(listed):
        if item.tag == "score-part":
            for found in opened.values():
                found[1] += 1
        elif item.get("type") == "start":
            opened[item.get("number", "1")] = [item, 0]
        elif start := opened.pop(item.get("number", "1"), None):
            if start[1] < 2:
                listed.remove(start[0])
                listed.remove(item)


def take(root, picked):
    """只留下 picked 这几个声部（第几个），返回新的谱子。原来的不动。"""
    root = copy.deepcopy(root)
    parts, called = root.findall("part"), names(root)
    kept, gone = [parts[i] for i in picked], [part for i, part in enumerate(parts) if i not in picked]
    listed = root.find("part-list")
    for part in gone:
        _barlines(part, kept[0])
        root.remove(part)
        for item in listed.findall("score-part"):
            if item.get("id") == part.get("id"):
                listed.remove(item)
    _groups(listed)
    for part in kept:                        # 原来的分行分页是给总谱用的
        for measure in part.findall("measure"):
            for item in measure.findall("print"):
                item.attrib.pop("new-system", None)
                item.attrib.pop("new-page", None)
    # 记号要按时间放，先把没留下的声部也当成一份谱子来读
    left = [(m, beat, x) for part in gone for m, beat, _, x in timed(part) if _for_all(x)]
    document = Document(root)
    have = [(m, beat, _same(x)) for m, beat, _, x in timed(kept[0])]
    last = len(kept[0].findall("measure"))
    for m, beat, direction in left:
        if m < last and (m, beat, _same(direction)) not in have:
            have.append((m, beat, _same(direction)))
            place(document, 0, "1", (m, beat), copy.deepcopy(direction))
    words = heading.read(root)
    if not words["subtitle"] and len(picked) < len(parts):
        heading.write(document, dict(words, subtitle=" · ".join(called[i] for i in picked)))
    return Document(root)


def ask(app, root):
    """挑哪几个声部单独做成一份。返回 [第几个声部]；取消就是空的。"""
    called = names(root)
    return pick(app, called, t("抽出声部"), t("把哪些声部单独做成一份新谱子？"), t("会在新的标签里打开，可以导出 PDF 印给一个声部看。原来的谱子不变。"),
                t("做成新谱子"), [False] * len(called), len(called) - 1)


def pick(app, called, title, question, note, button, ticked, most=None):
    """挑声部的窗口，最多挑 most 个。返回 [第几个声部]；取消就是空的。"""
    box = Dialog(app)
    box.title(title)
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
    page.pack(padx=26, pady=22)
    app._label(page, question, 14, True).pack(anchor="w")
    app._label(page, note, 12, color=SOFT, wraplength=380,
               justify="left").pack(anchor="w", pady=(4, 12))
    card = ctk.CTkScrollableFrame(page, width=380, height=min(34 * len(called), 300), fg_color=CARD, corner_radius=10)
    card._scrollbar.configure(height=0)      # 不然它自己至少有 200 高
    card.pack(fill="x")

    def chosen():
        return [i for i, value in enumerate(ticks) if value.get()]

    def show():
        go.configure(state="normal" if 0 < len(chosen()) <= (len(called) if most is None else most) else "disabled")
    ticks = []
    for name, on in zip(called, ticked):
        ticks.append(ctk.BooleanVar(box, on))
        ctk.CTkCheckBox(card, text=name, variable=ticks[-1], command=show, font=app._font(), text_color=INK, fg_color=ACCENT,
                        hover_color=PRESSED, border_color=SOFT, border_width=2, checkbox_width=20, checkbox_height=20,
                        corner_radius=5).pack(anchor="w", padx=8, pady=5)

    def finish():
        if go.cget("state") == "normal":
            answer.extend(chosen())
            box.destroy()
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(16, 0))
    go = app._button(buttons, button, finish, main=True, width=130)
    go.pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    show()
    box.bind("<Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    box.focus_set()
    app.wait_window(box)
    return answer
