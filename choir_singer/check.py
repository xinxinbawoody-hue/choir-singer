"""检查谱子：找出唱不到的音、没地方换气的长句、漏掉的歌词和长短不对的小节，点一下就翻到那里。"""
import re
import xml.etree.ElementTree as ET
from bisect import bisect_right

import customtkinter as ctk

from . import guess
from .document import midi_of, pitch_name
from .i18n import t
from .popup import Dialog
from .theme import CARD, EDGE, INK, QUIET, SOFT

# 合唱里一般唱得到的最低和最高的音。名字里写着哪个声部就按哪个
RANGES = [(r"mezzo|女中|^mez\b", 57, 77), (r"soprano|女高|^(S|sop)\.? ?\d?$", 59, 81), (r"alto|女低|^(A|alt)\.? ?\d?$", 53, 74),
          (r"tenor|男高|^(T|ten)\.? ?\d?$", 47, 69), (r"baritone|男中|^bar\.? ?\d?$", 43, 67), (r"\bbass\b|男低|^B\.? ?\d?$", 39, 64)]
BREATH = 14                                  # 一口气最多唱几秒
MOST = 200                                   # 最多列出几条


def _range(name):
    return next(((low, high) for words, low, high in RANGES if re.search(words, name, re.I)), None)


def reach(lines, more=0):
    """整首移 more 个半音以后，每条线够不够得着：[(line, 低几个半音, 高几个半音)]，都是 0 就唱得到。认不出是哪个声部的不算。"""
    found = []
    for line in lines:
        limits, midis = _range(line.whole), [n.midi + more for n in line.notes if not n.spoken]
        if limits and midis:
            found.append((line, max(limits[0] - min(midis), 0), max(max(midis) - limits[1], 0)))
    return found


def best_shift(lines, most=6):
    """整首移高或移低几个半音最好唱：唱不到的音最少，一样好就移得最少。0 是不用移。"""
    def bad(more):
        beyond = 0
        for line in lines:
            limits = _range(line.whole)
            if limits:
                for n in (n for n in line.notes if not n.spoken):
                    out = max(limits[0] - n.midi - more, n.midi + more - limits[1])
                    beyond += max(out, 0) * (n.end - n.start)
        return round(beyond, 3), abs(more)
    return min(range(-most, most + 1), key=bad)


def too_high(document):
    """男声写成普通的高音谱号，又高得唱不到：多半是谱号下面漏了一个小 8，要低八度唱。返回这样的声部是第几个。"""
    found = []
    for p, part in enumerate(document.parts):
        limits, clefs = _range(document.title(p)), part.findall("measure/attributes/clef")
        midis = [midi_of(note) for note in part.iterfind("measure/note") if note.find("pitch") is not None]
        if limits and limits[1] < 70 and part.find("measure/attributes/transpose") is None and midis and max(midis) > limits[1] and min(midis) - 12 >= limits[0] - 4 and clefs and all(
                clef.findtext("sign") == "G" and not int(clef.findtext("clef-octave-change") or 0) for clef in clefs):
            found.append(p)
    return found


def lower(document, parts):
    """这几个声部低八度唱：谱号下面加一个小 8，音符在五线谱上的位置不变。"""
    for p in parts:
        for clef in document.parts[p].iterfind("measure/attributes/clef"):
            old = clef.find("clef-octave-change")
            if old is not None:
                clef.remove(old)
            ET.SubElement(clef, "clef-octave-change").text = "-1"
        for tag in "pitch/octave", "rest/display-octave":
            for octave in document.parts[p].iterfind(f"measure/note/{tag}"):
                octave.text = str(int(octave.text) - 1)
    return []


def problems(score, document):
    """[(第几秒, 小节号, 哪个声部, 说明, 音符的编号或 None)]，按先后排好。"""
    fifths = document.fifths()
    starts, found, seen, beyond = [at for at, _ in score.bars], [], set(), {}
    place = lambda at: max(bisect_right(starts, at + .01) - 1, 0)

    def add(at, name, words, ref=None, bar=None):
        bar = bar or score.bars[place(at)][1]
        key = bar, name, words               # 反复的地方只说一次，几条线唱的一样也只说一次
        if key not in seen:
            seen.add(key)
            found.append((at, bar, name, words, ref))

    sung = {part.get("id") for part in document.parts if part.find("measure/note/lyric") is not None}
    held = {name for name, note in document.notes.items() if note.find("notations/fermata") is not None}
    pause = lambda n: n.breath or n.ref in held              # 延长记号的地方也能换气
    for line in score.lines:
        if line.piano or not line.notes:
            continue
        name = line.whole
        limits, phrase = _range(name), line.notes[0].start
        for before, n, after in zip([None, *line.notes], line.notes, [*line.notes[1:], None]):
            if limits and not n.spoken and not limits[0] <= n.midi <= limits[1]:
                beyond.setdefault((name, n.midi > limits[1], limits), {}).setdefault(n.ref, n)      # 反复的地方只算一次
            if before is None or n.start - before.end > .12 or pause(before):
                phrase = n.start
            if (before is None or n.start - before.end > .3) and (not n.lyric or n.guessed and n.lyric in guess.LAST) and line.key.split(" ")[0] in sung:
                add(n.start, name, t("休止以后的第一个音没有歌词"), n.ref)
            if (after is None or after.start - n.end > .12 or pause(n)) and n.end - phrase > BREATH:
                first = next(x for x in line.notes if x.start >= phrase)
                add(phrase, name, t("连着唱 {seconds} 秒没有地方换气，可以加换气记号", seconds=round(n.end - phrase)), first.ref)
    for (name, high, limits), notes in beyond.items():
        for run in _runs(sorted(notes.values(), key=lambda n: n.start), lambda n: place(n.start)):
            worst, bars = (max if high else min)(n.midi for n in run), [score.bars[place(n.start)][1] for n in (run[0], run[-1])]
            words = ("{note} 太高了，一般唱到 {limit}" if high else "{note} 太低了，一般唱到 {limit}") if len(run) == 1 else (
                "{count} 个音太高了，最高到 {note}，一般唱到 {limit}" if high else "{count} 个音太低了，最低到 {note}，一般唱到 {limit}")
            add(run[0].start, name, t(words, count=len(run), note=pitch_name(worst, fifths), limit=pitch_name(limits[high], fifths)), run[0].ref,
                bars[0] if bars[0] == bars[1] else f"{bars[0]}–{bars[1]}")
    for at, end, high, low, first in _crossings(score):
        add(at, low.whole, t("比上面的{name}还高（{own} 和 {other}），两个声部交叉了", name=high.whole, own=pitch_name(first[1].midi, fifths), other=pitch_name(first[0].midi, fifths)),
            first[1].ref, _bars(score, place(at), place(end)))
    last = len(score.meters) - 1
    for k, (at, length, sign) in enumerate(score.meters):
        if not sign:
            continue
        full, now = sign[0] * 4 / sign[1], score.seconds(at)
        if length > full + 1e-6:
            add(now, "", t("这一小节比拍号长，多了 {beats} 拍", beats=f"{length - full:g}"))
        elif length < full - 1e-6 and 0 < k < last and not _split(score.meters, k, full):
            add(now, "", t("这一小节比拍号短，少了 {beats} 拍", beats=f"{full - length:g}"))
    return sorted(found, key=lambda x: x[0])


def _bars(score, first, last):
    return score.bars[first][1] if first == last else f"{score.bars[first][1]}–{score.bars[last][1]}"


def _crossings(score):
    """下面的声部唱得比上面的还高的地方：[(从几秒, 到几秒, 上面的线, 下面的线, 差得最多的两个音)]。隔得近的合在一起。
    只比相邻的、都认得出是哪个声部、而且本来就该一高一低的；碰一下就过去的不算。"""
    lines, found = [line for line in score.lines if not line.piano and line.notes and _range(line.whole)], []
    for high, low in zip(lines, lines[1:]):
        if high.whole == low.whole or _range(high.whole)[1] <= _range(low.whole)[1]:
            continue
        k, spans = 0, []
        for n in low.notes:
            while k < len(high.notes) and high.notes[k].end <= n.start + 1e-3:
                k += 1
            j = k
            while j < len(high.notes) and high.notes[j].start < n.end - 1e-3:
                above = high.notes[j]
                begin, end = max(n.start, above.start), min(n.end, above.end)
                if n.midi > above.midi and end - begin > .12:
                    if spans and begin - spans[-1][1] < 4:
                        old = spans[-1]
                        worst = max(old[2], (above, n), key=lambda pair: pair[1].midi - pair[0].midi)
                        spans[-1] = old[0], end, worst
                    else:
                        spans.append((begin, end, (above, n)))
                j += 1
        found += [(begin, end, high, low, pair) for begin, end, pair in spans]
    return found


def _runs(notes, bar):
    """隔得不远（中间空着不到两个小节）的音放在一起说。"""
    runs = []
    for n in notes:
        if runs and bar(n) - bar(runs[-1][-1]) <= 2:
            runs[-1].append(n)
        else:
            runs.append([n])
    return runs


def _split(meters, k, full):
    """一小节可能拆成两半写（弱起的反复就是这样）：和前一个或后一个加起来正好就不算错。
    最后常常少掉弱起的那几拍，所以也和第一小节加起来看。"""
    return any(0 <= i < len(meters) and abs(meters[i][1] + meters[k][1] - full) < 1e-6 for i in (k - 1, k + 1, 0))


def high_words(document, high):
    return t("“{names}”用的是普通高音谱号，好多音高得唱不到。男声一般比这样写的低八度唱。", names="、".join(document.title(p) for p in high))


def show(app):
    """检查结果的窗口。它不挡着谱子，可以一条一条点过去。返回这个窗口。"""
    box = Dialog(app)
    box.title(t("检查谱子"))
    box.transient(app)
    box.geometry(f"+{app.winfo_rootx() + max(app.winfo_width() - 520, 40)}+{app.winfo_rooty() + 90}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(fill="both", expand=True, padx=18, pady=16)
    words = app._label(page, size=13, wraplength=430, justify="left")
    words.pack(anchor="w", pady=(0, 10))
    holder = ctk.CTkFrame(page, fg_color="transparent")
    holder.pack(fill="both", expand=True)

    def look():
        for old in holder.winfo_children():
            old.destroy()
        ctk.CTkFrame(holder, height=1, fg_color="transparent").pack()    # 什么都没找到时，窗口也跟着变小
        app._settle()
        found = problems(app.score, app.document) if app.score else []
        words.configure(text=t("找到 {count} 处可能要看一下的地方，点一下翻到那里：", count=len(found)) if found else
                        t("没有发现问题：音都唱得到，有地方换气，歌词和小节也对得上。"))
        high = too_high(app.document) if app.score else []
        if high:                             # 改这一处，下面一大半就没有了
            top = ctk.CTkFrame(holder, fg_color=CARD, corner_radius=10)
            top.pack(fill="x", pady=(0, 10))
            app._label(top, high_words(app.document, high), wraplength=240, justify="left").pack(side="left", padx=12, pady=10)
            app._button(top, t("改成低八度"), lambda: (app.lower(high), look()), main=True, width=140).pack(side="right", padx=12)
        if not found:
            return
        card = ctk.CTkScrollableFrame(holder, width=430, height=min(48 * len(found), 380), fg_color=CARD, corner_radius=10)
        card._scrollbar.configure(height=0)      # 不然它自己至少有 200 高
        card.pack(fill="both", expand=True)
        for at, bar, name, what, ref in found[:MOST]:
            line = ctk.CTkLabel(card, text=t("第 {number} 小节", number=bar) + (f" · {name}" if name else "") + "\n" + what, justify="left", anchor="w",
                                font=app._font(13), text_color=INK, corner_radius=6, wraplength=400)
            line.pack(fill="x", padx=4, pady=2, ipady=3)
            line.bind("<Enter>", lambda e, line=line: line.configure(fg_color=QUIET))
            line.bind("<Leave>", lambda e, line=line: line.configure(fg_color="transparent"))
            line.bind("<Button-1>", lambda e, at=at, ref=ref: app.go_to(at, ref))
        if len(found) > MOST:
            app._label(card, t("后面还有 {count} 处没有列出来，改好这些再检查一遍。", count=len(found) - MOST), 12, color=SOFT).pack(anchor="w", padx=8, pady=6)

    row = ctk.CTkFrame(page, fg_color="transparent")
    row.pack(fill="x", pady=(12, 0))
    app._button(row, t("知道了"), box.destroy, main=True, width=100).pack(side="right")
    app._button(row, t("再检查一遍"), look, width=120).pack(side="right", padx=10)
    box.bind("<Escape>", lambda e: box.destroy())
    look()
    box.after(150, box.focus_set)
    return box


def ask_bar(app):
    """问要去第几小节，返回写的字；取消是空的。"""
    box = Dialog(app)
    box.title(t("跳到小节"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + app.winfo_width() // 2 - 150}+{app.winfo_rooty() + 160}")
    page, answer = ctk.CTkFrame(box, fg_color="transparent"), []
    page.pack(padx=22, pady=18)
    app._label(page, t("要去第几小节？")).pack(side="left", padx=(0, 10))
    field = ctk.CTkEntry(page, width=80, height=34, corner_radius=8, border_width=1, font=app._font(), fg_color=CARD, border_color=EDGE,
                         text_color=INK)
    field.pack(side="left", padx=(0, 10))

    def finish(event=None):
        answer.append(field.get().strip())
        box.destroy()
    app._button(page, t("去"), finish, main=True, width=60).pack(side="left")
    box.bind("<Return>", finish)
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    field.focus_set()
    app.wait_window(box)
    return answer[0] if answer else ""
