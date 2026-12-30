"""德文和意大利文歌词的读法。"""
import unittest

from choir_singer.languages import german, italian
from choir_singer.lyrics import guess_reading, to_sounds
from choir_singer.score import Line, Note

GERMAN = {"Stille": "sh t ih l ax", "Nacht": "n aa ~ch t", "schöner": "sh ~ö n ax ~r", "Götterfunken": "g ~ö t ax ~r f uh ng k ax n", "Ich": "ih ~ich", "Lieb": "l iy p", "liebe": "l iy b ax",
          "Freude": "f ~r oy d ax", "Seele": "z ~e l ax", "gehen": "g ~e ax n", "Geburt": "g ax b uh ~r t", "süß": "z ~ü s", "Zeit": "t s ay t", "ewigkeit": "~e v ih ~ich k ay t",
          "Bäume": "b oy m ax", "Mutter": "m uh t ax ~r", "sechs": "z eh k s", "Quelle": "k v eh l ax", "Vater": "f aa t ax ~r", "verstand": "f eh ~r sh t aa n t"}
ITALIAN = {"cielo": "ch y eh l ao", "che": "k eh", "gli": "l y iy", "sogno": "s ao n y ao", "ghirlanda": "g iy ~r l aa n d aa", "scendi": "sh eh n d iy", "pace": "p aa ch eh", "giorno": "jh ao ~r n ao",
           "bella": "b eh l aa", "pensiero": "p eh n s y eh ~r ao", "quando": "k w aa n d ao", "rosa": "~r ao z aa"}


def notes(text):
    found = []
    for word in text.split():
        for i, piece in enumerate(word.split("-")):
            found.append(Note(len(found), len(found) + 1, 60, piece, joined=i > 0))
    return found


class LanguagesTest(unittest.TestCase):
    def test_words(self):
        self.assertEqual({w: " ".join(german(w)) for w in GERMAN}, GERMAN)
        self.assertEqual({w: " ".join(italian(w)) for w in ITALIAN}, ITALIAN)

    def test_sung(self):
        from choir_singer.hints import _Plain
        read = lambda text, language: ["".join(s.before + s.body) if s else None for s in to_sounds(notes(text), _Plain, language)[0]]
        self.assertEqual(read("Stil-le Nacht", "german"), ["shtih", "lax", "naa~cht"])
        self.assertEqual(read("mai cie-lo", "italian"), ["may", "chyeh", "lao"])       # mai 只有一个音，两个元音连着

    def test_guess(self):
        guess = lambda text: guess_reading([Line("Soprano", notes(text))])
        self.assertEqual(guess("Stil-le Nacht hei-li-ge Nacht al-les schläft ein-sam wacht nur das trau-te hoch-hei-li-ge Paar und wir sin-gen in der Nacht"), "german")
        self.assertEqual(guess("La don-na è mo-bi-le qual piu-ma al ven-to mu-ta d'ac-cen-to e di pen-sie-ro sem-pre un a-ma-bi-le"), "italian")
        self.assertEqual(guess("Eve-ning wind is soft-ly blow-ing moon-light rests up-on your win-dow and the night is in my heart"), "english")
        self.assertEqual(guess("Glo-ri-a in ex-cel-sis De-o et in ter-ra pax ho-mi-ni-bus bo-nae vo-lun-ta-tis lau-da-mus te"), "latin")


if __name__ == "__main__":
    unittest.main()
