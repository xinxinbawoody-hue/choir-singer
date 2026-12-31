"""自动写钢琴伴奏。"""
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from choir_singer import accompany, chords
from choir_singer.blank import HIGH, KINDS, make
from choir_singer.document import Document, EditError, midi_of
from choir_singer.harmonize import arrange, forget
from choir_singer.marks import marks, place, set_rehearsal
from choir_singer.score import load_tree
from tests.test_harmonize import tune

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"

WANTED = (("2", (0, 0), 'pedal type="start"'), ("2", (0, 3), 'pedal type="stop"'), ("2", (0, 3), 'pedal type="start"'), ("2", (1, 2), 'pedal type="stop"'),
          ("1", (0, 1), 'wedge type="crescendo"'), ("1", (1, 1), 'wedge type="stop"'))


class AccompanyTest(unittest.TestCase):
    def write(self, document, *more):
        found = []
        document.change(lambda d: found.append(accompany.write(d, *more)) or [], document)
        return found[0]

    def hands(self, document, p, m):
        unit = document.divisions(p, m)
        return [[(Fraction(e.start, unit), Fraction(e.length, unit), [midi_of(n) for n in e.notes if n.find("pitch") is not None]) for e in document.events(document.measure(p, m), v)] for v in "15"]

    def test_every_style_fills_every_bar(self):
        for meter in ((4, 4), (3, 4), (2, 4), (6, 8), (5, 4)):
            for style in accompany.STYLES:
                document = tune(["C5", "E5", "G5", "E5", "D5", "B4", "C5"], parts=KINDS["女高、女低、男高、男低和钢琴"], bars=4, meter=meter)
                _, guessed = self.write(document, style)
                self.assertTrue(guessed)
                bars = 0
                for m in range(4):
                    for hand in self.hands(document, 4, m):
                        self.assertEqual(sum(x[1] for x in hand), document._long(4, m))
                        bars += any(x[2] for x in hand)
                    left = self.hands(document, 4, m)[1]
                    self.assertFalse(len(left) > 4 and all(x[1] == Fraction(1, 2) for x in left))
                self.assertGreater(bars, 2)
                document.score()

    def test_every_note_has_its_own_strength(self):
        """一句里先响上去再收下来，低音和最上面的音比中间的响；三连音写得对；不要的时候就不写。"""
        lines = ["C5", "D5", "E5", "G5", "A5", "G5", "E5", "D5", "C5", "D5", "E5", "D5", "C5", "R", "R", "R"]
        document = tune(lines * 2, parts=KINDS["女高、女低、男高、男低和钢琴"], bars=8)
        self.write(document, "sway")
        loud = {}
        for m in range(8):
            for n in document.measure(4, m).findall("note"):
                if n.find("pitch") is not None:
                    loud.setdefault(m, []).append(float(n.get("dynamics")) * .9)
        mean = [sum(x) / len(x) for _, x in sorted(loud.items())]
        self.assertGreater(mean[1], mean[0] + 5)
        self.assertGreater(mean[1], mean[3] + 5)
        self.assertGreater(mean[5], mean[4] + 5)
        three = [n for n in document.measure(4, 0).findall("note") if n.find("time-modification") is not None]
        self.assertEqual((len(three), sum(n.find("notations/tuplet[@type='start']") is not None for n in three), sum(n.find("notations/tuplet[@type='stop']") is not None for n in three)), (12, 4, 4))
        document = tune(lines, parts=KINDS["女高、女低、男高、男低和钢琴"], bars=4)
        self.write(document, "pop", True, False, False)
        self.assertFalse(any(n.get("dynamics") for m in range(4) for n in document.measure(4, m).findall("note")))

    def test_the_chords_on_the_score_are_followed(self):
        document = tune(["C5"] * 8, parts=KINDS["女高、女低、男高、男低和钢琴"], bars=2)
        document.change(lambda d: [chords.place(d, 0, "1", (m, 0), chords.parse(name)) for m, name in enumerate(("Am", "F/A"))] and [], document)
        _, guessed = self.write(document, "block")
        self.assertFalse(guessed)
        for m, tones in enumerate(({9, 0, 4}, {5, 9, 0})):
            right, left = self.hands(document, 4, m)
            self.assertEqual({x % 12 for *_, notes in right for x in notes}, tones)
            self.assertEqual(left[0][2][0] % 12, 9)

    def test_sections_are_played_differently(self):
        names = ["C5", "E5", "D5", "C5"]
        document = tune(names * 4 + ["G5", "A5", "G5", "F5"] * 4 + names * 4, parts=KINDS["女高、女低、男高、男低和钢琴"], bars=12)
        for m, text in ((0, "A"), (4, "B"), (8, "C")):
            document.change(lambda d: set_rehearsal(d, (m, Fraction(0)), text) and [], document)
        self.write(document, "varied")
        played = [[[(x[0], x[1], len(x[2])) for x in hand] for hand in self.hands(document, 4, m)] for m in range(12)]
        self.assertNotEqual(played[1], played[5])
        self.assertNotEqual(played[5], played[9])
        loud = [(x.start[0], x.text) for x in marks(document, 4) if x.kind in ("dynamics", "wedge")]
        self.assertEqual([m for m, text in loud if text not in ("crescendo", "diminuendo")], [0, 4, 8])
        self.assertEqual([text for _, text in loud if text in ("crescendo", "diminuendo")], ["crescendo", "diminuendo"])

    def test_empty_bars_before_the_tune_become_an_introduction(self):
        document = tune(["R"] * 16 + ["C5", "E5", "G5", "E5", "D5", "B4", "C5", "C5"], parts=KINDS["女高、女低、男高、男低和钢琴"], bars=6)
        self.write(document, "varied")
        left = [next(x[2] for x in self.hands(document, 4, m)[1] if x[2])[0] % 12 for m in range(4)]
        self.assertEqual(left, [0, 9, 5, 7])                 # C、Am、F、G
        self.assertEqual([x.text for x in marks(document, 0) if x.kind == "chord" and x.start[0] < 4], ["C", "Am", "F", "G"])
        document = tune(["R"] * 16 + ["C5"] * 8, parts=KINDS["女高、女低、男高、男低和钢琴"], bars=6)
        self.write(document, "ballad")       # 别的弹法照旧空着
        self.assertFalse(any(x[2] for hand in self.hands(document, 4, 0) for x in hand))

    def test_marks_stay_on_their_beats(self):
        document = tune(["C5"] * 8, parts=KINDS["女高、女低、男高、男低和钢琴"], bars=2)
        document.change(lambda d: [place(d, 4, staff, at, ET.fromstring(f"<direction><direction-type><{x}/></direction-type></direction>")) for staff, at, x in WANTED] and [], document)
        before = [(x.kind, x.staff, x.start, x.end) for x in marks(document, 4)]
        self.assertEqual(len(before), 3)
        self.write(document)
        self.assertEqual([(x.kind, x.staff, x.start, x.end) for x in marks(document, 4)], before)

    def test_bars_with_notes_are_kept(self):
        document = tune(["C5"] * 8, parts=KINDS["女高、女低、男高、男低和钢琴"], bars=2)
        name = document.measure(4, 0).find("note").get("id")
        document.change(lambda d: d.write_note(name, "D", "quarter") and [], document)
        before = self.hands(document, 4, 0)
        self.write(document)
        self.assertEqual(self.hands(document, 4, 0), before)
        self.assertTrue(any(x[2] for x in self.hands(document, 4, 1)[1]))
        with self.assertRaises(EditError):
            document.change(lambda d: accompany.write(d)[0], document)

    def test_a_piano_is_added_when_there_is_none(self):
        document = Document(load_tree(EXAMPLE))
        document.change(arrange, document, [0])
        self.write(document, "broken")
        self.assertEqual([document.title(p) for p in range(2)], ["Soprano", "Piano"])
        self.assertTrue(forget(document))
        self.assertRaises(EditError, accompany.write, Document(make([("女高", HIGH)], bars=2)))


if __name__ == "__main__":
    unittest.main()
