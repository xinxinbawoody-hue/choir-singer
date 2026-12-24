"""导出的 MIDI：时间、拍号、踏板、歌词都对。"""
import unittest
from pathlib import Path

from choir_singer import midi
from choir_singer.score import read_score

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


def parse(data):
    """每条轨 [(第几格, 内容)]。"""
    count, at, tracks = int.from_bytes(data[10:12], "big"), 14, []
    for _ in range(count):
        assert data[at:at + 4] == b"MTrk"
        end = at + 8 + int.from_bytes(data[at + 4:at + 8], "big")
        at, now, found = at + 8, 0, []

        def number():
            nonlocal at
            value = 0
            while True:
                at += 1
                value = value << 7 | data[at - 1] & 127
                if data[at - 1] < 128:
                    return value
        while at < end:
            now += number()
            first = at
            if data[at] == 255:
                at += 2
                size = number()
                at += size
            else:
                at += 2 if data[at] >> 4 == 12 else 3
            found.append((now, data[first:at]))
        assert at == end and found[-1][1] == b"\xff\x2f\0"
        tracks.append(found)
    return tracks


class MidiTest(unittest.TestCase):
    def setUp(self):
        self.score = read_score(EXAMPLE)

    def test_every_note_is_there_at_the_right_time(self):
        first, *tracks = parse(midi.write(self.score))
        self.assertEqual(len(tracks), 5)
        self.assertEqual([m for _, m in first if m[1] == 0x58], [b"\xff\x58\x04\x04\x02\x18\x08"])
        for line, track in zip(self.score.lines, tracks):
            starts = sorted((at, m[1]) for at, m in track if m[0] >> 4 == 9)
            self.assertEqual(starts, sorted({(round(self.score.beat(n.start) * midi.TICKS), n.midi) for n in line.notes}))      # 左右手同时弹同一个键，只写一次
            down = {}
            for at, m in track:              # 每个音都松开，松开以前不会再弹
                if m[0] >> 4 == 9:
                    self.assertFalse(down.get(m[1]))
                    down[m[1]] = True
                elif m[0] >> 4 == 8:
                    down[m[1]] = False
            self.assertFalse(any(down.values()))

    def test_only_the_piano_with_its_pedal(self):
        piano = [line for line in self.score.lines if line.piano]
        piano[0].pedalled = True
        _, track = parse(midi.write(self.score, piano))
        feet = [m[2] for _, m in track if m[0] >> 4 == 11]
        self.assertEqual(feet, [127, 0] * (len(feet) // 2))
        piano[0].pedalled = False
        _, track = parse(midi.write(self.score, piano))
        self.assertFalse([m for _, m in track if m[0] >> 4 == 11])

    def test_words(self):
        _, soprano, *_ = parse(midi.write(self.score))
        words = [m[3:].decode("utf-8") for _, m in soprano if m[:2] == b"\xff\x05"]
        self.assertEqual(words[:3], [n.lyric for n in self.score.lines[0].notes if n.lyric][:3])

    def test_a_short_first_bar(self):
        self.score.meters = [(0, 1, (3, 4)), (1, 3, (3, 4)), (4, 1.5, (3, 4))]
        self.assertEqual(midi._signs(self.score), [(0, (1, 4)), (480, (3, 4)), (1920, (3, 8))])


if __name__ == "__main__":
    unittest.main()
