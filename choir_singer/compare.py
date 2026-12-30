"""两个版本的谱子哪里不一样：编曲改了一版，看看改了哪几小节。"""
import difflib
import threading
from collections import Counter
from fractions import Fraction
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from .document import Document, midi_of
from .i18n import t
from .popup import Dialog
from .score import ScoreError, load_tree
from .theme import CARD, INK, QUIET, SOFT

MOST = 300                                   # 最多列出几条


def _bars(document, p):
    """第 p 个声部每个小节里有什么：[(音, 歌词, 记号)]。同样的音乐，不管用什么软件写，得到的都一样。"""
    made, unit = [], 1
    for measure in document.parts[p].findall("measure"):
        now, last, notes, words, marks = Fraction(0), Fraction(0), [], [], []
        for el in measure:
            if el.tag == "attributes":
                unit = int(el.findtext("divisions") or unit)
                for tag in ("time", "key"):
                    for sign in el.findall(tag):
                        marks.append((Fraction(0), tag, " ".join(x.text or "" for x in sign if x.tag in ("beats", "beat-type", "fifths"))))
            elif el.tag in ("backup", "forward"):
                now += Fraction(int(el.findtext("duration") or 0), unit) * (1 if el.tag == "forward" else -1)
            elif el.tag == "direction":
                for x in el.findall("direction-type/*"):
                    if x.tag == "dynamics":
                        marks += [(now, d.tag, d.text or "") for d in x]
                    elif x.tag in ("wedge", "words", "rehearsal"):
                        marks.append((now, x.tag, (x.get("type") or x.text or "").strip()))
            elif el.tag == "note":
                length = Fraction(int(el.findtext("duration") or 0), unit)
                at = last if el.find("chord") is not None else now
                if el.find("chord") is None:
                    last, now = now, now + length
                if el.find("pitch") is not None:
                    tied = any(x.get("type") == "stop" for x in el.findall("tie"))
                    notes.append((at, length, midi_of(el), tied, el.find("grace") is not None))
                    marks += [(at, x.tag, x.get("type") or "") for x in [*el.findall("notations/articulations/*"), *el.findall("notations/ornaments/*"), *el.findall("notations/fermata"),
                                                                        *el.findall("notations/slur"), *el.findall("notations/slide"), *el.findall("notations/glissando")]]
                for lyric in el.findall("lyric"):
                    text = "".join(x.text or "" for x in lyric.findall("text")).strip()
                    if text:
                        words.append((at, lyric.get("number") or "1", text))
        made.append((tuple(sorted(notes)), tuple(sorted(words)), tuple(sorted(marks, key=str))))
    return made


def _partners(new, old):
    """现在这份的每个声部是另一份里的哪一个：先看名字，再看位置。没有就是 None。"""
    names = [[d.title(p).casefold() for p in range(len(d.parts))] for d in (new, old)]
    found, left = {}, set(range(len(old.parts)))
    for p, name in enumerate(names[0]):
        if names[0].count(name) == names[1].count(name) == 1:
            found[p] = names[1].index(name)
            left.discard(found[p])
    for p in range(len(new.parts)):
        if p not in found:
            found[p] = p if p in left and len(new.parts) == len(old.parts) else None
            left.discard(found[p])
    return found, sorted(left)


def differences(new, old):
    """[(现在这份的第几小节, 第几个声部或者 None, 说明)]，从 0 数起，按先后排好。"""
    partners, gone = _partners(new, old)
    found = [(0, p, t("这个声部是新加的")) for p, q in partners.items() if q is None] + [
        (0, None, t("少了一个声部：{name}", name=old.title(q))) for q in gone]
    pairs = [(p, q, _bars(new, p), _bars(old, q)) for p, q in partners.items() if q is not None]
    if not pairs:
        return found
    count = [max(len(pair[k]) for pair in pairs) for k in (2, 3)]
    empty = (), (), ()
    whole = [[tuple((pair[k][m] if m < len(pair[k]) else empty)[0] for pair in pairs) for m in range(count[k - 2])] for k in (2, 3)]
    # 空小节到处都是，不能拿它们来对齐；前后加一点点位置的信息就够了
    for bars in whole:
        for m, bar in enumerate(bars):
            if not any(bar):
                bars[m] = "empty", next((x for x in bars[m + 1:] if any(x) and x[0] != "empty"), None)
    for kind, a, b, c, d in difflib.SequenceMatcher(None, whole[1], whole[0], autojunk=False).get_opcodes():
        for m, n in zip(range(c, d), range(a, b)):
            for p, _, here, there in pairs:
                x, y = here[m] if m < len(here) else empty, there[n] if n < len(there) else empty
                what = [name for name, one, two in zip((t("音"), t("歌词"), t("力度和记号")), x, y) if one != two]
                if what:
                    more = _words(x, y) if what == [t("歌词")] else ""
                    found.append((m, p, t("、").join(what) + t("不一样") + more))
        same = min(b - a, d - c)
        if d - c > same:
            found.append((c + same, None, t("多了 {count} 个小节", count=d - c - same)))
        elif b - a > same:
            found.append((min(c + same, count[0] - 1), None, t("这里以前还有 {count} 个小节", count=b - a - same)))
    return sorted(found, key=lambda x: (x[0], -1 if x[1] is None else x[1]))


def _words(x, y):
    """只有歌词变了：写出原来的和现在的。"""
    old, new = Counter(w[2] for w in y[1]), Counter(w[2] for w in x[1])
    gone, more = list((old - new).elements()), list((new - old).elements())
    return t("：{old} → {new}", old=" ".join(gone) or "—", new=" ".join(more) or "—") if gone or more else ""


def choose(app):
    """选另一份谱子，读好以后打开结果的窗口。"""
    path = filedialog.askopenfilename(title=t("和哪一份比较"), initialdir=str(app.path.parent), filetypes=[
        (t("谱子"), "*.musicxml *.mxl *.xml *.mscz *.choir *.mid *.midi"), (t("所有文件"), "*.*")])
    if not path:
        return
    app.staff.close_entry()
    app._settle()
    app.tell(t("正在比较……"))
    work, answer = app.work, []

    def read():
        try:
            answer.append(Document(_root(path)))
        except ScoreError as e:
            answer.append(t(str(e)))
        except Exception:
            answer.append(t("这份谱子读不了。"))

    def wait():
        if not answer:
            app.after(100, wait)
        elif work is app.work:
            if isinstance(answer[0], str):
                app.tell(answer[0])
            else:
                app.tell("")
                show(app, answer[0], Path(path).name)
    threading.Thread(target=read, daemon=True).start()
    wait()


def _root(path):
    if Path(path).suffix.lower() == ".choir":
        import xml.etree.ElementTree as ET

        from .session import open_project
        return ET.fromstring(open_project(path)[0])
    return load_tree(path)


def show(app, old, name):
    """结果的窗口。点一条就翻到那个小节。"""
    document = app.document
    found = differences(document, old)
    box = Dialog(app)
    box.title(t("和“{name}”比较", name=name))
    box.transient(app)
    box.geometry(f"+{app.winfo_rootx() + max(app.winfo_width() - 520, 40)}+{app.winfo_rooty() + 90}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(fill="both", expand=True, padx=18, pady=16)
    app._label(page, t("现在这份和“{name}”有 {count} 处不一样，点一下翻到那里：", name=name, count=len(found)) if found else
               t("两份谱子一样：音、歌词、力度和记号都没有差别。"), 13, wraplength=430, justify="left").pack(anchor="w", pady=(0, 10))
    if found:
        card = ctk.CTkScrollableFrame(page, width=430, height=min(48 * len(found), 380), fg_color=CARD, corner_radius=10)
        card._scrollbar.configure(height=0)
        card.pack(fill="both", expand=True)
        measures = document.parts[0].findall("measure")

        def go(m, p):
            first = document.measure(p or 0, m)
            if document is app.document and first is not None and first.find("note") is not None and first.find("note").get("id") in document.notes:
                app.staff.select([first.find("note").get("id")], show=True)
        for m, p, what in found[:MOST]:
            title = t("第 {number} 小节", number=measures[m].get("number", str(m + 1)) if m < len(measures) else m + 1) + (f" · {document.title(p)}" if p is not None else "")
            line = ctk.CTkLabel(card, text=title + "\n" + what, justify="left", anchor="w", font=app._font(13), text_color=INK, corner_radius=6, wraplength=400)
            line.pack(fill="x", padx=4, pady=2, ipady=3)
            line.bind("<Enter>", lambda e, line=line: line.configure(fg_color=QUIET))
            line.bind("<Leave>", lambda e, line=line: line.configure(fg_color="transparent"))
            line.bind("<Button-1>", lambda e, m=m, p=p: go(m, p))
        if len(found) > MOST:
            app._label(card, t("后面还有 {count} 处没有列出来。", count=len(found) - MOST), 12, color=SOFT).pack(anchor="w", padx=8, pady=6)
    row = ctk.CTkFrame(page, fg_color="transparent")
    row.pack(fill="x", pady=(12, 0))
    app._button(row, t("知道了"), box.destroy, main=True, width=100).pack(side="right")
    box.bind("<Escape>", lambda e: box.destroy())
    box.after(150, box.focus_set)
    return box
