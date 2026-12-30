"""同一行谱上写两个声部：写、换过去、删掉，唱的时候歌词怎么算。"""
import unittest
from fractions import Fraction as F
from pathlib import Path

from choir_singer import layers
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
        d.change(layers.swap, d, chosen)     # 换回去
        self.assertEqual(layers.voices(d, 0, 0, "1"), ["1"])

    def test_a_rest_can_be_hidden(self):
        d = self.d
        self.write(0, 0, 2, "half")
        rest = d.events(d.measure(0, 0), "2")[-1].notes[0]
        d.change(layers.delete, d, [rest.get("id")])
        self.assertEqual(d.events(d.measure(0, 0), "2")[-1].notes[0].get("print-object"), "no")
        self.write(0, 2, 1, "quarter")       # 藏起来的地方照样能写
        self.assertEqual(self.voice(0, 1)[1], (2, 1, ["F"]))


if __name__ == "__main__":
    unittest.main()
