"""摇摆节奏。"""
import unittest

from choir_singer import midi
from choir_singer.blank import HIGH, make
from choir_singer.document import Document
from choir_singer.marks import tempo_word


class SwingTest(unittest.TestCase):
    def setUp(self):
        self.document = Document(make((("Soprano", HIGH),), bars=4, bpm=60))
        self.first = [self.document.measure(0, m).find("note").get("id") for m in range(4)]

    def write(self, m, *values):
        def fill(d):
            name = d.measure(0, m).find("note").get("id")
            for value in values:
                name = d.write_note(name, "D", value)[0]
                name = d.around(name, 1) or name
            return []
        self.document.change(fill, self.document)

    def say(self, m, text):
        name = self.document.measure(0, m).find("note").get("id")
        self.document.change(lambda d: tempo_word(d, [name], text), self.document)

    def starts(self):
        return [round(n.start, 3) for n in self.document.score().lines[0].notes]

    def test_long_and_short(self):
        self.write(0, *["eighth"] * 8), self.write(1, "eighth", "eighth"), self.write(2, "eighth", "eighth")
        even = self.starts()
        self.assertEqual(even[:4], [0, .5, 1, 1.5])
        self.say(0, "Swing"), self.say(2, "Straight")
        self.assertEqual(self.starts(), [0, .667, 1, 1.667, 2, 2.667, 3, 3.667, 4, 4.667, 8, 8.5])
        self.say(0, "Light swing")           # 换掉原来的
        self.assertEqual(self.starts()[:4], [0, .6, 1, 1.6])
        self.say(0, "Light swing")           # 再点一次就去掉
        self.assertEqual(self.starts(), even)

    def test_other_rhythms_stay(self):
        self.say(0, "Swing")
        self.write(0, "eighth", "eighth", "16th", "16th", "eighth", "quarter", "quarter")
        self.write(1, "quarter", "quarter", "half")
        name = self.document.measure(0, 1).find("note").get("id")
        self.document.change(lambda d: d.triplet(name, 3), self.document)
        self.assertEqual(self.starts(), [0, .667, 1, 1.25, 1.5, 2, 3, 4, 5, 6])

    def test_back_and_forth(self):
        """第几拍和第几秒对得上，rit. 也照样。"""
        self.write(0, *["eighth"] * 8), self.write(1, *["eighth"] * 8)
        self.say(0, "Swing"), self.say(1, "rit.")
        score = self.document.score()
        for beat in (0, .25, .5, 1, 3.5, 4.5, 6.75, 9, 12):
            self.assertAlmostEqual(score.beat(score.seconds(beat)), beat, 6)
        self.assertAlmostEqual(score.seconds(1.5), 1 + 2 / 3)
        self.assertAlmostEqual(score.seconds(4), 4)
        self.assertGreater(score.seconds(8), 8.2)

    def test_midi_keeps_a_steady_tempo(self):
        self.write(0, *["eighth"] * 4)
        self.say(0, "Swing")
        data = midi.write(self.document.score())
        self.assertEqual(data.count(b"\xff\x51"), 1)


if __name__ == "__main__":
    unittest.main()
