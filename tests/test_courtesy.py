"""提醒升降号，和手动连符尾。"""
import copy
import unittest

from choir_singer import blank, courtesy
from choir_singer.document import Document, EditError


def song(keys, value="quarter", fifths=0):
    """单声部，一个一个写下去。keys 是 MIDI 里第几个键。"""
    made = blank.make((("S", blank.HIGH),), fifths=fifths, bars=4)
    document = made if isinstance(made, Document) else Document(made)
    rest = next(iter(document.notes))
    names = []
    for key in keys:
        names += document.write_note(rest, key, value)
        rest = document.beside(names[-1], 1)
    return document, names


class CourtesyTest(unittest.TestCase):
    def signs(self, keys, fifths=0):
        document, names = song(keys, fifths=fifths)
        root = copy.deepcopy(document.root)
        count = courtesy.add(root)
        found = [n.get("id") for n in root.iter("note") for a in n.findall("accidental") if a.get("parentheses")]
        self.assertEqual(count, len(found))
        self.assertFalse([a for a in document.root.iter("accidental") if a.get("parentheses")])
        return [(names.index(n), next(x.findtext("accidental") for x in root.iter("note") if x.get("id") == n)) for n in found]

    def test_the_bar_after(self):
        self.assertEqual(self.signs([66, 67, 69, 67, 65, 67, 65, 60]), [(4, "natural")])           # 只写一次
        self.assertEqual(self.signs([66, 65, 69, 67, 65, 67, 65, 60]), [])                         # 当时就还原了
        self.assertEqual(self.signs([66, 67, 69, 67, 77, 67, 64, 60]), [])                         # 别的八度不管
        self.assertEqual(self.signs([65, 67, 69, 67, 66, 67, 64, 60], fifths=1), [(4, "sharp")])
        self.assertEqual(self.signs([66, 67, 69, 67, 60, 60, 60, 60, 65]), [])                     # 隔了一小节


class BeamTest(unittest.TestCase):
    def test_join_and_break(self):
        document, names = song([60, 62, 64, 65, 67, 69, 71, 72], "eighth")
        beams = lambda: " ".join((document.notes[n].findtext("beam") or "-")[0] for n in names)
        self.assertEqual(beams(), "b e b e b e b e")
        document.join_beams(names[:4])
        self.assertEqual(beams(), "b c c e b e b e")
        document.join_beams([names[2]])      # 从这个音断开
        self.assertEqual(beams(), "b e b e b e b e")
        document.join_beams([names[2]])
        self.assertEqual(beams(), "b c c e b e b e")
        document.join_beams(names[3:6])      # 从别的组里拿过来
        self.assertEqual(beams(), "b c e b c e b e")
        document.join_beams(names[3:6])
        self.assertEqual(beams(), "b c e - - - b e")

    def test_only_short_notes(self):
        document, names = song([60, 62, 64])
        with self.assertRaises(EditError):
            document.join_beams(names)
        with self.assertRaises(EditError):
            document.join_beams(names[:1])


if __name__ == "__main__":
    unittest.main()
