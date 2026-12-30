"""力度抄给别的声部。"""
import unittest

from choir_singer.check import best_shift, reach
from choir_singer.document import Document, EditError
from choir_singer.marks import add_line, marks, set_dynamic, share
from choir_singer.score import load_tree
from choir_singer.signatures import transpose


class ShareTest(unittest.TestCase):
    def setUp(self):
        self.doc = Document(load_tree("examples/evening-wind.musicxml"))
        self.bar = lambda p, m: [n.get("id") for n in self.doc.measure(p, m).findall("note") if n.find("pitch") is not None]
        self.found = lambda p: [(m.kind, m.text, m.start, m.end) for m in marks(self.doc, p) if m.kind in ("dynamics", "wedge")]

    def change(self, action):
        return self.doc.change(action, self.doc)

    def test_copied_and_replaced(self):
        names = self.bar(1, 2) + self.bar(1, 3)
        self.change(lambda d: set_dynamic(d, names, "pp"))
        self.change(lambda d: add_line(d, names, "crescendo"))
        self.change(lambda d: set_dynamic(d, self.bar(2, 2), "ff"))
        self.change(lambda d: add_line(d, self.bar(2, 1) + self.bar(2, 2), "diminuendo"))
        before, piano = [self.found(p) for p in range(4)], self.found(4)
        self.change(lambda d: share(d, names, [0, 1, 2, 3]) and names)
        inside = lambda found: [x for x in found if (2, 0) <= x[2] < (4, 0)]
        for p in 0, 2, 3:
            self.assertEqual(inside(self.found(p)), inside(before[1]))
            self.assertEqual([x for x in self.found(p) if x[2] < (1, 0)], [x for x in before[p] if x[2] < (1, 0)])
        self.assertEqual((self.found(1), self.found(4)), (before[1], piano))
        self.assertNotIn("diminuendo", [x[1] for x in self.found(2)])                # 伸进来的那条也去掉，不叠在一起
        again = [self.found(p) for p in range(4)]
        self.change(lambda d: share(d, names, [0, 1, 2, 3]) and names)               # 再抄一次还是一样
        self.assertEqual([self.found(p) for p in range(4)], again)

    def test_nothing_to_copy(self):
        with self.assertRaises(EditError):
            self.change(lambda d: share(d, self.bar(0, 3), [1]))
        self.change(lambda d: set_dynamic(d, self.bar(0, 3), "f"))
        self.change(lambda d: d.delete(self.bar(1, 3)))
        with self.assertRaises(EditError):   # 那一小节女低不唱
            self.change(lambda d: share(d, self.bar(0, 3), [1]))


class ReachTest(unittest.TestCase):
    def test_easiest_key(self):
        doc = Document(load_tree("examples/evening-wind.musicxml"))
        lines = lambda d: [x for x in d.score().lines if not x.piano]
        self.assertEqual(best_shift(lines(doc)), 0)
        self.assertFalse(any(low or high for _, low, high in reach(lines(doc))))
        most = next(n for n in range(1, 13) if any(high for *_, high in reach(lines(doc), n)))
        doc.change(lambda d: transpose(d, most + 2), doc)
        self.assertTrue(any(high for *_, high in reach(lines(doc))))
        best = best_shift(lines(doc))
        self.assertLess(best, 0)
        self.assertGreaterEqual(best, -3)
        self.assertFalse(any(high for *_, high in reach(lines(doc), best)))


if __name__ == "__main__":
    unittest.main()
