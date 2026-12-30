"""比较两个版本的谱子。"""
import unittest

from choir_singer.compare import differences
from choir_singer.document import Document
from choir_singer.score import load_tree


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.old, self.new = (Document(load_tree("examples/evening-wind.musicxml")) for _ in range(2))
        self.first = [self.new.events(self.new.measure(p, 2), "1")[0].notes[0].get("id") for p in range(4)]

    def where(self):
        return [(m, p) for m, p, _ in differences(self.new, self.old)]

    def test_same(self):
        self.assertEqual(self.where(), [])

    def test_changes(self):
        self.new.change(self.new.move, [self.first[1]], 1)
        self.new.change(self.new.set_lyric, self.first[3], "Sun")
        self.assertEqual(self.where(), [(2, 1), (2, 3)])
        self.assertIn("Moon", differences(self.new, self.old)[1][2])

    def test_more_bars(self):
        self.new.change(self.new.add_measure, self.first[0])
        self.new.change(self.new.move, [self.new.events(self.new.measure(0, 5), "1")[0].notes[0].get("id")], 1)
        self.assertEqual(self.where(), [(3, None), (5, 0)])
        self.old, self.new = self.new, self.old
        self.assertEqual([p for _, p in self.where()], [None, 0])


if __name__ == "__main__":
    unittest.main()
