"""节拍器和预备拍。"""
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from choir_singer.clicks import LENGTH, Clicks, beats, count_in
from choir_singer.mixer import SR
from choir_singer.player import BLOCK, Player
from choir_singer.score import Score, read_score

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


def score(*meters, bpm=60):
    return Score([], [], [], tempos=[(0.0, float(bpm))], meters=list(meters))


class ClickTest(unittest.TestCase):
    def test_beats(self):
        self.assertEqual(beats(score((0, 4, (4, 4)))), [(0, True), (1, False), (2, False), (3, False)])
        self.assertEqual(beats(score((0, 3, (6, 8)))), [(0, True), (1.5, False)])
        self.assertEqual(beats(score((0, 1.5, (3, 8)))), [(0, True), (.5, False), (1, False)])
        self.assertEqual(beats(score((0, 1, (3, 4)), (1, 3, (3, 4)))), [(0, False), (1, True), (2, False), (3, False)])

    def test_bars_agree(self):
        song = read_score(EXAMPLE)
        strong = [at for at, first in beats(song) if first]
        np.testing.assert_allclose(strong, [at for at, _ in song.bars])
        for at in (0, 3.3, 20):
            self.assertAlmostEqual(song.seconds(song.beat(at)), at)

    def test_the_same_sound_in_any_pieces(self):
        clicks = Clicks(score((0, 4, (4, 4))))
        whole = np.zeros((4 * SR, 2), np.float32)
        clicks.add(whole, 0)
        pieces = np.zeros_like(whole)
        for at in range(0, len(whole), 777):
            clicks.add(pieces[at:at + 777], at)
        np.testing.assert_array_equal(whole, pieces)
        self.assertGreater(np.abs(whole[SR:SR + LENGTH]).max(), .1)
        self.assertEqual(np.abs(whole[SR + LENGTH:2 * SR]).max(), 0)

    def test_count_in_comes_before_the_song(self):
        lead = count_in(score((0, 4, (4, 4)), bpm=120), 0, BLOCK)
        self.assertEqual(len(lead) % BLOCK, 0)
        self.assertTrue(0 <= len(lead) - 2 * SR < BLOCK)
        song = np.full((SR, 2), .25, np.float32)
        player = Player(SimpleNamespace(length=SR, master=1, block=lambda at, count, *_: song[at:at + count].copy()))
        player._do = lambda job: None
        player.play(lead)
        player.playing = True
        heard = np.concatenate([player.next_block(BLOCK) for _ in range(len(lead) // BLOCK)])
        np.testing.assert_array_equal(heard, lead)
        self.assertEqual(player.position, 0)
        self.assertAlmostEqual(float(player.next_block(BLOCK)[0, 0]), .25)
        self.assertEqual(player.position, BLOCK)


class SlowTest(unittest.TestCase):
    def test_slower_but_the_same_pitch(self):
        now = np.arange(3 * SR) / SR
        song = np.repeat((.3 * np.sin(2 * np.pi * 220 * now) + .2 * np.sin(2 * np.pi * 331 * now))[:, None], 2, 1).astype(np.float32)

        def block(at, count, *_):
            out = np.zeros((count, 2), np.float32)
            part = song[at:at + count]
            out[:len(part)] = part
            return out
        for speed in (.5, .7, .9):
            player = Player(SimpleNamespace(length=len(song), master=1, block=block))
            player.playing = True
            player.set_speed(speed)
            heard = []
            while player.playing:
                heard.append(player.next_block(BLOCK))
            heard = np.concatenate(heard)
            self.assertLess(abs(len(heard) - len(song) / speed), 2 * BLOCK)
            middle = heard[SR // 2:SR // 2 + 2 * SR, 0]
            power = np.abs(np.fft.rfft(middle * np.hanning(len(middle))))
            self.assertLess(abs(int(np.argmax(power)) - 440), 2)              # 每格半赫兹
            self.assertLess(abs(int(np.argmax(power[550:])) + 550 - 662), 2)
            self.assertLess(np.abs(np.diff(middle)).max(), 1.5 * np.abs(np.diff(song[:, 0])).max())        # 接的地方没有咔嗒声


if __name__ == "__main__":
    unittest.main()
