"""页面设置：纸多大、横着还是竖着、谱子印多大。窗口里看到的页和导出的 PDF 都按这里来。"""
from dataclasses import asdict, dataclass

import customtkinter as ctk

from . import settings
from .i18n import t
from .popup import Dialog
from .theme import ACCENT, CARD, EDGE, INK, PICKED, PRESSED, QUIET, QUIET_PRESSED, SOFT

PAPERS = {                                   # 竖着放时的宽和高（毫米）
    "A4": (210, 297), "A3": (297, 420), "A5": (148, 210), "B4": (250, 353), "B5": (176, 250),
    "Letter": (215.9, 279.4), "Legal": (215.9, 355.6), "Tabloid": (279.4, 431.8)}
OWN = "自定义"
SIZES = range(50, 201, 10)                   # 谱子可以印成原来的百分之几
UNIT = 2720 / 210                            # 谱子是 100% 时，一毫米等于排版软件的多少个单位；五线谱高 5.6 毫米
SMALLEST, LARGEST = 100, 900                 # 自己填的宽和高（毫米）最小和最大


@dataclass(frozen=True)
class Paper:
    name: str = "A4"
    wide: bool = False
    size: int = 100
    width: float = 210                       # 只有自定义时才用
    height: float = 297

    @property
    def mm(self):
        w, h = PAPERS.get(self.name, (self.width, self.height))
        return (h, w) if self.wide else (w, h)

    @property
    def units(self):
        """一页有多大，单位是排版软件的。谱子印得越大，一页就越“小”，放得下的音越少。"""
        return tuple(round(v * UNIT * 100 / self.size) for v in self.mm)

    @property
    def points(self):
        """一页有多大，单位是 PDF 用的七十二分之一英寸。"""
        return tuple(v * 72 / 25.4 for v in self.mm)


def saved():
    """上次选的；没选过，或者存的东西不对，就是竖着的 A4。"""
    try:
        paper = Paper(**settings.get("paper"))
        ok = paper.name in (*PAPERS, OWN) and paper.size in SIZES and all(SMALLEST <= v <= LARGEST for v in (paper.width, paper.height))
        return paper if ok else Paper()
    except TypeError:
        return Paper()


def save(paper):
    settings.put("paper", asdict(paper))


def ask(app, change):
    """页面设置的窗口。每选一样就调用 change(Paper)，后面的谱子马上跟着变。点了“导出 PDF”就返回 True。"""
    box = Dialog(app)
    box.title(t("页面设置"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 60}+{app.winfo_rooty() + 60}")
    page, answer, now = ctk.CTkFrame(box, fg_color="transparent"), [], [app.paper]
    page.pack(padx=26, pady=22)
    page.columnconfigure(1, weight=1)

    def put(**new):
        paper = Paper(**(asdict(now[0]) | new))
        if paper != now[0]:
            now[0] = paper
            change(paper)

    def label(row, text):
        app._label(page, t(text)).grid(row=row, column=0, sticky="e", padx=(0, 12), pady=6)

    label(0, "纸张")
    names = [*PAPERS, OWN]
    words = [f"{name}  ({w:g} × {h:g})" for name, (w, h) in PAPERS.items()] + [t(OWN)]

    def choose(i):
        if names[i] == OWN and now[0].name != OWN:           # 从刚才那张纸的大小改起
            w, h = PAPERS[now[0].name]
            put(name=OWN, width=w, height=h)
            for field, value in zip(fields, (w, h)):
                field.delete(0, "end")
                field.insert(0, f"{value:g}")
        else:
            put(name=names[i])
        own.grid(row=1, column=1, sticky="w", pady=6) if names[i] == OWN else own.grid_forget()
    app._menu(page, words, names.index(now[0].name), 250, choose).grid(row=0, column=1, sticky="w", pady=6)

    own, fields = ctk.CTkFrame(page, fg_color="transparent"), []

    def typed(event=None):
        """自己填的宽和高。填得不对就放回原来的。"""
        values = []
        for field, before in zip(fields, (now[0].width, now[0].height)):
            try:
                value = min(max(float(field.get().replace(",", ".")), SMALLEST), LARGEST)
            except ValueError:
                value = before
            value = value if value == value else before      # “nan” 也读得成数字
            field.delete(0, "end")
            field.insert(0, f"{value:g}")
            values.append(value)
        if now[0].name == OWN:
            put(width=values[0], height=values[1])

    for k, (name, value) in enumerate((("宽度", now[0].width), ("高度", now[0].height))):
        app._label(own, t(name)).pack(side="left", padx=(0 if k == 0 else 12, 6))
        field = ctk.CTkEntry(own, width=70, height=32, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD,
                             border_color=EDGE, text_color=INK)
        field.insert(0, f"{value:g}")
        field.bind("<Return>", typed)
        field.bind("<FocusOut>", typed)
        field.pack(side="left")
        fields.append(field)
    app._label(own, t("毫米"), color=SOFT).pack(side="left", padx=(6, 0))
    if now[0].name == OWN:
        own.grid(row=1, column=1, sticky="w", pady=6)

    label(2, "方向")
    ways = [t("竖着"), t("横着")]
    way = ctk.CTkSegmentedButton(page, values=ways, command=lambda value: put(wide=value == ways[1]), font=app._font(), height=32,
                                 corner_radius=8, fg_color=QUIET, unselected_color=QUIET, unselected_hover_color=QUIET_PRESSED,
                                 selected_color=PICKED, selected_hover_color=PICKED, text_color=INK)
    way.set(ways[now[0].wide])
    way.grid(row=2, column=1, sticky="w", pady=6)

    label(3, "谱子大小")
    app._menu(page, [f"{n}%" for n in SIZES], SIZES.index(now[0].size), 110, lambda i: put(size=SIZES[i])).grid(
        row=3, column=1, sticky="w", pady=6)
    empty = ctk.BooleanVar(value=settings.get("hide_empty") is True)
    ctk.CTkCheckBox(page, text=t("导出 PDF 和图片时，一行里整条都空着的谱表不印"), variable=empty, command=lambda: settings.put("hide_empty", empty.get()), font=app._font(),
                    text_color=INK, fg_color=ACCENT, hover_color=PRESSED, border_color=SOFT, border_width=2, checkbox_width=20, checkbox_height=20, corner_radius=5).grid(
        row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))
    app._label(page, t("改了以后，后面的谱子会马上重新排。导出的 PDF 和看到的一样。"), 12, color=SOFT).grid(
        row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))

    def export():
        typed()
        answer.append(True)
        box.destroy()

    def done():
        typed()
        box.destroy()

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(16, 0))
    app._button(buttons, t("导出 PDF…"), export, main=True, width=130).pack(side="right")
    app._button(buttons, t("好"), done, width=90).pack(side="right", padx=10)
    box.bind("<Escape>", lambda e: done())
    box.protocol("WM_DELETE_WINDOW", done)
    box.wait_visibility()
    box.grab_set()
    box.focus_set()
    app.wait_window(box)
    return bool(answer)
