"""中文歌词在十六分音符下面也不叠在一起。"""
import unittest
import xml.etree.ElementTree as ET

import verovio

from choir_singer.drawing import ROOM
from choir_singer.engraving import read_svg, tidy

NOTE = ('<note id="n{i}"><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><type>16th</type>'
        '<lyric><text>{word}</text></lyric></note>')
SCORE = ('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>S</part-name></score-part></part-list><part id="P1">'
         '<measure number="1"><attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time>'
         '<clef><sign>G</sign><line>2</line></clef></attributes>{notes}</measure></part></score-partwise>')


class WideWords(unittest.TestCase):
    def test_no_overlap(self):
        root = tidy(ET.fromstring(SCORE.format(notes="".join(NOTE.format(i=i, word="歌") for i in range(16)))))
        self.assertEqual(root.findtext(".//text"), "歌" + ROOM)
        for space in 1.2, 2.2:               # 紧凑、适中
            tools = verovio.toolkit()
            tools.setOptions(dict(scale=40, breaks="none", lyricWordSpace=space, adjustPageWidth=True))
            tools.loadData(ET.tostring(root, encoding="unicode"))
            svg = tools.renderToSVG(1)
            size = max(float(e.get("font-size")[:-2]) for e in ET.fromstring(svg).iter() if e.get("font-size")) * .04
            xs = sorted(x for x, _ in read_svg(svg).words.values())
            self.assertEqual(len(xs), 16)
            self.assertGreaterEqual(min(b - a for a, b in zip(xs, xs[1:])), size)


if __name__ == "__main__":
    unittest.main()
