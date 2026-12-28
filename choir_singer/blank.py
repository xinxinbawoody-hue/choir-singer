"""新建一份空白谱子：选好有哪些声部、调号、拍号、速度和小节数，得到一份全是休止符的谱子。"""
import re
import xml.etree.ElementTree as ET
from fractions import Fraction

import customtkinter as ctk

from . import heading, marks, pickup, settings
from .document import Document
from .i18n import t
from .popup import Dialog
from .signatures import KEY_NAMES, METERS
from .signdialog import key_words, read_meter
from .theme import CARD, EDGE, INK, SOFT

HIGH, TENOR, LOW = ("G", 2, 0), ("G", 2, -1), ("F", 4, 0)    # 谱号、写在第几线、移几个八度
PIANO = "钢琴"
KINDS = {                                    # 有哪些声部：[(名字, 谱号)]
    "女高、女低、男高、男低和钢琴": (("女高", HIGH), ("女低", HIGH), ("男高", TENOR), ("男低", LOW), (PIANO, None)),
    "女高、女低、男高、男低": (("女高", HIGH), ("女低", HIGH), ("男高", TENOR), ("男低", LOW)),
    "女声三部和钢琴": (("女高 1", HIGH), ("女高 2", HIGH), ("女低", HIGH), (PIANO, None)),
    "女声两部和钢琴": (("女高", HIGH), ("女低", HIGH), (PIANO, None)),
    "男声四部": (("男高 1", TENOR), ("男高 2", TENOR), ("男中", LOW), ("男低", LOW)),
    "女声独唱和钢琴": (("女声", HIGH), (PIANO, None)),
    "男声独唱和钢琴": (("男声", TENOR), (PIANO, None)),
}
MOST = 300                                   # 最多一次建多少小节


def make(parts, title="", composer="", fifths=0, meter=(4, 4), bpm=90, bars=16, start=0):
    """返回一份空白谱子的 MusicXML。start 是弱起有几拍（四分音符算一拍），不算在 bars 里；最后一小节就少这几拍。"""
    root = ET.Element("score-partwise", version="4.0")
    listed = ET.SubElement(root, "part-list")
    singers = sum(clef is not None for _, clef in parts)
    if singers > 1:                          # 人声左边画一个方括号
        group = ET.SubElement(listed, "part-group", type="start", number="1")
        ET.SubElement(group, "group-symbol").text = "bracket"
    unit = 4                                 # 一拍分成几格
    length = str(Fraction(4 * meter[0], meter[1]) * unit)
    for k, (name, clef) in enumerate(parts, 1):
        about = ET.SubElement(listed, "score-part", id=f"P{k}")
        ET.SubElement(about, "part-name").text = t(name)
        if clef is None:
            ET.SubElement(ET.SubElement(about, "score-instrument", id=f"P{k}-I1"), "instrument-name").text = "Piano"
            sound = ET.SubElement(about, "midi-instrument", id=f"P{k}-I1")
            ET.SubElement(sound, "midi-program").text = "1"
        elif k == singers > 1:
            ET.SubElement(listed, "part-group", type="stop", number="1")
        part, clefs = ET.SubElement(root, "part", id=f"P{k}"), [clef] if clef else [HIGH, LOW]
        for m in range(1, bars + 1):
            measure = ET.SubElement(part, "measure", number=str(m))
            if m == 1:
                _write_signs(measure, unit, fifths, meter, clefs)
            for staff in range(1, len(clefs) + 1):
                if staff > 1:
                    ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = length
                note = ET.SubElement(measure, "note")
                ET.SubElement(note, "rest", measure="yes")
                ET.SubElement(note, "duration").text = length
                ET.SubElement(note, "voice").text = str(4 * staff - 3)
                if len(clefs) > 1:
                    ET.SubElement(note, "staff").text = str(staff)
        ET.SubElement(ET.SubElement(measure, "barline", location="right"), "bar-style").text = "light-heavy"
    document = Document(root)
    if start:
        pickup._add_first(document, start)
        document._index()
        for measure in root.findall("part/measure[1]"):
            measure.set("implicit", "yes")
        pickup.set_ending(document, pickup.full(document, 0) - start)
    marks.set_tempo(document, (0, Fraction(0)), bpm)
    if title or composer:
        heading.write(document, dict.fromkeys(heading.FIELDS, "") | dict(title=title, composer=composer))
    return document.root


def _write_signs(measure, unit, fifths, meter, clefs):
    signs = ET.SubElement(measure, "attributes")
    ET.SubElement(signs, "divisions").text = str(unit)
    ET.SubElement(ET.SubElement(signs, "key"), "fifths").text = str(fifths)
    time = ET.SubElement(signs, "time")
    ET.SubElement(time, "beats").text, ET.SubElement(time, "beat-type").text = map(str, meter)
    if len(clefs) > 1:
        ET.SubElement(signs, "staves").text = str(len(clefs))
    for staff, (sign, line, octaves) in enumerate(clefs, 1):
        clef = ET.SubElement(signs, "clef", {"number": str(staff)} if len(clefs) > 1 else {})
        ET.SubElement(clef, "sign").text, ET.SubElement(clef, "line").text = sign, str(line)
        if octaves:
            ET.SubElement(clef, "clef-octave-change").text = str(octaves)


def file_name(title):
    """标题里不能用在文件名里的字换掉。"""
    return re.sub(r'[\\/:*?"<>|\s]+', " ", title).strip(" .")[:60] or t("新谱子")


def _number(field, low, high):
    try:
        value = float(field.get())
    except ValueError:
        return None
    return value if low <= value <= high else None


def ask(app):
    """新建谱子的窗口。返回 (标题, MusicXML)；取消就返回 None。"""
    box = Dialog(app)
    box.title(t("新建谱子"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
    page.pack(padx=26, pady=22)
    look = dict(height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD, border_color=EDGE, text_color=INK)

    def put(row, name, widget):
        app._label(page, t(name)).grid(row=row, column=0, sticky="e", padx=(0, 12), pady=6)
        widget.grid(row=row, column=1, sticky="w", pady=6)
        return widget

    def entry(value="", width=300, parent=None):
        field = ctk.CTkEntry(parent or page, width=width, **look)
        field.insert(0, value)
        field.bind("<KeyRelease>", lambda e: check())
        return field

    kinds, keys = list(KINDS), sorted(KEY_NAMES)
    last = settings.get("new_score")
    chosen = [last if last in range(len(kinds)) else 0, keys.index(0)]
    title, composer = put(0, "标题", entry()), put(1, "作曲", entry())
    put(2, "声部", app._menu(page, [t(kind) for kind in kinds], chosen[0], 300, lambda i: chosen.__setitem__(0, i)))
    put(3, "调号", app._menu(page, [key_words(k) for k in keys], chosen[1], 300, lambda i: chosen.__setitem__(1, i)))
    meter = put(4, "拍号", ctk.CTkComboBox(
        page, values=[f"{a}/{b}" for a, b in METERS], width=110, dropdown_font=app._font(), button_color=EDGE,
        dropdown_fg_color=CARD, dropdown_text_color=INK, command=lambda value: check(), **look))
    meter.set("4/4")
    meter.bind("<KeyRelease>", lambda e: check())
    row = ctk.CTkFrame(page, fg_color="transparent")
    speed = entry("90", 70, row)
    speed.pack(side="left")
    app._label(row, t("每分钟多少拍（四分音符算一拍）"), 12, color=SOFT).pack(side="left", padx=10)
    put(5, "速度", row)
    row = ctk.CTkFrame(page, fg_color="transparent")
    bars = entry("16", 70, row)
    bars.pack(side="left")
    app._label(row, t("不够的话，写着写着可以再加"), 12, color=SOFT).pack(side="left", padx=10)
    put(6, "小节数", row)
    row = ctk.CTkFrame(page, fg_color="transparent")
    early = entry("0", 70, row)
    early.pack(side="left")
    app._label(row, t("拍；没有弱起就写 0。最后一小节会相应少几拍"), 12, color=SOFT).pack(side="left", padx=10)
    put(7, "弱起", row)
    problem = app._label(page, size=12, color=SOFT)
    problem.grid(row=8, column=1, sticky="w")

    def start():
        """弱起有几拍，四分音符算一拍；写得不对就是 None。"""
        beats, count = read_meter(meter.get()), _number(early, 0, 32)
        if beats is None or count is None or count * 4 != int(count * 4) or count >= beats[0] or (beats[1] == 16 and count * 2 != int(count * 2)):
            return None
        return Fraction(count) * Fraction(4, beats[1])

    def check():
        count = _number(bars, 1, MOST)
        wrong = (t("拍号要写成 4/4 这样") if read_meter(meter.get()) is None else
                 t("速度要在 20 到 400 之间") if _number(speed, 20, 400) is None else
                 t("小节数要在 1 到 {most} 之间", most=MOST) if count is None or count != int(count) else
                 t("弱起要比一小节短，例如 1 或者 0.5 拍") if start() is None else "")
        problem.configure(text=wrong)
        go.configure(state="disabled" if wrong else "normal")
        return not wrong

    def finish():
        if check():
            settings.put("new_score", chosen[0])
            words = title.get().strip()
            answer.append((words, make(KINDS[kinds[chosen[0]]], words, composer.get().strip(), keys[chosen[1]], read_meter(meter.get()),
                                       _number(speed, 20, 400), int(_number(bars, 1, MOST)), start())))
            box.destroy()

    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(14, 0))
    go = app._button(buttons, t("新建"), finish, main=True, width=120)
    go.pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    box.bind("<Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    title.focus_set()
    app.wait_window(box)
    return answer[0] if answer else None
