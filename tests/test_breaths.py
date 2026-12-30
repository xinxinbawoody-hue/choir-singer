"""长句子自动写换气记号。"""
import unittest

from choir_singer import breaths
from choir_singer.document import Document
from choir_singer.score import load_tree


class BreathsTest(unittest.TestCase):
    def setUp(self):
        self.doc = Document(load_tree("examples/evening-wind.musicxml"))
        self.rests = [e.notes[0].get("id") for m in range(8) for e in self.doc.events(self.doc.measure(0, m), "1") if e.rest]

    def test_short_phrases_need_none(self):
        self.assertEqual(breaths.places(self.doc.score(), self.doc), [])

    def test_long_phrases(self):
        for name in self.rests:              # 女高音的休止符都唱满：整首一口气
            made = self.doc.change(self.doc.write_note, name, "G", "quarter")[0]
            self.doc.change(self.doc.set_lyric, made, "ah")
        found = breaths.places(self.doc.score(), self.doc)
        self.assertTrue(found and all(self.doc.place[n][0] == 0 for n in found))
        self.doc.change(self.doc.articulate, found, "breath-mark")
        line, long = self.doc.score().lines[0], 0
        for n in line.notes:
            begin = n.start if not long else begin
            long = 0 if n.breath else 1
            self.assertLess(n.end - begin, breaths.LONGEST + .5)
            if n.breath:                     # 不在一个词的中间
                after = line.notes[line.notes.index(n) + 1]
                self.assertTrue(after.lyric and not after.joined)
        self.assertEqual(breaths.places(self.doc.score(), self.doc), [])                  # 再点一次不会越加越多

    def test_inside_a_slur(self):
        notes = [e.notes[0].get("id") for e in self.doc.events(self.doc.measure(0, 0), "1")]
        self.doc.change(self.doc.slur, notes[:3])
        self.assertEqual(breaths._slurred(self.doc) & set(notes), set(notes[:2]))


if __name__ == "__main__":
    unittest.main()
