"""窗口界面。耗时的工作（下载、合成）放在后台线程，界面通过队列收消息，所以不会卡住。"""
import ctypes
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.font
import traceback
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import voices
from .lyrics import has_latin
from .render import Cancelled, Job, default_voice, render
from .score import ScoreError, read_score

SKIP = "不唱"
QUALITY = {"快速试听（每声部 1 人）": (1, 8), "标准（每声部 2 人）": (2, 20), "大合唱（每声部 3 人）": (3, 20)}
LATIN = {"英文": "english", "汉语拼音": "pinyin"}
FONT = "Microsoft YaHei UI" if sys.platform == "win32" else "WenQuanYi Zen Hei"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("合唱谱演唱")
        scale = self.winfo_fpixels("1i") / 96
        self.geometry(f"{int(760 * scale)}x{int(620 * scale)}")
        self.minsize(int(640 * scale), int(520 * scale))
        self.messages = queue.Queue()
        self.stop = threading.Event()
        self.lines, self.rows, self.score, self.result = [], [], None, None
        self._style()
        self._build()
        self.after(80, self._poll)

    # ---------- 界面 ----------
    def _style(self):
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            tk.font.nametofont(name).configure(family=FONT, size=10)
        style = ttk.Style(self)
        if "vista" not in style.theme_names():
            style.theme_use("clam")
        style.configure("Title.TLabel", font=(FONT, 16, "bold"))
        style.configure("Hint.TLabel", foreground="#666666")
        style.configure("Go.TButton", font=(FONT, 11, "bold"), padding=8)

    def _build(self):
        page = ttk.Frame(self, padding=20)
        page.pack(fill="both", expand=True)
        ttk.Label(page, text="合唱谱演唱", style="Title.TLabel").pack(anchor="w")

        top = ttk.Frame(page)
        top.pack(fill="x", pady=(12, 4))
        self.open_button = ttk.Button(top, text="打开谱子…", command=self.choose_score)
        self.open_button.pack(side="left")
        self.file_label = ttk.Label(top, text="支持 MuseScore 文件和导出的 MusicXML", style="Hint.TLabel")
        self.file_label.pack(side="left", padx=12)

        self.parts = ttk.LabelFrame(page, text="声部", padding=12)
        self.parts.pack(fill="both", expand=True, pady=10)
        self.canvas = tk.Canvas(self.parts, highlightthickness=0, height=120,
                                background=ttk.Style(self).lookup("TFrame", "background"))
        bar = ttk.Scrollbar(self.parts, command=self.canvas.yview)
        self.table = ttk.Frame(self.canvas)
        window = self.canvas.create_window(0, 0, anchor="nw", window=self.table)
        self.table.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.table.columnconfigure(0, weight=1)
        ttk.Label(self.table, text="打开谱子后，在这里给每个声部选声音。", style="Hint.TLabel").grid()

        options = ttk.Frame(page)
        options.pack(fill="x")
        ttk.Label(options, text="效果").pack(side="left")
        self.quality = self._choice(options, list(QUALITY), 1, 24)
        self.quality.pack(side="left", padx=(6, 20))
        self.latin_label = ttk.Label(options, text="字母歌词按")
        self.latin = self._choice(options, list(LATIN), 0, 10)

        self.notice = ttk.Label(page, style="Hint.TLabel", wraplength=700, justify="left")
        self.notice.pack(fill="x", pady=(10, 0))
        self.bar = ttk.Progressbar(page, maximum=1.0)
        self.bar.pack(fill="x", pady=(10, 4))
        self.status = ttk.Label(page, text="")
        self.status.pack(anchor="w")

        bottom = ttk.Frame(page)
        bottom.pack(fill="x", pady=(10, 0))
        self.go = ttk.Button(bottom, text="开始演唱", style="Go.TButton", command=self.start, state="disabled")
        self.go.pack(side="left")
        self.folder_button = ttk.Button(bottom, text="打开文件夹", command=lambda: open_path(self.result.parent),
                                        state="disabled")
        self.folder_button.pack(side="right")
        self.play_button = ttk.Button(bottom, text="播放", command=lambda: open_path(self.result), state="disabled")
        self.play_button.pack(side="right", padx=8)

    @staticmethod
    def _choice(parent, values, index, width):
        box = ttk.Combobox(parent, values=values, state="readonly", width=width)
        box.current(index)
        return box

    def _show_parts(self):
        for w in self.table.winfo_children():
            w.destroy()
        self.rows = []
        for c, text in enumerate(("声部", "声音", "音量")):
            ttk.Label(self.table, text=text, style="Hint.TLabel").grid(row=0, column=c, sticky="w", padx=6)
        names = [v.name for v in voices.VOICES.values()] + [SKIP]
        for r, line in enumerate(self.lines, 1):
            ttk.Label(self.table, text=line.name).grid(row=r, column=0, sticky="w", padx=6, pady=5)
            voice = self._choice(self.table, names, list(voices.VOICES).index(default_voice(line)), 16)
            voice.grid(row=r, column=1, padx=6)
            volume = tk.DoubleVar(value=1.0)
            ttk.Scale(self.table, from_=0, to=2, variable=volume, length=160).grid(row=r, column=2, padx=6)
            self.rows.append((line, voice, volume))

    # ---------- 操作 ----------
    def choose_score(self):
        path = filedialog.askopenfilename(title="打开谱子", filetypes=[
            ("乐谱", "*.musicxml *.mxl *.xml *.mscz *.mscx"), ("所有文件", "*.*")])
        if path:
            self.load_score(path)

    def load_score(self, path):
        self.score = Path(path)
        self.file_label.configure(text=self.score.name)
        self.status.configure(text="正在读谱……")
        self._busy(True, stoppable=False)
        self._work(lambda: ("score", read_score(path)))

    def start(self):
        if self.go.cget("text") == "停止":
            self.stop.set()
            self.status.configure(text="正在停止……")
            return
        ids = {v.name: k for k, v in voices.VOICES.items()}
        jobs = [Job(line, ids[v.get()], volume.get()) for line, v, volume in self.rows if v.get() != SKIP]
        if not jobs:
            messagebox.showinfo("合唱谱演唱", "请至少给一个声部选声音。")
            return
        missing = [k for k in voices.VOICES if any(j.voice == k for j in jobs) and not voices.is_installed(k)]
        if missing and not self._agree(missing):
            return
        singers, steps = QUALITY[self.quality.get()]
        latin, out = LATIN[self.latin.get()], self.score.with_name(self.score.stem + "_演唱")
        self.stop.clear()
        self._busy(True)
        progress = lambda fraction, text: self.messages.put(("progress", (fraction, text)))

        def work():
            for k in missing:
                name = voices.VOICES[k].name
                voices.install(k, lambda f: progress(f, f"正在下载 {name}：{f:.0%}"), self.stop.is_set)
            return "done", render(jobs, out, singers, steps, latin, progress, self.stop.is_set)
        self._work(work)

    def _agree(self, missing):
        """第一次用某个声库时，说明使用条款并征得同意。"""
        box = tk.Toplevel(self)
        box.title("下载声音")
        box.transient(self)
        box.resizable(False, False)
        page, answer = ttk.Frame(box, padding=20), []
        page.pack()
        size = sum(voices.VOICES[k].size_mb for k in missing)
        ttk.Label(page, text=f"第一次使用要下载声音，共约 {size} MB。它们由各自的作者提供：").pack(anchor="w")
        for k in missing:
            v = voices.VOICES[k]
            ttk.Label(page, text=v.name, font=(FONT, 11, "bold")).pack(anchor="w", pady=(12, 0))
            ttk.Label(page, text=v.terms, wraplength=460, justify="left").pack(anchor="w")
            link = ttk.Label(page, text="查看完整条款", foreground="#0a58ca", cursor="hand2")
            link.pack(anchor="w")
            link.bind("<Button-1>", lambda e, url=v.terms_url: webbrowser.open(url))
        buttons = ttk.Frame(page)
        buttons.pack(fill="x", pady=(18, 0))
        ttk.Button(buttons, text="同意并下载", command=lambda: (answer.append(1), box.destroy())).pack(side="right")
        ttk.Button(buttons, text="取消", command=box.destroy).pack(side="right", padx=8)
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
            except (ScoreError, OSError) as e:
                self.messages.put(("error", str(e)))
            except Exception:
                self.messages.put(("error", "出错了，请把下面的内容发给开发者：\n\n" + traceback.format_exc()[-1500:]))
        threading.Thread(target=run, daemon=True).start()

    def _busy(self, busy, stoppable=True):
        self.open_button.configure(state="disabled" if busy else "normal")
        for box in [self.quality, self.latin] + [r[1] for r in self.rows]:
            box.configure(state="disabled" if busy else "readonly")
        self.go.configure(text="停止" if busy and stoppable else "开始演唱",
                          state="normal" if (busy and stoppable) or (not busy and self.lines) else "disabled")
        if busy:
            for b in (self.play_button, self.folder_button):
                b.configure(state="disabled")

    def _poll(self):
        while not self.messages.empty():
            kind, data = self.messages.get()
            if kind == "progress":
                self.bar["value"], text = data
                self.status.configure(text=text)
                continue
            if kind == "score":
                self.lines, warnings = data
                self.result = None
                self._show_parts()
                self.notice.configure(text="\n".join(warnings))
                for w in (self.latin_label, self.latin):
                    w.pack_forget()
                if has_latin(self.lines):
                    self.latin_label.pack(side="left")
                    self.latin.pack(side="left", padx=6)
                self.status.configure(text=f"读到 {len(self.lines)} 个声部")
            elif kind == "done":
                self.result, unknown = data
                self.status.configure(text=f"完成，已保存到“{self.result.parent.name}”文件夹")
                if unknown:
                    self.notice.configure(text="这些歌词不认识，读音是猜的：" + "、".join(unknown[:20]))
            elif kind == "stopped":
                self.status.configure(text="已停止")
            elif kind == "error":
                self.status.configure(text="没有完成")
                messagebox.showerror("合唱谱演唱", data)
            self.bar["value"] = 0
            self._busy(False)
            if self.result:
                for b in (self.play_button, self.folder_button):
                    b.configure(state="normal")
        self.after(80, self._poll)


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
    if sys.argv[1:2] == ["--render"]:
        sing_without_window(*sys.argv[2:4])
        return
    if sys.platform == "win32":              # 高分辨率屏幕上字不发虚
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    app = App()
    if len(sys.argv) > 1:                    # 把谱子拖到程序图标上也能打开
        app.load_score(sys.argv[1])
    app.mainloop()
