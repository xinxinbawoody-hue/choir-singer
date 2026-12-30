"""滑音：写在谱子上，唱的时候滑过去。"""
import unittest

import numpy as np

from choir_singer import glides
from choir_singer.document import Document, EditError, midi_of
from choir_singer.score import load_tree
from choir_singer.singer import FRAME, glide

SCORE = "examples/evening-wind.musicxml"


class GlidesTest(unittest.TestCase):
    def setUp(self):
        self.doc = Document(load_tree(SCORE))
        notes = [e.notes[0] for m in range(len(self.doc.parts[0].findall("measure"))) for e in self.doc.events(self.doc.measure(0, m), "1")]
        self.names = [n.get("id") for n in notes]
        self.at = next(i for i, (a, b) in enumerate(zip(notes, notes[1:])) if a.find("pitch") is not None and b.find("pitch") is not None
                       and midi_of(a) != midi_of(b) and a.find("tie") is None and b.find("tie") is None)

    def ends(self):
        return [[n for n, note in self.doc.notes.items() if glides._items(note, kind)] for kind in ("start", "stop")]

    def test_write_and_take_away(self):
        a, b = self.names[self.at:self.at + 2]
        self.doc.change(glides.toggle, self.doc, [a])
        self.assertEqual(self.ends(), [[a], [b]])
        self.assertEqual([n.ref for n in self.doc.score().lines[0].notes if n.glide], [a])
        self.doc.change(glides.toggle, self.doc, [a, b])
        self.assertEqual(self.ends(), [[], []])

    def test_a_lost_end(self):
        a, b = self.names[self.at:self.at + 2]
        self.doc.change(glides.toggle, self.doc, [a])
        before = self.doc.version
        self.doc.change(self.doc.delete, [b])
        self.assertEqual(self.ends(), [[], []])
        self.doc.go_to(before)
        self.doc.change(self.doc.delete, [a])
        self.assertEqual(self.ends(), [[], []])
        with self.assertRaises(EditError):
            self.doc.change(glides.toggle, self.doc, [self.names[-1] if self.doc.event(self.names[-1])[3].rest else a])

    def test_pitch(self):
        notes = [(0, 100, 60, True), (100, 200, 67, False)]
        found = glide(np.r_[np.full(100, 60.), np.full(100, 67.)], notes)
        self.assertTrue((np.diff(found) > -1e-9).all())
        self.assertEqual((found[5], found[150]), (60, 67))
        self.assertTrue(62 < found[60] < 66)
        self.assertTrue(np.abs(np.diff(found)).max() < .4)
        still = glide(np.full(200, 60.), [(0, 100, 60, False), (100, 200, 67, False)])
        self.assertTrue((still == 60).all())


if __name__ == "__main__":
    unittest.main()
