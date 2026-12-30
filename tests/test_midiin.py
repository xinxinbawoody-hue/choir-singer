"""把 MIDI 变成谱子：自己导出的要能原样读回来，弹得不准的要对齐。"""
import random
import tempfile
import unittest
from pathlib import Path

from choir_singer import midi, midiin
from choir_singer.midi import TICKS, _meta, _track
from choir_singer.score import ScoreError, load_tree, read_tree

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


def file(*tracks):
    return b"MThd" + (6).to_bytes(4, "big") + b"".join(n.to_bytes(2, "big") for n in (1, len(tracks), TICKS)) + b"".join(tracks)


def tune(notes, program=52, more=()):
    """notes 是 [(第几拍, 几拍, 音高)]。"""
    events = [(0, 0, bytes([192, program])), *more]
    for at, long, key in notes:
        events += [(round(at * TICKS), 5, bytes([144, key, 80])), (round((at + long) * TICKS), 2, bytes([128, key, 0]))]
    return _track(events)


def written(root, p=0):
    return [(n.findtext("pitch/step"), n.findtext("type"), len(n.findall("dot")), n.find("time-modification") is not None)
            for n in root.findall("part")[p].iter("note")]


class MidiInTest(unittest.TestCase):
    def test_our_own_file_comes_back(self):
        a = read_tree(load_tree(EXAMPLE))
        b = read_tree(midiin.convert(midi.write(a), "Evening Wind"))
        self.assertEqual([(x.name, x.piano) for x in b.lines], [(x.name, x.piano) for x in a.lines])
        self.assertEqual(len(b.bars), len(a.bars))
        what = lambda score, line: sorted((round(score.beat(n.start), 2), round(score.beat(n.end), 2), n.midi, n.lyric, n.joined) for n in line.notes)
        for x, y in zip(a.lines[:4], b.lines):
            self.assertEqual(what(b, y), what(a, x))

    def test_uneven_playing_is_put_on_the_beat(self):
        random.seed(3)
        notes = [(k / 2 + random.uniform(0, .04), .4 + random.uniform(-.05, .05), 60 + k % 5) for k in range(16)]
        self.assertEqual({x[1:] for x in written(midiin.convert(file(tune(notes))))}, {("eighth", 0, False)})

    def test_lengths_ties_and_triplets(self):
        root = midiin.convert(file(tune([(0, 1.5, 60), (1.5, .5, 62), (2, 1 / 3, 64), (7 / 3, 1 / 3, 65), (8 / 3, 1 / 3, 67), (3, 2, 69)])))
        self.assertEqual(written(root)[:8], [("C", "quarter", 1, False), ("D", "eighth", 0, False), ("E", "eighth", 0, True), ("F", "eighth", 0, True),
                                             ("G", "eighth", 0, True), ("A", "quarter", 0, False), ("A", "quarter", 0, False), (None, "quarter", 0, False)])
        self.assertEqual([x.get("type") for x in root.iter("tie")], ["start", "stop"])
        self.assertEqual([x.get("type") for x in root.iter("tuplet")], ["start", "stop"])

    def test_piano_gets_two_staves_and_two_voices(self):
        root = midiin.convert(file(tune([(0, 4, 72), *((k, 1, 64 + k) for k in range(4)), (0, 4, 40), (0, 4, 47)], 0)))
        self.assertEqual(root.findtext(".//staves"), "2")
        self.assertEqual({(n.findtext("staff"), n.findtext("voice")) for n in root.iter("note")}, {("1", "1"), ("1", "2"), ("2", "5")})
        self.assertTrue(read_tree(root).lines[0].piano)

    def test_key_meter_and_split_words(self):
        words = [(k * TICKS, 3, _meta(5, w)) for k, w in enumerate((b"fu", b"ture ", b"is ", b"here "))]
        signs = [(0, 0, _meta(88, bytes([3, 2, 24, 8]))), (0, 0, _meta(89, bytes([0, 0])))]
        root = midiin.convert(file(tune([(k, 1, x) for k, x in enumerate((62, 66, 69, 73, 74, 66))], 52, words + signs)))
        self.assertEqual([root.findtext(".//fifths"), root.findtext(".//beats"), len(root.findall("part/measure"))], ["2", "3", 2])
        self.assertEqual([(n.lyric, n.joined) for n in read_tree(root).lines[0].notes[:3]], [("fu", False), ("ture", True), ("is", False)])

    def test_a_broken_file_is_explained(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.mid"
            for data in (b"", b"hello", file(), file(_track([]))):
                path.write_bytes(data)
                with self.assertRaises(ScoreError):
                    load_tree(path)
            path.write_bytes(midi.write(read_tree(load_tree(EXAMPLE)))[:900])            # 只下载了一半
            read_tree(load_tree(path))


if __name__ == "__main__":
    unittest.main()
