"""英文单词分音节。"""
import unittest

from choir_singer.document import syllables
from choir_singer.syllab import hyphened, split

WORDS = """eve-ning nev-er riv-er o-pen a-bove heav-en beau-ti-ful ev-ery moon-light soft-ly fin-ger sing-er sing-ing to-geth-er hal-le-lu-jah
    lit-tle ta-ble cre-ate pow-er flow-er run-ning win-ning for-ev-er some-thing chil-dren an-gry spir-it vi-o-lin qui-et sci-ence i-de-a be-gin be-yond
    mu-sic se-cret a-cross si-lent to-mor-row re-mem-ber lov-ing want-ed ques-tion spe-cial un-der fa-ther fa-thers keep-er de-sire be-liev-ing ris-ing
    roy-al play-er heav-en-ly gen-tle twin-kle na-ture great-est up-on glo-ry vic-to-ry""".split()
ALONE = "fire tired loved jumped world girl through strength rhythm the a I'll xyzzyq love".split()


class SyllabTest(unittest.TestCase):
    def test_words(self):
        self.assertEqual(["-".join(split(word.replace("-", ""))) for word in WORDS], WORDS)
        self.assertEqual([split(word) for word in ALONE], [(word,) for word in ALONE])

    def test_every_word_stays_whole(self):
        from choir_singer.syllab import _lines
        for word in list(_lines())[::17]:
            pieces = split(word)
            self.assertEqual("".join(pieces), word)
            self.assertTrue(all(pieces), word)

    def test_a_line_of_lyrics(self):
        self.assertEqual(hyphened("Evening wind, don't re-mem-ber! “Moonlight” 晚风 Forever_ read=red"),
                         "Eve-ning wind, don't re-mem-ber! “Moon-light” 晚风 For-ev-er_ read=red")
        self.assertEqual(len(syllables(hyphened("Moonlight rests upon your fingers"))), 8)

    def test_words_not_in_the_dictionary(self):
        for word in ("e-ven-tide", "may-ing", "dew-drops", "fad-eth", "run-neth", "go-eth", "wan-der-eth", "sing-est", "green-sleeves", "night-in-gales", "ho-san-nas", "lul-lay", "mid-sum-mer", "blargs"):
            self.assertEqual("-".join(split(word.replace("-", ""))), word)

    def test_reading_of_words_not_in_the_dictionary(self):
        from choir_singer.lyrics import _derived
        for word, sound in {"maying": "m ey ih ng", "childhood's": "ch ay l d hh uh d z", "nightingales": "n ay t ih ng g ey l z", "merrier": "m eh r iy er", "slumbered": "s l ah m b er d", "fadeth": "f ey d ih th"}.items():
            self.assertEqual(_derived(word)[0], sound.split())
        for word in ("freud'", "saides"):
            self.assertFalse(_derived(word))


if __name__ == "__main__":
    unittest.main()
