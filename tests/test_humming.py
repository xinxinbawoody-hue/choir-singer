"""给一段旋律写上 ooh、ah、mm。"""
import unittest

from choir_singer import humming
from choir_singer.document import Document
from choir_singer.score import load_tree


class HummingTest(unittest.TestCase):
    def setUp(self):
        self.doc = Document(load_tree("examples/evening-wind.musicxml"))
        self.events = [e for m in range(4) for e in self.doc.events(self.doc.measure(1, m), "1")]
        self.names = [e.notes[0].get("id") for e in self.events]

    def words(self):
        return [self.doc.lyric(n)[0].rstrip("_") if not e.rest else "-" for n, e in zip(self.names, self.events)]

    def fill(self, *how):
        self.doc.change(humming.fill, self.doc, self.names, *how)
        return self.words()

    def test_every_note(self):
        self.assertEqual({w for w in self.fill("mm", humming.EACH) if w != "-"}, {"mm"})

    def test_held(self):
        found, pitches = self.fill("ooh"), [n.midi for n in self.doc.score().lines[1].notes]
        self.assertEqual(found[0], "ooh")
        begins = [i for i, w in enumerate(found) if w == "ooh"]
        self.assertTrue(len(begins) < len(found))
        for i in begins[1:]:                 # 只在休止符后面，或者一样高的音重新起头
            self.assertTrue(found[i - 1] == "-" or pitches[i - found[:i].count("-")] == pitches[i - 1 - found[:i].count("-")])
        self.assertTrue(self.doc.extended(self.names[0]) or found[1] != "")

    def test_every_bar(self):
        found = self.fill("ah", humming.BARS)
        first = {self.doc.place[n][1]: n for n, w in reversed(list(zip(self.names, found))) if w != "-"}
        self.assertEqual({self.doc.lyric(n)[0].rstrip("_") for n in first.values()}, {"ah"})


if __name__ == "__main__":
    unittest.main()
