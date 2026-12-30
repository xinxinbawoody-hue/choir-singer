"""加声部、删声部、换先后。"""
import re
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from choir_singer import blank, engraving, marks, parts, pickup
from choir_singer.blank import HIGH
from choir_singer.document import Document, EditError, _short
from choir_singer.score import load_tree, read_tree, tempo_of

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


def plain(document):
    return re.sub(r"\s+", " ", document.text())


def tempos(document):
    return [(p, tempo_of(x)) for p, part in enumerate(document.parts) for x in part.iter("direction") if tempo_of(x)]


class PartsTest(unittest.TestCase):
    def setUp(self):
        self.d = Document(load_tree(EXAMPLE))
        self.names = [self.d.title(p) for p in range(len(self.d.parts))]

    def titles(self):
        return [self.d.title(p) for p in range(len(self.d.parts))]

    def test_every_change_can_be_undone_and_redone(self):
        d, first = self.d, plain(self.d)
        many = len(self.names)
        for wanted in (list(reversed(range(many))), list(range(1, many)), [*range(many), ("New", HIGH)], [("Piano", None), 0]):
            before = d.version
            d.change(parts.arrange, d, wanted)
            after, version = plain(d), d.version
            self.assertEqual(self.titles(), [self.names[x] if isinstance(x, int) else x[0] for x in wanted])
            self.assertEqual(read_tree(d.root).warnings, [])
            d.go_to(before)
            self.assertEqual(plain(d), first)
            d.go_to(version)
            self.assertEqual(plain(d), after)
            d.go_to(before)

    def test_the_tempo_stays_when_the_first_part_goes_or_moves(self):
        d, before = self.d, tempos(self.d)
        self.assertTrue(before)
        many = len(self.names)
        for wanted in (list(range(1, many)), [*range(1, many), 0]):
            version = d.version
            d.change(parts.arrange, d, wanted)
            self.assertEqual(set(tempos(d)), set(before))
            d.go_to(version)

    def test_a_new_part_can_be_written_on(self):
        d = self.d
        d.change(parts.arrange, d, [*range(len(self.names)), ("Alto 2", HIGH)])
        p = len(d.parts) - 1
        self.assertEqual([len(part.findall("measure")) for part in d.parts], [len(d.parts[0].findall("measure"))] * len(d.parts))
        d.change(d.write_at, p, 1, "1", Fraction(0), 34, "quarter")
        self.assertIn("Alto 2", [line.name for line in read_tree(d.root).lines])

    def test_a_pickup_is_kept_in_the_new_part(self):
        d = Document(blank.make((("A", HIGH), ("B", HIGH)), start=Fraction(1)))
        d.change(parts.arrange, d, [0, 1, (blank.PIANO, None)])
        self.assertEqual(pickup.lengths(d), (Fraction(1), Fraction(3)))
        self.assertEqual({d._long(p, 0) for p in range(3)}, {Fraction(1)})
        self.assertEqual(d.staves(2), 2)

    def test_brackets_follow_their_parts(self):
        d = Document(blank.make((("A", HIGH), ("B", HIGH), ("C", HIGH), ("P", None))))
        shape = lambda: "".join({"start": "[", "stop": "]"}.get(x.get("type")) or x.findtext("part-name") for x in d.root.find("part-list"))
        self.assertEqual(shape(), "[ABC]P")
        for wanted, result in (([1, 0, 2, 3], "[BAC]P"), ([0, 1, 3, 2], "[AB]PC"), ([0, 3], "AP"), ([0, 1, 2, ("D", HIGH), 3], "[ABCD]P")):
            version = d.version
            d.change(parts.arrange, d, wanted)
            self.assertEqual(shape(), result)
            d.go_to(version)

    def test_one_part_must_stay(self):
        with self.assertRaises(EditError):
            self.d.change(parts.arrange, self.d, [])
        self.assertEqual(self.titles(), self.names)

    def test_rehearsal_marks_are_not_doubled(self):
        d = self.d
        marks.set_tempo(d, (2, Fraction(0)), 70)
        d._index()
        d.change(parts.arrange, d, [2, 0, 1])
        self.assertEqual([p for p, _ in tempos(d)], [0] * len(tempos(d)))
