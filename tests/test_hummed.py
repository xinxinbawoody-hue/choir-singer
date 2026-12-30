"""ooh-ooh、la-la-la 这些跟着哼的音节，连着写的时候各读各的。"""
import unittest

from choir_singer.lyrics import to_sounds
from choir_singer.score import Note

WORDS = {"ooh-ooh": "uw|uw", "oh-oh-oh": "ow|ow|ow", "o-oh": "ow|ow", "la-la-la": "l aa|l aa|l aa", "sha-la-la": "sh aa|l aa|l aa", "da-ba-dum": "d aa|b aa|d ah m",
         "hey-ey": "hh ey|", "yeah-eah": "y ae|", "stay-ay-ay": "s t ey||", "to-day-ay": "t ax|d ey|", "go-o-o": "g ow||", "you-ooh": "y uw|uw", "day-o": "d ey|ow",
         "ba-by": "b ey|b iy", "ma-ma": "m aa|m ax", "ba-na-na": "b ax|n ae|n ax", "so-lo": "s ow|l ow", "ra-di-o": "r ey|d iy|ow", "i-de-a": "ay|d iy|ax",
         "a-way": "ax|w ey", "oo": "uw", "ba": "b aa", "fa": "f aa", "moh": "m ow", "uh-huh": "ah|hh ah", "mm": "m", "Mmm": "m", "mm-mm": "m|m", "hmm": "m",
         "L.A.": "eh l ey", "U.S.A.": "y uw eh s ey", "L.A.'s": "eh l ey z",
         "th'e-ter-nal": "dh ih|t er|n ax l", "sea-bird": "s iy|b er d", "lov-in'": "l ah|v ih n", "Je-su": "y ey|z uw"}


class Voice:
    """只会英文的歌手，元音用的是词典里的名字。"""
    english, chinese, glides = {}, {"a": ["a"]}, set()
    vowels = {"aa", "ae", "ah", "ao", "aw", "ax", "ay", "eh", "er", "ey", "ih", "iy", "ow", "oy", "uh", "uw"}

    def english_symbol(self, phoneme):
        return phoneme


class HummedTest(unittest.TestCase):
    def test_words(self):
        for word, wanted in WORDS.items():
            notes = [Note(k, k + 1, 60, piece, joined=k > 0) for k, piece in enumerate(word.split("-"))]
            sounds, unknown = to_sounds(notes, Voice())
            self.assertEqual("|".join(" ".join(s.before + s.body) if s else "" for s in sounds), wanted, word)
            self.assertEqual(unknown, [], word)


if __name__ == "__main__":
    unittest.main()
