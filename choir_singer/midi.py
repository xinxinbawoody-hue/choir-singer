"""把谱子存成 MIDI，给 DAW 或者别的钢琴软件用。速度、拍号、踏板、歌词和每个音的力度都带上。"""
from dataclasses import replace

from .piano import performed, pressed, touch
from .score import DRUMS, level_at, velocity

TICKS = 480                                  # 一拍分成几格
AAHS = 52                                    # 通用 MIDI 里的人声“啊”
LIFT = TICKS // 16                           # 换踏板时抬起这么久再踩


def _number(value):
    """MIDI 里不定长的数：每个字节放 7 位。"""
    found = [value & 127]
    while value := value >> 7:
        found.insert(0, value & 127 | 128)
    return bytes(found)


def _track(events):
    """events 是 [(第几格, 同一格里的先后, 内容)]。"""
    data, now = b"", 0
    for at, _, message in sorted(events, key=lambda e: e[:2]):
        data += _number(max(0, at - now)) + message
        now = max(now, at)
    data += b"\0\xff\x2f\0"
    return b"MTrk" + len(data).to_bytes(4, "big") + data


def _meta(kind, data):
    return bytes([255, kind]) + _number(len(data)) + data


def _meter(length):
    """一小节 length 拍，写成拍号 (几, 几分音符)。"""
    for unit in (4, 8, 16, 32):
        if abs(length * unit / 4 - round(length * unit / 4)) < 1e-6:
            return round(length * unit / 4), unit
    return max(round(length), 1), 4


def _signs(score):
    """[(第几格, 拍号)]，只在变的地方写。弱起这样不满的小节按实际长度写，后面的小节线才对得上。"""
    found, last = [], None
    for at, length, nominal in score.meters:
        sign = nominal if nominal and abs(nominal[0] * 4 / nominal[1] - length) < 1e-6 else _meter(length)
        if sign != last and length > 0 and 0 < sign[0] < 256:
            found.append((round(at * TICKS), sign))
            last = sign
    return found


def _force(line, note):
    now = velocity(level_at(line.loudness, note.start), note.stressed)
    if note.push is None:
        return now
    return min(max(round(note.push + now - velocity(level_at(line.written, note.start), note.stressed)), 1), 127)


def _part(score, name, lines, channel):
    """一个声部一条轨。声部里有几条线的合在一起，齐唱的音只写一次。"""
    tick = lambda seconds: round(score.beat(seconds) * TICKS)
    events = [(0, 0, _meta(3, name.encode("utf-8"))), (0, 1, bytes([192 | channel, (lines[0].tool or 0) % DRUMS if lines[0].piano else AAHS]))]
    notes, words = {}, {}
    for line in lines:
        sung = [n for n in line.notes if n.lyric]
        unfinished = {id(a) for a, b in zip(sung, sung[1:]) if b.joined}        # 单词还没唱完的，后面写减号
        # 钢琴像真人那样弹时，快慢和轻重都写进去；踏板另外写，所以这里不延长
        for n, begin, until, force in [(n, a, b, touch(line, n, more)) for n, a, b, more in performed(line, held=False)] if line.piano else \
                [(n, n.start, n.end, _force(line, n)) for n in line.notes]:
            start = tick(begin)
            end, before = notes.get((n.midi, start), (0, 0))
            notes[n.midi, start] = max(end, tick(until), start + 1), max(before, force)
            if n.lyric:
                words.setdefault(start, n.lyric.partition("=")[0] + "-" * (id(n) in unfinished))
        for down, up in pressed(line):
            down, up = tick(down), tick(up)
            if up > down:
                events.append((min(down + LIFT, up - 1) if down else 0, 4, bytes([176 | channel, 64, 127])))
                events.append((up, 2, bytes([176 | channel, 64, 0])))
    events += [(at, 3, _meta(5, word.encode("utf-8"))) for at, word in words.items()]
    following = {}
    for (key, start), (end, force) in sorted(notes.items(), reverse=True):
        end = min(end, following.get(key, end))              # 同一个键再弹以前先松开
        following[key] = start
        events += [(start, 5, bytes([144 | channel, key, force])), (end, 2, bytes([128 | channel, key, 0]))]
    return _track(events)


def write(score, lines=None):
    """返回 MIDI 文件的内容。lines 是要写进去的线，不写就是全部。"""
    if score.straight:                       # 摇摆写成音的位置，不写成忽快忽慢的速度
        score = replace(score, tempos=score.straight)
    parts = {}
    for line in score.lines if lines is None else lines:
        parts.setdefault((line.key.split(" ")[0], line.named), []).append(line)
    first = [(round(at * TICKS), 1, _meta(81, min(round(6e7 / bpm), 0xffffff).to_bytes(3, "big"))) for at, bpm in score.tempos]
    first += [(at, 0, _meta(88, bytes([count, unit.bit_length() - 1, 24, 8]))) for at, (count, unit) in _signs(score)]
    tracks = [_track(first)]
    for i, group in enumerate(parts.values()):
        channel = 9 if group[0].tool == DRUMS else i % 15 + (i % 15 > 8)          # 第 10 个通道（9）留给打击乐
        tracks.append(_part(score, group[0].named or (group[0].name.rsplit(" ", 1)[0] if len(group) > 1 else group[0].name), group, channel))
    return b"MThd" + (6).to_bytes(4, "big") + b"".join(n.to_bytes(2, "big") for n in (1, len(tracks), TICKS)) + b"".join(tracks)
