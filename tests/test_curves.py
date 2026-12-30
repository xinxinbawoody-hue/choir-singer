"""延音线和连音线：和弦里的分得开，拖过的记得住。"""
import unittest
import xml.etree.ElementTree as ET

from choir_singer import curves
from choir_singer.document import Document


def note(step, octave, tie, chord=False, slur=""):
    ties = "".join(f'<tie type="{x}"/>' for x in tie.split())
    tied = "".join(f'<tied type="{x}"/>' for x in tie.split()) + (f'<slur type="{slur}" number="1"/>' if slur else "")
    return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>{octave}</octave></pitch><duration>4</duration>{ties}<voice>1</voice>"
            f"<type>whole</type><notations>{tied}</notations></note>")


def score(*bars):
    begin = "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
    text = "".join(f'<measure number="{k + 1}">{begin if not k else ""}{bar}</measure>' for k, bar in enumerate(bars))
    return Document(ET.fromstring(f'<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list><part id="P1">{text}</part></score-partwise>'))


def drawn(name, start, end, y, up, more=""):
    a, b = (y - 153, y - 105) if up else (y + 107, y + 155)
    return f'<g id="{name}" class="tie{more}" data-startid="#{start}" data-endid="#{end}">\n<path d="M1000,{y} C1400,{a} 2600,{a} 3000,{y} C2600,{b} 1400,{b} 1000,{y}" stroke-width="9" />\n</g>'


class CurvesTest(unittest.TestCase):
    def setUp(self):
        self.doc = score(note("G", 4, "start") + note("A", 4, "start", True) + note("B", 4, "start", True), note("G", 4, "stop") + note("A", 4, "stop", True) + note("B", 4, "stop", True))
        self.names = [n.get("id") for n in self.doc.root.iter("note")]

    def test_chord_ties_are_apart(self):
        """二度挨着的两条朝同一边，外面那条鼓得更高，中间差得比一条线粗。"""
        a, b, c, d, e, f = self.names
        svg = "".join(f'<g id="{x}" class="note"></g>' for x in self.names) + drawn("t1", c, f, 900, True) + drawn("t2", b, e, 990, True) + drawn("t3", a, d, 1080 + 90, False)
        found = curves.find(curves.shape(svg, curves.read(self.doc.root)))
        top, inner, low = (found["tie", x, y, "whole"][3] for x, y in ((c, f), (b, e), (a, d)))
        self.assertGreater(inner - top, .7 * curves.SPACE)
        self.assertGreater(low, 1170)
        self.assertLess(inner, 990)

    def test_moved_by_hand(self):
        a, *_, d, _, _ = self.names
        svg, key = "".join(f'<g id="{x}" class="note"></g>' for x in self.names) + drawn("t3", a, d, 1000, False), ("tie", a, d, "whole")
        plain = curves.find(curves.shape(svg, curves.read(self.doc.root)))[key]
        curves.move(self.doc, key, (10, 5, 0, 0, 0))
        curves.move(self.doc, key, (0, 0, -10, 0, -10))
        moved = curves.find(curves.shape(svg, curves.read(self.doc.root)))[key]
        self.assertEqual((moved[0] - plain[0], moved[1] - plain[1], moved[4] - plain[4], moved[5]), (180, -90, -180, plain[5]))
        self.assertAlmostEqual(moved[3] - plain[3], 180 - 45, delta=3)
        again = Document(ET.fromstring(ET.tostring(self.doc.root)))          # 存了再打开还在
        self.assertEqual(curves.read(again.root)[0], {key[:3]: (10, 5, -10, 0, -10)})
        curves.move(self.doc, key, None)
        self.assertEqual(curves.read(self.doc.root)[0], {})
        self.assertNotIn("moved", ET.tostring(self.doc.root, encoding="unicode"))

    def test_positions_of_other_programs_are_left_alone(self):
        tied = next(self.doc.root.iter("tied"))
        tied.set("relative-y", "40")
        self.assertEqual(curves.read(self.doc.root)[0], {})

    def test_after_a_line_break(self):
        """换行断开的线：前一段只跟着头走，后一段只跟着尾走。"""
        a, *_, d, _, _ = self.names
        curves.move(self.doc, ("tie", a, d), (10, 0, 0, 20, 0))
        svg = f'<g id="{a}" class="note"></g><g id="{d}" class="note"></g>' + drawn("t", a, d, 1000, False) + drawn("t", a, d, 5000, False, " id-t spanning").replace('id="t" ', "", 1)
        found = curves.find(curves.shape(svg, curves.read(self.doc.root)))
        self.assertEqual({k[3] for k in found}, {"first", "last"})
        self.assertEqual(found["tie", a, d, "first"][:2] + found["tie", a, d, "first"][4:], (1180, 1000, 3000, 1000))
        self.assertEqual(found["tie", a, d, "last"][:2] + found["tie", a, d, "last"][4:], (1000, 5000, 3000, 4640))

    def test_loose_ties(self):
        """接到别的谱上去的延音线，不能去接后面不相干的音。"""
        doc = score(note("C", 5, "start") + note("E", 5, "start", True), note("C", 5, "stop"), note("E", 4, "stop"))
        curves.loose(doc.root)
        self.assertEqual([x.get("type") for x in doc.root.iter("tied")], ["start", "let-ring", "stop"])

    def test_flip_and_delete(self):
        a, *_, d, _, _ = self.names
        curves.flip(self.doc, ("tie", a, d), True)
        self.assertEqual(self.doc.notes[a].find("notations/tied").get("orientation"), "over")
        curves.drop(self.doc, ("tie", a, d))
        self.assertIsNone(self.doc.notes[a].find("tie"))
        self.assertIsNone(self.doc.notes[d].find("tie"))
        slurred = score(note("C", 5, "", slur="start"), note("E", 5, "", slur="stop"))
        a, d = (n.get("id") for n in slurred.root.iter("note"))
        curves.drop(slurred, ("slur", a, d))
        self.assertIsNone(slurred.root.find(".//slur"))


if __name__ == "__main__":
    unittest.main()
