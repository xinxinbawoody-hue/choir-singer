"""自动配和声。"""
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from choir_singer import harmonize
from choir_singer.blank import HIGH, KINDS, make
from choir_singer.document import Document, EditError, midi_of
from choir_singer.marks import marks, place

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


def tune(names, value="quarter", parts=(("女高", HIGH),), **more):
    """一段旋律：C5 D5 …，R 是休止。"""
    document = Document(make(parts, **more))
    first = document.parts[0].find("measure/note").get("id")
    document.change(lambda d: _write(d, names, value, first), document)
    return document


def _write(document, names, value, name):
    for word in names:
        if word == "R":
            name = document.set_length(name, value)[0]
        else:
            name = document.write_note(name, word[0], value)[0]
            here = midi_of(document.notes[name])
            want = 12 * (int(word[-1]) + 1) + {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[word[0]]
            document.move([name], octaves=round((want - here) / 12))
        name = document.around(name, 1) or name
    return []


def lines(document):
    return [harmonize.melody(document, p)[0] for p in range(4)]


def chords(document):
    return [m.text for m in marks(document, 0) if m.kind == "chord"]


class HarmonizeTest(unittest.TestCase):
    def check(self, document):
        """音域对，不交叉，声部之间没有平行五度、八度。"""
        parts = lines(document)
        for line, (low, high) in zip(parts[1:], harmonize.RANGES[1:]):
            self.assertTrue(all(low <= x.midi <= high for x in line))
        self.assertEqual(len({tuple((x.at, x.end) for x in line) for line in parts}), 1)
        for now in zip(*parts):
            self.assertEqual([x.midi for x in now], sorted((x.midi for x in now), reverse=True))
        for before, after in zip(zip(*parts), list(zip(*parts))[1:]):
            for i in range(4):
                for j in range(i + 1, 4):
                    a, b, c, d = before[i].midi, before[j].midi, after[i].midi, after[j].midi
                    self.assertFalse(a != c and b != d and (a - b) % 12 == (c - d) % 12 and (a - b) % 12 in (0, 7), (before[i].at, i, j))

    def test_a_melody_with_words(self):
        document = Document(ET.parse(EXAMPLE).getroot())
        document.change(lambda d: harmonize.arrange(d, [0]), document)
        document.change(lambda d: harmonize.write(d, 0), document)
        self.assertEqual([document.title(p) for p in range(4)], ["Soprano", "Alto", "Tenor", "Bass"])
        self.check(document)
        words = [[x.text for x in part.iter("text")] for part in document.parts]
        self.assertEqual(words[1:], [words[0]] * 3)
        self.assertEqual(chords(document)[-1], "G")
        self.assertEqual(len(document.score().lines), 4)
        document.go_to(0)
        self.assertTrue(document.parts)

    def test_a_note_from_outside_the_key(self):
        """旋律里有 ♯F：用 D7，后面走到 G；没有升降号的旋律用不上这种和弦。"""
        document = tune("C5 E5 G4 E5 F4 F4 A4 F4 G4 B4 D5 G4 C5 C5 C5 C5".split(), bars=4)
        self.assertFalse({"D7", "E7", "A7", "C7", "B7"} & set(self.harmonized(document)))
        document = tune("C5 E5 G4 E5 F4 F4 A4 F4 G4 B4 D5 G4 C5 C5 C5 C5".split(), bars=4)
        names = [n.get("id") for n in document.parts[0].iter("note") if n.findtext("pitch/step") == "F"]
        document.change(lambda d: d.move(names, semitones=1), document)
        found = self.harmonized(document)
        self.assertEqual(found[found.index("D7") + 1][0], "G")
        self.check(document)

    def harmonized(self, document):
        document.change(lambda d: harmonize.write(d, 0), document)
        return chords(document)

    def test_the_end_is_home(self):
        document = tune("C5 D5 E5 F5 G5 A5 B5 C6".split(), bars=2)
        document.change(lambda d: harmonize.write(d, 0), document)
        self.assertEqual((chords(document)[0], chords(document)[-1]), ("C", "C"))
        self.check(document)
        minor = tune("A4 B4 C5 E5 D5 C5 B4 A4".split(), bars=2)
        minor.change(lambda d: harmonize.write(d, 0), minor)
        self.assertEqual(chords(minor)[-1], "Am")

    def test_chords_on_the_score_are_followed(self):
        document = tune("E5 E5 E5 E5 F5 F5 F5 F5".split(), bars=2)
        for m, name in enumerate(("Am7", "Dm/F")):
            document.change(lambda d: harmonize.place(d, 0, "1", (m, 0), harmonize.parse(name)) is None or [], document)
        document.change(lambda d: harmonize.write(d, 0), document)
        self.assertEqual(chords(document), ["Am7", "Dm/F"])
        _, alto, tenor, bass = lines(document)
        self.assertEqual({(a.midi % 12 in (9, 0, 4, 7), b.midi % 12) for a, b in zip(alto[:4], bass[:4])}, {(True, 9)})
        self.assertEqual({x.midi % 12 for x in bass[4:]}, {5})

    def test_empty_parts_are_filled_and_others_kept(self):
        document = tune("G4 A4 B4 C5".split(), parts=KINDS["女高、女低、男高、男低和钢琴"], bars=1)
        document.change(lambda d: harmonize.write(d, 0, chords=False), document)
        self.assertEqual([document.title(p) for p in range(len(document.parts))], ["女高", "女低", "男高", "男低", "钢琴"])
        self.check(document)
        self.assertEqual(chords(document), [])
        old = [midi_of(n) for n in document.parts[1].iter("note") if n.find("pitch") is not None]
        document.change(lambda d: harmonize.write(d, 0), document)                 # 都写了东西：另外加三个
        self.assertEqual([document.title(p) for p in range(4)], ["女高", "女低 2", "男高 2", "男低 2"])
        self.assertEqual([midi_of(n) for n in document.parts[4].iter("note") if n.find("pitch") is not None], old)

    def test_the_marks_of_the_other_parts_stay_on_their_beats(self):
        document = tune(["C5"] * 8, parts=KINDS["女高、女低、男高、男低和钢琴"], bars=2)
        written = [((0, 0), 'wedge type="crescendo"'), ((0, 3), 'wedge type="stop"'), ((1, 2), "dynamics")]
        for at, x in written:
            item = ET.fromstring(f"<direction><direction-type><{x}/></direction-type></direction>")
            if x == "dynamics":
                ET.SubElement(item.find("direction-type/dynamics"), "p")
            document.change(lambda d: place(d, 1, "1", at, item) and [], document)
        before = [(x.text, x.start, x.end) for x in marks(document, 1)]
        document.change(lambda d: harmonize.write(d, 0) and [], document)
        self.assertEqual([(x.text, x.start, x.end) for x in marks(document, 1)], before)
        self.assertEqual(len(before), 2)

    def test_long_notes(self):
        document = tune("C5 D5 E5 C5 G5 F5 E5 D5 C5 R R R".split(), bars=3)
        document.change(lambda d: harmonize.write(d, 0, held=True), document)
        for line in lines(document)[1:]:
            self.assertTrue(all(x.end - x.at >= 1 for x in line))
        self.assertEqual({x.text for x in document.parts[1].iter("text")}, {"呜"})
        document.score()

    def test_rests_in_triplets(self):
        """三连音里有休止符：别的声部也照着写成三连音。"""
        document = tune(["C5", "D5", "E5", "C5"])
        first = document.parts[0].find("measure/note").get("id")
        document.change(lambda d: d.triplet(first, 3), document)      # 后面两格是休止符
        document.change(lambda d: harmonize.write(d, 0), document)
        for p in range(4):
            events = document.events(document.measure(p, 0), "1")
            self.assertEqual([(e.rest, bool(e.tuplet)) for e in events], [(False, True), (True, True), (True, True)] + [(False, False)] * 3)
            self.assertEqual(sum(e.length for e in events), 4 * document.divisions(p, 0))

    def test_the_melody_in_any_voice(self):
        for lead, names in enumerate(("C5 D5 E5 F5 G5 E5 D5 C5", "G4 A4 G4 F4 E4 F4 D4 C4", "E4 F4 E4 D4 C4 D4 E4 C4", "C3 D3 E3 F3 G3 G3 F3 C3")):
            document = tune(["C4"], parts=KINDS["女高、女低、男高、男低和钢琴"], bars=2)
            first = document.parts[0].find("measure/note").get("id")
            document.change(lambda d: d.set_length(first, "quarter") and [], document)
            document.change(lambda d: d.delete([first]), document)
            name = document.parts[lead].find("measure/note").get("id")
            document.change(lambda d: _write(d, names.split(), "quarter", name), document)
            before = [x.midi for x in harmonize.melody(document, lead)[0]]
            document.change(lambda d: harmonize.write(d, lead), document)
            self.assertEqual([document.title(p) for p in range(len(document.parts))], ["女高", "女低", "男高", "男低", "钢琴"])
            self.assertEqual([x.midi for x in lines(document)[lead]], before)
            self.assertEqual({len(x) for x in lines(document)}, {8})
            for now in zip(*lines(document)):
                self.assertEqual([x.midi for x in now], sorted((x.midi for x in now), reverse=True))

    def test_guesses_where_nothing_is_written(self):
        """只在开头写了几个和弦：后面隔得远的地方要猜，不能一个和弦拖到底。"""
        document = tune("C5 E5 G5 E5".split() + "D5 G5 B4 D5".split() * 6 + "C5 C5 C5 C5".split(), bars=8)
        document.change(lambda d: harmonize.place(d, 0, "1", (0, 0), harmonize.parse("C")) is None or [], document)
        document.change(lambda d: harmonize.write(d, 0), document)
        self.assertEqual(chords(document)[0], "C")
        self.assertIn("G", " ".join(chords(document)[1:]))
        self.assertEqual({x.midi % 12 for x in lines(document)[3][4:16]}, {0})          # 前四小节照着写的
        document.change(lambda d: harmonize.write(d, 0, again=True) and [], document)
        self.assertNotEqual(chords(document)[1], "C")

    def test_nothing_to_do(self):
        document = Document(make([("女高", HIGH)], bars=2))
        self.assertEqual(harmonize.singers(document), [])
        self.assertRaises(EditError, harmonize.write, document, 0)


if __name__ == "__main__":
    unittest.main()
