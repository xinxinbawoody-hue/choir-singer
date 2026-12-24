"""导出音频的窗口：选要哪些轨道、存到哪里、叫什么名字。"""
import re
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import settings
from .i18n import t
from .mixer import Practice, safe_name
from .theme import ACCENT, CARD, EDGE, INK, PAGE, PRESSED, SOFT


def file_names(name, picked, kind="wav"):
    """每条选中的轨道存成什么文件名。picked 是 [(声部名，总混音是 None, 音轨)]。"""
    files, used = {}, set()
    for part, track in picked:
        stem = new = name if part is None else f"{name}_{safe_name(part)}"
        number = 2
        while new.lower() in used:           # 两个声部重名
            new, number = f"{stem}_{number}", number + 1
        used.add(new.lower())
        files[f"{new}.{kind}"] = track
    return files


def practices(rows, title):
    """每个人声声部一份练唱用的混音：[(文件名里的字, Practice)]。同一个声部拆成几条线的，算在一起。"""
    parts = {}
    for row in rows:
        if not row.line.piano:
            parts.setdefault(row.line.part or row.line.name, []).append(row)
    return [(f"{title(own[0])}_{t('练唱')}", Practice([row.track for row in own])) for own in parts.values()]


def ask(app, rows, folder, name):
    """打开窗口，返回 {文件位置: 音轨}；取消就返回 None。"""
    box = ctk.CTkToplevel(app, fg_color=PAGE)
    box.title(t("导出音频"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{min(app.winfo_rooty() + 40, 30)}")
    page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
    page.pack(padx=26, pady=22)

    def heading(text):
        app._label(page, text, 13, True).pack(anchor="w", pady=(0, 6))

    def entry(parent, value, width):
        field = ctk.CTkEntry(parent, width=width, height=36, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD,
                             border_color=EDGE, text_color=INK)
        field.insert(0, value)
        return field

    heading(t("轨道"))
    tall = box.winfo_screenheight() / ctk.ScalingTracker.get_widget_scaling(app) - 540      # 矮的屏幕也要看得到最下面的按钮
    card = ctk.CTkScrollableFrame(page, width=430, height=min(34 * (len(rows) + 2), 300, max(tall, 68)), fg_color=CARD, corner_radius=10)
    card._scrollbar.configure(height=0)      # 不然它自己至少有 200 高
    card.pack(fill="x", pady=(0, 16))
    ticks, learn, learning = [], [], None

    def tick(text, on, color=INK):
        value = ctk.BooleanVar(box, on)
        ctk.CTkCheckBox(card, text=text, variable=value, command=show, font=app._font(), text_color=color, fg_color=ACCENT,
                        hover_color=PRESSED, border_color=SOFT, border_width=2, checkbox_width=20, checkbox_height=20,
                        corner_radius=5).pack(anchor="w", padx=8, pady=5)
        return value

    def chosen():
        """现在的选择对应哪些文件。"""
        words = re.sub(r'[\\/:*?"<>|]+', "_", name_field.get()).strip(" .") or safe_name(name)
        picked = [(part, track) for value, part, track in ticks if value.get()] + (learn if learning and learning.get() else [])
        return {Path(folder_field.get().strip()) / file: track for file, track in file_names(words, picked, kinds[kind.get()]).items()}

    def show(event=None):
        files = list(chosen())
        text = t("会存成 {count} 个文件：\n{names}", count=len(files), names="、".join(p.name for p in files[:3]) +
                 ("……" if len(files) > 3 else "")) if files else t("请至少选一条轨道")
        summary.configure(text=text)
        go.configure(state="normal" if files else "disabled")

    def browse():
        path = filedialog.askdirectory(parent=box, title=t("选择文件夹"), initialdir=folder_field.get())
        if path:
            folder_field.delete(0, "end")
            folder_field.insert(0, str(Path(path)))

    def finish():
        files = chosen()
        place = Path(folder_field.get().strip())
        if not place.is_absolute():
            messagebox.showerror(t("导出音频"), t("请选择一个文件夹"), parent=box)
            return
        old = [p.name for p in files if p.exists()]
        if old and not messagebox.askyesno(t("导出音频"), t("这些文件已经有了，要覆盖吗？") + "\n\n" + "\n".join(old), parent=box):
            return
        settings.put("format", kinds[kind.get()])
        answer.append(files)
        box.destroy()

    ticks.append((tick(t("总混音（按现在的静音和独奏）"), True), None, None))
    learn = practices(rows, app._title_of)
    if len(rows) > 1 and learn:
        learning = tick(t("练唱音轨：每个声部一份，自己的声部响，别的轻"), False)
    for row in rows:
        ticks.append((tick(row.line.name, False, row.color), row.line.name, row.track))

    heading(t("文件名"))
    name_field = entry(page, name, 450)
    name_field.pack(anchor="w", pady=(0, 16))
    name_field.bind("<KeyRelease>", show)
    heading(t("格式"))
    kinds = {t("WAV（音质最好，文件大）"): "wav", t("MP3（文件小，方便发给别人）"): "mp3"}
    kind = app._menu(page, list(kinds), 1 if settings.get("format") == "mp3" else 0, 450, lambda i: show())
    kind.pack(anchor="w", pady=(0, 16))
    heading(t("文件夹"))
    line = ctk.CTkFrame(page, fg_color="transparent")
    line.pack(fill="x", pady=(0, 14))
    folder_field = entry(line, str(folder), 350)
    folder_field.pack(side="left")
    app._button(line, t("浏览…"), browse, width=90).pack(side="right")
    summary = app._label(page, size=12, color=SOFT, wraplength=450, justify="left")
    summary.pack(anchor="w")
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(16, 0))
    go = app._button(buttons, t("导出"), finish, main=True, width=120)
    go.pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    show()
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    app.wait_window(box)
    return answer[0] if answer else None
