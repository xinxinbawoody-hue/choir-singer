"""整个小节复制粘贴，弱起和不完全的最后一小节。"""
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from choir_singer import bars, blank, pickup
from choir_singer.check import _split
from choir_singer.document import Document, EditError
from choir_singer.marks import _write_line, loose, marks, set_dynamic
from choir_singer.score import fill_empty, load_tree, read_tree
from choir_singer.signatures import _length

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


def sounds(document, p, first, last):
    """这几个小节里的音：[(第几小节, 从哪里开始, 多长, 音高)]。"""
    found = []
    for m in range(first, last + 1):
        measure, unit = document.measure(p, m), document.divisions(p, m)
        for voice in sorted({n.findtext("voice") or "1" for n in measure.findall("note")}):
            found += [(m - first, Fraction(e.start, unit), Fraction(e.length, unit), [(n.findtext("pitch/step"), n.findtext("pitch/octave")) for n in e.notes])
                      for e in document.events(measure, voice) if not e.rest]
    return found


class BarsTest(unittest.TestCase):
    def setUp(self):
        self.d = Document(load_tree(EXAMPLE))
        self.rows = len(self.d.table())

    def paste(self, row, first, clip):
        found = []
        self.d.change(lambda: (found.append(bars.paste_bars(self.d, row, first, clip)), bars.names(self.d, found[0]))[1])
        self.assertEqual(read_tree(self.d.root).warnings, [])
        return found[0]

    def test_bars_are_copied_with_their_dynamics(self):
        d = self.d
        d.change(set_dynamic, d, [d.measure(0, 1).find("note").get("id")], "ff")
        clip, before = bars.copy_bars(d, (0, self.rows - 1, 1, 2)), [sounds(d, p, 1, 2) for p in range(len(d.parts))]
        self.assertEqual(self.paste(0, 5, clip), (0, self.rows - 1, 5, 6))
        self.assertEqual([sounds(d, p, 5, 6) for p in range(len(d.parts))], before)
        loud = lambda m: [mark.text for mark in marks(d, 0) if mark.kind == "dynamics" and mark.start[0] == m]
        self.assertEqual((loud(5), loud(1)), (["ff"], ["ff"]))
        self.paste(0, 5, clip)               # 再贴一次，记号不会变成两个
        self.assertEqual(loud(5), ["ff"])

    def test_lines_make_room_for_pasted_bars(self):
        d, row = self.d, self.rows - 1
        p, staff = d.table()[row]
        d.change(bars.delete_bars, d, (row, row, 0, len(d.parts[p].findall("measure")) - 1))
        for start, end in (((0, 0), (1, 0)), ((2, 1), (6, 0))):
            d.change(lambda: _write_line(d, p, staff, "pedal", "pedal", *((m, Fraction(b)) for m, b in (start, end))) or [])
        self.paste(row, 3, bars.copy_bars(d, (row, row, 0, 0)))
        self.assertEqual([(x.start, x.end) for x in marks(d, p) if x.kind == "pedal"], [((0, 0), (1, 0)), ((2, 1), (3, 0)), ((3, 0), (3, 4)), ((4, 0), (6, 0))])

    def test_a_line_squeezed_to_nothing_leaves_with_its_bar(self):
        d = self.d
        d.change(lambda: _write_line(d, 0, "1", "wedge", "crescendo", (1, Fraction(0)), (2, Fraction(0))) or [])
        before = [mark for mark in marks(d, 0) if mark.kind == "wedge"]
        d.change(d.delete_measure, d.measure(0, 1).find("note").get("id"))
        self.assertEqual((len([mark for mark in marks(d, 0) if mark.kind == "wedge"]), loose(d, 0)), (len(before) - 1, []))

    def test_a_hairpin_stays_where_it_is_when_triplets_change(self):
        d = self.d
        name = next(n.get("id") for n in d.measure(0, 1).findall("note") if n.findtext("type") == "quarter")
        _, _, _, event = d.event(name)
        at = Fraction(event.start, d.divisions(0, 1)) + Fraction(1, 2)
        d.change(d.triplet, name)
        before = len([x for x in marks(d, 0) if x.kind == "wedge"])
        d.change(lambda: _write_line(d, 0, "1", "wedge", "crescendo", (1, at), (2, Fraction(0))) or [])
        for action in (lambda: d.set_length(name, "quarter", 0), lambda: d.triplet(name)):
            d.change(action)
            found = [x.start for x in marks(d, 0) if x.kind == "wedge"]
            self.assertEqual((len(found), (1, at) in found), (before + 1, True))

    def test_bars_are_added_at_the_end(self):
        d, many = self.d, len(self.d.parts[0].findall("measure"))
        clip, before = bars.copy_bars(d, (0, 0, 0, 2)), sounds(d, 0, 0, 2)
        self.paste(1, many - 1, clip)
        self.assertEqual(len(d.parts[0].findall("measure")), many + 2)
        self.assertEqual(sounds(d, 1, many - 1, many + 1), before)

    def test_deleted_bars_are_empty_and_too_few_staves_say_so(self):
        d = self.d
        clip = bars.copy_bars(d, (0, self.rows - 1, 1, 1))
        d.change(bars.delete_bars, d, (0, 1, 1, 2))
        self.assertEqual(sounds(d, 0, 1, 2) + sounds(d, 1, 1, 2), [])
        self.assertTrue(sounds(d, 2, 1, 2))
        with self.assertRaises(EditError):
            self.paste(1, 0, clip)


class PickupTest(unittest.TestCase):
    def numbers(self, d):
        return [(x.get("number"), x.get("implicit")) for x in d.parts[-1].findall("measure")]

    def test_a_pickup_goes_in_front_and_comes_off_again(self):
        d = Document(load_tree(EXAMPLE))
        many, before = len(d.parts[0].findall("measure")), [sounds(d, p, 0, 3) for p in range(len(d.parts))]
        speed = [n.start for n in read_tree(d.root).lines[0].notes][:4]
        d.change(pickup.change, d, Fraction(1), None)
        self.assertEqual((pickup.lengths(d)[0], len(d.parts[0].findall("measure"))), (1, many + 1))
        self.assertEqual(self.numbers(d)[:2], [("0", "yes"), ("1", None)])
        self.assertEqual([sounds(d, p, 1, 4) for p in range(len(d.parts))], before)
        self.assertEqual((d.meter(0, 1), d.key(0, 1)), ((4, 4), d.key(0, 0)))
        later = [n.start for n in read_tree(d.root).lines[0].notes][:4]
        self.assertEqual(len({round(b - a, 6) for a, b in zip(speed, later)}), 1)
        d.change(d.write_note, d.measure(0, 0).find("note").get("id"), "G", "quarter")
        with self.assertRaises(EditError):   # 有音，不能再缩短
            d.change(pickup.change, d, Fraction(1, 2), None)
        d.change(pickup.change, d, None, None)
        self.assertEqual((pickup.lengths(d)[0], self.numbers(d)[0]), (None, ("1", None)))
        self.assertEqual(sounds(d, 0, 0, 0)[0][1], 3)
        d.change(pickup.change, d, Fraction(1), None)        # 前面空着三拍，直接去掉
        self.assertEqual((len(d.parts[0].findall("measure")), sounds(d, 0, 0, 0)[0][1]), (many + 1, 0))

    def test_writing_goes_on_after_a_tied_note(self):
        d = Document(blank.make(blank.KINDS["男声四部"], bars=3))
        at = d.measure(0, 0).find("note").get("id")
        for letter in "CDE":
            made, = d.change(d.write_note, at, letter, "quarter")
            at = d.after(made)[1]
        made, = d.change(d.write_note, at, "F", "quarter", 1)      # 过了小节线，后面半拍用延音线连着
        tail, at = d.after(made)
        self.assertEqual((d.event(tail)[1], d.event(tail)[3].start, d.event(at)[1]), (1, 0, 1))
        d.change(d.write_note, at, "G", "half")
        self.assertEqual([n.findtext("pitch/step") for m in range(2) for n in d.measure(0, m).iter("note") if n.find("pitch") is not None],
                         list("CDEFFG"))

    def test_long_notes_stay_tied_over_bars(self):
        """第一小节里就要写成两个音符的长音，过了小节线还连着；后来从中间切断，也不留半截延音线。"""
        d = Document(blank.make(blank.KINDS["男声四部"], bars=3))
        at = d.measure(0, 0).find("note").get("id")
        first, = d.change(d.write_note, at, "C", "16th", 1)
        long, = d.change(d.write_note, d.after(first)[1], "D", "whole", 1)
        tied = lambda kind: [n for n in d.notes.values() if any(t.get("type") == kind for t in n.findall("tie"))]
        self.assertEqual((len(tied("start")), len(tied("stop"))), (len(tied("stop")),) * 2)
        end, _ = d.after(long)
        self.assertEqual(d.event(end)[1], 1)
        self.assertEqual(Fraction(d.event(end)[3].end, d.divisions(0, 1)), 6 + Fraction(3, 8) - 4)
        d.change(d.write_rest, end, "quarter")
        self.assertEqual(len(tied("start")), len(tied("stop")))

    def test_hold_the_last_note(self):
        d = Document(blank.make(blank.KINDS["男声四部"], bars=1))
        first, = d.change(d.write_note, d.measure(0, 0).find("note").get("id"), "C", "half", 1)
        d.change(d.set_lyric, first, "la")
        d.change(d.add_above, first, "E")
        d.change(d.hold, first, "half")                 # 一拍在这一小节，一拍在新加的小节
        d.change(d.hold, first, "quarter")
        found = [(e.length, len(e.notes), e.rest) for m in range(2) for e in d.events(d.measure(0, m), "1")]
        unit = d.divisions(0, 0)
        self.assertEqual(found[:4], [(3 * unit, 2, False), (unit, 2, False), (unit, 2, False), (unit, 2, False)])
        self.assertEqual([sorted({n.midi for n in line.notes}) for line in d.score().lines], [[64], [60]])
        self.assertEqual([len(line.notes) for line in d.score().lines], [1, 1])
        self.assertEqual({tuple(t.get("type") for t in n.findall("notations/tied")) for n in d.notes.values() if n.find("pitch") is not None},
                         {("start",), ("stop", "start"), ("stop",)})

    def test_writing_rests(self):
        d = Document(blank.make(blank.KINDS["男声四部"], bars=2))
        shape = lambda m: [(e.start, e.length, e.rest) for e in d.events(d.measure(0, m), "1")]
        unit, last = d.divisions(0, 0), d.measure(0, 0).find("note").get("id")
        last, = d.change(d.write_rest, last, "quarter", 1)
        self.assertEqual(shape(0)[0], (0, 1.5 * unit, True))
        last, = d.change(d.write_note, d.after(last)[1], "C", "half")
        last, = d.change(d.write_rest, d.after(last)[1], "whole")   # 休止符只到小节末尾
        unit = d.divisions(0, 0)
        self.assertEqual(shape(0)[1], (1.5 * unit, 2 * unit, False))
        self.assertEqual((shape(0)[-1][:2], len(shape(1))), ((3.5 * unit, .5 * unit), 1))
        d.change(d.write_rest, d.around(last, -1), "half")          # 盖住写好的音
        self.assertTrue(all(rest for *_, rest in shape(0)))

    def test_the_first_note_suits_the_clef(self):
        for kind, octaves in (("男声四部", "4433"), ("女高、女低、男高、男低", "5543")):
            d = Document(blank.make(blank.KINDS[kind], bars=1))
            for p, octave in enumerate(octaves):
                made, = d.change(d.write_note, d.measure(p, 0).find("note").get("id"), "C", "quarter")
                self.assertEqual(d.notes[made].findtext("pitch/octave"), octave)

    def test_the_last_long_note_is_shortened(self):
        d = Document(blank.make(blank.KINDS["男声四部"], bars=3))
        last = d.measure(0, 2).find("note").get("id")
        d.change(d.write_note, last, "C", "whole")
        self.assertTrue(pickup.fits(d, 3))
        d.change(pickup.change, d, Fraction(1), Fraction(3))
        self.assertEqual(sounds(d, 0, 2, 2)[0][1:3], (0, 3))
        self.assertEqual(self.numbers(d), [("0", "yes"), ("1", None), ("2", "yes")])
        self.assertTrue(d.measure(0, 2).find("barline") is not None)
        self.assertTrue(_split([(0, 1), (0, 4), (0, 3)], 2, 4))
        first, = d.change(d.write_note, d.measure(1, 2).find("note").get("id"), "C", "quarter")
        d.change(d.write_note, d.around(first, 1), "C", "quarter")           # 第二拍也有音：缩不到一拍
        self.assertFalse(pickup.fits(d, 1))
        with self.assertRaises(EditError):
            d.change(pickup.change, d, Fraction(1), Fraction(1))

    def test_a_new_score_with_a_pickup(self):
        for meter, start in ((4, 4), Fraction(1)), ((6, 8), Fraction(1, 2)), ((3, 4), Fraction(3, 2)):
            for parts in blank.KINDS.values():
                d = Document(blank.make(parts, "送别", meter=meter, bars=5, start=start))
                self.assertEqual([_length(d, m) for m in (0, 1, 5)], [start, Fraction(4 * meter[0], meter[1]), Fraction(4 * meter[0], meter[1]) - start])
                score = read_tree(d.root)
                self.assertEqual((score.warnings, len(score.bars)), ([], 6))
                self.assertEqual(d.meter(0, 3), meter)


class NewBarTest(unittest.TestCase):
    def test_a_left_hand_that_reaches_into_the_upper_staff(self):
        """左手这一小节写在右手的谱上：后面加的空小节里，两条谱还是各写各的休止符。"""
        d = Document(blank.make(blank.KINDS["女高、女低、男高、男低和钢琴"], bars=3))
        p = len(d.parts) - 1
        for note in d.measure(p, 2).findall("note"):
            note.find("staff").text = "1" if note.findtext("staff") == "2" else "2"
        name = d.measure(p, 2).find("note").get("id")
        for where in (name, d.measure(p, 0).find("note").get("id")):
            d.change(d.add_measure, where)
            m = d.place[where][1] + 1
            self.assertEqual([(n.findtext("staff"), n.findtext("voice")) for n in d.measure(p, m).findall("note")], [("1", "1"), ("2", "5")])


class EmptyBarsTest(unittest.TestCase):
    def test_bars_with_nothing_in_them(self):
        """空小节里什么也没写、有的声部少几个小节：打开时补上休止符，才点得到。"""
        bar = '<measure number="%d">%s</measure>'
        head = "<attributes><divisions>2</divisions><time><beats>3</beats><beat-type>4</beat-type></time>%s</attributes>"
        note = "<note><pitch><step>C</step><octave>4</octave></pitch><duration>%d</duration><voice>1</voice></note>"
        root = ET.fromstring('<score-partwise><part-list><score-part id="A"><part-name>A</part-name></score-part><score-part id="B">'
                             '<part-name>B</part-name></score-part></part-list><part id="A">'
                             + bar % (0, head % "" + note % 2) + bar % (1, "<forward><duration>6</duration></forward>") + bar % (2, note % 6)
                             + '</part><part id="B">' + bar % (0, head % "<staves>2</staves>") + bar % (1, "") + "</part></score-partwise>")
        fill_empty(root)
        d = Document(root)
        self.assertEqual({d.place[n] for n in d.notes}, {(p, m) for p in (0, 1) for m in (0, 1, 2)})
        self.assertEqual([d._long(1, m) for m in range(3)], [1, 3, 3])
        self.assertEqual([n.findtext("staff") for n in d.measure(1, 2).iter("note")], ["1", "2"])
        self.assertIsNone(d.measure(0, 1).find("forward"))
        self.assertEqual(len([n for line in d.score().lines for n in line.notes]), 2)


if __name__ == "__main__":
    unittest.main()
