"""只看几个声部。"""
import copy
import unittest

from choir_singer import showing
from choir_singer.document import Document
from choir_singer.score import load_tree


class ShowingTest(unittest.TestCase):
    def setUp(self):
        self.root = load_tree("examples/evening-wind.musicxml")
        if hasattr(self.root, "getroot"):
            self.root = self.root.getroot()
        self.names = [p.get("id") for p in self.root.findall("part")]

    def test_what_is_for_everybody_stays(self):
        before = Document(copy.deepcopy(self.root)).score()
        showing.keep(self.root, set(self.names[:2]))
        self.assertEqual([p.get("id") for p in self.root.findall("part")], self.names[2:])
        self.assertEqual([p.get("id") for p in self.root.iter("score-part")], self.names[2:])
        after = Document(self.root).score()
        self.assertEqual(after.end, before.end)              # 速度和反复都还在

    def test_never_everything(self):
        showing.keep(self.root, set(self.names))
        showing.keep(self.root, {"nobody"})
        self.assertEqual(len(self.root.findall("part")), len(self.names))


if __name__ == "__main__":
    unittest.main()
