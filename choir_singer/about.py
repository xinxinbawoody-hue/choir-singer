"""关于这个软件：现在是哪一版、有没有新版本、出过什么错。"""
import errno
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

import customtkinter as ctk

from .i18n import t
from .system import MAC, app_folder, certificates
from .theme import ACCENT, CARD, PAGE, SOFT

VERSION = "0.4.0"                            # 每次发布以前改
HOME = "https://github.com/xinxinbawoody-hue/choir-singer"
NEWS = "https://api.github.com/repos/xinxinbawoody-hue/choir-singer/releases?per_page=20"


# ---------- 新版本 ----------
def number(tag):
    """v0.10.2 是 (0, 10, 2)，这样 0.10 比 0.9 新。"""
    return tuple(int(x) for x in re.findall(r"\d+", tag)[:3])


def newest(releases, system="Mac" if MAC else "Windows"):
    """给这种电脑的最新一版：(版本, 网页)。没有就是 None。"""
    fits = [(number(r["tag_name"]), r["html_url"]) for r in releases
            if not r.get("draft") and any(system.lower() in a["name"].lower() for a in r.get("assets", []))]
    return max(fits, default=None)


def look():
    """问一下 GitHub。只在用户点了以后才问，不会发出任何和谱子有关的东西。"""
    request = urllib.request.Request(NEWS, headers={"User-Agent": "choir-singer"})
    with urllib.request.urlopen(request, timeout=15, context=certificates()) as answer:
        return newest(json.load(answer))


# ---------- 出错记录 ----------
def errors():
    return app_folder() / "errors.txt"


def explain(error):
    """文件读不了、存不了的原因，用平常的话说。"""
    name = Path(error.filename).name.replace(".part", "") if isinstance(error.filename, (str, os.PathLike)) else ""
    if isinstance(error, FileNotFoundError):
        return t("找不到“{name}”。它或者它的文件夹可能被移走、改名或删掉了。", name=name)
    if isinstance(error, PermissionError):
        return t("“{name}”用不了：可能正被别的软件开着，或者这个文件夹不让写。请关掉那个软件，或者换个文件夹再试。", name=name)
    if error.errno == errno.ENOSPC or getattr(error, "winerror", None) == 112:
        return t("磁盘满了。请删掉一些东西，或者换个地方再试。")
    return str(error)


def remember(kind, value, trace):
    """界面里出的错写进 errors.txt。只存在自己的电脑里。"""
    words = "".join(traceback.format_exception(kind, value, trace))
    if sys.stderr:
        print(words, file=sys.stderr)
    try:
        path = errors()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w" if path.exists() and path.stat().st_size > 200_000 else "a", encoding="utf-8") as file:
            file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {VERSION}  {platform.platform()}\n{words}\n")
    except OSError:
        pass


def _open(path):
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if MAC else "xdg-open", str(path)])


# ---------- 窗口 ----------
def show(app):
    box = ctk.CTkToplevel(app, fg_color=PAGE)
    box.title(t("关于这个软件"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 200}+{app.winfo_rooty() + 90}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=24, pady=20)
    card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
    card.pack(fill="x")
    app._label(card, t("合唱谱演唱"), 17, True).pack(anchor="w", padx=18, pady=(14, 0))
    app._label(card, t("版本 {number}（测试版）", number=VERSION), color=SOFT).pack(anchor="w", padx=18)
    app._label(card, t("可以免费使用，禁止商用。声音来自绮萱、CHiAKi、TIGER 和 FreePats，公开发布作品时请照他们的条款注明。"),
               wraplength=400, justify="left").pack(anchor="w", padx=18, pady=(8, 4))

    def link(words, press):
        label = app._label(card, words, color=ACCENT, cursor="hand2")
        label.pack(anchor="w", padx=18)
        label.bind("<Button-1>", lambda e: press())
    link(t("软件的网页"), lambda: webbrowser.open(HOME))
    link(t("报告问题"), lambda: webbrowser.open(HOME + "/issues"))
    if errors().exists():
        link(t("打开出错记录，报告问题时可以附上"), lambda: _open(errors()))
    app._label(card, "", height=8).pack()
    news = app._label(page, "", color=SOFT, wraplength=430, justify="left", height=0)
    news.pack(anchor="w", padx=4, pady=(12, 0))
    row = ctk.CTkFrame(page, fg_color="transparent")
    row.pack(fill="x", pady=(12, 0))
    app._button(row, t("知道了"), box.destroy, main=True, width=100).pack(side="right")
    check = app._button(row, t("检查新版本"), lambda: ask(), width=130)
    check.pack(side="right", padx=10)
    found = []

    def ask():
        check.configure(state="disabled")
        news.configure(text=t("正在看有没有新版本……"))

        def work():
            try:
                found.append(look())
            except Exception as e:           # 没有网，或者回答看不懂
                found.append(e)
        threading.Thread(target=work, daemon=True).start()
        box.after(100, wait)

    def wait():
        if not box.winfo_exists():
            return
        if not found:
            box.after(100, wait)
            return
        answer = found.pop()
        check.configure(state="normal")
        if isinstance(answer, Exception):
            news.configure(text=t("现在连不上网站，过一会儿再试。也可以直接看软件的网页。"))
        elif answer and answer[0] > number(VERSION):
            news.configure(text=t("有新版本 {number}。", number=".".join(map(str, answer[0]))))
            check.configure(text=t("去下载"), command=lambda: webbrowser.open(answer[1]))
        else:
            news.configure(text=t("已经是最新的了。"))
    box.bind("<Escape>", lambda e: box.destroy())
    box.after(150, box.focus_set)
    return box
