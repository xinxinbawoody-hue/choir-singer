"""窗口界面。耗时的工作（下载、合成）放在后台线程，界面通过队列收消息，所以不会卡住。"""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from tkinterdnd2 import DND_FILES, TkinterDnD

from . import i18n, voices
from .i18n import t
from .lyrics import has_latin
from .render import Cancelled, Job, default_voice, render
from .score import ScoreError, read_score

SKIP = "不唱"                                # 这几个表里的文字显示时再翻译
QUALITY = {"快速试听（每声部 1 人）": (1, 8), "标准（每声部 2 人）": (2, 20), "大合唱（每声部 3 人）": (3, 20)}
LATIN = {"英文": "english", "汉语拼音": "pinyin"}
SCORES = (".musicxml", ".mxl", ".xml", ".mscz", ".mscx")
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "WenQuanYi Zen Hei"

# 每个颜色都是 (浅色模式, 深色模式)，跟随系统
PAGE = ("#EEF1F5", "#171A21")
CARD = ("#FFFFFF", "#212630")
EDGE = ("#D8DEE7", "#323947")
INK = ("#1B2330", "#EDF0F5")
SOFT = ("#647084", "#97A2B5")
ACCENT = ("#3F55C6", "#6C82F0")
PRESSED = ("#3246AC", "#5A70DE")
QUIET = ("#E6EAF1", "#2D3441")               # 次要按钮
QUIET_PRESSED = ("#D9DFE9", "#394151")
PICKED = ("#FFFFFF", "#4A5468")
PARTS = (("#CF4A74", "#EE7A9C"), ("#C9801E", "#EDB04F"), ("#23897A", "#4FC0AD"), ("#3C6FC4", "#74A5F2"),
         ("#8453BE", "#B78CEB"), ("#5F7F2E", "#A3C467"))


class App(ctk.CTk, TkinterDnD.DnDWrapper):
    def __init__(self):
        super().__init__(fg_color=PAGE)
        self.TkdndVersion = TkinterDnD._require(self)
        self.geometry("880x660")
        self.minsize(760, 560)
        icon = Path(__file__).parent / "data" / "icon.ico"
        if sys.platform == "win32":
            self.iconbitmap(str(icon))
        self.messages = queue.Queue()
        self.stop = threading.Event()
        self.working = False
        self.lines, self.rows, self.warnings, self.score, self.result = [], [], [], None, None
        self.quality_choice, self.latin_choice = 1, 0
        self._build()
        self.drop_target_register(DND_FILES)
        self.dnd_bind("<<DropEnter>>", lambda e: self._highlight(True) or e.action)
        self.dnd_bind("<<DropLeave>>", lambda e: self._highlight(False) or e.action)
        self.dnd_bind("<<Drop>>", self._dropped)
        self.after(80, self._poll)

    # ---------- 小部件 ----------
    @staticmethod
    def _font(size=13, bold=False):
        return ctk.CTkFont(FONT, size, "bold" if bold else "normal")

    def _label(self, parent, text="", size=13, bold=False, color=INK, **kw):
        return ctk.CTkLabel(parent, text=text, font=self._font(size, bold), text_color=color, **kw)

    def _button(self, parent, text, command, main=False, **kw):
        look = (dict(fg_color=ACCENT, hover_color=PRESSED, text_color=("#FFFFFF", "#10131A"),
                     text_color_disabled=("#E3E7F7", "#3A4260")) if main
                else dict(fg_color=QUIET, hover_color=QUIET_PRESSED, text_color=INK, text_color_disabled=SOFT))
        return ctk.CTkButton(parent, text=text, command=command, corner_radius=8, height=44 if main else 36,
                             font=self._font(15 if main else 13, main), **look, **kw)

    def _menu(self, parent, values, index, width, command=lambda i: None):
        menu = ctk.CTkOptionMenu(
            parent, values=values, width=width, height=34, corner_radius=8, font=self._font(), dropdown_font=self._font(),
            fg_color=QUIET, button_color=QUIET, button_hover_color=QUIET_PRESSED, text_color=INK,
            dropdown_fg_color=CARD, dropdown_text_color=INK, dropdown_hover_color=QUIET,
            command=lambda value: command(values.index(value)))
        menu.set(values[index])
        return menu

    # ---------- 界面 ----------
    def _build(self):
        self.title(t("合唱谱演唱"))
        self.page = ctk.CTkFrame(self, fg_color="transparent")
        self.page.pack(fill="both", expand=True, padx=28, pady=(20, 22))
        self.page.columnconfigure(0, weight=1)
        self.page.rowconfigure(1, weight=1)
        header = ctk.CTkFrame(self.page, fg_color="transparent")
        header.grid(sticky="ew", pady=(0, 16))
        self._label(header, t("合唱谱演唱"), 22, True).pack(side="left")
        self.language = ctk.CTkSegmentedButton(
            header, values=list(i18n.LANGUAGES.values()), command=self._switch_language, font=self._font(12), height=30,
            corner_radius=8, fg_color=QUIET, unselected_color=QUIET, unselected_hover_color=QUIET_PRESSED,
            selected_color=PICKED, selected_hover_color=PICKED, text_color=INK)
        self.language.set(i18n.LANGUAGES[i18n.current])
        self.language.pack(side="right")
        self.rows = []
        if self.lines:
            self._build_score()
        else:
            self._build_welcome()

    def _build_welcome(self):
        """还没有谱子：整块区域都是放谱子的地方。"""
        self.drop = ctk.CTkFrame(self.page, fg_color=CARD, border_color=EDGE, border_width=2, corner_radius=14)
        self.drop.grid(row=1, sticky="nsew")
        middle = ctk.CTkFrame(self.drop, fg_color="transparent")
        middle.place(relx=.5, rely=.5, anchor="center")
        Staff(middle).pack(pady=(0, 22))
        self.drop_text = self._label(middle, t("把谱子拖到这里"), 20, True)
        self.drop_text.pack()
        self._label(middle, t("支持 MuseScore 文件（.mscz）和导出的 MusicXML"), color=SOFT).pack(pady=(6, 20))
        self.open_button = self._button(middle, t("选择文件"), self.choose_score, main=True, width=160)
        self.open_button.pack()
        self.status = self._label(middle, color=SOFT)
        self.status.pack(pady=(14, 0))

    def _build_score(self):
        self.drop = ctk.CTkFrame(self.page, fg_color=CARD, border_color=EDGE, border_width=1, corner_radius=14)
        self.drop.grid(row=1, sticky="nsew")
        self.drop.columnconfigure(0, weight=1)
        self.drop.rowconfigure(2, weight=1)

        top = ctk.CTkFrame(self.drop, fg_color="transparent")
        top.grid(sticky="ew", padx=20, pady=(16, 8))
        self.open_button = self._button(top, t("换一份谱子"), self.choose_score, width=120)
        self.open_button.pack(side="right")
        self._label(top, self.score.name, 16, True).pack(anchor="w")
        seconds = round(max(line.notes[-1].end for line in self.lines))
        self._label(top, t("{count} 个声部，{time}", count=len(self.lines), time=f"{seconds // 60}:{seconds % 60:02}"),
                    color=SOFT, height=20).pack(anchor="w")
        self.notice = self._label(self.drop, "\n".join(map(str, self.warnings)), 12, color=SOFT, justify="left", height=0,
                                  wraplength=760)
        if self.warnings:
            self.notice.grid(row=1, sticky="w", padx=20)

        table = ctk.CTkScrollableFrame(self.drop, fg_color="transparent", scrollbar_button_color=EDGE,
                                       scrollbar_button_hover_color=SOFT)
        table.grid(row=2, sticky="nsew", padx=(10, 6), pady=(0, 10))
        table.columnconfigure(2, weight=1)
        names = [t(v.name) for v in voices.VOICES.values()] + [t(SKIP)]
        length = max(line.notes[-1].end for line in self.lines)
        for column, text in ((3, t("声音")), (4, t("音量"))):
            self._label(table, text, 12, color=SOFT, height=18).grid(row=0, column=column, sticky="w",
                                                                      padx=(18 if column == 3 else 4, 0))
        for r, line in enumerate(self.lines, 1):
            row = Row(line, PARTS[(r - 1) % len(PARTS)], list(voices.VOICES).index(default_voice(line)))
            name = ctk.CTkFrame(table, fg_color="transparent")
            name.grid(row=r, column=0, sticky="w", padx=(10, 14), pady=9)
            self._label(name, line.name, 14, True, color=row.color, height=22, wraplength=150, justify="left").pack(anchor="w")
            low, high = min(n.midi for n in line.notes), max(n.midi for n in line.notes)
            self._label(name, f"{pitch_name(low)} – {pitch_name(high)}", 11, color=SOFT, height=16).pack(anchor="w")
            row.melody = Melody(table, line, length, row.color)
            row.melody.grid(row=r, column=2, sticky="ew", pady=9)
            row.menu = self._menu(table, names, row.voice, 150, lambda i, row=row: row.choose(i))
            row.menu.grid(row=r, column=3, padx=(16, 12))
            row.slider = ctk.CTkSlider(table, from_=0, to=2, width=110, height=16, button_color=row.color,
                                       button_hover_color=row.color, progress_color=row.color, fg_color=QUIET,
                                       command=lambda v, row=row: setattr(row, "volume", v))
            row.slider.set(row.volume)
            row.slider.grid(row=r, column=4, padx=(0, 8))
            self.rows.append(row)

        options = ctk.CTkFrame(self.page, fg_color="transparent")
        options.grid(row=2, sticky="ew", pady=(14, 0))
        self._label(options, t("效果"), color=SOFT).pack(side="left", padx=(0, 8))
        self.quality = self._menu(options, [t(q) for q in QUALITY], self.quality_choice, 240,
                                  lambda i: setattr(self, "quality_choice", i))
        self.quality.pack(side="left")
        self.latin = self._menu(options, [t(k) for k in LATIN], self.latin_choice, 110,
                                lambda i: setattr(self, "latin_choice", i))
        if has_latin(self.lines):
            self._label(options, t("字母歌词按"), color=SOFT).pack(side="left", padx=(20, 8))
            self.latin.pack(side="left")

        bottom = ctk.CTkFrame(self.page, fg_color="transparent")
        bottom.grid(row=3, sticky="ew", pady=(14, 0))
        self.go = self._button(bottom, t("开始演唱"), self.start, main=True, width=150)
        self.go.pack(side="left")
        self.folder_button = self._button(bottom, t("打开文件夹"), lambda: open_path(self.result.parent), width=110)
        self.play_button = self._button(bottom, t("播放"), lambda: open_path(self.result), width=90)
        middle = ctk.CTkFrame(bottom, fg_color="transparent")
        middle.pack(side="left", fill="x", expand=True, padx=18)
        self.status = self._label(middle, anchor="w", height=20)
        self.status.pack(fill="x")
        self.bar = ctk.CTkProgressBar(middle, height=6, progress_color=ACCENT, fg_color=QUIET)
        self.bar.set(0)
        if self.result:
            self._can_play()

    def _can_play(self):
        self.folder_button.pack(side="right")
        self.play_button.pack(side="right", padx=(0, 8))

    def _switch_language(self, name):
        """换语言：重新画一遍界面，保留已经打开的谱子和做过的选择。"""
        chosen = {v: k for k, v in i18n.LANGUAGES.items()}[name]
        if chosen == i18n.current:
            return
        i18n.use(chosen)
        i18n.save()
        before = self.rows
        self.page.destroy()
        self._build()
        for old, new in zip(before, self.rows):
            new.restore(old)

    # ---------- 拖拽 ----------
    def _highlight(self, on):
        if not self.working:
            self.drop.configure(border_color=ACCENT if on else EDGE)

    def _dropped(self, event):
        self._highlight(False)
        paths = [Path(p) for p in self.tk.splitlist(event.data)]
        if paths and not self.working:
            score = next((p for p in paths if p.suffix.lower() in SCORES), None)
            if score:
                self.load_score(score)
            else:
                self.status.configure(text=t("这不是谱子文件。请拖入 .mscz、.musicxml、.mxl 或 .xml。"))
        return event.action

    # ---------- 操作 ----------
    def choose_score(self):
        path = filedialog.askopenfilename(title=t("选择文件"), filetypes=[
            (t("乐谱"), " ".join("*" + s for s in SCORES)), (t("所有文件"), "*.*")])
        if path:
            self.load_score(path)

    def load_score(self, path):
        path = Path(path)
        self.status.configure(text=t("正在读谱……"))
        self._busy(True)
        self._work(lambda: ("score", (path, *read_score(path))))

    def start(self):
        if self.working:
            self.stop.set()
            self.status.configure(text=t("正在停止……"))
            return
        ids = list(voices.VOICES)            # 选项的顺序是：各个声音，最后一项是“不唱”
        chosen = [row for row in self.rows if row.voice < len(ids)]
        jobs = [Job(row.line, ids[row.voice], row.volume) for row in chosen]
        if not jobs:
            self.status.configure(text=t("请至少给一个声部选声音。"))
            return
        missing = [k for k in ids if any(j.voice == k for j in jobs) and not voices.is_installed(k)]
        if missing and not self._agree(missing):
            return
        singers, steps = list(QUALITY.values())[self.quality_choice]
        latin = list(LATIN.values())[self.latin_choice]
        out = self.score.with_name(f"{self.score.stem}_{t('演唱')}")
        self.stop.clear()
        self.result = None
        for row in self.rows:
            row.melody.progress(0)
        self.folder_button.pack_forget()
        self.play_button.pack_forget()
        self.bar.set(0)
        self.bar.pack(fill="x", pady=(6, 0))
        self._busy(True)
        self.go.configure(text=t("停止"), state="normal")
        progress = lambda fraction, text: self.messages.put(("progress", (fraction, text)))
        singing = lambda part, fraction: self.messages.put(("singing", (chosen[part], fraction)))

        def work():
            for k in missing:
                name = t(voices.VOICES[k].name)
                voices.install(k, lambda f: progress(f, t("正在下载 {name}：{percent}", name=name, percent=f"{f:.0%}")),
                               self.stop.is_set)
            return "done", render(jobs, out, singers, steps, latin, progress, singing, self.stop.is_set)
        self._work(work)

    def _agree(self, missing):
        """第一次用某个声库时，说明使用条款并征得同意。"""
        box = ctk.CTkToplevel(self, fg_color=PAGE)
        box.title(t("下载声音"))
        box.transient(self)
        box.resizable(False, False)
        box.geometry(f"+{self.winfo_rootx() + 120}+{self.winfo_rooty() + 60}")
        page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
        page.pack(padx=26, pady=22)
        size = sum(voices.VOICES[k].size_mb for k in missing)
        self._label(page, t("第一次使用要下载声音，共约 {size} MB。它们由各自的作者提供：", size=size),
                    wraplength=480, justify="left").pack(anchor="w", pady=(0, 12))
        for k in missing:
            v = voices.VOICES[k]
            card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
            card.pack(fill="x", pady=5)
            self._label(card, t(v.name), 14, True).pack(anchor="w", padx=16, pady=(10, 0))
            self._label(card, t(v.terms), wraplength=450, justify="left").pack(anchor="w", padx=16)
            link = self._label(card, t("查看完整条款"), color=ACCENT, cursor="hand2")
            link.pack(anchor="w", padx=16, pady=(0, 8))
            link.bind("<Button-1>", lambda e, url=v.terms_url: webbrowser.open(url))
        buttons = ctk.CTkFrame(page, fg_color="transparent")
        buttons.pack(fill="x", pady=(16, 0))
        self._button(buttons, t("同意并下载"), lambda: (answer.append(1), box.destroy()), main=True).pack(side="right")
        self._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
        box.wait_visibility()
        box.grab_set()
        self.wait_window(box)
        return bool(answer)

    # ---------- 后台工作 ----------
    def _work(self, job):
        def run():
            try:
                self.messages.put(job())
            except (Cancelled, InterruptedError):
                self.messages.put(("stopped", None))
            except (ScoreError, voices.DownloadError) as e:
                self.messages.put(("error", t(str(e))))
            except OSError as e:
                self.messages.put(("error", str(e)))
            except Exception:
                self.messages.put(("error", t("出错了，请把下面的内容发给开发者：") + "\n\n" + traceback.format_exc()[-1500:]))
        threading.Thread(target=run, daemon=True).start()

    def _busy(self, busy):
        self.working = busy
        state = "disabled" if busy else "normal"
        for w in [self.open_button, self.language] + [w for row in self.rows for w in (row.menu, row.slider)]:
            w.configure(state=state)
        if self.rows:
            for w in (self.quality, self.latin, self.go):
                w.configure(state=state)
            self.go.configure(text=t("开始演唱"))

    def _poll(self):
        while not self.messages.empty():
            kind, data = self.messages.get()
            if kind == "progress":
                self.bar.set(data[0])
                self.status.configure(text=data[1])
            elif kind == "singing":
                data[0].melody.progress(data[1])
            elif kind == "score":
                self.score, self.lines, self.warnings = data
                self.working, self.result = False, None
                self.page.destroy()
                self._build()
            else:
                self._finished(kind, data)
        self.after(80, self._poll)

    def _finished(self, kind, data):
        self._busy(False)
        if self.rows:
            self.bar.pack_forget()
        if kind == "done":
            self.result, unknown = data
            self._can_play()
            self.status.configure(text=t("完成，已保存到“{folder}”文件夹", folder=self.result.parent.name))
            if unknown:
                self.notice.configure(text=t("这些歌词不认识，读音是猜的：{words}", words=", ".join(unknown[:20])))
                self.notice.grid(row=1, sticky="w", padx=20)
        elif kind == "stopped":
            self.status.configure(text=t("已停止"))
        else:
            self.status.configure(text=t("没有完成"))
            messagebox.showerror(t("合唱谱演唱"), data)


class Row:
    """一个声部的设置。"""

    def __init__(self, line, color, voice):
        self.line, self.color, self.voice, self.volume = line, color, voice, 1.0
        self.menu = self.slider = self.melody = None

    def choose(self, voice):
        self.voice = voice
        self.melody.mute(voice >= len(voices.VOICES))

    def restore(self, old):
        self.menu.set(self.menu.cget("values")[old.voice])
        self.choose(old.voice)
        self.volume = old.volume
        self.slider.set(old.volume)
        self.melody.progress(old.melody.fraction)


class Drawing(tk.Canvas):
    """会跟随深浅色和窗口大小重画的画布。"""

    def __init__(self, parent, width, height):
        self.scale_factor = ctk.ScalingTracker.get_widget_scaling(parent)
        super().__init__(parent, highlightthickness=0, borderwidth=0,
                         width=int(width * self.scale_factor), height=int(height * self.scale_factor))
        ctk.AppearanceModeTracker.add(lambda mode: self.winfo_exists() and self.redraw(), self)
        self.bind("<Configure>", lambda e: self.redraw())

    @staticmethod
    def shade(pair):
        return pair[1] if ctk.get_appearance_mode() == "Dark" else pair[0]


class Melody(Drawing):
    """把一个声部的旋律画成小横条：越高的音越靠上，唱过的部分变成实色。"""

    def __init__(self, parent, line, length, color):
        self.line, self.length, self.color = line, length, color
        self.fraction, self.muted = 0, False
        super().__init__(parent, 200, 44)

    def progress(self, fraction):
        self.fraction = fraction
        self.redraw()

    def mute(self, muted):
        self.muted = muted
        self.redraw()

    def redraw(self):
        self.delete("all")
        self.configure(background=self.shade(CARD))
        width, height, s = self.winfo_width(), self.winfo_height(), self.scale_factor
        low, high = min(n.midi for n in self.line.notes), max(n.midi for n in self.line.notes)
        thick = 4 * s
        step = (height - thick - 6 * s) / max(high - low, 7)
        full = self.shade(self.color)
        pale = blend(full, self.shade(CARD), .62)
        if self.muted:
            full = pale = self.shade(EDGE)
        until = self.fraction * self.line.notes[-1].end
        for n in self.line.notes:
            x0, x1 = n.start / self.length * width, max(n.end / self.length * width - 1.5 * s, 0)
            y = 3 * s + (high - n.midi) * step
            self.create_rectangle(x0, y, max(x1, x0 + 2), y + thick, width=0,
                                  fill=full if self.fraction and n.end <= until + 1e-6 else pale)


class Staff(Drawing):
    """欢迎页的图案：五线谱上的四条旋律，四种颜色对应四个声部。"""

    TUNES = ((0, 1, 2, 1.5, 1, .5), (2, 2.5, 3, 2.5, 3, 2.5), (4.5, 4, 3.8, 4, 4.5, 4), (6.5, 6, 5.5, 6, 6.8, 6))

    def __init__(self, parent):
        super().__init__(parent, 300, 104)

    def redraw(self):
        self.delete("all")
        self.configure(background=self.shade(CARD))
        w, h, s = self.winfo_width(), self.winfo_height(), self.scale_factor
        for i in range(5):
            y = h * (i + 1) / 6
            self.create_line(0, y, w, y, fill=self.shade(EDGE), width=max(1, s))
        for tune, color in zip(self.TUNES, PARTS):
            for i, level in enumerate(tune):
                x, y = w * (i + .12) / 6, 6 * s + (h - 18 * s) * level / 7
                self.create_line(x, y, x + w / 6 * .72, y, fill=self.shade(color), width=7 * s, capstyle="round")


def blend(a, b, amount):
    """把颜色 a 往 b 混合，amount 是 b 占的比例。"""
    channels = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(channels(a), channels(b)))


def pitch_name(midi):
    return ("C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B")[midi % 12] + str(midi // 12 - 1)


def open_path(path):
    """用系统默认程序打开文件或文件夹。"""
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def sing_without_window(path, out):
    """不开窗口直接唱完一份谱子，自动检查打包好的软件时使用。"""
    lines, _ = read_score(path)
    jobs = [Job(line, default_voice(line)) for line in lines]
    for k in {j.voice for j in jobs}:
        if not voices.is_installed(k):
            voices.install(k)
    render(jobs, out, singers=1, steps=4)


def main():
    i18n.load()
    if sys.argv[1:2] == ["--render"]:
        sing_without_window(*sys.argv[2:4])
        return
    app = App()
    if len(sys.argv) > 1:                    # 把谱子拖到程序图标上也能打开
        app.load_score(sys.argv[1])
    app.mainloop()
