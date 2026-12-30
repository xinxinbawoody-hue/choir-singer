"""把和弦拆给几个声部。"""
import unittest

from choir_singer import explode
from choir_singer.blank import KINDS, make
from choir_singer.document import Document, EditError, midi_of


def chords(document, p, *written, value="quarter"):
    """在第 p 行写和弦，像 "G E C"，从高到低。返回写了哪些音。"""
    name, made = document.measure(p, 0).find("note").get("id"), []
    for word in written:
        letters = word.split()
        if letters == ["R"]:
            name = document.set_length(name, value)[0]
        else:
            name = document.write_note(name, letters[0], value)[0]
        made.append(name)
        for letter in letters[1:]:           # 加在最低的音下面
            low = document.add_above(name, letter)[0]
            while midi_of(document.notes[low]) > min(midi_of(n) for n in document.event(name)[3].notes if n is not document.notes[low]):
                low = document.move([low], octaves=-1)[0]
        name = document.around(name, 1)
    return made


def sung(document, p):
    return ["-" if e.rest else "".join(sorted(n.findtext("pitch/step") for n in e.notes)) for e in document.events(document.measure(p, 0), "1")]


class ExplodeTest(unittest.TestCase):
    def setUp(self):
        self.document = Document(make(next(x for x in KINDS.values() if len(x) == 5), bars=2))

    def split(self, *written, p=0):
        found = []
        self.document.change(lambda d: found.extend(chords(d, p, *written)) or [], self.document)
        return self.document.change(lambda d: explode.split(d, found), self.document)

    def test_top_to_bottom(self):
        chosen = self.split("G E C", "A F", "R", "B")
        self.assertEqual([sung(self.document, p) for p in range(3)], [["G", "A", "-", "B"], ["E", "F", "-", "B"], ["C", "F", "-", "B"]])
        self.assertEqual(sung(self.document, 3), ["-"])
        self.assertEqual(len(chosen), 9)
        self.document.score()

    def test_lyrics_go_along(self):
        d, found = self.document, []
        d.change(lambda d: found.extend(chords(d, 1, "G E")) or [], d)
        d.change(lambda d: d.set_lyric(found[0], "la") or [], d)
        d.change(lambda d: explode.split(d, found), d)
        self.assertEqual([[n.findtext("lyric/text") for n in d.measure(p, 0).findall("note")][0] for p in (0, 1, 2)], [None, "la", "la"])

    def test_from_the_piano(self):
        self.split("G E C", p=4)
        self.assertEqual([sung(self.document, p)[0] for p in range(3)], ["G", "E", "C"])
        self.assertEqual(sung(self.document, 4)[0], "CEG")

    def test_thirds_below(self):
        """给旋律加一条平行三度，再拆成两个声部。"""
        d, found = self.document, []
        d.change(lambda d: found.extend(chords(d, 0, "G", "R", "A")) or [], d)
        added = d.change(lambda d: d.add_moved(found, steps=-2), d)
        self.assertEqual(sung(d, 0), ["EG", "-", "AF", "-"])
        self.assertEqual(len(added), 2)
        d.change(lambda d: d.add_moved([found[0]], interval=(4, 7)), d)
        self.assertEqual(sung(d, 0)[0], "DEG")
        with self.assertRaises(EditError):
            d.change(lambda d: d.add_moved([found[1]], steps=2), d)

    def test_what_cannot_be_split(self):
        for p, written in (0, ("G",)), (3, ("G E",)):
            with self.assertRaises(EditError):
                self.split(*written, p=p)


if __name__ == "__main__":
    unittest.main()
