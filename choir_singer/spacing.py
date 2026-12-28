"""间距和字号：歌词的字间距、几段歌词之间的行距、音符疏密这些，用户可以自己调。窗口里看到的和导出的 PDF 都按这里来。"""
from dataclasses import asdict, dataclass, replace

import customtkinter as ctk

from . import settings
from .i18n import t
from .popup import Dialog, close
from .theme import ACCENT, EDGE, INK, PRESSED, SOFT

OLD = 55, 100, 160, 230                      # 以前“歌词间距”的四档，相当于现在的百分之几
SIDE, TOP = 236, 200                         # 100% 时，纸的左右和上面留多少（排版软件的单位）
LINE = 1.22                                  # 100% 时，一段歌词占字的几倍高
# (名字, Spacing 里的哪一项, 最小, 最大)
KINDS = (("页边距", "margins", 50, 160), ("标题上下的距离", "heading", 50, 200), ("歌词字间距", "words", 20, 300), ("歌词大小", "lyric", 70, 150), ("多段歌词的行距", "verses", 85, 200),
         ("音符疏密", "notes", 60, 200), ("五线谱之间", "staves", 60, 300), ("一行谱和一行谱之间", "systems", 50, 500))


@dataclass(frozen=True)
class Spacing:
    """每一项都是平常的百分之几。"""
    margins: int = 100
    heading: int = 100
    words: int = 100
    lyric: int = 100
    verses: int = 100
    notes: int = 100
    staves: int = 100
    systems: int = 100
    numbers: bool = False                    # 每一小节都写第几小节；平常只写在每行开头

    @property
    def options(self):
        """告诉排版软件的几个数：((名字, 数), ...)。heading 是给谱头的，见 engraving 的 load。"""
        side = round(SIDE * self.margins / 100)
        return (("pageMarginLeft", side), ("pageMarginRight", side), ("pageMarginTop", round(TOP * self.margins / 100)), ("heading", self.heading / 100),
                ("lyricWordSpace", 2.2 * self.words / 100), ("lyricSize", 4.5 * self.lyric / 100), ("lyricHeightFactor", LINE * self.verses / 100),
                ("spacingLinear", .38 * self.notes / 100), ("spacingStaff", round(14 * self.staves / 100)), ("spacingBracketGroup", round(14 * self.staves / 100)),
                ("spacingSystem", round(6 * self.systems / 100)), ("mnumInterval", int(self.numbers)))

    @property
    def air(self):
        """谱头用的：(页边距, 标题上下的距离)，都是平常的几倍。"""
        return self.margins / 100, self.heading / 100

    @property
    def verse(self):
        """上一段歌词到下一段多远，是五线谱两条线距离的几倍。"""
        return 2.2 * self.lyric / 100 * LINE * self.verses / 100


def saved():
    """上次调的；没调过，或者存的东西不对，就是平常的样子。"""
    found, old = settings.get("spacing"), settings.get("lyric_space")
    try:
        spacing = Spacing(**found)
        ok = isinstance(spacing.numbers, bool) and all(isinstance(getattr(spacing, kind), int) and low <= getattr(spacing, kind) <= high for _, kind, low, high in KINDS)
        return spacing if ok else Spacing()
    except TypeError:
        return Spacing(words=OLD[old]) if old in range(len(OLD)) else Spacing()


def save(spacing):
    settings.put("spacing", asdict(spacing))


def show(app):
    """打开调间距的小窗口。开着它也能继续写谱子。"""
    old = getattr(app, "spacing_box", None)
    if old and old.winfo_exists():
        old.lift()
        old.focus_set()
        return old
    app.spacing_box = Panel(app)
    return app.spacing_box


class Panel(Dialog):
    def __init__(self, app):
        super().__init__(app)
        self.app, self.sliders, self.wait = app, {}, None
        self.title(t("间距和字号"))
        self.transient(app)
        self.resizable(False, False)
        self.geometry(f"+{app.winfo_rootx() + max(app.winfo_width() - 560, 40)}+{app.winfo_rooty() + 90}")
        page = ctk.CTkFrame(self, fg_color="transparent")
        page.pack(padx=26, pady=20)
        for row, (name, kind, low, high) in enumerate(KINDS):
            app._label(page, t(name)).grid(row=row, column=0, sticky="e", padx=(0, 12), pady=7)
            slider = ctk.CTkSlider(page, from_=low, to=high, number_of_steps=(high - low) // 5, width=220, height=16, progress_color=ACCENT, fg_color=EDGE,
                                   button_color=ACCENT, button_hover_color=PRESSED, command=lambda value, kind=kind: self._slide(kind, value))
            slider.grid(row=row, column=1)
            number = app._label(page, "", 12, color=SOFT, width=48, anchor="e")
            number.grid(row=row, column=2, padx=(8, 0))
            self.sliders[kind] = slider, number
        self.numbers = ctk.CTkCheckBox(page, text=t("每一小节都写上小节号"), font=app._font(), text_color=INK, border_color=EDGE, fg_color=ACCENT,
                                       hover_color=PRESSED, checkbox_width=20, checkbox_height=20, corner_radius=5, border_width=2,
                                       command=lambda: self._use(replace(app.spacing, numbers=bool(self.numbers.get()))))
        self.numbers.grid(row=len(KINDS), column=1, columnspan=2, sticky="w", pady=7)
        app._label(page, t("拖动以后谱子马上重新排，导出的 PDF 也一样。所有谱子都用这一套。"), 12, color=SOFT, wraplength=380, justify="left").grid(
            row=len(KINDS) + 1, column=0, columnspan=3, sticky="w", pady=(10, 0))
        keys = ctk.CTkFrame(page, fg_color="transparent")
        keys.grid(row=len(KINDS) + 2, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        app._button(keys, t("好"), self.destroy, main=True, width=100).pack(side="right")
        app._button(keys, t("恢复默认"), lambda: self._use(Spacing()), width=110).pack(side="right", padx=10)
        self.bind("<Escape>", lambda e: close(app) or self.destroy())
        self.refresh()

    def refresh(self):
        for kind, (slider, number) in self.sliders.items():
            slider.set(getattr(self.app.spacing, kind))
            number.configure(text=f"{getattr(self.app.spacing, kind)}%")
        self.numbers.select() if self.app.spacing.numbers else self.numbers.deselect()

    def _slide(self, kind, value):
        value = 5 * round(value / 5)
        if value != getattr(self.app.spacing, kind):
            self._use(replace(self.app.spacing, **{kind: value}))

    def _use(self, spacing):
        self.app.use_spacing(spacing)
        self.refresh()
