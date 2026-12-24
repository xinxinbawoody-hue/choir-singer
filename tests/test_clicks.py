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
        player = Player(SimpleNamespace(length=SR, master=1, block=lambda at, count: song[at:at + count].copy()))
        player._do = lambda job: None
        player.play(lead)
        player.playing = True
        heard = np.concatenate([player.next_block(BLOCK) for _ in range(len(lead) // BLOCK)])
        np.testing.assert_array_equal(heard, lead)
        self.assertEqual(player.position, 0)
        self.assertAlmostEqual(float(player.next_block(BLOCK)[0, 0]), .25)
        self.assertEqual(player.position, BLOCK)


if __name__ == "__main__":
    unittest.main()
