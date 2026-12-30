"""合唱排练：起音、自己的声部占的地方、放给人听的声音。"""
import unittest

import numpy as np

from choir_singer import rehearse
from choir_singer.engraving import Page, System
from choir_singer.mixer import SR, Mixer


class Tone:
    """只会响一个固定大小的声音。"""
    muted = solo = False

    def __init__(self, back):
        self.back, self.line, self.sound = back, type("Line", (), {"piano": False}), np.zeros((SR, 2), np.int16)

    def block(self, start, count, alone=False):
        return np.full((count, 2), .1, np.float32)


class RehearseTest(unittest.TestCase):
    def test_starting_notes_fill_whole_blocks(self):
        for midis in ([60], [48, 55, 64, 72]):
            sound = rehearse.pitches(midis, 1024)
            self.assertEqual(len(sound) % 1024, 0)
            self.assertAlmostEqual(float(np.abs(sound).max()), .5, places=3)
        self.assertGreater(len(rehearse.pitches([48, 55, 64, 72], 1024)), len(rehearse.pitches([60], 1024)))
        self.assertEqual(len(rehearse.pitches([], 1024)), 0)

    def test_notes_come_from_low_to_high(self):
        sound, each = rehearse.pitches([48, 60, 72], 1024)[:, 0], int(.75 * SR)
        rest = len(sound) - 3 * each - int(1.7 * SR)
        for k, midi in enumerate((48, 60, 72)):
            part = sound[rest + k * each:][:each]
            self.assertAlmostEqual(np.argmax(np.abs(np.fft.rfft(part))) * SR / each, 440 * 2 ** ((midi - 69) / 12), delta=4)

    def test_other_parts_are_softer_only_when_heard(self):
        mixer = Mixer()
        mixer.tracks = [Tone(1), Tone(.3)]
        self.assertAlmostEqual(float(mixer.block(0, 10)[0, 0]), .2, places=5)
        self.assertAlmostEqual(float(mixer.block(0, 10, True)[0, 0]), .13, places=5)

    def test_bands_keep_the_lyrics_with_their_part(self):
        system = System(100, 300, 0, 500, [(100, 140), (200, 240), (260, 300)], hems=[170, 240, 300])
        page = Page(500, 400, {"a": (0, 80, 0), "b": (0, 220, 0)}, words={"a": (0, 170)}, systems=[system])
        (first,), (second,) = (rehearse.bands(page, 0, [0, 1, 1], {p}, 10) for p in (0, 1))
        self.assertTrue(first[1] == second[0] and 170 < first[1] < 200)
        self.assertEqual((first[0], second[1]), rehearse.reach(page, 0, 10))
        self.assertEqual((first[0], second[1]), (70, 340))
        self.assertEqual(rehearse.bands(page, 0, [0, 1], {0}, 10), [])


if __name__ == "__main__":
    unittest.main()
