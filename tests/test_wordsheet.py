"""把歌词抄成文字。"""
import unittest

from choir_singer import wordsheet
from choir_singer.document import Document
from choir_singer.score import load_tree


class WordsheetTest(unittest.TestCase):
    def test_example(self):
        doc = Document(load_tree("examples/evening-wind.musicxml"))
        self.assertEqual(wordsheet.text(doc), "Soprano, Alto, Tenor, Bass\nEvening wind is softly blowing\nMoonlight rests upon your fingers\n"
                                              "Slowly sing with me together\ntill the night becomes the spring")
        name = next(iter(doc.notes))
        doc.change(doc.set_lyric, name, "Morn", True)
        self.assertTrue(wordsheet.text(doc).startswith("Soprano\nMornning wind"))
        self.assertIn("\n\n\nAlto, Tenor, Bass\nEvening", wordsheet.text(doc))

    def test_joined(self):
        self.assertEqual(wordsheet._joined([("ri", True), ("ri", True), ("rise", False), ("till", False)]), "ri-ri-rise till")
        self.assertEqual(wordsheet._joined([("晚", False), ("风，", False), ("吹", False), ("Moon", True), ("light", False)]), "晚风，吹 Moonlight")


if __name__ == "__main__":
    unittest.main()
