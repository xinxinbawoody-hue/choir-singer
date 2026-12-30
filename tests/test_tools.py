"""换谱号、等音、再写一遍、音程、插入小节、连音和小节线。"""
import re
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from choir_singer import clefs, measures
from choir_singer.blank import HIGH, LOW, TENOR, make
from choir_singer.document import Document, EditError, midi_of, pitch_of
from choir_singer.score import load_tree, read_tree

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


class ToolsTest(unittest.TestCase):
    def setUp(self):
        self.d = Document(load_tree(EXAMPLE))
        self.first = [n.get("id") for n in self.d.measure(0, 0).findall("note")]

    def sound(self, p=0):
        return [(n.start, n.end, n.midi) for n in read_tree(self.d.root).lines[p].notes]

    def pitches(self, names):
        return [pitch_of(self.d.notes[n]) for n in names]

    def test_a_clef_lasts_until_the_next_one(self):
        d, before = self.d, self.sound()
        d.change(clefs.set_clef, d, 0, "1", 2, LOW)
        d.change(clefs.set_clef, d, 0, "1", 5, HIGH)
        self.assertEqual([clefs.clef_at(d, 0, "1", m) for m in (1, 2, 4, 5, 6)], [HIGH, LOW, LOW, HIGH, HIGH])
        self.assertEqual([d.clef(0, m, "1") for m in (1, 2, 5)], [30, 18, 30])
        self.assertEqual(self.sound(), before)
        d.change(clefs.set_clef, d, 0, "1", 2, HIGH)         # 换回来，后面那个就多余了
        self.assertEqual(len(clefs.written(d, 0, "1")), 1)
        d.change(clefs.set_clef, d, 0, "1", 0, TENOR)
        self.assertEqual([x[2] for x in clefs.written(d, 0, "1")], [TENOR])
        with self.assertRaises(EditError):
            d.change(clefs.set_clef, d, 0, "1", 3, TENOR)

    def test_the_clef_of_one_piano_staff(self):
        d, p = self.d, len(self.d.parts) - 1
        d.change(clefs.set_clef, d, p, "2", 1, HIGH)
        self.assertEqual([clefs.clef_at(d, p, s, 1) for s in "12"], [HIGH, HIGH])
        self.assertEqual([clefs.clef_at(d, p, s, 0) for s in "12"], [HIGH, LOW])

    def test_respelling_keeps_the_sound_and_comes_back(self):
        d, name = self.d, self.first[0]
        d.change(d.move, [name], 1)
        before, midi = pitch_of(d.notes[name]), midi_of(d.notes[name])
        seen = []
        for _ in range(3):
            d.change(d.respell, [name])
            seen.append(pitch_of(d.notes[name]))
            self.assertEqual(midi_of(d.notes[name]), midi)
        self.assertIn(before, seen)
        self.assertGreater(len(set(seen)), 1)

    def test_an_interval_keeps_its_name(self):
        d = Document(make((("A", HIGH),), bars=2))
        name = d.measure(0, 0).find("note").get("id")
        name = d.change(d.write_note, name, "C", "quarter")[0]
        d.change(lambda: d.move([name], interval=(2, 4)))
        self.assertEqual(pitch_of(d.notes[name])[:2], ("E", 0))
        d.change(lambda: d.move([name], interval=(2, 4)))
        self.assertEqual(pitch_of(d.notes[name])[:2], ("G", 1))
        d.change(lambda: d.move([name], interval=(-5, -8)))
        self.assertEqual(pitch_of(d.notes[name])[:2], ("B", 1))

    def test_a_phrase_is_written_again_right_after(self):
        d = self.d
        pitches, length = self.pitches(self.first), sum(int(d.notes[n].findtext("duration")) for n in self.first)
        made = d.change(d.repeat, self.first)
        self.assertEqual(self.pitches(made), pitches)
        self.assertEqual({d.place[n][1] for n in made}, {1})
        self.assertEqual(sum(int(d.notes[n].findtext("duration")) for n in made), length)
        made = d.change(d.repeat, self.first[:2])            # 从小节中间接着写
        self.assertEqual({d.place[n][1] for n in made}, {0})
        self.assertEqual(self.pitches(made), pitches[:2])

    def test_repeating_at_the_end_adds_a_bar(self):
        d, many = self.d, len(self.d.parts[0].findall("measure"))
        last = [n.get("id") for n in d.measure(0, many - 1).findall("note")]
        made = d.change(d.repeat, last)
        self.assertEqual(len(d.parts[0].findall("measure")), many + 1)
        self.assertTrue(made)

    def test_bars_go_before_after_and_at_the_start(self):
        d, many = self.d, len(self.d.parts[0].findall("measure"))
        total = read_tree(d.root).end
        d.change(measures.set_line, d, self.first, "light-light")
        second = d.measure(0, 1).find("note").get("id")
        d.change(measures.insert, d, second, 2, True)
        self.assertEqual(d.place[second][1], 3)
        self.assertEqual([measures.line_at(d, m) for m in range(4)], ["light-light", "regular", "regular", "regular"])
        d.change(measures.insert, d, second, 1)
        d.change(measures.insert, d, self.first[0], 2, True)
        self.assertEqual(d.place[self.first[0]][1], 2)
        self.assertEqual([len(part.findall("measure")) for part in d.parts], [many + 5] * len(d.parts))
        self.assertEqual([x.get("number") for x in d.parts[0].findall("measure")], [str(k + 1) for k in range(many + 5)])
        self.assertEqual((clefs.clef_at(d, 0, "1", 0), d.meter(0, 0)), (HIGH, (4, 4)))
        score = read_tree(d.root)
        self.assertEqual(score.warnings, [])
        self.assertAlmostEqual(score.lines[0].notes[0].start, 2 * total / many, delta=1)

    def test_barlines_come_and_go(self):
        d = self.d
        for style in ("dashed", "none", "light-heavy"):
            d.change(measures.set_line, d, self.first, style)
            self.assertEqual({p.find("measure/barline/bar-style").text for p in d.parts}, {style})
        d.change(measures.set_line, d, self.first, "regular")
        self.assertIsNone(d.measure(0, 0).find("barline"))

    def test_tuplets(self):
        for value, dots, count, kind, normal in (("quarter", 0, 3, "eighth", 2), ("quarter", 0, 5, "16th", 4), ("half", 0, 6, "eighth", 4), ("quarter", 0, 7, "16th", 4),
                                                 ("quarter", 1, 2, "eighth", 3), ("quarter", 1, 4, "eighth", 3), ("half", 1, 5, "eighth", 6)):
            d = Document(make((("A", HIGH),), bars=2))
            name = d.measure(0, 0).find("note").get("id")
            name = d.change(d.write_note, name, "C", value, dots)[0]
            d.change(d.triplet, name, count)
            group = [n for n in d.measure(0, 0).findall("note") if n.find("time-modification") is not None]
            self.assertEqual((len(group), {n.findtext("type") for n in group}, group[0].findtext("time-modification/normal-notes")), (count, {kind}, str(normal)))
            self.assertEqual(d._long(0, 0), Fraction(4))
            d.change(d.triplet, name, count)                 # 再点一次就合回去
            self.assertEqual((d.notes[name].findtext("type"), len(d.notes[name].findall("dot"))), (value, dots))
        with self.assertRaises(EditError):
            d.change(d.triplet, name, 3)

    def test_a_clef_is_drawn_at_the_bar_line_next_to_a_tuplet(self):
        """Verovio 只看一个声部的一拍分成几格，不改的话，谱号会画到前一小节的中间去。"""
        import verovio
        from choir_singer.engraving import tidy
        d = self.d
        d.change(clefs.set_clef, d, 0, "1", 1, LOW)
        d.change(d.triplet, self.first[2], 5)
        toolkit = verovio.toolkit()
        toolkit.loadData(ET.tostring(tidy(d.xml.tree()), encoding="unicode"))
        bar = toolkit.getMEI().split("<measure")[1].split("</layer>")[0]
        self.assertEqual(re.findall(r"<(note|rest|clef)\b", bar)[-1], "clef")
