"""只看几个声部。"""
import copy
import unittest
import xml.etree.ElementTree as ET
from types import SimpleNamespace

from choir_singer import showing
from choir_singer.document import Document
from choir_singer.engraving import _end_lines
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

    def test_empty_staves(self):
        """SA、TB 另外写在一行的谱子，空着的谱表自己收起来；普通的四部谱不收，除非用户选了。"""
        app = lambda names, choice=0: SimpleNamespace(work=SimpleNamespace(hide_choice=choice), document=SimpleNamespace(parts=names, title=lambda p: names[p]))
        apart, plain = ["Soprano", "Alto", "Tenor", "Bass", "SA", "TB"], ["Soprano", "Alto", "Tenor", "Bass", "Piano"]
        self.assertEqual([showing.condensed(app(x, k)) for x in (apart, plain) for k in (0, 1, 2)], [True, False, True, False, False, True])

    def test_lyric_lines_end_at_a_rest(self):
        note = lambda more: f"<note>{more}</note>"
        word = "<pitch/><lyric number='1'><text>day</text><extend/></lyric>"
        part = ET.fromstring("<part><measure>" + note(word) + note("<pitch/>") + note("<rest/>") + note("<pitch/>") + note(word) + note("<rest/>") + "</measure></part>")
        _end_lines(part)
        self.assertEqual([[x.get("type") for x in n.iter("extend")] for n in part.iter("note")], [[None], ["stop"], [], [], [], []])


if __name__ == "__main__":
    unittest.main()
