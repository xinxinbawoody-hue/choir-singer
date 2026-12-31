"""同一行谱上写两个声部：写、换过去、删掉，唱的时候歌词怎么算。"""
import copy
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction as F
from pathlib import Path

from choir_singer import engraving, guess, layers
from choir_singer.document import Document, pitch_of
from choir_singer.score import load_tree

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


class LayersTest(unittest.TestCase):
    def setUp(self):
        self.d = Document(load_tree(EXAMPLE))
        self.low = self.d.clef(0, 0, "1")

    def voice(self, m, k, p=0, staff="1"):
        d, names = self.d, layers.voices(self.d, p, m, staff)
        unit = d.divisions(p, m)
        return [(F(e.start, unit), F(e.length, unit), [pitch_of(n)[0] for n in e.notes if n.find("pitch") is not None]) for e in d.events(d.measure(p, m), names[k])]

    def write(self, m, at, up, value, p=0, staff="1"):
        return self.d.change(layers.write, self.d, p, m, staff, F(at), self.d.clef(p, m, staff) + up, value)

    def test_the_second_voice_goes_on_into_the_next_bar(self):
        before = self.voice(1, 0)
        self.assertEqual(len(layers.voices(self.d, 0, 1, "1")), 1)
        self.write(0, 2, 2, "whole")         # 后面那个小节里还没有第二个声部
        self.assertEqual(self.voice(0, 1)[-1], (2, 2, ["G"]))
        self.assertEqual(self.voice(1, 1), [(0, 2, ["G"]), (2, 2, [])])
        self.assertEqual(self.voice(1, 0), before)
        name = next(n.get("id") for n in self.d.measure(0, 0).findall("note") if n.findtext("voice") == layers.voices(self.d, 0, 0, "1")[1] and n.find("pitch") is not None)
        self.d.change(lambda d: d.repeat([name]), self.d)
        self.assertIn(["G"], [notes for *_, notes in self.voice(1, 1)])

    def test_the_first_voice_stays_as_it_is(self):
        before = self.voice(0, 0)
        self.write(0, 0, 2, "half")
        self.assertEqual(self.voice(0, 0), before)
        self.assertEqual(self.voice(0, 1), [(0, 2, ["G"]), (2, 2, [])])
        self.write(0, 3, 1, "half")          # 连到下一小节
        self.assertEqual(self.voice(1, 1)[0], (0, 1, ["F"]))
        self.d.score()

    def test_an_empty_second_voice_goes_away(self):
        xml = [x.tag for x in self.d.measure(0, 0)]
        name = self.write(0, 0, 2, "half")
        self.d.change(layers.delete, self.d, name)
        self.assertEqual(layers.voices(self.d, 0, 0, "1"), ["1"])
        self.assertEqual([x.tag for x in self.d.measure(0, 0)], xml)

    def test_the_piano_right_hand_can_have_two_voices(self):
        left = self.voice(0, 0, 4, "2")
        name = self.write(0, 1, 9, "half", 4)
        self.assertEqual([self.voice(0, 1, 4), self.voice(0, 0, 4, "2")], [[(0, 1, []), (1, 2, ["G"]), (3, 1, [])], left])
        self.d.change(layers.delete, self.d, name)
        self.assertEqual([len(layers.voices(self.d, 4, 0, "1")), self.voice(0, 0, 4, "2")], [1, left])

    def test_the_lower_note_of_a_chord_is_split_off_and_shares_the_word(self):
        d = self.d
        first = d.measure(0, 0).find("note").get("id")
        word = d.lyric(first)
        d.change(d.add_above, first, "E")
        chosen = d.change(layers.swap, d, [first])
        self.assertEqual([self.voice(0, 0)[0][2], self.voice(0, 1)[0][2]], [["E"], ["B"]])
        self.assertEqual(d.lyric(d.events(d.measure(0, 0), "1")[0].notes[0].get("id")), word)
        lines = [line for line in d.score().lines if line.key.startswith("P1")]
        self.assertEqual([line.notes[0].lyric for line in lines], [word[0]] * 2)
        d.change(layers.swap, d, chosen)     # 再换：两个音对调，一个也不丢
        self.assertEqual([self.voice(0, 0)[0][2], self.voice(0, 1)[0][2]], [["B"], ["E"]])

    def picture(self):
        """每个声部里有什么音：(小节, 声部, 开始, 长短, 音名, 歌词, 延音线, 连音线)。"""
        d = self.d
        return [(m, v, e.start, e.length, sorted(pitch_of(n)[0] for n in e.notes if n.find("pitch") is not None), [x.findtext("text") for n in e.notes for x in n.findall("lyric")],
                 sorted(x.get("type") for n in e.notes for x in n.findall("tie")), sorted(x.get("type") for n in e.notes for x in n.findall("notations/slur")))
                for m in range(4) for v in layers.voices(d, 0, m, "1") for e in d.events(d.measure(0, m), v) if not e.rest]

    def test_two_voices_trade_places(self):
        """另一个声部同时也有音：两边对换，一个音也不少；延音线过了小节线，连着的一起走。再换一次就和原来一样。"""
        d = self.d
        self.write(0, 0, 0, "half"), self.write(0, 2, 1, "half"), self.write(1, 0, 1, "half")
        high = [n.get("id") for n in d.measure(0, 0).findall("note") if n.findtext("voice") == "1"]
        low = [n.get("id") for m in (0, 1) for n in d.measure(0, m).findall("note") if n.findtext("voice") == "2" and n.find("pitch") is not None]
        d.change(d.tie, low[1:3])
        d.change(d.slur, low[:2])
        start = d.version
        before, notes, look = self.picture(), sorted(pitch_of(n) for n in d.root.iter("note") if n.find("pitch") is not None), d.score()
        self.assertEqual([layers.layer_of(d, n) for n in (high[0], low[0])], [0, 1])
        for pick in ([low[1]], [low[2]], low, high):
            chosen = d.change(layers.swap, d, pick)
            self.assertEqual(sorted(pitch_of(n) for n in d.root.iter("note") if n.find("pitch") is not None), notes)
            self.assertNotEqual(self.picture(), before)
            self.assertEqual({layers.layer_of(d, n) for n in chosen}, {1 if pick is high else 0})
            self.assertEqual(sum("start" in x[6] for x in self.picture()), sum("start" in x[6] for x in before))
            if len(pick) > 1:
                d.change(layers.swap, d, chosen)
                self.assertEqual(self.picture(), before)
            d.go_to(start)                   # 撤回
            self.assertEqual(self.picture(), before)
        self.assertEqual([len(line.notes) for line in d.score().lines], [len(line.notes) for line in look.lines])

    def test_a_rest_can_be_hidden(self):
        d = self.d
        self.write(0, 0, 2, "half")
        rest = d.events(d.measure(0, 0), "2")[-1].notes[0]
        d.change(layers.delete, d, [rest.get("id")])
        self.assertEqual(d.events(d.measure(0, 0), "2")[-1].notes[0].get("print-object"), "no")
        self.write(0, 2, 1, "quarter")       # 藏起来的地方照样能写
        self.assertEqual(self.voice(0, 1)[1], (2, 1, ["F"]))


class OneRowOfWordsTest(unittest.TestCase):
    """同一行谱上两个声部的歌词：一样的只写一遍，不一样的才分两行。"""

    def document(self, high, low):
        """两个声部各四个四分音符。没有词的写 None，休止写 0。"""
        def voice(words, number, step):
            return "".join(f"<note>{'<rest/>' if w == 0 else f'<pitch><step>{step}</step><octave>3</octave></pitch>'}<duration>1</duration><voice>{number}</voice><type>quarter</type>"
                           + (f'<lyric number="1"><syllabic>single</syllabic><text>{w}</text></lyric>' if w else "") + "</note>" for w in words)
        return Document(ET.fromstring(
            '<score-partwise version="3.1"><part-list><score-part id="P1"><part-name>Bass</part-name></score-part></part-list><part id="P1"><measure number="1">'
            "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>F</sign><line>4</line></clef></attributes>"
            + voice(high, 1, "E") + "<backup><duration>4</duration></backup>" + voice(low, 2, "C") + "</measure></part></score-partwise>"))

    def printed(self, d):
        """[(第几行, 字)]，先第一个声部，再第二个。"""
        root = copy.deepcopy(d.root)
        engraving.tidy(root)
        return [(x.get("number"), x.findtext("text")) for x in root.iter("lyric")]

    def test_the_same_words_are_printed_once(self):
        self.assertEqual(self.printed(self.document(["me", "know", "there", 0], ["Me", "know", "there.", "I"])), [("1", "me"), ("1", "know"), ("1", "there"), ("1", "I")])

    def test_different_words_get_their_own_row(self):
        self.assertEqual([row for row, _ in self.printed(self.document(["a", "b", "c", "d"], ["a", "x", "y", "z"]))], list("11112222"))

    def test_only_the_phrase_that_differs_goes_down(self):
        self.assertEqual(self.printed(self.document([0, "b", 0, "d"], [0, "x", 0, "d"])), [("1", "b"), ("1", "d"), ("2", "x")])

    def test_changing_a_shared_word_changes_both_singers(self):
        d = self.document(["me", "know", "there", 0], ["me", "know", "there", 0])
        high, low = ([n.get("id") for n in d.root.iter("note") if n.findtext("voice") == v] for v in "12")
        d.set_lyric(high[1], "see")
        self.assertEqual(d.lyric(low[1])[0], "see")
        d.set_lyric(low[2], "here")          # 只改下面的：从此两个声部不一样
        self.assertEqual((d.lyric(high[2])[0], d.lyric(low[2])[0]), ("there", "here"))
        self.assertEqual(len(self.printed(d)), 6)

    def test_guesses_are_not_written_twice(self):
        d = self.document(["me", "know", "there", 0], [None, None, None, "I"])
        sung = lambda: [[(n.lyric, n.start) for n in line.notes] for line in d.score().lines]
        before = sung()
        found = {n.ref: (n.lyric, n.joined) for line in d.score().lines for n in line.notes if n.guessed}
        self.assertEqual(len(found), 3)
        self.assertEqual(guess.write(d, found), 0)
        self.assertEqual((sung(), len(list(d.root.iter("lyric")))), (before, 4))

    def test_first_line_keeps_the_voices(self):
        """第一行谱：S 空着也要画，合写的 SA 空着就收起来。没有单独的 S、A 时，SA 就是真正的声部。"""
        bar = '<measure><note><rest measure="yes"/><duration>4</duration><voice>1</voice></note></measure>'

        def kept(*names):
            root = ET.fromstring("<score-partwise><part-list>" + "".join(f'<score-part id="{n}"><part-name>{n}</part-name></score-part>' for n in names) + "</part-list>"
                                 + "".join(f'<part id="{n}">{bar}</part>' for n in names) + "</score-partwise>")
            engraving._first_line(root)
            return [p.get("id") for p in root.findall("part") if p.find("measure/note/grace") is not None]
        self.assertEqual(kept("Soprano", "Alto", "SA", "TB", "Piano"), ["Soprano", "Alto", "TB", "Piano"])
        self.assertEqual(kept("SA", "TB"), ["SA", "TB"])


if __name__ == "__main__":
    unittest.main()