"""贴成两倍长或者一半长。"""
import unittest

from choir_singer import scaled
from choir_singer.blank import HIGH, make
from choir_singer.document import Document, EditError, midi_of
from choir_singer.score import load_tree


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


class PastTheEndTest(unittest.TestCase):
    def test_bars_are_added(self):
        """在最后几小节再写一遍、贴得比谱子长：自动加小节。"""
        for parts in (0,), (0, 1, 2):
            d = Document(load_tree("examples/evening-wind.musicxml"))
            count = lambda: len(d.parts[0].findall("measure"))
            bar = lambda p, m: [n.get("id") for n in d.measure(p, m).findall("note")]
            heights = lambda p, m: [midi_of(n) for n in d.measure(p, m).findall("note") if n.find("pitch") is not None]
            last = count() - 1
            names = [n for p in parts for m in (last - 1, last) for n in bar(p, m)]
            wanted = [heights(p, m) for p in parts for m in (last - 1, last)]
            d.change(lambda x: x.repeat(names), d)
            self.assertEqual(count(), last + 3)
            self.assertEqual([heights(p, m) for p in parts for m in (last + 1, last + 2)], wanted)
            clip = d.copy(names)
            d.change(lambda x: x.paste(bar(0, last + 2)[0], clip), d)
            self.assertEqual(count(), last + 4)
            self.assertEqual({len(part.findall("measure")) for part in d.parts}, {last + 4})


if __name__ == "__main__":
    unittest.main()
