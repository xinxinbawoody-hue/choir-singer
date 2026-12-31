"""谱上写着 Solo 和 Tutti：一个人唱，大家一起唱。"""
import copy
import unittest
from types import SimpleNamespace

import numpy as np

from choir_singer import draft
from choir_singer.document import Document
from choir_singer.marks import crew_word
from choir_singer.mixer import SR, Track, alone_at
from choir_singer.render import Job, render
from choir_singer.score import Line, Note, crew_of, load_tree


class SoloTest(unittest.TestCase):
    def setUp(self):
        self.document = Document(load_tree("examples/evening-wind.musicxml"))
        self.names = [n for n, note in self.document.notes.items() if self.document.place[n][0] == 0 and note.find("pitch") is not None]

    def solo(self):
        line = self.document.score().lines[0]
        return [n.ref for n in line.notes if n.solo], line

    def test_two_lines_one_singer(self):
        """两条线唱同样的独唱：只响一条，前后不变。"""
        from choir_singer.teams import _one_voice
        lines = [Line("S", [Note(k, k + 1, 60, "la", solo=k == 4) for k in range(9)]) for _ in range(2)]
        for line in lines:
            line.solos = [(4, 5)]
        for line, level in zip(lines, (1, 0)):
            points = _one_voice([(0.0, .5)], line, lines)
            self.assertEqual([round(float(np.interp(t, *zip(*points))), 3) for t in (3, 4, 4.9, 6)], [.5, level, level, .5])
        lines[1].notes[4].midi = 57                      # 两个人唱不一样的音，就是两个人
        self.assertEqual(_one_voice([(0.0, .5)], lines[1], lines), [(0.0, .5)])

    def test_words(self):
        for words in ("Solo", "(solo)", "S. Solo", "Tenor solo", "独唱", "男声领唱", "One voice"):
            self.assertEqual(crew_of(words), "solo", words)
        for words in ("Tutti", "All", "Unis.", "合唱", "full choir"):
            self.assertEqual(crew_of(words), "all", words)
        for words in ("solo piano", "all is well", "dolce", "slowly", ""):
            self.assertIsNone(crew_of(words), words)

    def test_a_passage(self):
        self.assertEqual(self.solo()[0], [])
        self.document.change(crew_word, self.document, self.names[2:5], "Solo")
        found, line = self.solo()
        self.assertEqual(found, self.names[2:5])
        self.assertEqual(len(line.solos), 1)
        self.assertFalse(any(n.solo for other in self.document.score().lines[1:] for n in other.notes))
        words = lambda: [x.text for x in self.document.root.iter("words")]
        self.assertEqual((words().count("Solo"), words().count("Tutti")), (1, 1))
        self.document.change(crew_word, self.document, self.names[2:5], "Solo")    # 再点一次
        self.assertEqual(self.solo()[0], [])
        self.assertEqual((words().count("Solo"), words().count("Tutti")), (0, 0))

    def test_without_tutti(self):
        """后面没写 Tutti：唱到整小节的休息为止。"""
        self.document.change(crew_word, self.document, self.names[:1], "Solo")
        self.assertEqual(self.solo()[0], self.names)
        bar = self.document.place[self.names[8]][1]
        before = [n for n in self.names if self.document.place[n][1] < bar]
        self.document.change(self.document.delete, [n for n in self.names if self.document.place[n][1] == bar])
        self.assertEqual(self.solo()[0], before)

    def test_only_that_phrase_changes(self):
        old = [Note(i, i + 1, 60, "a") for i in range(6)]
        new = copy.deepcopy(old)
        new[2].solo = new[3].solo = True
        begin, _, end, late = draft.compare(old, new)
        self.assertEqual((begin, end, late), (2, 4, 0))

    def test_one_voice_in_the_sound(self):
        def bank(voice):
            def sing(ns, sounds, **kw):
                n = int((ns[-1].end - ns[0].start + .8) * SR)
                return ns[0].start - .5, np.sin(np.arange(n) * .05).astype(np.float32)
            return SimpleNamespace(chinese={"a": ["a"]}, english={}, english_symbol=lambda p: p, vowels={"a"}, glides=set(), sing=sing)
        notes = [Note(i, i + 1, 60, "啊", solo=i in (2, 3)) for i in range(6)]
        sound = lambda count, alone=False: render([Job(Line("S", copy.deepcopy(notes)), "tiger", alone=alone)], 6, singers=count, load_bank=bank)[0][0]
        one, three = (x.sound[:, 0] * x.scale / x.balance for x in (sound(1), sound(3)))
        np.testing.assert_array_equal(sound(3, True).sound, sound(1).sound)          # 整个声部只有一个人
        at = slice(int(2.5 * SR), int(3.5 * SR))             # 中间只剩第一个人：波形一样，只是响一点（开头的回声不算）
        self.assertGreater(np.corrcoef(one[at], three[at])[0, 1], .97)
        away = slice(int(4.5 * SR), int(5.5 * SR))
        self.assertLess(np.corrcoef(one[away], three[away])[0, 1], .95)

    def test_the_size_of_the_section_does_not_matter(self):
        line = Line("S", [Note(0, 2, 60, "a", solo=True), Note(2, 4, 60, "a")], [(0, 1)], solos=[(0, 2)])
        track = Track(line, np.ones(4 * SR, np.float32) * .1)
        few = track.block(SR, 10).copy(), track.block(3 * SR, 10).copy()
        track.people = 16
        np.testing.assert_allclose(track.block(SR, 10), few[0], rtol=1e-3)
        np.testing.assert_allclose(track.block(3 * SR, 10), few[1] * 2, rtol=1e-3)
        self.assertEqual(list(alone_at([(1, 2)], np.array([0, 1.5, 3]))), [0, 1, 0])


if __name__ == "__main__":
    unittest.main()
