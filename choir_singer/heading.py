"""谱头：第一页最上面的标题、副标题、作词、作曲和编曲。读出来、写回去、算出每行字放在哪里，还有修改的窗口。"""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass

import customtkinter as ctk

from . import fonts, settings
from .choice import Choice
from .i18n import t
from .popup import Dialog
from .system import CTRL
from .theme import CARD, EDGE, INK, SOFT

FIELDS = {"title": "标题", "subtitle": "副标题", "lyricist": "作词", "composer": "作曲", "arranger": "编曲"}
SIDES = {"title": "center", "subtitle": "center", "lyricist": "left", "composer": "right", "arranger": "right"}
SIZES = {"title": 44, "subtitle": 23}        # 字有多大，单位和 engraving 里没放大的一页一样（一毫米 4.9）；别的都是 SMALL
SMALL, LEADING, PEOPLE = 17, 1.2, 1.3       # 小字的大小；标题一行占字的几倍高，作者一行占几倍高
UNDER, APART, BELOW = 7, 20, 66             # 副标题离标题、作者离标题、五线谱离作者各多远
PLAIN, ROOM = 100, 380                       # 没有谱头时第一条线在哪里；有谱头时最多能往下挪到哪里，也不超过一页的 PART
PART = .3
FOLIO = 34                                   # 页数的中间离纸的上边多远
CALLED = {"lyricist": ("作词：", "Words by "), "composer": ("作曲：", "Music by "), "arranger": ("编曲：", "Arranged by ")}    # 写在作者前面的字
SAID = re.compile(r"[:：]|^(作?词|作?曲|编曲?|改编|填词)[ 　]|(作词|作曲|编曲|改编|填词|[ 　][词曲编])$|\b(arr|arranged|words|lyrics|music|composed|by)\b", re.I)
SIDE, TOP = 194 * .38, 70                    # 页边距 100% 时，左右两边、标题上面各留多少


@dataclass(frozen=True)
class Line:
    text: str
    size: float
    side: str                                # left、center 或 right
    y: float                                 # 字的中间
    title: bool = False
    place: str = "people"                    # 用哪里的字体：title 或 people
    kind: str = "title"                      # FIELDS 里的哪一个
    row: int = 0                             # 它的第几行
    role: str = ""                           # 对齐的时候前面空出多宽：这几个字的宽度。作者有好几行，名字和名字对齐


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


def child(parent, tag, before=()):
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
        work = child(root, "work", ("work", "movement-number") + rest)
        child(work, "work-title", ("opus",)).text = values["title"]
        movement = root.find("movement-title")
        if movement is not None:
            movement.text = values["title"]
        about = child(root, "identification", rest[2:])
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
            more = child(about, "miscellaneous")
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


LANGUAGES = {None: "自动", "zh": "中文", "en": "英文", False: "不写"}           # 作者前面的字写哪种，和 settings 里记的


def called():
    """作者前面的字写哪种：None 是看谱头上有没有汉字，zh、en，False 是不写。"""
    kind = settings.get("called")
    return kind if kind in ("zh", "en") or kind is False else None


def font_of(place, score):
    """标题（title）或作者（people）的 (中文字体, 英文字体)。没有单独选的，和谱子上别的字一样（score）。"""
    return tuple(own or same for own, same in zip(fonts.saved(f"fonts_{place}"), score))


def written(values, kind):
    """谱子上写了的那几行。"""
    return list(filter(None, values[kind].split("\n")))


def _named(values, kind):
    """作者那几行字：[(文字, 前面空出哪几个字的宽度)]，第一行前面写上是作词还是作曲。用户自己已经写了的不再加。"""
    texts, language = written(values, kind), called()
    if language is False or SAID.search(values[kind]):
        return [(text, "") for text in texts]
    english = language == "en" if language else not re.search("[\u2e80-\u9fff]", "".join(values.values()))
    role = CALLED[kind][english]
    return [(role + text if k == 0 else text, role if k and not english else "") for k, text in enumerate(texts)]


def _room_for(high):
    """一页高 high 的时候，第一条五线谱最低在哪里。"""
    return min(ROOM, PART * high)


def lines(root, spacing=(1, 1), high=1753, big=1):
    """谱头每一行字放在哪里：[Line]。spacing 是 (页边距, 标题上下的距离)，都是平常的几倍；high 是一页多高；big 是这一页比平常的单位大几倍，见 engraving.Fit。

    从上到下是标题、副标题、作者，一层比一层小；左边和右边的作者从同一行开始。太多了就整个缩小一点，第一页还要放得下谱子。"""
    values, credits, (margin, air) = read(root), _credits(root), spacing
    made, y = [], 0.0
    for kind in ("title", "subtitle"):
        texts = written(values, kind)
        y += UNDER * air if made and texts else 0
        for k, text in enumerate(texts):
            made.append((text, SIZES[kind], "center", y + SIZES[kind] * LEADING / 2, "", kind, k))
            y += SIZES[kind] * LEADING
    columns = {"left": [], "center": [], "right": []}
    for kind in ("lyricist", "composer", "arranger"):
        if not values[kind]:
            continue
        words = credits[kind].find("credit-words") if kind in credits else None
        side = words.get("justify") if words is not None else None
        side = side if side in columns else SIDES[kind]
        columns[side] += [(*line, kind, k) for k, line in enumerate(_named(values, kind))]
    if any(columns.values()):
        y += APART * air if made else 0
        made += [(text, SMALL, side, y + (k + .5) * SMALL * PEOPLE, role, kind, row) for side, texts in columns.items() for k, (text, role, kind, row) in enumerate(texts)]
        y += max(map(len, columns.values())) * SMALL * PEOPLE
    top = TOP * margin
    fit = min(1, (_room_for(high / big) - top) / (y + BELOW * air)) if y else 1
    return [Line(text, size * fit * big, side, (top + middle * fit) * big, size == SIZES["title"], "people" if size == SMALL else "title", kind, row, role)
            for text, size, side, middle, role, kind, row in made]


def spots(found, width, margin=1, wide=lambda words, size: size * sum(1 if ord(c) > 0x2e7f else .5 for c in words)):
    """每一行字写在宽 width 的纸上哪里：[(x, 中间的 y, 多大, start、middle 或 end, 文字, 粗不粗, title 或 people)]。

    margin 是页边距，平常的几倍；wide(文字, 多大) 是作者那种字有多宽。右边写着“作曲：”“编曲：”的几行左边对齐，最长的一行到页边。"""
    edge = SIDE * margin
    sides = {"left": (edge, "start"), "center": (width / 2, "middle"), "right": (width - edge, "end")}
    labels = tuple(zh for zh, _ in CALLED.values())
    right = [line for line in found if line.side == "right"]
    if right and all(line.role or line.text.startswith(labels) for line in right):
        sides["right"] = width - edge - max(wide(line.role, line.size) + wide(line.text, line.size) for line in right), "start"
    return [(sides[line.side][0] + (wide(line.role, line.size) if line.role and sides[line.side][1] == "start" else 0),
             line.y, line.size, sides[line.side][1], _aired(line.text) if line.title else line.text, False, line.place) for line in found]


def _aired(title):
    """汉字的标题，字和字之间空开一点：两个字的空得最多，长的不空。"""
    if not re.fullmatch("[\u3400-\u9fff]{2,6}", title):
        return title
    return {2: "\u2003", 3: "\u2002", 4: "\u2005"}.get(len(title), "\u2009").join(title)


def number(i, width, margin=1, big=1):
    """第 i 页（从 0 数）的页数，和 spots 一样的写法。写在上面的角上：双数页在左，单数页在右；第一页有标题，不写。"""
    edge = SIDE * margin
    return [(width - edge if i % 2 == 0 else edge, FOLIO * min(margin / big, 1) * big, SMALL * big, "end" if i % 2 == 0 else "start", str(i + 1), False, "people")] if i else []


def staff_top(root, spacing=(1, 1), high=1753, big=1):
    """有谱头的时候，第一条五线谱该在哪里。没有谱头是 None。"""
    found = lines(root, spacing, high, big)
    if not found:
        return None
    fit = max(line.size / (SIZES["title"] if line.title else SMALL if line.place == "people" else SIZES["subtitle"]) for line in found)
    return max(line.y + line.size * (PEOPLE if line.place == "people" else LEADING) / 2 for line in found) + BELOW * spacing[1] * fit


def ask(app, document):
    """修改谱头的窗口。返回新的 {种类: 文字}；取消就返回 None。"""
    now, answer, fields = read(document.root), [], {}
    box = Dialog(app)
    box.title(t("标题和作者"))
    box.transient(app)
    box.resizable(False, False)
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
    app._label(page, t("作词、作曲、编曲这些字")).grid(row=len(FIELDS) + 1, column=0, sticky="e", padx=(0, 12), pady=(10, 0))
    kinds, language = list(LANGUAGES), [called()]
    way = Choice(page, [t(x) for x in LANGUAGES.values()], lambda value: language.__setitem__(0, next(k for k in kinds if t(LANGUAGES[k]) == value)))
    way.set(t(LANGUAGES[language[0]]))
    way.grid(row=len(FIELDS) + 1, column=1, sticky="w", pady=(10, 0))
    app._label(page, t("字体")).grid(row=len(FIELDS) + 2, column=0, sticky="e", padx=(0, 12), pady=(10, 0))
    faces, picked, keys = ctk.CTkFrame(page, fg_color="transparent"), {}, {}
    faces.grid(row=len(FIELDS) + 2, column=1, sticky="w", pady=(10, 0))

    def choose(place):
        box.grab_release()
        chosen = fonts.ask_fonts(app, picked[place], {"title": "标题的字体", "people": "作者的字体"}[place], box)
        if box.winfo_exists():
            box.grab_set()
            box.focus_set()
        if chosen:
            picked[place] = chosen
            show_face(place)

    def show_face(place):
        names = [fonts.NAMES.get(font[0], font[0]) for font in picked[place] if font]
        keys[place].configure(text=f"{t({'title': '标题', 'people': '作者'}[place])}{t('：')}{' + '.join(names) or t('和谱子一样')}")
    for place in ("title", "people"):
        picked[place] = fonts.saved(f"fonts_{place}")
        keys[place] = app._button(faces, "", lambda place=place: choose(place))
        keys[place].pack(anchor="w", pady=(0, 6))
        show_face(place)

    def finish():
        for kind, field in fields.items():
            text = field.get() if isinstance(field, ctk.CTkEntry) else field.get("1.0", "end")
            text = "\n".join(line.strip() for line in text.splitlines()).strip()
            now[kind] = now[kind] if text == now[kind].replace("\n", " ") and isinstance(field, ctk.CTkEntry) else text
        settings.put("called", language[0])
        for place, chosen in picked.items():
            fonts.save(*chosen, f"fonts_{place}")
        answer.append(now)
        box.destroy()

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=len(FIELDS) + 3, column=0, columnspan=2, sticky="ew", pady=(14, 0))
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
