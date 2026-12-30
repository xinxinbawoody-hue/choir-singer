"""练习包：每个声部一份练唱用的 MP3 和一份 PDF，自己的声部突出，放在同一个文件夹里，直接发给合唱团。"""
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import rehearse, settings
from .engraving import GAP, SCALE
from .i18n import t
from .mixer import Practice, safe_name
from .popup import Dialog
from .theme import ACCENT, CARD, INK, PRESSED, SOFT

TINT, PALE = "#E9ECFB", .62                  # 自己的声部下面垫的颜色；别的声部上面的白有多浓


def voices(app):
    """[(声部名, 谱子里第几个声部, 有哪几行)]，钢琴不算。"""
    found = {}
    for row in app.rows:
        if not row.line.piano:
            found.setdefault(app._part_of(row), []).append(row)
    return [(app.document.title(p), p, rows) for p, rows in found.items()]


def names(found, ready):
    """每个声部的两个文件叫什么：[(MP3 或 None, PDF)]。重名的后面加数字。ready 是哪些声部唱好了。"""
    used, made = set(), []
    for k, (name, *_) in enumerate(found):
        stem = base = f"{k + 1}_{safe_name(name)}"
        number = 2
        while stem.lower() in used:
            stem, number = f"{base}_{number}", number + 1
        used.add(stem.lower())
        made.append((f"{stem}.mp3" if ready[k] else None, f"{stem}.pdf"))
    return made


def marked(pages, document, chosen):
    """自己的声部突出来：每一页 (下面垫的颜色, 上面蒙的白)，都是 [(左, 上, 右, 下, 颜色, 多浓)]。pages 是排好准备打印的。"""
    table, g, made = [p for p in range(len(document.parts)) for _ in range(document.staves(p))], GAP * SCALE, []
    for page, _ in pages:
        under, over = [], []
        for r in range(len(page.systems)):
            found = rehearse.bands(page, r, table, chosen, g)
            at, low = rehearse.reach(page, r, g)
            for a, b in found:
                under.append((0, a, page.width, b, TINT, 1))
            for a, b in found + [(low, low)] if found else ():
                if a > at:
                    over.append((0, at, page.width, a, "#FFFFFF", PALE))
                at = max(at, b)
        made.append((under, over))
    return made


def ask(app):
    """选要哪些声部、放在哪里。返回 (文件夹, 要不要总混音, [voices 里的], 要不要简谱)；取消是 None。"""
    box = Dialog(app)
    box.title(t("练习包"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page, answer, found = ctk.CTkFrame(box, fg_color="transparent"), [], voices(app)
    page.pack(padx=26, pady=22)
    app._label(page, t("每个声部一个 MP3（自己的声部响，别的轻）和一个 PDF（自己的声部突出，别的变淡），放在同一个文件夹里，可以直接发给大家。"),
               wraplength=400, justify="left").pack(anchor="w", pady=(0, 12))
    card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
    card.pack(fill="x", pady=(0, 12))

    def tick(text, on=True):
        value = ctk.BooleanVar(box, on)
        ctk.CTkCheckBox(card, text=text, variable=value, font=app._font(), text_color=INK, fg_color=ACCENT, hover_color=PRESSED, border_color=SOFT,
                        border_width=2, checkbox_width=20, checkbox_height=20, corner_radius=5).pack(anchor="w", padx=14, pady=6)
        return value
    ticks = [tick(name) for name, *_ in found]
    whole = tick(t("总混音 MP3"))
    numbers = tick(t("每个声部再加一份简谱 PDF"), settings.get("pack_numbers") is True)
    quiet = [name for name, _, rows in found if not all(row.recipe for row in rows)]
    if quiet:
        app._label(page, t("还没唱好的声部只有 PDF，没有 MP3：{names}。想要 MP3，先点“开始演唱”。", names="、".join(quiet)), 12, color=SOFT, wraplength=400,
                   justify="left").pack(anchor="w", pady=(0, 8))

    def finish():
        picked = [x for x, value in zip(found, ticks) if value.get()]
        if not picked:
            return
        place = filedialog.askdirectory(parent=box, title=t("把练习包放在哪个文件夹里"), initialdir=str(app.path.parent))
        if not place:
            return
        folder = Path(place) / f"{safe_name(app.path.stem)}_{t('练习包')}"
        if folder.exists() and any(folder.iterdir()) and not messagebox.askyesno(
                t("练习包"), t("“{name}”文件夹已经有了，里面同名的文件会换成新的，继续吗？", name=folder.name), parent=box):
            return
        settings.put("pack_numbers", bool(numbers.get()))
        answer.append((folder, bool(whole.get()), picked, bool(numbers.get())))
        box.destroy()
    keys = ctk.CTkFrame(page, fg_color="transparent")
    keys.pack(fill="x", pady=(6, 0))
    app._button(keys, t("选文件夹并导出"), finish, main=True, width=150).pack(side="right")
    app._button(keys, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    app.wait_window(box)
    return answer[0] if answer else None


def sounds(folder, whole, picked, rows, title):
    """要存的音频：{文件位置: Practice，总混音是 None}。"""
    ready = [all(row.recipe for row in own) for _, _, own in picked]
    files = {folder / mp3: Practice([row.track for row in own]) for (_, _, own), (mp3, _) in zip(picked, names(picked, ready)) if mp3}
    if whole and files:
        files[folder / f"0_{t('总混音')}.mp3"] = None
    return files
