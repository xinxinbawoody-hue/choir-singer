"""歌词下面的发音提示。"""
import unittest
import xml.etree.ElementTree as ET

from choir_singer import hints
from choir_singer.document import Document
from choir_singer.engraving import Engraver
from choir_singer.paper import Paper
from choir_singer.reading import toned
from choir_singer.score import Note
from choir_singer.spacing import Spacing


def line(words, latin="english"):
    """一个音一个字，减号结尾的和后面是一个词。"""
    pieces = words.split()
    notes = [Note(i * .5, i * .5 + .5, 60, x.strip("-"), joined=i > 0 and pieces[i - 1].endswith("-"), ref=str(i)) for i, x in enumerate(pieces)]
    found = hints.of_line(notes, latin)
    return " ".join(found.get(str(i), "?") for i in range(len(notes)))


class HintsTest(unittest.TestCase):
    def test_mixed_lyrics(self):
        ns = [Note(i, i + 1, 60, words, ref=str(i)) for i, words in enumerate("さ 月=つき ー 你好 卡拉OK 你 20 你".split())]
        self.assertEqual(list(hints.of_line(ns, "english").values()), ["sɑ", "tsuki", "nǐ hǎo", "kǎ lā", "nǐ", "er ling", "nǐ"])

    def test_pinyin_has_tones(self):
        self.assertEqual(line("晚 风 静 静 地 长 大 着 绿"), "wǎn fēng jìng jìng de zhǎng dà zhe lǜ")
        self.assertEqual(line("地=di 女 银 行"), "dì nǚ yín háng")
        self.assertEqual(toned("一行行"), ["yī", "háng", "háng"])

    def test_words_are_cut_where_they_are_written(self):
        self.assertEqual(line("Moon- light rests up- on your sing- ing soft- ly"), "mun laɪt rɛsts əp ɑn jɔr sɪŋ ɪŋ sɔft li")
        self.assertEqual(line("ri- ri- rise the end"), "raɪ raɪ raɪz ði ɛnd")
        self.assertEqual(line("Sanc- tus Do- mi- nus", "latin"), "sɑnk tus dɔ mi nus")

    def test_every_sound_has_a_sign(self):
        from choir_singer.lyrics import english_words
        self.assertFalse({p for ways in list(english_words().values())[::50] for way in ways for p in way} - set(hints.IPA))

    def test_they_are_drawn_below_the_words(self):
        measure = ('<measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>' +
                   "".join(f'<note><pitch><step>C</step><octave>5</octave></pitch><duration>2</duration><type>half</type><lyric><text>{x}</text></lyric></note>' for x in ("晚", "wind")) + "</measure>")
        document = Document(ET.fromstring(f'<score-partwise><part-list><score-part id="P"><part-name>S</part-name></score-part></part-list><part id="P">{measure}</part></score-partwise>'))
        found, engraver = hints.of_score(document.score(), "english"), Engraver()
        self.addCleanup(engraver.close)
        self.assertEqual(sorted(found.values()), ["wǎn", "wɪnd"])
        drawn = []
        for given in {}, found:
            look = Spacing().options + (("hints", given),), "#000000", "#FFFFFF", (None, None), Paper().units
            kind, _, pages = engraver.wait_for(engraver.ask_print(document.xml, look))
            self.assertEqual(kind, "print")
            (page, ((drawing, _),)), = pages
            drawn.append((page.systems[0].hems[0], {piece[0]: (y, piece[1]) for _, y, _, pieces in drawing.texts for piece in pieces}))
        (plain, _), (deep, words) = drawn
        self.assertGreater(deep, plain + 10)
        self.assertGreater(words["wɪnd"][0], words["wind"][0])
        self.assertLess(words["wɪnd"][1], words["wind"][1])
        self.assertNotIn("wɪnd", "".join(document.xml.text()))           # 谱子没有改


if __name__ == "__main__":
    unittest.main()
