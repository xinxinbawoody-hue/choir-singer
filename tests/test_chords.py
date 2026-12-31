"""和弦记号：写法、写在谱子上、移调、复制，还有自动写。"""
import unittest
from fractions import Fraction
from pathlib import Path

from choir_singer import bars, chords, signatures
from choir_singer.document import Document, EditError
from choir_singer.harmony import KINDS, parse, text_of
from choir_singer.marks import marks, set_dynamic
from choir_singer.score import load_tree, read_tree

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


class ChordsTest(unittest.TestCase):
    def setUp(self):
        self.d = Document(load_tree(EXAMPLE))
        self.first = [n.get("id") for n in self.d.measure(0, 0).findall("note")]

    def chords(self, p=0):
        return [(m.start, m.text) for m in marks(self.d, p) if m.kind == "chord"]

    def test_every_way_of_writing_comes_back(self):
        for kind in KINDS:
            chord = parse(f"Eb{kind}/G")
            self.assertEqual(text_of(chord), f"E♭{kind.replace('#', '♯').replace('b', '♭')}/G")
            for item in chord.iter():        # 别的软件写的文件里没有这两样，也要认得出
                item.attrib.clear()
            self.assertEqual(text_of(chord), f"E♭{kind.replace('#', '♯').replace('b', '♭')}/G")
        self.assertEqual([text_of(parse(x)) for x in ("F#-7", "CM7", "bb", "n.c.", "G+", "A min7")], ["F♯m7", "Cmaj7", "B♭", "N.C.", "Gaug", "Am7"])
        import xml.etree.ElementTree as ET
        written = "<harmony><root><root-step>C</root-step></root><kind text='{}'>major</kind><degree><degree-value>{}</degree-value><degree-alter>0</degree-alter><degree-type>add</degree-type></degree></harmony>"
        self.assertEqual([text_of(ET.fromstring(written.format(*x))) for x in (("add4", 4), ("2", 2), ("", 9))], ["Cadd4", "C2", "Cadd9"])          # MuseScore 导出的
        for wrong in ("", "H7", "hello", "C/", "和弦"):
            self.assertIsNone(parse(wrong))

    def test_a_chord_is_written_changed_and_removed(self):
        d = self.d
        d.change(chords.set_chord, d, [self.first[2]], "Am7")
        self.assertEqual(self.chords(), [((0, Fraction(1)), "Am7")])
        d.change(chords.set_chord, d, [self.first[2]], "D/F#")
        self.assertEqual(self.chords(), [((0, Fraction(1)), "D/F♯")])
        mark = next(m for m in marks(d, 0) if m.kind == "chord")
        d.change(signatures.transpose, d, 2)
        self.assertEqual(self.chords(), [((0, Fraction(1)), "E/G♯")])
        mark = next(m for m in marks(d, 0) if m.kind == "chord")
        d.change(chords.set_chord, d, [], "", mark)
        self.assertEqual(self.chords(), [])
        with self.assertRaises(EditError):
            d.change(chords.set_chord, d, self.first, "what")

    def test_chords_stay_in_place_when_the_notes_change(self):
        d = self.d
        d.change(chords.set_chord, d, [self.first[2]], "Am7")
        d.change(set_dynamic, d, [self.first[2]], "ff")
        d.change(d.set_length, self.first[0], "half")
        self.assertEqual(self.chords(), [((0, Fraction(1)), "Am7")])
        self.assertIn((0, Fraction(1)), [m.start for m in marks(d, 0) if m.text == "ff"])

    def test_bars_take_their_chords_along(self):
        d = self.d
        d.change(chords.set_chord, d, [self.first[2]], "Am7")
        clip = bars.copy_bars(d, (0, 0, 0, 0))
        d.change(lambda: bars.names(d, bars.paste_bars(d, 0, 4, clip)))
        self.assertEqual(self.chords(), [((0, Fraction(1)), "Am7"), ((4, Fraction(1)), "Am7")])

    def test_the_chords_of_one_melody(self):
        """只有一条旋律：不写调外的、少见的和弦。"""
        d = Document(load_tree(EXAMPLE))
        d.change(chords.harmonize.arrange, d, [0])
        d.change(chords.write_all, d)
        found = [text for _, text in self.chords.__func__(type("", (), {"d": d}))]
        self.assertTrue(set(found) <= {"G", "Am", "Bm", "C", "D", "D7", "Em"}, found)
        self.assertEqual((found[0], found[-1]), ("G", "G"))

    def test_the_chords_of_the_example(self):
        d = self.d
        d.change(chords.write_all, d)
        self.assertEqual([text for _, text in self.chords()][:5], ["G", "C", "Em7", "D", "G"])
        self.assertEqual(read_tree(d.root).warnings, [])
        count = len(self.chords())
        d.change(chords.write_all, d)        # 再写一次不会重复
        self.assertEqual(len(self.chords()), count)
        d.change(chords.clear, d)
        self.assertEqual(self.chords(), [])
