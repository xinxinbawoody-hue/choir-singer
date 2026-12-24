"""哪些行是同一批人在唱。声部常常中间分开、后面又合起来：一批人总数不变，分开时平分，合起来时都去唱剩下的那几行。

印着的休止符是真的在休息，人不走；谱上没有印这一行，人才去了别的行。人数只影响音量，不用重新唱。
"""
import re

import customtkinter as ctk

from .check import RANGES
from .i18n import t
from .theme import CARD, INK, PAGE, SOFT

PEOPLE = 4                                   # 一个声部默认几个人
EMPTY = 3                                    # 谱子没说这一行印没印：连着空这么多小节，就当作人去了别的行


def own(line):
    """只有自己这个声部时，属于哪一批。同一个声部拆成的几条线总是一批。"""
    return "/".join(line.part) if line.part else line.key


def _kind(name):
    return next((words for words, _, _ in RANGES if re.search(words, name, re.I)), None)


def _parts(lines):
    """{声部: 它的几条线}，不算钢琴。"""
    found = {}
    for line in lines:
        if not line.piano:
            found.setdefault(own(line), []).append(line)
    return found


def _away(parts, score):
    """{声部: 哪几小节没有印在谱上}。parts 是同一批的几个声部。"""
    bars = [at for at, _ in score.bars] + [max(score.end, score.bars[-1][0] + .1)] if score.bars else [0, score.end]
    count = len(bars) - 1
    if score.hides:                          # 谱子里写明了
        return {name: {i for i in range(count) if all(any(a <= (bars[i] + bars[i + 1]) / 2 < b for a, b in line.away) for line in lines)}
                for name, lines in parts.items()}
    sings = {}
    for name, lines in parts.items():
        at = {i for i in range(count)}
        busy = set()
        for line in lines:
            i = 0
            for note in line.notes:
                while i < count and bars[i + 1] <= note.start + .01:
                    i += 1
                k = i
                while k < count and bars[k] < note.end - .01:
                    busy.add(k)
                    k += 1
        sings[name] = at & busy
    found = {}
    for name in parts:
        found[name], run = set(), []
        for i in range(count + 1):
            if i < count and i not in sings[name]:
                run.append(i)
                continue
            if len(run) >= EMPTY and any(sings[other] & set(run) for other in parts if other != name):
                found[name] |= set(run)
            run = []
    return found


def guess(score):
    """打开谱子时先猜一下：{声部: 属于哪一批}。只有真的分开又合起来的声部才算一批，一直各唱各的不动。"""
    parts, kinds = _parts(score.lines), {}
    for name, lines in parts.items():
        kind = _kind(lines[0].whole)
        if kind:
            kinds.setdefault(kind, []).append(name)
    teams = {name: name for name in parts}
    for names in kinds.values():
        called = {parts[name][0].whole.strip(" .").casefold() for name in names}
        if len(names) < 2 or not score.hides and len(called) > 1:      # 女高音 1、女高音 2 写得清清楚楚，不乱猜
            continue
        if any(_away({name: parts[name] for name in names}, score).values()):
            teams.update({name: names[0] for name in names})
    return teams


def people(rows, score):
    """{批: 默认一共几个人}：平时有几行就几个声部的人。"""
    found = {}
    for team, parts in _teams(rows).items():
        away = _away(parts, score)
        lengths, bars = {}, [at for at, _ in score.bars] + [score.end]
        for i, (a, b) in enumerate(zip(bars, bars[1:])):
            here = sum(i not in away[name] for name in parts)
            lengths[here] = lengths.get(here, 0) + b - a
        lengths.pop(0, None)
        found[team] = PEOPLE * (max(lengths, key=lengths.get) if lengths else 1)
    return found


def _teams(rows):
    found = {}
    for row in rows:
        if not row.line.piano:
            found.setdefault(row.team, {}).setdefault(own(row.line), []).append(row.line)
    return found


def mates(row, rows):
    """和这一行同一批的所有行，包括它自己。"""
    return [other for other in rows if other.team == row.team and not other.line.piano] if not row.line.piano else [row]


def share(rows, score):
    """算出每一行在每个时刻占这一批人的几分之几，记到 row.share 里：[(秒, 比例)]。"""
    bars = [at for at, _ in score.bars] or [0.0]
    for team, parts in _teams(rows).items():
        away = _away(parts, score)
        for row in rows:
            if row.line.piano or row.team != team:
                continue
            mine, levels = own(row.line), []
            for i, at in enumerate(bars):
                middle = (at + (bars[i + 1] if i + 1 < len(bars) else score.end)) / 2
                gone = lambda line: any(a <= middle < b for a, b in line.away)
                if i in away[mine] or gone(row.line):
                    levels.append(None)      # 自己不在：没有声音，跟着后面的走
                    continue
                split = sum(not gone(line) for line in parts[mine])
                levels.append(1 / max(1, sum(i not in away[name] for name in parts)) / max(1, split))
            row.share = _curve(bars, levels)
        for row in rows:
            row.apply()


def _curve(bars, levels):
    """在小节线前面一点点换过去：下一小节的第一个字常常提前一点出声。"""
    known = [x for x in levels if x is not None] or [1.0]
    after = known[-1]
    filled = []
    for level in reversed(levels):
        after = after if level is None else level
        filled.append(after)
    filled.reverse()
    points = [(0.0, filled[0])]
    for at, before, now in zip(bars[1:], filled, filled[1:]):
        if before != now:
            points += [(max(at - .2, points[-1][0]), before), (max(at - .06, points[-1][0] + .001), now)]
    return points


def ask(app, score, rows):
    """问哪些声部是同一批人。返回 {声部: 属于哪一批}，没改就是 None。"""
    parts = _parts([row.line for row in rows])
    now = {own(row.line): row.team for row in rows if not row.line.piano}
    names, titles = list(parts), {}
    for i, name in enumerate(names):
        titles[name] = f"{i + 1}. {parts[name][0].whole}"
    box = ctk.CTkToplevel(app, fg_color=PAGE)
    box.title(t("分开又合起来的声部"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page, answer, menus = ctk.CTkFrame(box, fg_color="transparent"), [], {}
    page.pack(padx=26, pady=22)
    app._label(page, t("哪几行是同一批人在唱？"), 14, True).pack(anchor="w")
    app._label(page, t("同一批人总数不变：分成几行时平分，合成一行时一起唱。谱上空着的行，人会去唱同一批的别的行。只改音量，不用重新唱。"), 12, color=SOFT, wraplength=430,
               justify="left").pack(anchor="w", pady=(4, 12))
    card = ctk.CTkScrollableFrame(page, width=430, height=min(44 * len(names), 330), fg_color=CARD, corner_radius=10)
    card._scrollbar.configure(height=0)
    card.pack(fill="x")
    card.grid_columnconfigure(0, weight=1)
    alone = t("自己一批")
    for i, name in enumerate(names):
        app._label(card, titles[name], 13, color=INK).grid(row=i, column=0, sticky="w", padx=8, pady=5)
        options = [alone] + [t("和“{name}”一批", name=titles[other]) for other in names[:i]]
        leader = next((k for k in range(i) if now[names[k]] == now[name]), None)
        if i:
            menus[name] = app._menu(card, options, 0 if leader is None else leader + 1, 230)
            menus[name].grid(row=i, column=1, sticky="e", padx=8, pady=5)

    def finish():
        chosen = {names[0]: names[0]} if names else {}
        for name in names[1:]:
            k = menus[name].cget("values").index(menus[name].get())
            chosen[name] = chosen[names[k - 1]] if k else name
        answer.append(chosen)
        box.destroy()
    buttons = ctk.CTkFrame(page, fg_color="transparent")
    buttons.pack(fill="x", pady=(16, 0))
    app._button(buttons, t("好"), finish, main=True, width=110).pack(side="right")
    app._button(buttons, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    box.bind("<Return>", lambda e: finish())
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    box.focus_set()
    app.wait_window(box)
    return answer[0] if answer else None


def together(rows):
    """几个声部算作同一批的，写成“T、T、T”，没有就是空的。"""
    found = [[lines[0].whole for lines in parts.values()] for parts in _teams(rows).values()]
    return "；".join(" + ".join(names) for names in found if len(names) > 1)
