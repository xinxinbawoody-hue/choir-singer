"""几个声部写在同一行谱上：SA 一行、TB 一行，或者 SATB 写成上下两行。

谱子里另外有 Soprano、Alto 这几行的，写在 SA 那一行的音就直接交给他们唱：人数、声音、排练和练习网页都不用另外选。
没有的，就从这一行里分出 S 和 A 两条线。高的音给 S，低的给 A；只有一个音时两边都唱；写着休止符的那一边不唱。
"""
import re

WORDS = (("S", r"[Ss]opran(?:os?|i)|SOPRANOS?|[Ss]op|女高音?声?部?"), ("A", r"(?:[Cc]ontr)?[Aa]lt(?:os?|i)|ALTOS?|[Aa]lt|女低音?声?部?"),
         ("T", r"[Tt]enor(?:s|e|i)?|TENORS?|[Tt]en|男高音?声?部?"), ("B", r"[Bb]aritones?|BARITONES?|[Bb]ar|男中音?声?部?|[Bb]ass(?:es|o|i|us)?|BASS(?:ES)?|男低音?声?部?"))
TOKEN = re.compile("|".join(f"(?P<{letter}>(?:{words})(?![a-z])|{letter})" for letter, words in WORDS) + r"|(?P<more>[1-4])")
GAP = re.compile(r"(?:[\s.·/&+,、，和与-]|\band\b|\bund\b)*")
NUMBER = re.compile(r"\.?\s?([1-4]|III|II|I|IV)(?![A-Za-z\d])")
ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4"}
BOTH = (re.compile(r"\W*(women('?s)?( voices)?|ladies|girls|女声|女聲)\W*", re.I), "SA"), (re.compile(r"\W*(men('?s)?( voices)?|gentlemen|boys|男声|男聲)\W*", re.I), "TB")


def _tokens(name):
    """声部名字里写着哪些人：[(S、A、T 还是 B, 第几个或空的, 谱上怎么写的)]。有认不出来的字就是空的。"""
    found, at = [], GAP.match(name).end()
    while at < len(name):
        m = TOKEN.match(name, at)
        if not m or m["more"] and not (found and found[-1][1]):
            return []
        at = m.end()
        if m["more"]:                        # Tenor 1 & 2 里的 2
            letter, _, words = found[-1]
            found.append((letter, m["more"], words))
        else:
            number = NUMBER.match(name, at)
            at = number.end() if number else at
            found.append((m.lastgroup, ROMAN.get(number[1], number[1]) if number else "", m[0]))
        at = GAP.match(name, at).end()
    ranks = ["SATB".index(letter) for letter, *_ in found]
    return found if ranks == sorted(ranks) else []               # 吉他的 TAB 谱不是 T、A、B


def parts_of(name):
    """声部名字里写着几个声部。"""
    return _tokens(name)


def members(name):
    """这一行是哪几个声部一起用的，不是就是空的。"""
    found = _tokens(name)
    return found if len(found) > 1 else []


def _split(chord, count):
    """一个和弦分给 count 个声部：[每个声部的音]。音不够时大家唱一样的，多出来的给上面的声部。"""
    chord = sorted(chord, key=lambda n: -n["midi"])
    words = next((n for n in chord if n["lyric"]), None)
    if words:                                # 歌词只写在一个音上，大家都要唱
        chord = [n | {k: words[k] for k in ("lyric", "joined", "unfinished")} for n in chord]
    if len(chord) <= count:
        return [[chord[i * len(chord) // count]] for i in range(count)]
    return [[n for j, n in enumerate(chord) if j * count // len(chord) == i] for i in range(count)]


def _bar(voices, rests, count):
    """一个小节分给 count 个声部，返回每个声部的 {开始: 和弦}。voices 是 [(声音, {开始: 和弦})]，rests 是 {声音: 看得见的休止符}。"""
    given = [{} for _ in range(count)]
    voices = sorted(voices, key=lambda x: int(x[0]) if x[0].isdigit() else 9)
    lane = [k * len(voices) // count for k in range(count)] if len(voices) <= count else []
    for v, (name, chords) in enumerate(voices):
        mine = [k for k in range(count) if lane[k] == v] if lane else [v * count // len(voices)]
        for at, chord in chords.items():
            for k, notes in zip(mine, _split(chord, len(mine))):
                given[k].setdefault(at, []).extend(notes)
    if len(voices) > 1 and lane:             # 第二个声部空着、又没有写休止符的地方，和另一个声部唱一样的
        for k in range(count):
            name, own = voices[lane[k]]
            taken = [(at, max(n["end"] for n in chord)) for at, chord in own.items()] + rests.get(name, [])
            others = voices[lane[k] - 1] if lane[k] else voices[1]
            for at, chord in others[1].items():
                end = max(n["end"] for n in chord)
                if not any(a < end - 1e-6 and at < b - 1e-6 for a, b in taken):
                    given[k][at] = _split(chord, 2)[1 if lane[k] else 0]
    for mine in given:                       # 歌词只写给了一个声部
        if mine and not any(n["lyric"] for chord in mine.values() for n in chord):
            given_words = {at: word for _, chords in reversed(voices) for at, chord in chords.items() if (word := next((n for n in chord if n["lyric"]), None))}
            in_order = dict(zip(sorted(mine), (given_words[at] for at in sorted(given_words)))) if len(mine) == len(given_words) else given_words       # 节奏不同、字数一样：按顺序
            for at, chord in mine.items():
                words = in_order.get(at)
                if words:
                    mine[at] = [n | {k: words[k] for k in ("lyric", "joined", "unfinished")} for n in chord]
    return given


def _singers(tokens, parts):
    """每个 token 由哪几个真的声部唱：[[声部]]，没有就是空的。"""
    known, made = [(t[0], part) for part in parts if len(t := _tokens(part["name"])) == 1], []
    for k, (letter, number, _) in enumerate(tokens):
        same = [part for (other, own, _), part in known if other == letter and (not number or own == number)]
        ranks = [i for i, token in enumerate(tokens) if token[0] == letter]
        if not number and len(ranks) > 1 and len(same) >= len(ranks):        # SSA：第一个 S 是 Soprano 1，第二个是 Soprano 2
            same = [part for j, part in enumerate(same) if j * len(ranks) // len(same) == ranks.index(k)]
        made.append(same)
    return made


def _names(tokens):
    """分出来的线叫什么：谱上怎么写就怎么叫，一样的加上号码。"""
    made = []
    for k, (letter, number, words) in enumerate(tokens):
        same = [i for i, token in enumerate(tokens) if token[2] == words]
        made.append(f"{words} {number or same.index(k) + 1}" if number or len(same) > 1 else words)
    return made


def fold(parts):
    """parts 是读好的每个声部，直接改：写在一起的音交给真正唱的声部；没有这个声部的，记到 split 里，另外成一条线。

    每个声部是 dict：id、name、voices {(谱表, 声音): {开始: 和弦}}、dyn、wedges、printed、rests、sings（不是乐器）、split、also。
    """
    ready = []
    for part in parts:
        if not part["sings"] or not part["voices"]:
            continue
        tokens = members(part["name"])
        only = False
        if not tokens:                       # “Women”“男声”：谱子里真的有这两个声部才算
            tokens = next(([(x, "", x) for x in letters] for rule, letters in BOTH if rule.fullmatch(part["name"])), [])
            only = True
        staves = sorted({staff for staff, _ in part["voices"]})
        rows = part["staves"]
        if len(tokens) % rows or not tokens:
            continue
        each = len(tokens) // rows
        singers, names = _singers(tokens, [x for x in parts if x is not part and x["sings"]]), _names(tokens)
        if not only or all(singers):
            ready.append((part, tokens, staves, each, singers, names))
    _between([(part, staff) for part, _, staves, *_ in ready for staff in staves])
    for part, tokens, staves, each, singers, names in ready:
        split = [{} for _ in tokens]
        rest = {}
        for staff in staves:
            first = (int(staff) - 1) * each
            here = range(first, first + each)
            for start, end, *_ in part["printed"]:
                voices = [(voice, {at: chord for at, chord in part["voices"].get((own, voice), {}).items() if start - 1e-6 <= at < end - 1e-6})
                          for own, voice in dict.fromkeys([*part["voices"], *part["rests"]]) if own == staff]
                rests = {voice: [(max(a, start), b) for a, b in spans if start - 1e-6 <= a < end - 1e-6] for (own, voice), spans in part["rests"].items() if own == staff}
                voices = [(voice, chords) for voice, chords in voices if chords or rests.get(voice)]
                if not any(chords for _, chords in voices):
                    continue
                # 自己那一行这时候也有音的人，忙不过来
                free = [k for k in here if not singers[k] or not all(_busy(x, start, end) for x in singers[k])]
                if not free:
                    for voice, chords in voices:
                        rest.setdefault((staff, voice), {}).update(chords)
                    continue
                for k, chords in zip(free, _bar(voices, rests, len(free))):
                    if not singers[k]:
                        split[k].update(chords)
                    for who in singers[k]:
                        if not _busy(who, start, end):
                            who["given"].append((start, end, part, staff, chords))
        part["voices"] = {voice: chords for voice, chords in rest.items() if chords}
        part["split"] = [(names[k], tokens[k][0] + (tokens[k][1] or str(k)), str(k // each + 1), chords) for k, chords in enumerate(split) if chords]
    for part in parts:
        _take(part)


def _between(rows):
    """歌词常常只在 SA 和 TB 两行中间印一次，文件里就只有 SA 有。TB 哪个小节没有歌词、节奏又对得上，就用 SA 的。"""
    if len(rows) < 2:
        return
    sung = [[{at: [n for voice in found for n in voice.get(at, ())] for at in {at for voice in found for at in voice}}
             for found in [[chords for (own, _), chords in part["voices"].items() if own == staff]]][0] for part, staff in rows]
    known = [{at: word for at, chord in chords.items() if (word := next((n for n in chord if n["lyric"]), None))} for chords in sung]
    for k, (part, _) in enumerate(rows):
        others, last = sorted((i for i in range(len(rows)) if i != k), key=lambda i: abs(i - k)), None
        for start, end, *_ in part["printed"]:
            mine = sorted(at for at in sung[k] if start - 1e-6 <= at < end - 1e-6)
            if not mine:
                continue
            until = max(n["end"] for at in mine for n in sung[k][at])
            if any(at in known[k] for at in mine):
                last = until
                continue
            for i in others:
                words = [at for at in mine if at in known[i]]
                # 紧跟着自己的歌词、又只对上一个字：多半是自己那个字还在拖着
                if words and all(at in sung[i] for at in mine) and (len(words) > 1 or last is None or mine[0] > last + 1e-6):
                    for at in words:
                        for n in sung[k][at]:
                            n.update({key: known[i][at][key] for key in ("lyric", "joined", "unfinished")})
                    last = None
                    break


def _busy(part, start, end):
    return any(start - 1e-6 <= at < end - 1e-6 for chords in part["voices"].values() for at in chords)


def _take(part):
    """把交过来的音放进自己的第一条线，那几个小节的强弱也照那一行的。"""
    if not part["given"]:
        return
    key = min(part["voices"], default=("1", "1"))
    lane = part["voices"].setdefault(key, {})
    seen = set()
    for start, end, source, staff, chords in part["given"]:
        for at, chord in chords.items():
            lane.setdefault(at, []).extend(chord)
        if source["id"] not in part["also"]:
            part["also"].append(source["id"])
        if (start, source["id"]) in seen:
            continue
        seen.add((start, source["id"]))
        inside = lambda at, stops=False: start + 1e-6 < at <= end + 1e-6 if stops else start - 1e-6 <= at < end - 1e-6
        for mine, theirs in (key[0], staff), ((key[0], "crew"), (staff, "crew")):
            part["dyn"].setdefault(mine, []).extend(x for x in source["dyn"].get(theirs, []) if inside(x[0]))
        part["wedges"].setdefault(key[0], []).extend(x for x in source["wedges"].get(staff, []) if inside(x[0], x[1] in ("stop", "text end")))
    if not lane:                             # 分到的都是休止
        del part["voices"][key]
        return
    bars = {start for start, *_ in part["given"]}
    part["printed"] = [(start, end, shown | {key}, hidden - {key}) if start in bars else (start, end, shown, hidden) for start, end, shown, hidden in part["printed"]]
    for marks in (*part["dyn"].values(), *part["wedges"].values()):
        marks.sort(key=lambda x: x[0])
