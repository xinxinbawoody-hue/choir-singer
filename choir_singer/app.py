"""窗口界面。耗时的工作（下载、合成）放在后台线程，界面通过队列收消息，所以不会卡住。"""
import ctypes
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

from . import i18n, piano, settings, voices
from .i18n import t
from .lyrics import has_latin
from .mixer import Mixer
from .player import Player, PlayerError
from .render import Cancelled, Job, default_voice, positions, render
from .score import ScoreError, read_score
from .theme import (ACCENT, CARD, EDGE, FONT, INK, ON_ACCENT, ON_ACCENT_OFF, PAGE, PARTS, PIANO, PICKED, PRESSED, QUIET,
                    QUIET_PRESSED, SOFT, shade)
from .timeline import ROW, RULER, Timeline

SKIP, SKIP_PIANO = "不唱", "不弹"            # 这几个表里的文字显示时再翻译
QUALITY = {"快速试听（每声部 1 人）": (1, 8), "标准（每声部 2 人）": (2, 20), "大合唱（每声部 3 人）": (3, 20)}
LATIN = {"英文": "english", "汉语拼音": "pinyin"}
SCORES = (".musicxml", ".mxl", ".xml", ".mscz", ".mscx")
class App(ctk.CTk, TkinterDnD.DnDWrapper):
    def __init__(self):
        super().__init__(fg_color=PAGE)
        self.TkdndVersion = TkinterDnD._require(self)
        room = self.winfo_screenheight() / ctk.ScalingTracker.get_window_scaling(self) - 110
        self.geometry(f"1120x{int(min(870, max(600, room)))}")
        self.minsize(900, 600)
        icon = Path(__file__).parent / "data" / "icon.ico"
        if sys.platform == "win32":
            self.iconbitmap(str(icon))
        self.messages = queue.Queue()
        self.stop = threading.Event()
        self.working = False
        self.path, self.score, self.rows, self.result = None, None, [], None
        self.unknown = []
        self.mixer = Mixer()
        self.player = Player(self.mixer)
        self.was_playing = False
        self.quality_choice, self.latin_choice = 1, 0
        self._build()
        self.drop_target_register(DND_FILES)
        self.dnd_bind("<<DropEnter>>", lambda e: self._highlight(True) or e.action)
        self.dnd_bind("<<DropLeave>>", lambda e: self._highlight(False) or e.action)
        self.dnd_bind("<<Drop>>", self._dropped)
        self.bind("<space>", self._space)
        self.after(80, self._poll)
        self.after(33, self._follow)

    # ---------- 小部件 ----------
    @staticmethod
    def _font(size=13, bold=False):
        return ctk.CTkFont(FONT, size, "bold" if bold else "normal")

    def _label(self, parent, text="", size=13, bold=False, color=INK, **kw):
        return ctk.CTkLabel(parent, text=text, font=self._font(size, bold), text_color=color, **kw)

    def _button(self, parent, text, command, main=False, **kw):
        look = (dict(fg_color=ACCENT, hover_color=PRESSED, text_color=ON_ACCENT, text_color_disabled=ON_ACCENT_OFF) if main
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
        if self.score:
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
        self.drop.columnconfigure(1, weight=1)
        self.drop.rowconfigure(3, weight=1)

        top = ctk.CTkFrame(self.drop, fg_color="transparent")
        top.grid(columnspan=2, sticky="ew", padx=20, pady=(16, 6))
        self.open_button = self._button(top, t("换一份谱子"), self.choose_score, width=120)
        self.open_button.pack(side="right")
        for text, factor in (("＋", 1.5), ("－", 1 / 1.5)):
            self._button(top, text, lambda f=factor: self.timeline.set_zoom(self.timeline.zoom * f),
                         width=36).pack(side="right", padx=(0, 8))
        self._label(top, self.path.name, 16, True).pack(anchor="w")
        self._label(top, t("{count} 个声部，{time}", count=len(self.score.lines), time=clock(self.score.end)),
                    color=SOFT, height=20).pack(anchor="w")
        self.notice = self._label(self.drop, size=12, color=SOFT, justify="left", height=0, wraplength=980)
        self._show_notice()

        side = 286                           # 左边每个声部的控制区宽度
        ctk.CTkFrame(self.drop, width=side, height=RULER, fg_color="transparent").grid(row=2, column=0, padx=(12, 0))
        ruler = ctk.CTkFrame(self.drop, fg_color="transparent", height=RULER)
        ruler.grid(row=2, column=1, sticky="ew", padx=(0, 26))
        table = ctk.CTkScrollableFrame(self.drop, fg_color="transparent", scrollbar_button_color=EDGE,
                                       scrollbar_button_hover_color=SOFT)
        table.grid(row=3, columnspan=2, sticky="nsew", padx=(6, 4))
        table.columnconfigure(1, weight=1)
        clean_after_scrolling(table)
        self.table = table
        controls = ctk.CTkFrame(table, width=side, height=ROW * len(self.rows), fg_color="transparent")
        controls.grid(row=0, column=0)
        controls.grid_propagate(False)
        for r, row in enumerate(self.rows):
            self._build_row(controls, r, row, side)
        self.timeline = Timeline(ruler, table, self.score, self.rows, self._seek, self._edited)
        self.timeline.ruler.pack(fill="x")
        self.timeline.body.grid(row=0, column=1, sticky="ew")
        across = ctk.CTkScrollbar(self.drop, orientation="horizontal", height=12, command=self.timeline.scroll,
                                  button_color=EDGE, button_hover_color=SOFT)
        across.grid(row=4, column=1, sticky="ew", padx=(0, 26), pady=(2, 8))
        self.timeline.body.configure(xscrollcommand=across.set)

        options = ctk.CTkFrame(self.page, fg_color="transparent")
        options.grid(row=2, sticky="ew", pady=(14, 0))
        self._label(options, t("效果"), color=SOFT).pack(side="left", padx=(0, 8))
        self.quality = self._menu(options, [t(q) for q in QUALITY], self.quality_choice, 240,
                                  lambda i: setattr(self, "quality_choice", i))
        self.quality.pack(side="left")
        self.latin = self._menu(options, [t(k) for k in LATIN], self.latin_choice, 110,
                                lambda i: setattr(self, "latin_choice", i))
        if has_latin(self.score.lines):
            self._label(options, t("字母歌词按"), color=SOFT).pack(side="left", padx=(20, 8))
            self.latin.pack(side="left")

        bottom = ctk.CTkFrame(self.page, fg_color="transparent")
        bottom.grid(row=3, sticky="ew", pady=(14, 0))
        self.go = self._button(bottom, t("开始演唱"), self.start, main=True, width=150)
        self.go.pack(side="left")
        self.play_button = self._button(bottom, "▶", self._toggle, width=52)
        self.play_button.pack(side="left", padx=(10, 0))
        self.time = self._label(bottom, "", 13, width=110)
        self.time.pack(side="left", padx=(6, 0))
        self.folder_button = self._button(bottom, t("打开文件夹"), lambda: open_path(self.result.parent), width=110)
        self.save_button = self._button(bottom, t("导出音频"), self._save, width=110)
        self.save_button.pack(side="right")
        middle = ctk.CTkFrame(bottom, fg_color="transparent")
        middle.pack(side="left", fill="x", expand=True, padx=14)
        self.status = self._label(middle, anchor="w", height=20, size=12, color=SOFT,
                                  text=t("点时间轴可以跳转；拖动力度曲线可以调强弱，右键删除一个点"))
        self.status.pack(fill="x")
        self.bar = ctk.CTkProgressBar(middle, height=6, progress_color=ACCENT, fg_color=QUIET)
        self.bar.set(0)
        self._show_time()
        self._busy(self.working)

    def _build_row(self, parent, r, row, width):
        box = ctk.CTkFrame(parent, width=width, height=ROW, fg_color="transparent")
        box.place(x=0, y=r * ROW)
        box.pack_propagate(False)
        first = ctk.CTkFrame(box, fg_color="transparent", height=30)
        first.pack(fill="x", padx=(10, 14), pady=(8, 0))
        row.solo_button = self._toggle_button(first, "S", row, "solo")
        row.mute_button = self._toggle_button(first, "M", row, "muted")
        name = row.line.name if len(row.line.name) < 19 else row.line.name[:18] + "…"
        self._label(first, name, 14, True, color=row.color, height=24).pack(side="left")
        notes = [n.midi for n in row.line.notes]
        self._label(first, f"{pitch_name(min(notes))}–{pitch_name(max(notes))}", 11, color=SOFT, height=24).pack(side="left", padx=8)
        second = ctk.CTkFrame(box, fg_color="transparent")
        second.pack(fill="x", padx=(10, 14), pady=(6, 0))
        choices = row.choices()
        row.menu = self._menu(second, [text for _, text in choices], [k for k, _ in choices].index(row.voice), 158,
                              lambda i, row=row: self._choose_voice(row, i))
        row.menu.configure(dynamic_resizing=False)
        row.menu.pack(side="left")
        row.slider = ctk.CTkSlider(second, from_=0, to=2, width=94, height=16, button_color=row.color,
                                   button_hover_color=row.color, progress_color=row.color, fg_color=QUIET,
                                   command=row.set_volume)
        row.slider.set(row.volume)
        row.slider.pack(side="right")
        row.reset = self._label(box, t("恢复谱面力度"), 11, color=SOFT, cursor="hand2", height=18)
        row.reset.bind("<Button-1>", lambda e, row=row: self._reset(row))
        if row.edited:
            row.reset.pack(anchor="w", padx=12)

    def _toggle_button(self, parent, letter, row, field):
        def show():
            on = getattr(row, field)
            button.configure(fg_color=row.color if on else QUIET, text_color=ON_ACCENT if on else SOFT,
                             hover_color=row.color if on else QUIET_PRESSED)

        def click():
            setattr(row, field, not getattr(row, field))
            row.apply()
            show()
            for other in self.rows:
                other.hushed = any(x.solo for x in self.rows) and not other.solo
                self.timeline.refresh(other)
        button = ctk.CTkButton(parent, text=letter, width=26, height=24, corner_radius=6, font=self._font(11, True),
                               command=click)
        button.pack(side="right", padx=(4, 0))
        show()
        return button

    def _show_notice(self):
        texts = list(map(str, self.score.warnings))
        if self.unknown:
            texts.append(t("这些歌词不认识，读音是猜的：{words}", words=", ".join(self.unknown[:20])))
        self.notice.configure(text="\n".join(texts))
        if texts:
            self.notice.grid(row=1, columnspan=2, sticky="w", padx=20)

    def _switch_language(self, name):
        """换语言：重新画一遍界面，保留已经打开的谱子和做过的选择。"""
        chosen = {v: k for k, v in i18n.LANGUAGES.items()}[name]
        if chosen == i18n.current:
            return
        i18n.use(chosen)
        i18n.save()
        self.page.destroy()
        self._build()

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
        self.player.pause()
        self._work(lambda: ("score", (path, read_score(path))))

    def start(self):
        if self.working:
            self.stop.set()
            self.status.configure(text=t("正在停止……"))
            return
        if not any(row.voice for row in self.rows):
            self.status.configure(text=t("请至少给一个声部选声音。"))
            return
        singers, steps = list(QUALITY.values())[self.quality_choice]
        latin = list(LATIN.values())[self.latin_choice]
        # 只重新合成改过声音或效果的声部
        recipe = lambda row: (row.voice,) if row.line.piano else (row.voice, singers, steps, latin)
        rows = [row for row in self.rows if row.voice and row.recipe != recipe(row)]
        if not rows:
            self.status.configure(text=t("所有声部都已经是最新的"))
            return
        missing = [k for k in voices.VOICES if any(row.voice == k for row in rows) and not voices.is_installed(k)]
        if missing and not self._agree(missing):
            return
        self.player.pause()
        self.stop.clear()
        for row in rows:
            row.drop_track()
            self.timeline.paint(row)
        self._refresh_mixer()
        self._working_look()
        pans = dict(zip(map(id, self.score.lines), positions(self.score.lines)))
        progress = lambda fraction, text: self.messages.put(("progress", (fraction, text)))
        singing = lambda part, fraction: self.messages.put(("singing", (rows[part], fraction)))
        seconds = self.score.end

        def work():
            for k in missing:
                name = t(voices.VOICES[k].name)
                voices.install(k, lambda f: progress(f, t("正在下载 {name}：{percent}", name=name, percent=f"{f:.0%}")),
                               self.stop.is_set)
            jobs = [Job(row.line, sound_file(row.voice) if row.line.piano else row.voice, pans[id(row.line)]) for row in rows]
            tracks, unknown = render(jobs, seconds, singers, steps, latin, progress, singing, self.stop.is_set)
            return "sung", (list(zip(rows, tracks, map(recipe, rows))), unknown)
        self._work(work)

    def _working_look(self):
        self.bar.set(0)
        self.bar.pack(fill="x", pady=(6, 0))
        self._busy(True)
        self.go.configure(text=t("停止"), state="normal")

    def _choose_voice(self, row, i):
        voice = row.choices()[i][0]
        if voice == "browse":
            path = filedialog.askopenfilename(title=t("选择钢琴音源"), filetypes=[(t("SF2 音源"), "*.sf2")])
            if path:
                settings.put("piano", path)
                voice = "sf2:" + path
            else:
                voice = row.voice
        if voice != row.voice:
            row.voice = voice
            row.drop_track()
            self._refresh_mixer()
        choices = row.choices()
        row.menu.configure(values=[text for _, text in choices],
                           command=lambda text: self._choose_voice(row, [x for _, x in row.choices()].index(text)))
        row.menu.set(dict(choices)[row.voice])
        self.timeline.refresh(row)

    # ---------- 播放和调整 ----------
    def _refresh_mixer(self):
        self.mixer.tracks = [row.track for row in self.rows if row.track]
        state = "normal" if self.mixer.tracks and not self.working else "disabled"
        for w in (self.play_button, self.save_button):
            w.configure(state=state)

    def _toggle(self):
        try:
            self.player.toggle()
        except PlayerError as e:
            messagebox.showerror(t("合唱谱演唱"), str(e))

    def _space(self, event):
        if self.score and self.mixer.tracks and not self.working:
            self._toggle()

    def _seek(self, seconds):
        self.timeline.move_to(seconds)
        self.player.seek(seconds)
        self._show_time()

    def _show_time(self):
        self.time.configure(text=f"{clock(self.timeline.position)} / {clock(self.score.end)}")

    def _follow(self):
        """每秒约 30 次，让播放线跟着声音走。"""
        playing = self.player.playing
        if self.score and (playing or self.was_playing):
            self.timeline.move_to(min(self.player.seconds, self.score.end), follow=playing)
            self._show_time()
            if playing != self.was_playing:
                self.play_button.configure(text="❚❚" if playing else "▶")
        self.was_playing = playing
        self.after(33, self._follow)

    def _edited(self, row):
        """力度曲线改过了。人声马上生效；钢琴要按新的力度重新弹一遍，很快。"""
        row.show_reset()
        if not (row.line.piano and row.track) or self.working:
            return
        track, voice, length, recipe = row.track, row.voice, len(row.track.sound), row.recipe
        self.status.configure(text=t("正在更新钢琴……"))
        self._busy(True)

        def work():
            sound = piano.play(row.line, sound_file(voice), length)
            return "sung", ([(row, type(track)(row.line, sound, balance=track.balance), recipe)], None)
        self._work(work)

    def _reset(self, row):
        if not row.locked:
            row.line.loudness = list(row.original)
            self.timeline.refresh(row)
            self._edited(row)

    def _save(self):
        if self.working or not self.mixer.tracks:
            return
        out = self.path.with_name(f"{self.path.stem}_{t('演唱')}")
        self.status.configure(text=t("正在导出……"))
        self._busy(True)
        self._work(lambda: ("saved", self.mixer.save(out)))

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
        self._label(page, t("第一次使用要下载声音，共约 {size} MB。它们由各自的作者免费提供，请先看使用条款：", size=size),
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
            except (ScoreError, PlayerError, piano.PianoError, voices.DownloadError) as e:
                self.messages.put(("error", t(str(e))))
            except OSError as e:
                self.messages.put(("error", str(e)))
            except Exception:
                self.messages.put(("error", t("出错了，请把下面的内容发给开发者：") + "\n\n" + traceback.format_exc()[-1500:]))
        threading.Thread(target=run, daemon=True).start()

    def _busy(self, busy):
        self.working = busy
        state = "disabled" if busy else "normal"
        for w in (self.open_button, self.language):
            w.configure(state=state)
        if self.score:
            for w in [self.quality, self.latin, self.go] + [row.menu for row in self.rows]:
                w.configure(state=state)
            for row in self.rows:
                row.locked = busy
            self.go.configure(text=t("开始演唱"))
            self._refresh_mixer()
            if self.result and not busy:
                self.folder_button.pack(side="right", padx=(0, 8), after=self.save_button)
            else:
                self.folder_button.pack_forget()

    def _poll(self):
        while not self.messages.empty():
            kind, data = self.messages.get()
            if kind == "progress":
                self.bar.set(data[0])
                self.status.configure(text=data[1])
            elif kind == "singing":
                data[0].fraction = data[1]
                self.timeline.paint(data[0])
            elif kind == "score":
                self.path, self.score = data
                self.working, self.result, self.unknown = False, None, []
                singers = [line for line in self.score.lines if not line.piano]
                self.rows = [Row(line, PIANO if line.piano else PARTS[singers.index(line) % len(PARTS)])
                             for line in self.score.lines]
                self.mixer.tracks = []
                self.player.seek(0)
                self.page.destroy()
                self._build()
            else:
                self._finished(kind, data)
        self.after(80, self._poll)

    def _finished(self, kind, data):
        if self.score:
            self.bar.pack_forget()
        if kind == "sung":
            tracks, unknown = data
            for row, track, recipe in tracks:
                row.track, row.recipe, row.fraction = track, recipe, 1
                row.apply()
                self.timeline.paint(row)
            if unknown is not None:          # 刚唱完：自动存一份；只是改了钢琴力度就不存
                self.unknown = unknown
                self._show_notice()
                self._busy(False)
                self._save()
                return
            self.status.configure(text="")
        elif kind == "saved":
            self.result = data
            self.status.configure(text=t("已保存到“{folder}”文件夹", folder=data.parent.name))
        elif kind == "stopped":
            self.status.configure(text=t("已停止"))
        else:
            self.status.configure(text=t("没有完成"))
            messagebox.showerror(t("合唱谱演唱"), data)
        for row in self.rows:
            if not row.track and row.fraction:
                row.fraction = 0
                self.timeline.paint(row)
        self._busy(False)

    def destroy(self):
        self.stop.set()
        self.player.close()
        super().destroy()


class Row:
    """一个声部的设置和合成好的声音。"""

    def __init__(self, line, color):
        self.line, self.color, self.original = line, color, list(line.loudness)
        self.volume, self.muted, self.solo, self.hushed, self.locked = 1.0, False, False, False, False
        self.track = self.recipe = None      # recipe 记录这条音轨是用什么声音和效果合成的
        self.fraction = 0
        self.voice = default_voice(line)     # 空字符串表示不唱
        saved = settings.get("piano")
        if line.piano and saved and Path(saved).exists():
            self.voice = "sf2:" + saved

    def choices(self):
        """菜单里的选项：[(编号, 文字)]。"""
        if not self.line.piano:
            return [(k, t(v.name)) for k, v in voices.VOICES.items() if v.sings] + [("", t(SKIP))]
        files = {p for p in (settings.get("piano"), self.voice[4:] if self.voice.startswith("sf2:") else None) if p}
        return [("piano", t(voices.VOICES["piano"].name)), *(("sf2:" + p, Path(p).stem) for p in sorted(files)),
                ("browse", t("选择 SF2 音源…")), ("", t(SKIP_PIANO))]

    @property
    def silent(self):
        return self.muted or self.hushed or not self.voice

    @property
    def edited(self):
        return list(self.line.loudness) != self.original

    def show_reset(self):
        self.reset.pack_forget()
        if self.edited:
            self.reset.pack(anchor="w", padx=12)

    def set_volume(self, volume):
        self.volume = volume
        self.apply()

    def apply(self):
        if self.track:
            self.track.volume, self.track.muted, self.track.solo = self.volume, self.muted, self.solo

    def drop_track(self):
        self.track, self.recipe, self.fraction = None, None, 0


class Staff(tk.Canvas):
    """欢迎页的图案：五线谱上的四条旋律，四种颜色对应四个声部。"""

    TUNES = ((0, 1, 2, 1.5, 1, .5), (2, 2.5, 3, 2.5, 3, 2.5), (4.5, 4, 3.8, 4, 4.5, 4), (6.5, 6, 5.5, 6, 6.8, 6))

    def __init__(self, parent):
        self.s = ctk.ScalingTracker.get_widget_scaling(parent)
        super().__init__(parent, highlightthickness=0, borderwidth=0, width=int(300 * self.s), height=int(104 * self.s))
        ctk.AppearanceModeTracker.add(lambda mode: self.winfo_exists() and self.redraw(), self)
        self.redraw()

    def redraw(self):
        self.delete("all")
        self.configure(background=shade(CARD))
        w, h, s = 300 * self.s, 104 * self.s, self.s
        for i in range(5):
            y = h * (i + 1) / 6
            self.create_line(0, y, w, y, fill=shade(EDGE), width=max(1, s))
        for tune, color in zip(self.TUNES, PARTS):
            for i, level in enumerate(tune):
                x, y = w * (i + .12) / 6, 6 * s + (h - 18 * s) * level / 7
                self.create_line(x, y, x + w / 6 * .72, y, fill=shade(color), width=7 * s, capstyle="round")


def clean_after_scrolling(table):
    """Windows 滚动时直接搬动屏幕上的像素，电脑忙的时候（比如正在唱）会留下重影。滚动后让整个区域重画一遍。"""
    if sys.platform != "win32":
        return
    canvas, bar, waiting = table._parent_canvas, table._scrollbar, []

    def repaint():
        waiting.clear()
        if canvas.winfo_exists():
            ctypes.windll.user32.RedrawWindow(ctypes.c_void_p(canvas.winfo_id()), None, None, 0x81)   # 连同里面的所有小部件

    def scrolled(first, last):
        bar.set(first, last)
        if not waiting:
            waiting.append(canvas.after(30, repaint))
    canvas.configure(yscrollcommand=scrolled)


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def sound_file(voice):
    """钢琴音源文件的位置。"""
    if voice.startswith("sf2:"):
        return voice[4:]
    return next((voices.voices_folder() / "piano" / "bank").rglob("*.sf2"))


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
    score = read_score(path)
    for k in {default_voice(line) for line in score.lines}:
        if not voices.is_installed(k):
            voices.install(k)
    jobs = [Job(line, sound_file("piano") if line.piano else default_voice(line), pan)
            for line, pan in zip(score.lines, positions(score.lines))]
    mixer = Mixer()
    mixer.tracks, _ = render(jobs, score.end, singers=1, steps=4)
    mixer.save(out)


def main():
    i18n.load()
    if sys.argv[1:2] == ["--render"]:
        sing_without_window(*sys.argv[2:4])
        return
    app = App()
    if len(sys.argv) > 1:                    # 把谱子拖到程序图标上也能打开
        app.load_score(sys.argv[1])
    app.mainloop()
