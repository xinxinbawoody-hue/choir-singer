"""把 MIDI 文件变成谱子：分出声部和小节，把长短对齐到能写出来的音符，歌词也带上。

MIDI 里只有什么时候按下、什么时候松开，没有音符长短、谱号和声部的分法，这些都是估出来的。
"""
import re
import statistics
import xml.etree.ElementTree as ET
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction as F
from itertools import groupby

from .document import Document
from .i18n import t
from .score import HANZI

UNIT = 24                                    # 一拍分成几格：32 分音符和三连音都放得下
VOICE = re.compile(r"sop|mezzo|alt|ten|bar|bass(?!oon)|voc|voice|choir|vox|solo|女|男|声|唱|高|低", re.I)
MEN = re.compile(r"tenor|\bten\b|\bt ?\d?$|男高", re.I)
SIZES = [("whole", F(4)), ("half", F(2)), ("quarter", F(1)), ("eighth", F(1, 2)), ("16th", F(1, 4)), ("32nd", F(1, 8))]
PIANO, AAHS = 0, 52
HIGH, TENOR, LOW = ("G", 2, 0), ("G", 2, -1), ("F", 4, 0)            # 谱号、写在第几线、移几个八度


class NotMidi(ValueError):
    pass


@dataclass
class Track:
    name: str = ""
    program: int = -1
    notes: list = field(default_factory=list)            # [[开始, 结束, 音高, 力度]]，单位是拍
    words: list = field(default_factory=list)            # [(第几拍, 字)]


# ---------- 读文件 ----------
def _text(data):
    for coding in ("utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(coding).replace("\0", "")
        except UnicodeDecodeError:
            pass
    return ""


def _chunk(data):
    """一条轨里的各个事件：(第几格, 状态, 内容)。"""
    at, now, status = 0, 0, 0

    def number():
        nonlocal at
        value = 0
        while True:
            value, at = value << 7 | data[at] & 127, at + 1
            if not data[at - 1] & 128:
                return value
    while at < len(data):
        now += number()
        if at < len(data) and data[at] & 128:
            status, at = data[at], at + 1
        if status == 255:
            kind, at = data[at], at + 1
            size = number()
            yield now, (255, kind), data[at:at + size]
            at += size
        elif status in (240, 247):
            size = number()
            at += size
        elif status >= 128:
            size = 1 if status >> 4 in (12, 13) else 2
            yield now, (status, None), data[at:at + size]
            at += size
        else:
            raise NotMidi


def parse(data):
    """返回 (各条轨, 速度 [(拍, 每分钟几拍)], 拍号 [(拍, 几, 几分音符)], 调号 [(拍, 几个升降号)])。"""
    if data[:4] == b"RIFF":                  # 有的文件外面多包了一层
        data = data[max(data.find(b"MThd"), 0):]
    if data[:4] != b"MThd" or len(data) < 14:
        raise NotMidi
    ticks, at, found = int.from_bytes(data[12:14], "big"), 8 + int.from_bytes(data[4:8], "big"), []
    if ticks & 0x8000 or not ticks:          # 按秒算的，没有拍子：当成每分钟 120 拍
        ticks = max((256 - (ticks >> 8)) * (ticks & 255) // 2, 1) if ticks else 480
    tempos, meters, keys = {}, {}, {}
    while at + 8 <= len(data):
        kind, size = data[at:at + 4], int.from_bytes(data[at + 4:at + 8], "big")
        body, at = data[at + 8:at + 8 + size], at + 8 + size
        if kind != b"MTrk":
            continue
        tracks, name, words, held, plain = {}, "", [], {}, []
        try:
            for tick, (status, meta), content in _chunk(body):
                beat = tick / ticks
                if meta == 3 and not name:
                    name = " ".join(_text(content).split())
                elif meta == 5:
                    words.append((beat, _text(content)))
                elif meta == 1:
                    plain.append((beat, _text(content)))
                elif meta == 81 and len(content) == 3:
                    tempos[beat] = 6e7 / max(int.from_bytes(content, "big"), 1)
                elif meta == 88 and len(content) >= 2:
                    meters[beat] = content[0], 1 << content[1]
                elif meta == 89 and len(content) >= 1:
                    keys[beat] = content[0] - 256 if content[0] > 127 else content[0]
                elif meta is None:
                    channel, act = status & 15, status >> 4
                    track = tracks.setdefault(channel, Track())
                    if act == 12:
                        if track.program < 0 or not track.notes:
                            track.program = content[0]
                    elif act == 9 and content[1]:
                        note = [beat, None, content[0], content[1]]
                        held.setdefault((channel, content[0]), []).append(note)
                        track.notes.append(note)
                    elif act in (8, 9) and held.get((channel, content[0])):
                        held[channel, content[0]].pop(0)[1] = beat
        except IndexError:                   # 文件不完整，读到哪里算哪里
            pass
        singing = [(beat, x) for beat, x in plain if x[:1] not in "@%" and x.strip()]
        if not words and any(x[0] in "/\\" for _, x in singing):         # 卡拉 OK 的歌词写在普通文字里
            words = singing
        mine = [(channel, track) for channel, track in sorted(tracks.items()) if channel != 9 and track.notes]
        for channel, track in mine:
            track.name = name if len(mine) < 2 else ""
            for note in track.notes:
                note[1] = max(note[1] if note[1] is not None else note[0] + 1, note[0] + .02)
            track.notes.sort()
            found.append(track)
        if words:
            if mine:
                mine[0][1].words = words
            else:
                found.append(Track(name, words=words))
    return found, sorted(tempos.items()), [(beat, *x) for beat, x in sorted(meters.items())], sorted(keys.items())


# ---------- 对齐 ----------
def _grids(notes):
    """每一拍分成几份：{第几拍: 份数}。照着这一拍里各个音开始的地方，看哪种分法最合适。"""
    beats = {}
    for note in notes:
        beats.setdefault(int(note[0] + 1 / 16), []).append(note[0])
    found = {}
    for beat, starts in beats.items():
        inside = {round(at - beat, 3) for at in starts}
        cost = lambda n, more: sum(abs(x * n - round(x * n)) / n for x in inside) + more * len(inside)
        found[beat] = min((4, 0), (3, .018), (8, .03), key=lambda x: cost(*x))[0]
    return found


def _snap(notes):
    """[(开始, 长短, 音高)]，都在能写出来的位置上。"""
    grids = _grids(notes)

    def near(at):
        beat = int(at + 1 / 16)
        n = grids.get(beat, 4)
        return beat + F(max(round((at - beat) * n), 0), n)
    begins = {id(note): near(note[0]) for note in notes}
    order = sorted(set(begins.values()))
    found = {}
    for note in notes:
        start = begins[id(note)]
        k = bisect_right(order, start)
        following = order[k] if k < len(order) else None
        beat = int(start)
        cell = F(1, grids.get(beat, 4))
        end = max(near(note[1]), start + cell)
        if following is not None and note[1] > float(following) - .3 and note[1] < float(following) + .12 and note[1] - note[0] > .45 * float(following - start):
            end = following                  # 差一点点到下一个音：本来就是连着写的
        elif following is None or end < following:
            rough = F(1, 2) if grids.get(beat, 4) != 3 else F(1, 3)      # 后面空着的，凑到半拍
            up = beat + -(-(end - beat) // rough) * rough
            if up - end <= F(1, 4) and note[1] - note[0] > .3 and (following is None or up <= following):
                end = up
        key = start, note[2]
        found[key] = max(found.get(key, 0), end - start)
    return [(start, length, midi) for (start, midi), length in sorted(found.items())]


def _single(notes):
    """只有一条旋律的声部：同时开始的是和弦，前面的音没松开就到下一个音为止。返回 [(开始, 长短, [音高])]。"""
    groups = [(start, [x for x in group]) for start, group in groupby(notes, key=lambda x: x[0])]
    found = []
    for k, (start, group) in enumerate(groups):
        length = max(x[1] for x in group)
        if k + 1 < len(groups):
            length = min(length, groups[k + 1][0] - start)
        found.append((start, length, sorted(x[2] for x in group)))
    return found


def _layers(notes, begins):
    """一条谱上的音分成一个或两个声部：[[(开始, 长短, [音高])], …]。先在小节线上切开，一个小节一个小节地分。"""
    chords = {}
    for start, length, midi in notes:
        chords.setdefault((start, length), []).append(midi)
    found = [[], []]
    bars = {}
    for (start, length), keys in sorted(chords.items()):
        end, tied = start + length, False
        while start < end:
            k = bisect_right(begins, start)
            stop = min(end, begins[k]) if k < len(begins) else end
            bars.setdefault(k, []).append([start, stop - start, sorted(keys), tied, stop < end])
            start, tied = stop, True
    for _, items in sorted(bars.items()):
        lanes = [[], []]
        for item in items:
            ends = [lane[-1][0] + lane[-1][1] if lane else 0 for lane in lanes]
            same = next((lane for lane in lanes if lane and lane[-1][0] == item[0]), None)
            if ends[0] <= item[0]:
                lanes[0].append(item)
            elif lanes[0][-1][0] + F(1, 4) >= ends[0] or ends[0] - item[0] <= F(1, 4) and lanes[0][-1][0] < item[0]:
                lanes[0][-1][1], lanes[0][-1][4] = item[0] - lanes[0][-1][0], False      # 只多按了一小会儿
                if lanes[0][-1][1] <= 0:
                    lanes[0].pop()
                lanes[0].append(item)
            elif ends[1] <= item[0]:
                lanes[1].append(item)
            elif same is not None:           # 三样长短同时开始：并进和弦里
                same[-1][2] = sorted({*same[-1][2], *item[2]})
            else:
                lanes[1][-1][1], lanes[1][-1][4] = item[0] - lanes[1][-1][0], False
                lanes[1].append(item)
        if lanes[1]:
            high = [statistics.mean([x for item in lane for x in item[2]]) for lane in lanes]
            if high[1] > high[0]:
                lanes.reverse()
        for lane, out in zip(lanes, found):
            out += lane
    return [lane for lane in found if lane] or [[]]


def _hands(notes):
    """一条轨里的钢琴分成右手和左手。同时弹的音从最宽的空当分开，一只手的看离哪边近。"""
    high, low, hands = 67.0, 48.0, ([], [])
    for _, group in groupby(sorted(notes, key=lambda x: (x[0], x[2])), key=lambda x: x[0]):
        group = list(group)
        keys = [x[2] for x in group]
        gaps = [(b - a, k + 1) for k, (a, b) in enumerate(zip(keys, keys[1:]))]
        if gaps and (max(gaps)[0] >= 7 or keys[-1] - keys[0] > 14):
            cut = max(gaps)[1]
        else:
            middle = statistics.mean(keys)
            cut = 0 if abs(middle - high) <= abs(middle - low) else len(keys)
        for hand, part in ((1, group[:cut]), (0, group[cut:])):
            hands[hand].extend(part)
        if cut:
            low += (statistics.mean(keys[:cut]) - low) * .3
        if cut < len(keys):
            high += (statistics.mean(keys[cut:]) - high) * .3
        low, high = min(low, 60), max(high, 58, low + 7)
    return hands


# ---------- 调号、速度、歌词 ----------
def _fifths(tracks, keys):
    """几个升降号。文件里写着的要和音对得上才信：很多软件不管什么调都写 C。"""
    weight = Counter()
    for track in tracks:
        for start, end, midi, _ in track.notes:
            weight[midi % 12] += min(end - start, 4)
    whole = sum(weight.values()) or 1
    inside = lambda n: sum(weight[(n * 7 + x) % 12] for x in (0, 2, 4, 5, 7, 9, 11)) / whole
    best = max(range(-6, 7), key=lambda n: (round(inside(n), 3), -abs(n)))
    return keys[0][1] if keys and -7 <= keys[0][1] <= 7 and inside(keys[0][1]) >= inside(best) - .03 else best


def _speeds(tempos, end):
    """只留下至少管一小节的速度。人弹出来的快慢变化不写成记号。"""
    tempos = tempos if tempos and tempos[0][0] <= 0 else [(0.0, 120.0), *tempos]
    spans = [(at, bpm, (tempos[k + 1][0] if k + 1 < len(tempos) else max(end, at + 4)) - at) for k, (at, bpm) in enumerate(tempos)]
    steady = [(at, bpm) for at, bpm, long in spans if long >= 4]
    if not steady or steady[0][0] > 0:
        early = [x for x in spans if not steady or x[0] < steady[0][0]]
        beats = sum(long for *_, long in early) or 1
        steady.insert(0, (0.0, beats / sum(long / bpm for _, bpm, long in early)))
    found = []
    for at, bpm in steady:
        if not found or abs(bpm / found[-1][1] - 1) > .02:
            found.append((at, bpm))
    return found


def _sung(words):
    """歌词事件 → [(第几拍, 字, 后面还连着)]。"""
    clean = [(at, re.sub(r"[\r\n\\/]", " ", x) if x.strip() not in "-_" else x) for at, x in words if x.strip()]
    spaced = sum(x.endswith(" ") or x.startswith(" ") for _, x in clean) >= max(len(clean) * .2, 2)
    found = []
    for k, (at, x) in enumerate(clean):
        word = x.strip()
        joined = word.endswith("-") and len(word) > 1
        if spaced and not joined and k + 1 < len(clean) and not HANZI.search(word):
            joined = not x.endswith(" ") and not clean[k + 1][1].startswith(" ")
        word = word.strip("-_ ")
        if word:
            found.append((at, word, joined))
    return found


def _give_words(tracks):
    """单独放一条轨的歌词，给开始的时间最对得上的那条旋律。"""
    singers = [track for track in tracks if track.notes]
    for track in tracks:
        if track.words and not track.notes and singers:
            times = [at for at, _ in track.words]
            fit = lambda one: sum(any(abs(at - x[0]) < .06 for x in one.notes[max(k - 2, 0):k + 2]) for at in times if (k := bisect_right([x[0] for x in one.notes], at)) is not None) / max(len({x[0] for x in one.notes}), len(times))
            best = max(singers, key=fit)
            if not best.words and fit(best) > .3:
                best.words = track.words
    return singers


# ---------- 写谱子 ----------
def _notated(start, length, rest):
    """一段时间拆成能写出来的音符：[(长短, 名字, 附点)]。start 是小节里的第几拍。"""
    found = []
    while length > 0:
        off = start % 1
        room = length
        if off and off + length > 1 and not (not rest and off == F(1, 2) and length == 1):
            room = 1 - off                   # 不在拍子上开始的，先写到下一拍，拍子才看得清
        for name, size in SIZES:
            if not rest and size > F(1, 8) and size * F(3, 2) <= room:
                piece = size * F(3, 2), name, 1
                break
            if size <= room and (not rest or start % size == 0):
                piece = size, name, 0
                break
        else:
            break
        found.append(piece)
        start, length = start + piece[0], length - piece[0]
    return found


def _note(measure, length, name, dots, voice, staff, keys, spell, ties=(False, False), tuplet=None):
    """写一个音（keys 是和弦里的音高，空着是休止符）。返回第一个音符。"""
    first = None
    for k, midi in enumerate(keys or [None]):
        note = ET.SubElement(measure, "note")
        first = first if first is not None else note
        if k:
            ET.SubElement(note, "chord")
        if midi is None:
            ET.SubElement(note, "rest")
        else:
            step, alter, octave = spell(midi)
            pitch = ET.SubElement(note, "pitch")
            ET.SubElement(pitch, "step").text = step
            if alter:
                ET.SubElement(pitch, "alter").text = str(alter)
            ET.SubElement(pitch, "octave").text = str(octave)
        ET.SubElement(note, "duration").text = str(int(length * UNIT))
        kinds = [kind for kind, on in zip(("stop", "start"), ties) if on] if midi is not None else []
        for kind in kinds:
            ET.SubElement(note, "tie", type=kind)
        ET.SubElement(note, "voice").text = voice
        ET.SubElement(note, "type").text = name
        for _ in range(dots):
            ET.SubElement(note, "dot")
        if tuplet is not None:
            part = ET.SubElement(note, "time-modification")
            ET.SubElement(part, "actual-notes").text, ET.SubElement(part, "normal-notes").text = "3", "2"
        ET.SubElement(note, "staff").text = staff
        if kinds or tuplet and not k:
            signs = ET.SubElement(note, "notations")
            for kind in kinds:
                ET.SubElement(signs, "tied", type=kind)
            for kind in tuplet if tuplet and not k else ():
                ET.SubElement(signs, "tuplet", type=kind)
    return first


def _write_bar(measure, begin, length, items, voice, staff, spell, words):
    """items 是这个小节里这个声部的音 [[开始, 长短, 音高, 从前面连来, 连到后面]]。"""
    if not items:
        rest = _note(measure, length, "whole", 0, voice, staff, None, spell)
        rest.find("rest").set("measure", "yes")
        rest.remove(rest.find("type"))
        return
    now, line = F(0), []                     # 先把空着的地方补上休止符
    for start, long, keys, before, after in items:
        start -= begin
        if start > now:
            line.append((now, start - now, None, False, False))
        line.append((start, long, keys, before, after))
        now = start + long
    if now < length:
        line.append((now, length - now, None, False, False))
    cells = []                               # 三连音的一拍单独写，跨进去的音在拍子上切开
    odd = {int(x) for a, b, *_ in line for x in (a, a + b) if (x * 8).denominator != 1}
    for a, b, keys, before, after in line:
        end = a + b
        cuts = sorted({x for beat in odd for x in (F(beat), F(beat + 1)) if a < x < end})
        for x, y in zip([a, *cuts], [*cuts, end]):
            cells.append((x, y - x, keys, before if x == a else keys is not None, after if y == end else keys is not None))
    group = {}
    for cell in cells:
        if int(cell[0]) in odd and cell[1] < 1:
            group.setdefault(int(cell[0]), []).append(cell)
    for start, long, keys, before, after in cells:
        three = group.get(int(start), []) if long < 1 else []
        if three:
            whole = [x[0] for x in three]
            kinds = [kind for kind, on in (("start", start == whole[0]), ("stop", start == whole[-1])) if on]
            pieces = [(long, "quarter" if long == F(2, 3) else "eighth", 0)]
            if (long * 3).denominator != 1:  # 一拍里又有三连音又有别的，凑到最近的三分之一
                pieces = [(long, "16th", 0)]
        else:
            pieces, kinds = _notated(start, long, keys is None), None
        at = start
        for k, (size, name, dots) in enumerate(pieces):
            ties = before if not k else keys is not None, after if k + 1 == len(pieces) else keys is not None
            note = _note(measure, size, name, dots, voice, staff, keys, spell, ties, kinds if three else None)
            word = words.pop(begin + at, None) if keys and not ties[0] else None
            if word:
                lyric = ET.SubElement(note, "lyric", number="1")
                ET.SubElement(lyric, "syllabic").text = {(False, False): "single", (False, True): "begin", (True, True): "middle", (True, False): "end"}[word[1:]]
                ET.SubElement(lyric, "text").text = word[0]
            at += size


def _bars(meters, end):
    """各个小节从第几拍开始：([拍], [(几, 几分音符)])，最后多一个结束的地方。"""
    meters = [(F(round(at * 4), 4), a, b) for at, a, b in meters if a and b in (1, 2, 4, 8, 16, 32)]
    if not meters or meters[0][0] > 0:
        meters.insert(0, (F(0), 4, 4))
    begins, signs, now, k = [], [], F(0), 0
    while now < end or not begins:
        while k + 1 < len(meters) and meters[k + 1][0] <= now:
            k += 1
        length = F(4 * meters[k][1], meters[k][2])
        if k + 1 < len(meters):              # 拍号换得比小节长短早：这一小节就短一点
            length = min(length, meters[k + 1][0] - now)
        begins.append(now), signs.append(meters[k][1:])
        now += length
        if len(begins) > 5000:
            break
    return [*begins, now], signs


def _staves(tracks):
    """[(名字, 音色, [每条谱上的音], 是不是人声, 歌词)]。"""
    found = []
    hand = re.compile(r"\b(l\.?h|r\.?h|left|right|treble|bass clef|up|down)\b\.?( hand)?|[左右]手", re.I)
    for track in tracks:
        starts = Counter(round(x[0], 2) for x in track.notes)
        thick = sum(n > 1 for n in starts.values()) / len(starts)
        spread = max(x[2] for x in track.notes) - min(x[2] for x in track.notes)
        keyed = -1 <= track.program < 8 and not (VOICE.search(track.name) and not re.search("piano|钢琴", track.name, re.I))
        sings = bool(track.words) or track.program in range(52, 55) or not keyed and track.program < 8 or \
            track.program < 8 and thick < .05 and spread <= 26 and not re.search("piano|钢琴|key|harp", track.name, re.I)
        if sings or not keyed:
            found.append([track.name, track.program if not sings else AAHS, [_snap(track.notes)], sings, _sung(track.words), False])
            continue
        plain = " ".join(hand.sub("", track.name).split())
        mine = [_snap(track.notes)]
        last = found[-1] if found else None
        if last and last[5] and len(last[2]) == 1 and (last[0] == plain or not plain) and (hand.search(track.name) or not track.name or last[0] == track.name):
            last[2] += mine                  # 左右手分成了两条轨
            last[2].sort(key=lambda notes: -statistics.mean(x[2] for x in notes))
            continue
        found.append([plain, PIANO, mine, False, [], True])
    for item in found:
        if item[5] and len(item[2]) == 1:
            item[2] = list(_hands(item[2][0]))
    return found


def convert(data, title=""):
    """MIDI 文件的内容 → MusicXML。"""
    tracks, tempos, meters, keys = parse(data)
    tracks = _give_words(tracks)
    if not tracks:
        raise NotMidi
    fifths = _fifths(tracks, keys)
    end = max(x[1] for track in tracks for x in track.notes)
    staves = _staves(tracks)
    end = max(max((a + b for notes in item[2] for a, b, _ in notes), default=F(0)) for item in staves)
    begins, signs = _bars(meters, end)
    root = ET.Element("score-partwise", version="4.0")
    if title:
        ET.SubElement(ET.SubElement(root, "work"), "work-title").text = title
    listed = ET.SubElement(root, "part-list")
    order = {s: 1 for s in "FCGDAEB"[:max(fifths, 0)]} | {s: -1 for s in "BEADGCF"[:max(-fifths, 0)]}
    spell = lambda midi: Document._spell(None, midi, order, fifths >= 0)
    speeds = _speeds(tempos, float(end))
    singers = [k for k, item in enumerate(staves) if item[3]]
    for k, (name, program, lanes, sings, words, _) in enumerate(staves):
        about = ET.SubElement(listed, "score-part", id=f"P{k + 1}")
        ET.SubElement(about, "part-name").text = name or (t("钢琴") if program == PIANO else t("声部") + (f" {singers.index(k) + 1}" if len(singers) > 1 and sings else ""))
        ET.SubElement(ET.SubElement(about, "score-instrument", id=f"P{k + 1}-I1"), "instrument-name").text = "Choir Aahs" if sings else "Piano" if program == PIANO else name
        ET.SubElement(ET.SubElement(about, "midi-instrument", id=f"P{k + 1}-I1"), "midi-program").text = str(max(program, 0) + 1)
        part = ET.SubElement(root, "part", id=f"P{k + 1}")
        clefs = [_clef(name, notes, sings) if len(lanes) == 1 else (HIGH, LOW)[i] if not notes else _clef("", notes, False) for i, notes in enumerate(lanes)]
        layers = []
        for notes in lanes:
            if sings:
                pieces = []
                for start, length, midis in _single(notes):
                    pieces += [(start, length, midi) for midi in midis]
                layers.append(_layers(pieces, begins))
            else:
                layers.append(_layers(notes, begins))
        starts = sorted({x[0] for notes in lanes for x in notes})
        given, before = {}, False
        for at, word, joined in words:
            near = min(starts, key=lambda x: abs(float(x) - at))
            if abs(float(near) - at) < .3:
                old = given.get(near, ("", before))
                given[near] = old[0] + word, old[1], joined
                before = joined
        for m, (begin, sign) in enumerate(zip(begins, signs)):
            measure, length = ET.SubElement(part, "measure", number=str(m + 1)), begins[m + 1] - begin
            if not m or sign != signs[m - 1]:
                _signs(measure, not m, fifths, sign, clefs)
            if not k:
                for at, bpm in speeds:
                    if begin <= at < begins[m + 1]:
                        _speed(measure, bpm)
            first = True
            for i, voices in enumerate(layers):
                for v, lane in enumerate(voices):
                    items = [x for x in lane if begin <= x[0] < begins[m + 1]]
                    if v and not items:
                        continue
                    if not first:
                        ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = str(int(length * UNIT))
                    _write_bar(measure, begin, length, items, str(4 * i + v + 1), str(i + 1), spell, given)
                    first = False
        ET.SubElement(ET.SubElement(measure, "barline", location="right"), "bar-style").text = "light-heavy"
    document = Document(root)
    for p, part in enumerate(document.parts):
        for m, measure in enumerate(part.findall("measure")):
            for voice in {n.findtext("voice") for n in measure.findall("note")}:
                document._beam(p, m, voice)
            document._write_accidentals(p, m)
    return document.root


def _clef(name, notes, sings):
    middle = statistics.median(x[2] for x in notes) if notes else 72
    if sings and (MEN.search(name) or 52 <= middle < 60 and not re.search("bas|bar|男低|男中", name, re.I)):
        return TENOR
    return HIGH if middle >= 58 else LOW


def _signs(measure, first, fifths, sign, clefs):
    signs = ET.SubElement(measure, "attributes")
    if first:
        ET.SubElement(signs, "divisions").text = str(UNIT)
        ET.SubElement(ET.SubElement(signs, "key"), "fifths").text = str(fifths)
    time = ET.SubElement(signs, "time")
    ET.SubElement(time, "beats").text, ET.SubElement(time, "beat-type").text = map(str, sign)
    if first:
        if len(clefs) > 1:
            ET.SubElement(signs, "staves").text = str(len(clefs))
        for staff, (letter, line, octaves) in enumerate(clefs, 1):
            clef = ET.SubElement(signs, "clef", {"number": str(staff)} if len(clefs) > 1 else {})
            ET.SubElement(clef, "sign").text, ET.SubElement(clef, "line").text = letter, str(line)
            if octaves:
                ET.SubElement(clef, "clef-octave-change").text = str(octaves)


def _speed(measure, bpm):
    direction = ET.SubElement(measure, "direction", placement="above")
    mark = ET.SubElement(ET.SubElement(direction, "direction-type"), "metronome")
    ET.SubElement(mark, "beat-unit").text, ET.SubElement(mark, "per-minute").text = "quarter", str(round(bpm))
    ET.SubElement(direction, "sound", tempo=str(round(bpm, 2)))
