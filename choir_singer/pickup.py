"""弱起小节，和跟它对应的、不完全的最后一小节。长短都用拍来说，一拍是一个四分音符。"""
import copy
import xml.etree.ElementTree as ET
from fractions import Fraction

import customtkinter as ctk

from .document import EditError, put, staff_of, voice_of
from .i18n import Text, t
from .popup import Dialog
from .score import tempo_of
from .signatures import _length, _rebar, _write_attributes
from .theme import SOFT


def full(document, m):
    beats, kind = document.meter(0, m)
    return Fraction(4 * beats, kind)


def lengths(document):
    """现在的样子：(弱起有几拍, 最后一小节有几拍)，完整的小节是 None。"""
    last = len(document.parts[0].findall("measure")) - 1
    short = lambda m: length if (length := _length(document, m)) < full(document, m) else None
    return short(0), short(last) if last else None


def sounding(document, m):
    """第 m 小节里的每个音：[(从第几拍开始, 到第几拍结束, 是不是三连音)]。"""
    found = []
    for p in range(len(document.parts)):
        measure = document.measure(p, m)
        for voice in {voice_of(n) for n in measure.findall("note")} if measure is not None else ():
            unit = document.divisions(p, m)
            found += [(Fraction(e.start, unit), Fraction(e.end, unit), e.tuplet) for e in document.events(measure, voice) if not e.rest]
    return found


def fits(document, beats):
    """最后一小节能不能缩到 beats 拍：最后的长音可以缩短，但是每个音都要还在里面，三连音也不能切开。"""
    last = len(document.parts[0].findall("measure")) - 1
    return all(start < beats and (end <= beats or not tuplet) for start, end, tuplet in sounding(document, last))


def set_pickup(document, beats):
    """开头变成 beats 拍的弱起；None 是不要弱起，前面补上休止符。返回做了什么：new（前面加了一个小节）或 cut（改了第一小节）。"""
    whole, now, heard, done = full(document, 0), _length(document, 0), sounding(document, 0), "cut"
    size = beats or whole
    if size == now:
        return None
    silent = min((start for start, *_ in heard), default=now)
    if now >= whole and silent < now - size:             # 第一小节一开头就有音：在它前面加一个
        _add_first(document, size)
        done = "new"
    elif silent < now - size:
        raise EditError(Text("弱起小节里的音比这个长，放不下。请先删掉几个音"))
    else:
        resize(document, 0, size, size - now)
    first = document.parts[0].find("measure").get("number")
    for part in document.parts:
        measure = part.find("measure")
        if beats:
            measure.set("implicit", "yes")
            measure.set("number", "0")
        else:
            measure.attrib.pop("implicit", None)
            measure.set("number", "1" if first == "0" else first or "1")
    document._renumber()
    document._index()
    return done


def set_ending(document, beats):
    """最后一小节变成 beats 拍；None 是完整的一小节。"""
    last = len(document.parts[0].findall("measure")) - 1
    size = beats or full(document, last)
    if not last or size == _length(document, last):
        return
    if not fits(document, size):
        raise EditError(Text("最后一小节里的音比这个长，放不下。请先删掉几个音，或者在后面加一个小节"))
    resize(document, last, size, Fraction(0))
    for part in document.parts:
        measure = part.findall("measure")[last]
        measure.set("implicit", "yes") if beats else measure.attrib.pop("implicit", None)
    document._index()


def _add_first(document, size):
    for p, part in enumerate(document.parts):
        old = part.find("measure")
        signs = document._cells(p, 0, size), document.divisions(p, 0)
        new = ET.Element("measure", number="0")
        document._hand_over(copy.deepcopy(old), new)
        for item in new.findall("attributes/divisions"):
            item.text = str(signs[1])
        for a in old.findall("attributes")[:1]:          # 谱号、调号、拍号搬到新的小节里
            for item in [x for x in a if x.tag != "divisions"]:
                a.remove(item)
        for d in [d for d in old.findall("direction") if tempo_of(d)]:
            before = list(old)[:list(old).index(d)]
            if not any(x.tag == "note" for x in before):
                old.remove(d)
                new.append(d)
        for item in old.findall("print"):
            old.remove(item)
            new.insert(0, item)
        voices = {staff_of(n): voice_of(n) for n in reversed(old.findall("note"))} or {"1": "1"}
        for i, (staff, voice) in enumerate(sorted(voices.items())):
            if i:
                ET.SubElement(ET.SubElement(new, "backup"), "duration").text = str(signs[0])
            for rest in document._spread(None, 0, signs[0], signs[1], voice, staff):
                put(rest, "staff", staff)
                new.append(rest)
        part.insert(list(part).index(old), new)


def resize(document, m, size, move):
    """第 m 小节变成 size 拍，里面的音都往后挪 move 拍（负数是往前）。"""
    now, whole = _length(document, m), size == full(document, m)
    for p, part in enumerate(document.parts):
        if m >= len(part.findall("measure")):
            continue
        old = part.findall("measure")[m]
        times, prints, attributes = old.findall("attributes/time"), old.findall("print"), dict(old.attrib)
        _rebar(document, p, part, m, m + 1, [now], size, 1, move, whole)
        new = part.findall("measure")[m]
        new.attrib.clear()
        new.attrib.update(attributes)
        new.attrib.pop("width", None)
        if times:
            _write_attributes(new, times[:1])
        for item in reversed(prints):
            new.insert(0, item)
    document._index()
    for p in range(len(document.parts)):
        measure = document.measure(p, m)
        for voice in {voice_of(n) for n in measure.findall("note")} if measure is not None else ():
            document._beam(p, m, voice)
        if measure is not None:
            document._write_accidentals(p, m)


def choices(whole, kind):
    """拍号里的一拍是 kind 分音符时，不完全的小节可以有几拍：[四分音符算一拍的拍数]。"""
    step = min(Fraction(4, kind) / 2, Fraction(1, 2))
    return [step * k for k in range(1, int(whole / step) + 1) if step * k < whole]


def beats_words(beats, kind):
    """“1 拍”“1.5 拍”；一拍是拍号下面写的那种音符。"""
    count = beats / Fraction(4, kind)
    return t("半拍") if count == Fraction(1, 2) else t("1 拍") if count == 1 else t("{count} 拍", count=f"{float(count):g}")


def ask(app, document):
    """设置弱起和最后一小节的窗口。返回 (弱起几拍, 最后一小节几拍)，None 是完整的小节；取消就返回 None。"""
    last = len(document.parts[0].findall("measure")) - 1
    now, sizes = lengths(document), [(full(document, m), document.meter(0, m)[1]) for m in (0, last)]
    lists = [sorted({*choices(*size), *([length] if length else [])}) for size, length in zip(sizes, now)]
    box, answer, picked, menus = Dialog(app), [], list(now), []
    box.title(t("弱起和不完全小节"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=26, pady=22)
    names = [[t(whole)] + [beats_words(x, size[1]) for x in found]
             for whole, found, size in zip(("没有弱起", "完整的一小节"), lists, sizes)]

    def choose(k, i):
        picked[k] = lists[k][i - 1] if i else None
        if not k and last:                   # 开头多出来几拍，结尾就少几拍
            rest = sizes[0][0] - picked[0] if picked[0] else None
            picked[1] = rest if rest in lists[1] and fits(document, rest) else None
            menus[1].set(names[1][lists[1].index(picked[1]) + 1 if picked[1] else 0])
        show()

    def show():
        rest = sizes[0][0] - picked[0] if picked[0] else None
        wrong = picked[1] and picked[1] != now[1] and not fits(document, picked[1])
        about.configure(text=t("最后一小节里的音比这个长，放不下。请先删掉几个音，或者在后面加一个小节") if wrong else
                        t("最后一小节里的音放不进 {beats}，所以留着完整的一小节", beats=beats_words(rest, sizes[1][1]))
                        if rest and not picked[1] and rest in lists[1] and not fits(document, rest) else
                        t("弱起和最后一小节加起来正好是一小节") if rest and rest == picked[1] else "")
        go.configure(state="disabled" if wrong else "normal")
        return not wrong

    for k, name in enumerate(("开头的弱起", "最后一小节")):
        app._label(page, t(name)).grid(row=k, column=0, sticky="e", padx=(0, 12), pady=6)
        menus.append(app._menu(page, names[k], lists[k].index(now[k]) + 1 if now[k] else 0, 200, lambda i, k=k: choose(k, i)))
        menus[k].grid(row=k, column=1, sticky="w", pady=6)
    app._label(page, t("第一小节前面空着的拍子会直接去掉；一开头就有音的话，在它前面加一个弱起小节。弱起不算进小节号。"), 12, color=SOFT, wraplength=400,
               justify="left").grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
    about = app._label(page, "", 12, color=SOFT, wraplength=400, justify="left")
    about.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def finish():
        if show():
            answer.append(tuple(picked))
            box.destroy()
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(14, 0))
    go = app._button(buttons, t("好"), finish, main=True, width=110)
    go.pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    show()
    box.bind("<Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    box.focus_set()
    app.wait_window(box)
    return answer[0] if answer else None


def change(document, start, end):
    """一起改开头和结尾。返回改完以后选中哪个音。"""
    if end is None or end != lengths(document)[1]:
        set_ending(document, end)
    set_pickup(document, start)
    return [document.parts[0].find("measure/note").get("id")]
