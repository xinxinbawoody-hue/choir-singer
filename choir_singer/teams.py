"""哪些行是同一批人在唱。声部常常中间分开、后面又合起来：一批人总数不变，分开时平分，合起来时都去唱剩下的那几行。

分两层。team 是一批人，比如 Tenor 1 和从它分出来的 Tenor 1 div.：总人数固定，几行平分，不必是整数。
section 是一个大声部，比如 Tenor 1 和 Tenor 2：平时各唱各的，其中一批人的行都没有印时，他们去唱剩下的行。

印着的休止符是真的在休息，人不走；谱上没有印这一行，人才去了别的行。人数只影响音量，不用重新唱。
"""
import re

import customtkinter as ctk
import numpy as np

from .check import RANGES
from .i18n import t
from .popup import Dialog
from .theme import CARD, INK, SOFT

PEOPLE = 4                                   # 一个声部默认几个人
EMPTY = 3                                    # 谱子没说这一行印没印：连着空这么多小节，就当作人去了别的行


DIV = re.compile(r"\s*\bdiv(isi)?\b.*$", re.I)      # Tenor 1 div. 是从 Tenor 1 分出来的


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


def _bars(score):
    return [at for at, _ in score.bars] + [max(score.end, score.bars[-1][0] + .1)] if score.bars else [0, max(score.end, .1)]


def _busy(lines, bars):
    """哪几小节有音。"""
    busy, count = set(), len(bars) - 1
    for line in lines:
        i = 0
        for note in line.notes:
            while i < count and bars[i + 1] <= note.start + .01:
                i += 1
            k = i
            while k < count and bars[k] < note.end - .01:
                busy.add(k)
                k += 1
    return busy


def _away(parts, score):
    """{声部: 哪几小节没有印在谱上}。parts 是同一个大声部的几个声部。"""
    bars = _bars(score)
    count, found = len(bars) - 1, {}
    sings = {name: _busy(lines, bars) for name, lines in parts.items()}
    for name, lines in parts.items():
        others = set().union(*(sings[other] for other in parts if other != name))
        if score.hides:                      # 谱子里写明了
            found[name] = {i for i in range(count) if all(any(a <= (bars[i] + bars[i + 1]) / 2 < b for a, b in line.away) for line in lines)}
        else:
            found[name], run = set(), []
            for i in range(count + 1):
                if i < count and i not in sings[name]:
                    run.append(i)
                    continue
                if len(run) >= EMPTY and others & set(run):
                    found[name] |= set(run)
                run = []
        if DIV.search(lines[0].whole):       # 临时分出来的行，整小节空着就是还没分开，或者已经合回去了
            found[name] |= others - sings[name]
    return found


def guess(score):
    """打开谱子时先猜一下：({声部: 属于哪一批}, {声部: 属于哪个大声部})。只有真的分开又合起来的声部才算一批，一直各唱各的不动。"""
    parts, kinds = _parts(score.lines), {}
    for name, lines in parts.items():
        kind = _kind(lines[0].whole)
        if kind:
            kinds.setdefault(kind, []).append(name)
    team, section = ({name: name for name in parts} for _ in range(2))
    for names in kinds.values():
        called = {}
        for name in names:
            called.setdefault(DIV.sub("", parts[name][0].whole).strip(" .").casefold(), []).append(name)
        for same in called.values():
            if len(same) > 1 and (any(DIV.search(parts[name][0].whole) for name in same) or any(_away({name: parts[name] for name in same}, score).values())):
                team.update({name: same[0] for name in same})
        # 没写明哪里没印时，女高音 1、女高音 2 空几小节可能真的是在休息，不乱猜
        if score.hides and any(_away({name: parts[name] for name in names}, score).values()):
            section.update({name: names[0] for name in names})
        else:
            section.update({name: team[name] for name in names})
    return team, section


def people(rows, score):
    """{批: 默认一共几个人}：平时有几行就几个声部的人。"""
    found = {}
    for parts in _groups(rows, "section").values():
        away, bars = _away(parts, score), _bars(score)
        for team, mine in _groups(rows, "team").items():
            if not set(mine) <= set(parts):
                continue
            lengths = {}
            for i, (a, b) in enumerate(zip(bars, bars[1:])):
                here = sum(i not in away[name] for name in mine)
                lengths[here] = lengths.get(here, 0) + b - a
            lengths.pop(0, None)
            found[team] = PEOPLE * (max(lengths, key=lengths.get) if lengths else 1)
    return found


def _groups(rows, level):
    """{批或者大声部: {声部: 它的几条线}}"""
    found = {}
    for row in rows:
        if not row.line.piano:
            found.setdefault(getattr(row, level), {}).setdefault(own(row.line), []).append(row.line)
    return found


def mates(row, rows):
    """和这一行同一批的所有行，包括它自己。"""
    return [other for other in rows if other.team == row.team and not other.line.piano] if not row.line.piano else [row]


def share(rows, score):
    """算出每一行在每个时刻唱的人是这一批人的几分之几，记到 row.share 里：[(秒, 比例)]。别的批过来一起唱时会大于 1。"""
    bars, count = _bars(score), {row.team: row.people for row in rows}
    team = {own(row.line): row.team for row in rows if not row.line.piano}
    for section, parts in _groups(rows, "section").items():
        away, sizes = _away(parts, score), []
        for i in range(len(bars) - 1):
            here = {}                        # {批: 有几行印着}
            for name in parts:
                if i not in away[name]:
                    here[team[name]] = here.get(team[name], 0) + 1
            lost = sum(count[x] for x in {team[name] for name in parts} - set(here))
            sizes.append({x: (1 + lost / len(here) / count[x]) / n for x, n in here.items()})
        for row in rows:
            if row.line.piano or row.section != section:
                continue
            mine, levels = own(row.line), []
            for i in range(len(bars) - 1):
                gone = [any(a <= (bars[i] + bars[i + 1]) / 2 < b for a, b in line.away) for line in (row.line, *parts[mine])]
                # 自己不在：没有声音，跟着后面的走
                levels.append(None if i in away[mine] or gone[0] else sizes[i][row.team] / max(1, gone[1:].count(False)))
            row.share = _one_voice(_curve(bars[:-1], levels), row.line, parts[mine])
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


def _one_voice(points, line, others):
    """写着 Solo 的地方，同一个声部的几条线唱的是同样的音：只留第一条，不然就成了两个人。"""
    for start, end in line.solos:
        sung = lambda x: [(round(n.start, 3), n.midi) for n in x.notes if start - .001 <= n.start < end]
        same = [x for x in others if (start, end) in x.solos and sung(x) == sung(line)]
        if not any(x is line for x in same):
            same.append(line)
        if len(same) < 2:
            continue
        level, at = float(same[0] is line), lambda t: float(np.interp(t, *zip(*points)))
        a, b = max(start - .2, .001), end + .2
        points = [p for p in points if p[0] < a - .06] + [(a - .06, at(a - .06)), (a, level), (b, level), (b + .06, at(b + .06))] + [p for p in points if p[0] > b + .06]
    return points


def ask(app, rows):
    """问哪些声部是同一批人。返回 ({声部: 属于哪一批}, {声部: 属于哪个大声部})，没改就是 None。"""
    parts = _parts([row.line for row in rows])
    team, section = ({own(row.line): getattr(row, level) for row in rows if not row.line.piano} for level in ("team", "section"))
    names, titles = list(parts), {}
    for i, name in enumerate(names):
        titles[name] = f"{i + 1}. {parts[name][0].whole}"
    box = Dialog(app)
    box.title(t("分开又合起来的声部"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 160}+{app.winfo_rooty() + 60}")
    page, answer, menus = ctk.CTkFrame(box, fg_color="transparent"), [], {}
    page.pack(padx=26, pady=22)
    app._label(page, t("哪几行是同一批人在唱？"), 14, True).pack(anchor="w")
    app._label(page, t("“从它分出来”：总人数不变，分开时平分，例如 Tenor 1 和 Tenor 1 div.。“空着时去唱它”：平时各唱各的，自己这行没有印的时候去帮着唱，例如最后只剩一行男高音。只改音量，不用重新唱。"),
               12, color=SOFT, wraplength=500, justify="left").pack(anchor="w", pady=(4, 12))
    card = ctk.CTkScrollableFrame(page, width=500, height=min(44 * len(names), 330), fg_color=CARD, corner_radius=10)
    card._scrollbar.configure(height=0)
    card.pack(fill="x")
    card.grid_columnconfigure(0, weight=1)
    alone = t("自己一批")
    for i, name in enumerate(names):
        app._label(card, titles[name], 13, color=INK).grid(row=i, column=0, sticky="w", padx=8, pady=5)
        if not i:
            continue
        options = [alone] + [t(words, name=titles[other]) for words in ("从“{name}”分出来", "空着时去唱“{name}”") for other in names[:i]]
        same = next((k for k in range(i) if team[names[k]] == team[name]), None)
        near = next((k for k in range(i) if section[names[k]] == section[name]), None)
        menus[name] = app._menu(card, options, 1 + same if same is not None else 1 + i + near if near is not None else 0, 270)
        menus[name].grid(row=i, column=1, sticky="e", padx=8, pady=5)

    def finish():
        teams, sections = {}, {}
        for i, name in enumerate(names):
            k = menus[name].cget("values").index(menus[name].get()) if i else 0
            other = names[(k - 1) % i] if k else name
            teams[name] = teams[other] if 1 <= k <= i else name
            sections[name] = sections[other] if k else name
        answer.append((teams, sections))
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
    """几个声部算作同一批的，和平时各唱各的、空着时一起唱的，写成两句：“Tenor 1 + Tenor 1 div.”。没有就是空的。"""
    name = {own(row.line): row.line.whole for row in rows}
    team = {own(row.line): row.team for row in rows}
    same = [" + ".join(name[x] for x in parts) for parts in _groups(rows, "team").values() if len(parts) > 1]
    near = [" + ".join(name[x] for x in first) for parts in _groups(rows, "section").values()
            if len(first := list({team[x]: x for x in reversed(parts)}.values())[::-1]) > 1]
    return "；".join(same), "；".join(near)
