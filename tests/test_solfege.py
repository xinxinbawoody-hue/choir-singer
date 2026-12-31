"""音符下面的唱名。"""
import unittest

from choir_singer import solfege
from choir_singer.document import Document, pitch_name
from choir_singer.score import load_tree
from choir_singer.signatures import set_key, signs, transpose


class SolfegeTest(unittest.TestCase):
    def test_scales(self):
        scales = {0: "C D E F G A B", 1: "G A B C D E F#", 3: "A B C# D E F# G#", -2: "Bb C D Eb F G A", -5: "Db Eb F Gb Ab Bb C", 7: "C# D# E# F# G# A# B#", -7: "Cb Db Eb Fb Gb Ab Bb"}
        for fifths, words in scales.items():
            self.assertEqual([solfege.name(x[0], {"#": 1, "b": -1}.get(x[1:], 0), fifths) for x in words.split()], list(solfege.SCALE))
        self.assertEqual([solfege.name(*x, 0) for x in (("F", 1), ("B", -1), ("G", 1), ("E", -1))], ["fi", "te", "si", "me"])
        self.assertEqual([solfege.name(*x, -3) for x in (("B", 0), ("A", 0), ("F", 1))], ["si", "fi", "ri"])         # c 小调的导音是 si

    def test_same_in_every_key(self):
        doc = Document(load_tree("examples/evening-wind.musicxml"))
        before = solfege.of_score(doc.score(), doc)
        self.assertGreater(len(before), 50)
        self.assertFalse(any(doc.place[n][0] == 4 for n in before))          # 钢琴不写
        for steps in 3, 5, -4:
            doc.change(lambda d: transpose(d, steps), doc)
            self.assertEqual(solfege.of_score(doc.score(), doc), before)

    def test_fewest_sharps_or_flats(self):
        """移到升降号少的写法：D 大调降半音是五个降号的 D♭，不是七个升号；中间换过调的，每一段都这样。"""
        doc = Document(load_tree("examples/evening-wind.musicxml"))
        before = solfege.of_score(doc.score(), doc)
        doc.change(lambda d: transpose(d, 7), doc)                           # 本来是 G 大调，先移到 D
        name = next(n for n, (p, m) in doc.place.items() if m == 4)
        doc.change(lambda d: set_key(d, name, -1), doc)
        doc.change(lambda d: transpose(d, -1), doc)
        self.assertEqual([x for _, x in signs(doc, "key")], [-5, 4])
        self.assertEqual({k: v for k, v in solfege.of_score(doc.score(), doc).items() if doc.place[k][1] < 4}, {k: v for k, v in before.items() if doc.place[k][1] < 4})

    def test_names_follow_the_key(self):
        names = lambda fifths: " ".join(pitch_name(midi, fifths)[:-1] for midi in range(60, 72))
        self.assertEqual(names(0), "C C♯ D E♭ E F F♯ G A♭ A B♭ B")
        self.assertEqual(names(-5), "C D♭ D E♭ E F G♭ G A♭ A B♭ B")
        self.assertEqual(names(5), "C C♯ D D♯ E F F♯ G G♯ A A♯ B")
        self.assertEqual([pitch_name(59, -7), pitch_name(60, 7), pitch_name(60)], ["C♭4", "B♯3", "C4"])
        for fifths in range(-7, 8):          # 调里的七个音只有调号里的升降号
            home = 60 + 7 * fifths % 12
            self.assertEqual(sum("♯" in x or "♭" in x for x in (pitch_name(home + k, fifths) for k in (0, 2, 4, 5, 7, 9, 11))), abs(fifths))


if __name__ == "__main__":
    unittest.main()
