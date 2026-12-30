"""唱好以前先放的“啊”：高低、长短和接起来的地方。"""
import unittest

import numpy as np

from choir_singer import draft, vowel
from choir_singer.mixer import SR
from choir_singer.score import Line, Note


def height(sound):
    """听起来多高（Hz）。"""
    part = sound[SR // 5:SR // 5 + 32768]
    return np.abs(np.fft.rfft(part * np.hanning(len(part)), 1 << 18)).argmax() * SR / (1 << 18)


class VowelTest(unittest.TestCase):
    def setUp(self):
        self.keys = vowel.keys("tiger", False)
        t = np.arange(int(vowel.LONG * SR)) / SR
        self.vowel = vowel.Vowel(self.keys, np.array([.2 * np.sin(2 * np.pi * 440 * 2 ** ((k - 69) / 12) * t) for k in self.keys], np.float32))

    def test_every_pitch_and_length(self):
        for midi in range(self.keys[0], self.keys[-1] + 1, 5):
            for seconds in (.3, 1.2, 4):
                sound = self.vowel.tone(midi, seconds)
                self.assertEqual(len(sound), int((seconds + .09) * SR))
                if seconds > 1:
                    self.assertAlmostEqual(12 * np.log2(height(sound) / 440) + 69, midi, delta=.1)
                self.assertLess(abs(np.diff(sound)).max(), .08)          # 接头处不能有咔的一声
        self.assertIsNone(self.vowel.tone(100, 1))

    def test_notes_too_high_for_the_singer_still_sound(self):
        line = Line("Soprano", [Note(0, .5, 60), Note(.5, 1, 100)])
        track = draft.track(line, 2, vowel=self.vowel)
        self.assertTrue(track.draft)
        for begin in (.1, .6):
            self.assertGreater(abs(track.sound[int(begin * SR):int((begin + .3) * SR)]).max(), 1000)


if __name__ == "__main__":
    unittest.main()
