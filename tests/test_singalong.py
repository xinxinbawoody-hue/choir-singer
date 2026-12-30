"""跟唱打分：听音高、对时间、打分。"""
import unittest

import numpy as np

from choir_singer.mixer import SR
from choir_singer.pitch import HOP, KINDS, RATE, WINDOW, Ear, judge, lateness, lean, pitch_of, total
from choir_singer.score import Note

TUNE = 60, 62, 64, 65, 67, 69, 67, 65, 64, 62, 60, 59
NOTES = [Note(1 + .5 * k, 1.5 + .5 * k, midi) for k, midi in enumerate(TUNE)]


def voice(midis, late=0.0, seed=1):
    """一段像人唱的声音：有泛音、有一点颤音和气声。每个音半秒，None 是不唱。"""
    rng, count = np.random.default_rng(seed), int(.5 * SR)
    line = np.concatenate([np.full(count, np.nan if m is None else m, float) for m in midis])
    silent = np.isnan(line)
    line = np.where(silent, 60, line) + .15 * np.sin(2 * np.pi * 5.5 * np.arange(len(line)) / SR)
    turn = 2 * np.pi * np.cumsum(440 * 2 ** ((line - 69) / 12)) / SR
    wave = sum(a * np.sin((k + 1) * turn) for k, a in enumerate((.6, 1, .5, .3, .2))) * .08 * ~silent
    wave = np.concatenate([np.zeros(int((1 + late) * SR)), wave, np.zeros(SR // 2)])
    return (wave + rng.normal(0, .001, len(wave))).astype(np.float32)


def heard(wave, speed=1):
    ear = Ear(None)
    for at in range(0, len(wave), 1024):
        ear.put(wave[at:at + 1024], ((at + 1024) / SR * speed, speed))
    return ear.frames


class SingAlongTest(unittest.TestCase):
    def results(self, midis, late=.2):
        frames = heard(voice(midis, late))
        guess = lateness(NOTES, frames)
        self.assertAlmostEqual(guess, late, delta=.06)
        return judge(NOTES, frames, guess)

    def kinds(self, *args):
        return [r.kind for r in self.results(*args)]

    def test_pitch(self):
        rng = np.random.default_rng(0)
        for midi in np.arange(40, 85, 1.7):
            f, at = 440 * 2 ** ((midi - 69) / 12), np.arange(WINDOW) / RATE
            for loud in ((1, .5, .3), (.2, 1, .6, .4)):
                wave = .1 * sum(a * np.sin(2 * np.pi * f * (k + 1) * at + k) for k, a in enumerate(loud)) + rng.normal(0, .005, WINDOW)
                self.assertAlmostEqual(pitch_of(wave)[0], midi, delta=.1)
        self.assertIsNone(pitch_of(np.zeros(WINDOW))[0])
        self.assertIsNone(pitch_of(rng.normal(0, .1, WINDOW))[0])

    def test_right_even_an_octave_away(self):
        for more in 0, -12, 12:
            results = self.results([m + more for m in TUNE])
            self.assertEqual({r.kind for r in results}, {"right"})
            self.assertGreaterEqual(total(results), 97)

    def test_a_quiet_microphone(self):
        """笔记本的麦克风常常录得很轻，也要听得见。"""
        frames = heard(voice(TUNE, .1) * .05)
        self.assertEqual({r.kind for r in judge(NOTES, frames, lateness(NOTES, frames))}, {"right"})
        self.assertEqual({r.kind for r in judge(NOTES, heard(np.random.default_rng(2).normal(0, .02, 8 * SR).astype(np.float32)))}, {"missed"})

    def test_sharp_flat_wrong_and_missed(self):
        self.assertEqual(set(self.kinds([m + .6 for m in TUNE])), {"high"})
        flat = self.results([m - .6 for m in TUNE])
        self.assertEqual({r.kind for r in flat}, {"low"})
        self.assertAlmostEqual(lean(flat), -60, delta=8)
        sung = list(TUNE)
        sung[4], sung[8] = 71, None
        found = self.kinds(sung)
        self.assertEqual((found[4], found[8]), ("wrong", "missed"))
        self.assertEqual(found.count("right"), 10)

    def test_the_last_time_counts(self):
        """循环唱了两遍，算后一遍；没有放到的地方不算。"""
        ear = Ear(None)
        for midis in [m + .7 for m in TUNE[:6]], TUNE[:6]:
            wave = voice(midis)
            for at in range(0, len(wave), 1024):
                ear.put(wave[at:at + 1024], ((at + 1024) / SR, 1))
            ear.rest = ear.rest[:0]
        results = judge(NOTES, ear.frames, 0)
        self.assertEqual({r.kind for r in results[:6]}, {"right"})
        self.assertLessEqual(len(results), 8)

    def test_slower(self):
        frames = heard(voice([m for m in TUNE for _ in range(2)]), .5)             # 放慢一半：一个音唱一秒
        notes = [Note(n.start - .5, n.end - .5, n.midi) for n in NOTES]
        self.assertEqual({r.kind for r in judge(notes, frames, 0)}, {"right"})

    def test_nothing_yet(self):
        self.assertEqual((judge(NOTES, []), total([]), lean([]), lateness(NOTES, [])), ([], 0, 0, None))
        self.assertEqual(len(KINDS), 5)
        self.assertLess(HOP, WINDOW)


if __name__ == "__main__":
    unittest.main()
