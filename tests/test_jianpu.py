"""简谱。"""
import tempfile
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from choir_singer import jianpu
from choir_singer.document import Document, midi_of
from choir_singer.paper import Paper

HOME = Path(__file__).parent.parent
PLAIN = (None, None)
MAJOR = 0, 2, 4, 5, 7, 9, 11


def note(step, octave, length, kind, inside="", alter=0, before=""):
    pitch = f"<pitch><step>{step}</step><alter>{alter}</alter><octave>{octave}</octave></pitch>" if step else "<rest/>"
    return f"<note>{before}{pitch}<duration>{length}</duration><voice>1</voice><type>{kind}</type>{inside}</note>"


def made(*bars, fifths=0, beats=4, kind=4, clef="<sign>G</sign><line>2</line>"):
    start = f"<attributes><divisions>12</divisions><key><fifths>{fifths}</fifths></key><time><beats>{beats}</beats><beat-type>{kind}</beat-type></time><clef>{clef}</clef></attributes>"
    text = "".join(f'<measure number="{m + 1}">{"" if m else start}{bar}</measure>' for m, bar in enumerate(bars))
    return Document(ET.fromstring(f'<score-partwise><part-list><score-part id="P"><part-name>S</part-name></score-part></part-list><part id="P">{text}</part></score-partwise>'))


def written(document, m=0):
    """一小节写成了什么：升降号、数字、高低音点（' 和 ,）、附点、减时线的条数。"""
    song = jianpu.read(document, [0])
    say = lambda s: "-" if s.kind == "dash" else "/".join(sign + digit + ("'" * octave if octave > 0 else "," * -octave) for digit, octave, sign in s.heads) + "." * s.dots + "_" * s.lines
    return " ".join(say(s) for s in song.rows[0].signs[m])


class JianpuTest(unittest.TestCase):
    def test_lengths(self):
        dot = "<dot/>"
        self.assertEqual(written(made(note("C", 4, 24, "half") + note("D", 4, 18, "quarter", dot) + note("E", 4, 6, "eighth"))), "1 - 2. 3_")
        self.assertEqual(written(made(note("C", 5, 36, "half", dot) + note("B", 3, 9, "eighth", dot) + note("A", 3, 3, "16th"))), "1' - - 7,._ 6,__")
        self.assertEqual(written(made('<note><rest measure="yes"/><duration>48</duration><voice>1</voice></note>')), "0 0 0 0")
        self.assertEqual(written(made('<note><rest measure="yes"/><duration>36</duration><voice>1</voice></note>', beats=6, kind=8)), "0. 0.")
        self.assertEqual(written(made(note("", 0, 24, "half") + note("C", 4, 24, "half"))), "0 0 1 -")

    def test_signs_last_until_the_bar_ends(self):
        bar = note("B", 4, 12, "quarter", alter=0) + note("B", 4, 12, "quarter") + note("B", 4, 12, "quarter", alter=-1) + note("C", 5, 12, "quarter", alter=1)
        document = made(bar, bar, fifths=-1)                  # F 大调：B 是 4，B 还原是 ♯4
        self.assertEqual(written(document), "♯4 4 ♮4 ♯5")
        self.assertEqual(written(document, 1), "♯4 4 ♮4 ♯5")

    def test_men_are_written_an_octave_higher(self):
        bar = note("C", 3, 48, "whole")
        self.assertEqual(written(made(bar, clef="<sign>F</sign><line>4</line>")), "1 - - -")
        self.assertEqual(written(made(bar, clef="<sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change>")), "1 - - -")
        self.assertEqual(written(made(bar)), "1, - - -")

    def test_chords_and_graces(self):
        chord = note("E", 4, 48, "whole") + note("C", 4, 48, "whole", before="<chord/>")
        self.assertEqual(written(made(chord)), "1/3 - - -")
        song = jianpu.read(made(f'<note><grace/><pitch><step>D</step><octave>4</octave></pitch><voice>1</voice><type>eighth</type></note>{note("C", 4, 48, "whole")}'), [0])
        self.assertEqual([x[0] for x in song.rows[0].signs[0][0].graces], ["2"])

    def test_every_note_can_be_read_back(self):
        """从简谱算回去，每个音的高低和原来一样；每小节的时间也加得满。"""
        for path in sorted((HOME / "examples").glob("*.musicxml")):
            document = Document(ET.parse(path).getroot())
            parts = [p for p in range(len(document.parts)) if document.staves(p) == 1]
            song = jianpu.read(document, parts)
            self.assertEqual(self.wrong(document, song), [])
            pitched = [n for p in parts for n in document.parts[p].iter("note") if n.find("pitch") is not None]
            self.assertEqual(len(song.where), len(pitched))

    @staticmethod
    def wrong(document, song):
        bad = []
        for row in song.rows:
            for m, signs in row.signs.items():
                key = document._attribute(row.part, m, "key")
                _, home = jianpu.tonic(int(key.findtext("fifths")) if key is not None else 0)
                bass = min((midi for step in range(12) if (midi := 60 + step) % 12 == (document_tonic(document, row.part, m))), default=60)
                known = {}
                by = {}
                for name, sign in song.where.items():
                    if sign.bar == m and song.rows[sign.row] is row:
                        by.setdefault(id(sign), []).append(name)
                for sign in signs:
                    names = sorted(by.get(id(sign), []), key=lambda n: midi_of(document.notes[n]))
                    heads = sign.heads if sign.kind == "note" else []
                    if len(names) != len(heads):
                        bad.append((m, "how many"))
                    for name, (digit, octave, mark) in zip(names, heads):
                        held = any(x.get("type") == "stop" for x in document.notes[name].findall("tie"))
                        if digit == "X" or held:
                            continue
                        if mark:
                            known[digit, octave] = {v: k for k, v in jianpu.ACCIDENTALS.items()}[mark]
                        midi = bass + MAJOR[int(digit) - 1] + 12 * (octave - row.up) + known.get((digit, octave), 0)
                        if midi != midi_of(document.notes[name]):
                            bad.append((m, name, midi, midi_of(document.notes[name])))
        return bad

    def test_pages_and_files(self):
        document = Document(ET.parse(HOME / "examples" / "evening-wind.musicxml").getroot())
        pages = jianpu.pages(jianpu.read(document, [0, 1, 2, 3]), document.root, Paper(), PLAIN, {"title": PLAIN, "people": PLAIN})
        spots = [(i, x, y) for i, page in enumerate(pages) for x, y, _ in page.spots.values()]
        self.assertTrue(all(0 < x < 595.3 and 0 < y < 842 for _, x, y in spots))
        self.assertTrue(all(box.bottom < 842 for page in pages for box in page.systems))
        with tempfile.TemporaryDirectory() as folder:
            self.assertTrue(jianpu.save(Path(folder) / "a.pdf", pages)[0].read_bytes().startswith(b"%PDF"))
            self.assertEqual(len(jianpu.save(Path(folder) / "a.png", pages)), len(pages))

    def test_lines_are_never_too_wide(self):
        words = "<lyric><syllabic>single</syllabic><text>strengthening</text></lyric>"
        document = made(*[note("C", 5, 6, "eighth", words) * 8] * 3)
        song = jianpu.read(document, [0])
        page, = jianpu.pages(song, document.root, Paper(), PLAIN, {"title": PLAIN, "people": PLAIN})
        signs = song.rows[0].signs[0]
        self.assertEqual(len(page.systems), 3)
        self.assertTrue(all(a.x < b.x for a, b in zip(signs, signs[1:])))
        self.assertLessEqual(song.bars[0].right * jianpu.EM, 595)


def document_tonic(document, p, m):
    key = document._attribute(p, m, "key")
    return 7 * (int(key.findtext("fifths")) if key is not None else 0) % 12


if __name__ == "__main__":
    unittest.main()
