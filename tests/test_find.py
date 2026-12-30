"""查找歌词、换歌词。"""
import unittest
from pathlib import Path

from choir_singer.document import Document, EditError
from choir_singer.find import find, replace
from choir_singer.score import load_tree

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


class FindTest(unittest.TestCase):
    def setUp(self):
        self.d = Document(load_tree(EXAMPLE))
        self.notes = [n.get("id") for n in self.d.parts[0].iter("note") if n.find("lyric") is not None]

    def test_words_are_found_across_notes_and_in_score_order(self):
        d = self.d
        for name, (word, joined) in zip(self.notes, [("Fu", True), ("ture", False), ("is", False), ("fu", True), ("ture,", False)]):
            d.set_lyric(name, word, joined)
        found = [names for (p, _, _), names in find(d, "future") if p == 0]
        self.assertEqual(found, [self.notes[:2], self.notes[3:5]])
        self.assertEqual([names for _, names in find(d, "URE is")], [self.notes[1:3]])
        self.assertEqual(find(d, " , "), [])
        self.assertEqual(find(d, "zzz"), [])
        places = [(m, p) for (p, m, _), _ in find(d, d.lyric(self.notes[8])[0])]
        self.assertEqual(places, sorted(places))

    def test_replacing_keeps_the_number_of_notes(self):
        d = self.d
        for name, (word, joined) in zip(self.notes, [("fu", True), ("ture", False), ("is", False)]):
            d.set_lyric(name, word, joined)
        places = [x for x in find(d, "future") if x[0][0] == 0]
        d.change(replace, d, places, "sum-mer")
        self.assertEqual([d.lyric(n) for n in self.notes[:3]], [("sum", True), ("mer", False), ("is", False)])
        with self.assertRaises(EditError):
            replace(d, [x for x in find(d, "summer")], "rain")


if __name__ == "__main__":
    unittest.main()
