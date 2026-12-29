"""谱子上文字的字体：找出电脑里装了哪些，让用户给中文和英文各选一种。"""
import os
import re
import struct
import sys
import threading
import tkinter as tk
import tkinter.font
from functools import lru_cache
from pathlib import Path

import customtkinter as ctk
from PIL import ImageFont

from . import settings
from .i18n import t
from .popup import Dialog
from .theme import ACCENT, CARD, EDGE, INK, ON_ACCENT, PAGE, SOFT, shade

OWN = Path(__file__).parent / "data" / "fonts"
EDWIN = "Edwin"                              # 自带的英文字体，MuseScore 也用它；用户没有选别的，谱子上的英文和数字就是它
CHINESE = re.compile("[\u2e80-\u303f\u3040-\u9fff\uf900-\ufaff\uff00-\uffef]+")
# 常见的中文字体，电脑里登记的是英文名
NAMES = {
    "Microsoft YaHei": "微软雅黑", "Microsoft YaHei UI": "微软雅黑 UI", "Microsoft YaHei Light": "微软雅黑 细体", "SimSun": "宋体",
    "NSimSun": "新宋体", "SimHei": "黑体", "KaiTi": "楷体", "FangSong": "仿宋", "DengXian": "等线", "DengXian Light": "等线 细体",
    "Microsoft JhengHei": "微软正黑", "YouYuan": "幼圆", "LiSu": "隶书", "STKaiti": "华文楷体", "STSong": "华文宋体", "STXihei": "华文细黑",
    "STZhongsong": "华文中宋", "STFangsong": "华文仿宋", "STXingkai": "华文行楷", "STXinwei": "华文新魏", "STLiti": "华文隶书",
    "PingFang SC": "苹方", "Songti SC": "宋体", "Heiti SC": "黑体", "Kaiti SC": "楷体", "Hiragino Sans GB": "冬青黑体", "Baoli SC": "报隶", "Yuanti SC": "圆体",
    "STCaiyun": "华文彩云", "STHupo": "华文琥珀", "FZShuTi": "方正舒体", "FZYaoTi": "方正姚体",
}


def edwin(bold=False, italic=False):
    """Edwin 的文件。"""
    return str(OWN / f"Edwin-{'BdIta' if bold and italic else 'Bold' if bold else 'Italic' if italic else 'Roman'}.otf")


@lru_cache(1)
def _typed():
    """直接在谱子上打字时英文用哪种字体：系统肯让程序带自己的字体，就是 Edwin。"""
    try:
        for bold in (False, True):
            ctk.FontManager.load_font(edwin(bold))
        if EDWIN in tk.font.families():
            return EDWIN
    except Exception:
        pass
    return "Times New Roman" if sys.platform in ("win32", "darwin") else "Liberation Serif"


def _folders():
    if sys.platform == "win32":
        return [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"]
    if sys.platform == "darwin":
        return [Path("/System/Library/Fonts"), Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
    return [Path("/usr/share/fonts"), Path.home() / ".local/share/fonts"]


@lru_cache(1)
def installed():
    """电脑里的字体：(能写中文的, 能写英文的)，都是 {名字: [文件]}。头一次要一两秒。"""
    found = {}, {}
    for file in sorted(f for folder in _folders() if folder.is_dir() for f in folder.rglob("*") if f.suffix.lower() in (".ttf", ".ttc", ".otf")):
        for index in range(12):              # 一个 .ttc 里有好几种字体
            try:
                font = ImageFont.truetype(str(file), 24, index)
                shape = lambda c: (font.getbbox(c), bytes(font.getmask(c)))
                missing = shape("\U0010fffe")
                for fonts, samples in zip(found, ("乐谱", "aRg")):
                    if all(shape(c) not in (missing, shape(" ")) for c in samples):
                        files = fonts.setdefault(font.getname()[0], [])
                        if str(file) not in files:
                            files.append(str(file))
            except Exception:                # 坏掉的字体，或者后面没有了
                break
            if file.suffix.lower() != ".ttc":
                break
    return found


def saved(place="fonts"):
    """用户选的 ((中文字体, 文件), (英文字体, 文件))。没选过，或者字体已经卸载了，就是 None，用默认的。place 是哪里的字体。"""
    chosen = settings.get(place) or {}

    def read(kind):
        try:
            name, files = chosen[kind]
            return (name, tuple(files)) if files and all(Path(f).is_file() for f in files) else None
        except (KeyError, TypeError, ValueError):
            return None
    return read("chinese"), read("english")


def save(chinese, english, place="fonts"):
    settings.put(place, {"chinese": chinese, "english": english})


def face(fonts, words=""):
    """在谱子上直接打字时用的字体名字，和排出来的一样。"""
    chinese, english = fonts
    if chinese and CHINESE.search(words):
        return chinese[0]
    return english[0] if english else _typed()


def single(file, family):
    """字体文件的内容。.ttc 里有好几种字体，排版软件不认识，就把要的那一种单独取出来。"""
    data = Path(file).read_bytes()
    if data[:4] != b"ttcf":
        return data
    count = struct.unpack(">L", data[8:12])[0]
    index = next((i for i in range(count) if ImageFont.truetype(file, 24, i).getname()[0] == family), 0)
    at = struct.unpack(">L", data[12 + 4 * index:16 + 4 * index])[0]
    tables = struct.unpack(">H", data[at + 4:at + 6])[0]
    head, body, place = data[at:at + 12], b"", 12 + 16 * tables
    for k in range(tables):
        tag, check, start, size = struct.unpack(">4sLLL", data[at + 12 + 16 * k:at + 28 + 16 * k])
        head += struct.pack(">4sLLL", tag, check, place + len(body), size)
        body += data[start:start + size] + b"\0" * (-size % 4)
    return head + body


def ask_fonts(app, now, title="谱子上的字体", parent=None):
    """打开选字体的窗口。parent 是从哪个窗口里打开的。返回 (中文字体, 英文字体)，格式和 saved 一样；取消就返回 None。"""
    box = Dialog(app)
    box.title(t(title))
    box.transient(parent or app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + (240 if parent else 160)}+{app.winfo_rooty() + (110 if parent else 60)}")
    s = ctk.ScalingTracker.get_widget_scaling(app)
    page, answer, lists = ctk.CTkFrame(box, fg_color="transparent"), [], []
    page.pack(padx=26, pady=22)
    for k, (title, sample) in enumerate(((t("中文"), "春眠不觉晓 歌声"), (t("英文"), "Rise up and sing"))):
        app._label(page, title, bold=True).grid(row=0, column=k, sticky="w", padx=(0 if not k else 16, 0), pady=(0, 6))
        frame = ctk.CTkFrame(page, fg_color=CARD, border_width=1, border_color=EDGE, corner_radius=8)
        frame.grid(row=1, column=k, padx=(0 if not k else 16, 0))
        rows = tk.Listbox(frame, width=26, height=12, exportselection=False, activestyle="none", relief="flat", borderwidth=0,
                          highlightthickness=0, font=(app._font().cget("family"), -round(14 * s)), background=shade(CARD),
                          foreground=shade(INK), selectbackground=shade(ACCENT), selectforeground=shade(ON_ACCENT))
        bar = ctk.CTkScrollbar(frame, command=rows.yview, button_color=EDGE, button_hover_color=SOFT)
        rows.configure(yscrollcommand=bar.set)
        rows.pack(side="left", padx=(10, 0), pady=8)
        bar.pack(side="left", fill="y", padx=4, pady=6)
        rows.insert("end", t("正在找电脑里的字体……"))
        shown = tk.Label(page, text=sample, height=2, background=shade(PAGE), foreground=shade(INK))
        shown.grid(row=2, column=k, sticky="w", padx=(0 if not k else round(16 * s), 0), pady=(round(8 * s), 0))
        lists.append((rows, shown, []))

    def show(k):
        rows, shown, names = lists[k]
        picked = rows.curselection()
        name = names[picked[0]] if picked and names else None
        default = ("PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei") if not k else _typed()
        shown.configure(font=(name or default, -round(22 * s)))

    def fill():
        if not box.winfo_exists():
            return
        if search.is_alive():
            box.after(60, fill)
            return
        for k, (rows, _, names) in enumerate(lists):
            fonts = installed()[k]
            known = sorted((n for n in fonts if n in NAMES), key=list(NAMES).index) if not k else []
            names[:] = [None, *known, *sorted((n for n in fonts if n not in known), key=str.lower)]
            rows.delete(0, "end")
            for name in names:
                rows.insert("end", t("默认") if name is None else f"{NAMES[name]}（{name}）" if not k and name in NAMES else name)
            at = names.index(now[k][0]) if now[k] and now[k][0] in names else 0
            rows.selection_set(at)
            rows.see(at)
            rows.bind("<<ListboxSelect>>", lambda e, k=k: show(k))
            show(k)
        done.configure(state="normal")

    def finish():
        picked = []
        for k, (rows, _, names) in enumerate(lists):
            chosen = rows.curselection()
            name = names[chosen[0]] if chosen else None
            picked.append((name, tuple(installed()[k][name])) if name else None)
        answer.append(tuple(picked))
        box.destroy()

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=3, columnspan=2, sticky="e", pady=(16, 0))
    app._button(buttons, t("取消"), box.destroy, width=80).pack(side="left", padx=(0, 10))
    done = app._button(buttons, t("确定"), finish, main=True, width=80)
    done.configure(state="disabled")
    done.pack(side="left")
    box.bind("<Escape>", lambda e: box.destroy())
    search = threading.Thread(target=installed, daemon=True)
    search.start()
    fill()
    box.after(100, lambda: box.winfo_exists() and (box.grab_set(), box.focus_set()))
    box.wait_window()
    return answer[0] if answer else None
