"""谱头：第一页最上面的标题、副标题、作词、作曲和编曲。读出来、写回去、算出每行字放在哪里，还有修改的窗口。"""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import customtkinter as ctk

from . import settings
from .i18n import t
from .popup import Dialog
from .system import CTRL
from .theme import ACCENT, CARD, EDGE, INK, PRESSED, SOFT

FIELDS = {"title": "标题", "subtitle": "副标题", "lyricist": "作词", "composer": "作曲", "arranger": "编曲"}
SIDES = {"title": "center", "subtitle": "center", "lyricist": "left", "composer": "right", "arranger": "right"}
SIZES = {"title": 44, "subtitle": 24}        # 字有多大，单位和 engraving 里没放大的一页一样；别的都是 SMALL
SMALL, LEADING, APART = 18, 1.3, 8           # 小字的大小；一行占字的几倍高；标题和作者之间空多少                   # 小字的大小；一行占字的几倍高
TOP, BELOW = 30, 40                          # 第一行字上面、最后一行字和五线谱之间各留多少
PLAIN, ROOM = 80, 200                        # 没有谱头时第一条线在哪里；最多能往下挪到哪里
CALLED = {"lyricist": ("作词：", "Words: "), "composer": ("作曲：", "Music: "), "arranger": ("编曲：", "Arr. ")}    # 写在作者前面的字
SAID = re.compile(r"[:：]|^(作?词|作?曲|编曲?|改编|填词)[ 　]|(作词|作曲|编曲|改编|填词|[ 　][词曲编])$|\b(arr|arranged|words|lyrics|music|composed|by)\b", re.I)
EDGE_X = 42                                  # 左右两边留多少


@dataclass(frozen=True)
class Line:
    text: str
    size: float
    side: str                                # left、center 或 right
    y: float                                 # 字的中间
    bold: bool = False


def _credits(root):
    """谱面上写着的字：{种类: credit}。"""
    return {kind: credit for credit in root.findall("credit") if (kind := credit.findtext("credit-type")) in FIELDS}


def _words(credit):
    text = "".join(x.text or "" for x in credit.findall("credit-words"))
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def read(root):
    """谱头上现在写着什么：{种类: 文字}，没有的是空的。"""
    written = _credits(root)
    if written:                              # 谱面上有字，就以它为准；别的地方可能还留着“作曲 / 编排”这样的空位
        return {kind: _words(written[kind]) if kind in written else "" for kind in FIELDS}
    found = {x.get("type"): (x.text or "").strip() for x in root.findall("identification/creator")}
    found["title"] = (root.findtext("work/work-title") or root.findtext("movement-title") or "").strip()
    found["subtitle"] = next(((x.text or "").strip() for x in root.findall("identification/miscellaneous/miscellaneous-field")
                              if x.get("name") == "subtitle"), "")
    return {kind: found.get(kind, "") for kind in FIELDS}


def _child(parent, tag, before=()):
    """parent 里的 tag，没有就加上，放在 before 里的东西前面。"""
    found = parent.find(tag)
    if found is None:
        found = ET.Element(tag)
        parent.insert(next((i for i, x in enumerate(parent) if x.tag in before), len(parent)), found)
    return found


def write(document, values):
    """换成新的谱头。MuseScore 看的是 credit，别的软件看 work 和 creator，所以都写。"""
    root, old = document.root, _credits(document.root)
    size = lambda tag: float(root.findtext(f"defaults/page-layout/{tag}") or {"page-width": 1200, "page-height": 1700}[tag])
    wide, high = size("page-width"), size("page-height")
    if values != read(root):
        rest = "movement-title", "identification", "defaults", "credit", "part-list"
        work = _child(root, "work", ("work", "movement-number") + rest)
        _child(work, "work-title", ("opus",)).text = values["title"]
        movement = root.find("movement-title")
        if movement is not None:
            movement.text = values["title"]
        about = _child(root, "identification", rest[2:])
        for creator in about.findall("creator"):
            if creator.get("type") in FIELDS:
                about.remove(creator)
        for kind in ("arranger", "lyricist", "composer"):
            if values[kind]:
                creator = ET.Element("creator", type=kind)
                creator.text = values[kind]
                about.insert(0, creator)
        for more in about.findall("miscellaneous"):
            for field in more.findall("miscellaneous-field"):
                if field.get("name") == "subtitle":
                    more.remove(field)
        if values["subtitle"]:
            more = _child(about, "miscellaneous")
            ET.SubElement(more, "miscellaneous-field", name="subtitle").text = values["subtitle"]
    down = 0
    for kind in FIELDS:
        text, credit = values[kind], old.get(kind)
        if credit is not None and _words(credit) == text:        # 没改的保留原来的字号和位置
            continue
        if credit is not None:
            root.remove(credit)
        if text:
            new = ET.Element("credit", page="1")
            ET.SubElement(new, "credit-type").text = kind
            points = {"title": 22, "subtitle": 14}.get(kind, 10)
            down = {"title": 0, "subtitle": 60, "arranger": 160}.get(kind, 130)
            x = {"left": 85, "center": wide / 2, "right": wide - 85}[SIDES[kind]]
            ET.SubElement(new, "credit-words", {
                "default-x": f"{x:g}", "default-y": f"{high - 85 - down:g}", "justify": SIDES[kind], "valign": "top",
                "font-size": str(points)}).text = text
            place = next(i for i, x in enumerate(root) if x.tag == "part-list")
            root.insert(place, new)
    document.write_head()
    return []


def called():
    """作者前面要不要写“作词：”这样的字。"""
    return settings.get("called") is not False


def _named(values, kind):
    """作者那几行字，前面写上是作词还是作曲。用户自己已经写了的不再加。"""
    text = values[kind]
    if not called() or SAID.search(text):
        return text
    return CALLED[kind][not re.search("[\u2e80-\u9fff]", "".join(values.values()))] + text


def lines(root):
    """谱头每一行字放在哪里：[Line]。太多了就整个缩小一点，第一页还要放得下谱子。"""
    values, credits = read(root), _credits(root)
    made, y = [], 0.0
    for kind in ("title", "subtitle"):
        for text in filter(None, values[kind].split("\n")):
            made.append((text, SIZES[kind], "center", y + SIZES[kind] * LEADING / 2))
            y += SIZES[kind] * LEADING
    y += APART if made else 0
    columns = {"left": [], "center": [], "right": []}
    for kind in ("lyricist", "composer", "arranger"):
        if not values[kind]:
            continue
        words = credits[kind].find("credit-words") if kind in credits else None
        side = words.get("justify") if words is not None else None
        side = side if side in columns else SIDES[kind]
        columns[side] += filter(None, _named(values, kind).split("\n"))
    high = y + max(map(len, columns.values())) * SMALL * LEADING
    for side, texts in columns.items():      # 左右两边的最后一行对齐，都挨着谱子
        made += [(text, SMALL, side, high - (len(texts) - k - .5) * SMALL * LEADING) for k, text in enumerate(texts)]
    fit = min(1, (ROOM - TOP - BELOW) / high) if high else 1
    return [Line(text, size * fit, side, TOP + middle * fit, size == SIZES["title"]) for text, size, side, middle in made]


def spots(found, width):
    """每一行字写在宽 width 的纸上哪里：[(x, 中间的 y, 多大, start、middle 或 end, 文字, 粗不粗)]。"""
    sides = {"left": (EDGE_X, "start"), "center": (width / 2, "middle"), "right": (width - EDGE_X, "end")}
    return [(sides[line.side][0], line.y, line.size, sides[line.side][1], line.text, line.bold) for line in found]


def staff_top(root):
    """有谱头的时候，第一条五线谱该在哪里。没有谱头是 None。"""
    found = lines(root)
    return min(max(line.y + line.size * LEADING / 2 for line in found) + BELOW, ROOM) if found else None


def ask(app, document):
    """修改谱头的窗口。返回新的 {种类: 文字}；取消就返回 None。"""
    now, answer, fields = read(document.root), [], {}
    box = Dialog(app)
    box.title(t("标题和作者"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=26, pady=22)
    look = dict(width=360, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD, border_color=EDGE, text_color=INK)
    for row, (kind, name) in enumerate(FIELDS.items()):
        app._label(page, t(name)).grid(row=row, column=0, sticky="ne", padx=(0, 12), pady=(4, 0))
        if kind in ("title", "subtitle"):
            field = ctk.CTkEntry(page, height=34, **look)
            field.insert(0, now[kind].replace("\n", " "))
        else:                                # 作者可能要写好几行
            field = ctk.CTkTextbox(page, height=64, wrap="none", **look)
            field.insert("1.0", now[kind])
            field.bind("<Tab>", lambda e: (e.widget.tk_focusNext().focus_set(), "break")[1])
        field.grid(row=row, column=1, sticky="ew", pady=(0, 10))
        fields[kind] = field
    app._label(page, t("不要的就空着。作者可以写好几行。"), 12, color=SOFT).grid(row=len(FIELDS), column=1, sticky="w")
    named = ctk.CTkCheckBox(page, text=t("作者前面写上“作词：”“作曲：”“编曲：”"), font=app._font(12), text_color=INK, border_color=EDGE, fg_color=ACCENT,
                            hover_color=PRESSED, checkbox_width=20, checkbox_height=20, corner_radius=5, border_width=2)
    named.grid(row=len(FIELDS) + 1, column=1, sticky="w", pady=(8, 0))
    if called():
        named.select()

    def finish():
        for kind, field in fields.items():
            text = field.get() if isinstance(field, ctk.CTkEntry) else field.get("1.0", "end")
            text = "\n".join(line.strip() for line in text.splitlines()).strip()
            now[kind] = now[kind] if text == now[kind].replace("\n", " ") and isinstance(field, ctk.CTkEntry) else text
        settings.put("called", bool(named.get()))
        answer.append(now)
        box.destroy()

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=len(FIELDS) + 2, column=0, columnspan=2, sticky="ew", pady=(14, 0))
    app._button(buttons, t("好"), finish, main=True, width=120).pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    for kind in ("title", "subtitle"):
        fields[kind].bind("<Return>", lambda e: finish())
    box.bind(f"<{CTRL}-Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    fields["title"].focus_set()
    app.wait_window(box)
    return answer[0] if answer else None
