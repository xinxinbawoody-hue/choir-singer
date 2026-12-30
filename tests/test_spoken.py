"""× 符头：念出来，不唱。"""
import copy
import unittest

import numpy as np

from choir_singer import draft
from choir_singer.document import Document, EditError
from choir_singer.reading import tones
from choir_singer.score import Note, load_tree
from choir_singer.singer import FRAME, speak


class SpokenTest(unittest.TestCase):
    def test_mark_and_read(self):
        document = Document(load_tree("examples/evening-wind.musicxml"))
        names = [n for n, note in document.notes.items() if document.place[n][0] == 0 and note.find("pitch") is not None][:4]
        said = lambda: [n.ref for n in document.score().lines[0].notes if n.spoken]
        self.assertEqual(said(), [])
        document.change(document.speak, names)
        self.assertEqual(said(), names)
        document.change(document.move, names, 2)             # 改音高、改长短以后还是念的
        self.assertEqual(said(), names)
        document.change(document.speak, names)
        self.assertEqual(said(), [])
        rest = next(n for n, note in document.notes.items() if note.find("rest") is not None)
        with self.assertRaises(EditError):
            document.change(document.speak, [rest])

    def test_only_the_spoken_words_leave_the_written_pitch(self):
        size = round(.5 / FRAME)
        notes = [(k * size, (k + 1) * size, 60 + k, k in (2, 3), True, 0) for k in range(6)]
        sung = np.repeat([60.0, 61, 62, 63, 64, 65], size)
        found = speak(sung, notes)
        lead = round(.12 / FRAME)
        np.testing.assert_array_equal(found[:2 * size - lead], sung[:2 * size - lead])
        np.testing.assert_array_equal(found[4 * size:], sung[4 * size:])
        here = found[2 * size:4 * size]
        self.assertTrue(((here > 52) & (here < 63))[:-round(.15 / FRAME)].all())   # 女声平常说话的高低
        self.assertGreater(here[0], here[size - 20] + 1)     # 每个字往下落
        self.assertGreater(here[size // 3], here[size + size // 3] - 1)
        low = speak(sung - 12, [(a, b, m - 12, s, new, tone) for a, b, m, s, new, tone in notes])
        self.assertTrue((low[2 * size:4 * size - 13] < 54).all())

    def test_tones(self):
        self.assertEqual(tones("你好 不是 一天 一样 第一天 我们 美好"), [2, 3, 2, 4, 4, 1, 2, 4, 4, 1, 1, 3, 5, 2, 3])
        size = round(.4 / FRAME)
        for tone, way in (1, 0), (2, 1), (4, -1):
            found = speak(np.full(size, 60.0), [(0, size, 60, True, True, tone)])[size // 4:-size // 6]
            turn = found[-1] - found[0] + 1.6                # 一句话本来就慢慢低下去
            self.assertEqual(way, 1 if turn > 2 else -1 if turn < -2 else 0, tone)

    def test_that_phrase_is_done_again(self):
        old = [Note(i, i + 1, 60, "a") for i in range(4)]
        new = copy.deepcopy(old)
        new[1].spoken = True
        self.assertEqual(draft.compare(old, new)[:3], (1, 2, 2))


if __name__ == "__main__":
    unittest.main()
