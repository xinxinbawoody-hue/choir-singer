"""把合唱并成钢琴缩谱；换页；图片。"""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from choir_singer import drawing, reduce
from choir_singer.blank import HIGH, LOW, make
from choir_singer.document import Document, EditError
from choir_singer.score import load_tree, read_tree

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


def heard(document):
    """人声的音，和缩谱里的音。"""
    lines = read_tree(document.root).lines
    note = lambda n: (round(n.start, 3), round(n.end, 3), n.midi)
    return {note(n) for line in lines if not line.piano for n in line.notes}, {note(n) for n in lines[-1].notes}


class ReduceTest(unittest.TestCase):
    def add(self, d):
        lost = []
        d.change(lambda: (lost.append(reduce.add(d, "Reduction")), [])[1])
        self.assertEqual(lost, [0])
        for m in range(len(d.parts[0].findall("measure"))):
            self.assertEqual(d._long(len(d.parts) - 1, m), d._long(0, m))

    def test_every_note_of_the_choir_is_there(self):
        d = Document(load_tree(EXAMPLE))
        many = len(d.parts)
        self.add(d)
        sung, played = heard(d)
        self.assertEqual(sung, played)
        self.assertEqual(read_tree(d.root).lines[-1].name, "Reduction")
        self.add(d)                          # 再做一次是换掉，不是再加一个
        self.assertEqual(len(d.parts), many + 1)

    def test_different_rhythms_and_triplets(self):
        d = Document(make((("Soprano", HIGH), ("Alto", HIGH), ("Mezzo", HIGH), ("Bass", LOW)), bars=2))
        rest = lambda p, m=0, k=0: d.measure(p, m).findall("note")[k].get("id")
        for p, notes in enumerate((("whole",), ("half", "half"), ("quarter", "half", "quarter"), ("half",))):
            for k, value in enumerate(notes):
                d.change(d.write_note, rest(p, 0, k), "CEGC"[p], value)
        d.change(d.triplet, d.measure(3, 0).find("note").get("id"))
        self.add(d)
        starts = lambda notes: {(a, midi) for a, _, midi in notes}
        sung, played = heard(d)
        self.assertEqual(starts(sung), starts(played))
        self.assertEqual({n.findtext("voice") for n in d.measure(4, 0).findall("note")}, {"1", "2", "5"})

    def test_there_must_be_voices(self):
        d = Document(make((("Piano", None),), bars=2))
        with self.assertRaises(EditError):
            d.change(lambda: reduce.add(d, "Reduction"))


class PagesTest(unittest.TestCase):
    def test_a_page_break_comes_and_goes(self):
        d = Document(make((("Soprano", HIGH), ("Bass", LOW)), bars=6))
        name = d.measure(0, 1).find("note").get("id")
        d.change(d.toggle_break, name, True)
        self.assertEqual((d.xml.pages(), d.xml.breaks()), ({2}, {2}))
        d.change(d.toggle_break, name)       # 换页变成换行
        self.assertEqual((d.xml.pages(), d.xml.breaks()), (set(), {2}))
        d.change(d.toggle_break, name)
        self.assertEqual((d.xml.pages(), d.xml.breaks()), (set(), set()))

    def test_every_page_becomes_a_picture(self):
        from types import SimpleNamespace as Fake
        pages = [(Fake(width=100, height=140, systems=[], big=1), [])] * 2
        heads = [(50, 20, 10, "middle", "Title", False, (None, None))]
        first, second = drawing.page_pictures(pages, heads, (None, None))
        self.assertEqual(first.size, (200, 280))
        self.assertLess(first.convert("L").getextrema()[0], 100)         # 标题只在第一页
        self.assertEqual(second.convert("L").crop((0, 90, 200, 280)).getextrema(), (255, 255))
        self.assertLess(second.convert("L").crop((0, 0, 200, 90)).getextrema()[0], 100)              # 上面有页数
        only, = drawing.page_pictures(pages[:1], [], (None, None))
        self.assertEqual(only.convert("L").getextrema(), (255, 255))     # 只有一页就不写
        with tempfile.TemporaryDirectory() as folder:
            drawing.save(first, Path(folder) / "a.png")
            with Image.open(Path(folder) / "a.png") as saved:
                self.assertEqual(saved.size, (200, 280))
