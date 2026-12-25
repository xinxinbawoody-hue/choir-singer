"""“钢琴高级选项”：真人感和踏板怎么弹、混响多大，都可以自己调。开着这个窗口也能继续播放和改谱子。"""
from dataclasses import replace

import customtkinter as ctk

from .feel import Style
from .i18n import t
from .popup import Dialog, close
from .theme import ACCENT, CARD, EDGE, INK, PRESSED, QUIET, QUIET_PRESSED, SOFT

# (名字, Style 里的哪一项, 最小, 最大, 两头各是什么意思)
HUMAN = (("起伏", "wave", 0, 2, "平稳", "起伏大"), ("段落对比", "contrast", 0, 1, "照谱面", "对比强"),
         ("左右手", "hands", -1, 1, "左手突出", "右手突出"), ("松紧", "loose", 0, 2.5, "整齐", "松弛"))
PEDAL = (("踩多久", "hold", .3, 1, "干净", "连贯"),)
REVERB = "混响", "reverb", 0, 2, "干", "空旷"


def show(app, row):
    """给 row 这架钢琴调。已经开着就换成这一架。"""
    old = getattr(app, "piano_box", None)
    if old and old.winfo_exists():
        if old.row is row:
            old.lift()
            old.focus_set()
            return old
        old.destroy()
    app.piano_box = Panel(app, row)
    return app.piano_box


class Panel(Dialog):
    def __init__(self, app, row):
        super().__init__(app)
        self.app, self.row, self.sliders, self.only = app, row, {}, False
        self.title(t("钢琴高级选项"))
        self.transient(app)
        self.resizable(False, False)
        self.geometry(f"+{app.winfo_rootx() + max(app.winfo_width() - 860, 40)}+{app.winfo_rooty() + 90}")
        page = self.page = ctk.CTkFrame(self, fg_color="transparent")
        page.pack(padx=26, pady=20)
        pianos = sum(r.line.piano for r in app.rows)
        self.at = 0
        if pianos > 1:
            self._words(row.line.name, bold=True)
        self.human = self._switch("真人感", lambda: app._lively(row))
        for item in HUMAN:
            self._slider(*item)
        self.pedal = self._switch("踏板", lambda: app._pedal(row))
        self.source = ctk.CTkSegmentedButton(page, values=[t("谱上写的"), t("自动的")], command=lambda words: app._own_pedal(row, words == t("自动的")),
                                             font=app._font(12), text_color=INK, fg_color=QUIET, unselected_color=QUIET, unselected_hover_color=QUIET_PRESSED,
                                             selected_color=CARD, selected_hover_color=CARD)
        self.source.grid(row=self.at, column=0, columnspan=4, sticky="w", pady=(2, 4))         # 谱子上写了踏板才有得选
        self.at += 1
        for item in PEDAL:
            self._slider(*item)
        self._words(t("混响"), bold=True)
        self._slider(*REVERB)
        self._words(t("混响是演唱以后听到的，拖动时马上变；别的松开鼠标以后重弹一遍，播放不会停。MIDI 里没有混响。"), pad=(8, 0))
        keys = ctk.CTkFrame(page, fg_color="transparent")
        keys.grid(row=self.at, column=0, columnspan=4, sticky="ew", pady=(16, 0))
        self.play = app._button(keys, t("播放"), app.toggle, main=True, width=110)
        self.play.pack(side="left")
        self.solo = app._button(keys, "", self._only, width=110)
        self.solo.pack(side="left", padx=10)
        app._button(keys, t("恢复默认"), self._reset, width=110).pack(side="right")
        self.bind("<Escape>", lambda e: close(app) or self.destroy())
        self.bind("<space>", lambda e: app.toggle())
        self.refresh()

    # ---------- 画界面 ----------
    def _words(self, words, bold=False, pad=(14, 2)):
        self.app._label(self.page, words, 13 if bold else 12, bold, **({} if bold else dict(color=SOFT, wraplength=430, justify="left"))).grid(
            row=self.at, column=0, columnspan=4, sticky="w", pady=pad)
        self.at += 1

    def _switch(self, name, command):
        switch = ctk.CTkSwitch(self.page, text=t(name), command=command, font=self.app._font(13, True), progress_color=ACCENT, fg_color=EDGE)
        switch.grid(row=self.at, column=0, columnspan=4, sticky="w", pady=(14, 2))
        self.at += 1
        return switch

    def _slider(self, name, field, low, high, left, right):
        put = lambda column, words, **kw: self.app._label(self.page, t(words), 12 if kw else 13, **kw)
        put(0, name).grid(row=self.at, column=0, sticky="w", padx=(0, 14), pady=4)
        put(1, left, color=SOFT, anchor="e").grid(row=self.at, column=1, sticky="e")
        slider = ctk.CTkSlider(self.page, from_=low, to=high, width=230, height=18, fg_color=EDGE, progress_color=ACCENT,
                               button_color=ACCENT, button_hover_color=PRESSED, command=(lambda value: self._echo(value)) if field == "reverb" else None)
        slider.grid(row=self.at, column=2, padx=8)
        put(3, right, color=SOFT, anchor="w").grid(row=self.at, column=3, sticky="w")
        slider.bind("<ButtonRelease-1>", lambda e: self.after_idle(self._take, field), add="+")
        self.sliders[field] = slider
        self.at += 1

    # ---------- 调 ----------
    def _echo(self, value):
        self.row.reverb = value
        self.row.apply()

    def _take(self, field):
        """松开鼠标：离默认值很近就算默认值。"""
        slider = self.sliders[field]
        usual = 1.0 if field == "reverb" else getattr(Style(), field)
        value = slider.get()
        if abs(value - usual) < (slider._to - slider._from_) * .03:
            value = usual
            slider.set(value)
        if field == "reverb":
            self._echo(value)
            self.app._remember()
        else:
            self.app.set_style(self.row, replace(self.row.line.style, **{field: round(value, 3)}))

    def _reset(self):
        self._echo(1.0)
        self.app.set_style(self.row, Style())
        self.refresh()

    def destroy(self):
        """关掉窗口时，“只听钢琴”也跟着恢复。"""
        if self.only and self.row in self.app.rows and self.row.solo:
            self._only()
        super().destroy()

    def _only(self):
        """只听这架钢琴，再点一下恢复。"""
        self.only = not self.row.solo
        self.row.solo = not self.row.solo
        self.app._mix_changed()
        self.app.headers.refresh(self.row)
        self.refresh()

    def refresh(self):
        """按现在的设置摆好。撤回、换谱子以后也会叫。"""
        if self.row not in self.app.rows:
            self.destroy()
            return
        line = self.row.line
        for switch, on in ((self.human, line.lively), (self.pedal, line.pedalled)):
            switch.select() if on else switch.deselect()
        self.source.set(t("自动的") if line.over else t("谱上写的"))
        self.source.grid() if line.own else self.source.grid_remove()
        for field, slider in self.sliders.items():
            slider.set(self.row.reverb if field == "reverb" else getattr(line.style, field))
        self.solo.configure(text=t("听全部") if self.row.solo else t("只听钢琴"))
        self.show_playing()

    def show_playing(self):
        words = t("暂停") if self.app.player.playing else t("播放")
        if self.play.cget("text") != words:
            self.play.configure(text=words)
