"""贴成两倍长或者一半长。"""
import unittest

from choir_singer import scaled
from choir_singer.blank import HIGH, make
from choir_singer.document import Document, EditError


class ScaledTest(unittest.TestCase):
    def setUp(self):
        self.d = Document(make((("Soprano", HIGH),), bars=4))

        def fill(d):
            name = d.measure(0, 0).find("note").get("id")
            for letter, value, dots in ("C", "quarter", 1), ("D", "eighth", 0), ("E", "quarter", 0):
                name = d.around(d.write_note(name, letter, value, dots)[0], 1)
            d.triplet(d.event(d.measure(0, 0).findall("note")[2].get("id"))[3].notes[0].get("id"), 3)
            return []
        self.d.change(fill, self.d)
        self.names = [n.get("id") for n in self.d.measure(0, 0).findall("note")][:5]

    def paste(self, m, times):
        name = self.d.measure(0, m).find("note").get("id")
        clip = self.d.copy(self.names)
        self.d.change(lambda d: d.paste(name, scaled.lanes(clip, times)), self.d)
        return [(n.findtext("pitch/step") or "-", n.findtext("type"), len(n.findall("dot")), n.find("time-modification") is not None)
                for k in (m, m + 1) if self.d.measure(0, k) is not None for n in self.d.measure(0, k).findall("note")]

    def test_double(self):
        self.assertEqual(self.paste(1, 2)[:6], [("C", "half", 1, False), ("D", "quarter", 0, False), ("E", "quarter", 0, True), ("-", "quarter", 0, True),
                                                ("-", "quarter", 0, True), ("-", "half", 0, False)])

    def test_half(self):
        self.assertEqual(self.paste(1, .5)[:5], [("C", "eighth", 1, False), ("D", "16th", 0, False), ("E", "16th", 0, True), ("-", "16th", 0, True), ("-", "16th", 0, True)])
        for m in range(4):
            self.assertEqual(self.d._long(0, m), 4)

    def test_too_short(self):
        with self.assertRaises(EditError):
            self.paste(1, 1 / 32)


if __name__ == "__main__":
    unittest.main()
