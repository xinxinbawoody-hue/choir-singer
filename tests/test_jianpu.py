"""简谱。"""
import tempfile
import unittest
import xml.etree.ElementTree as ET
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

    def test_chords_above_several_parts_are_written_once(self):
        chord = "<harmony><root><root-step>C</root-step></root><kind>major</kind></harmony>"
        document = made(chord + chord + note("C", 4, 24, "half") + chord + note("C", 4, 24, "half"))
        song = jianpu.read(document, [0])
        self.assertEqual([(at, text) for at, text, kind in song.bars[0].top if kind == "chord"], [(0, "C"), (2, "C")])
        self.assertTrue(jianpu.pages(song, document.root, Paper(), PLAIN, {"title": PLAIN, "people": PLAIN}))

    def test_chords_and_graces(self):
        chord = note("E", 4, 48, "whole") + note("C", 4, 48, "whole", before="<chord/>")
        self.assertEqual(written(made(chord)), "1/3 - - -")
        song = jianpu.read(made(f'<note><grace/><pitch><step>D</step><octave>4</octave></pitch><voice>1</voice><type>eighth</type></note>{note("C", 4, 48, "whole")}'), [0])
        self.assertEqual([x[0] for x in song.rows[0].signs[0][0].graces], ["2"])

    def test_slashes_and_hanging_ties(self):
        """即兴的斜杠写成斜杠，也不唱；延音线后面是休止，就不画到很远的音上去。"""
        slash = note("B", 4, 12, "quarter", "<notehead>slash</notehead>")
        document = made(note("C", 4, 24, "half", before="") + note("D", 4, 24, "half").replace("<voice>", '<tie type="start"/><voice>'), note("", 0, 48, "whole"), slash * 4, note("D", 4, 48, "whole"))
        self.assertEqual(written(document, 2), "/ / / /")
        self.assertEqual(jianpu.read(document, [0]).slurs, [])
        self.assertEqual([n.midi for line in document.score().lines for n in line.notes], [60, 62, 62])

    def test_curves_do_not_cross(self):
        """外面的圆滑线整条在里面的延音线上面；接着的两条一样高，两头不碰。拖过的记在简谱自己那里。"""
        tie = lambda x, *kinds: x.replace("<voice>", "".join(f'<tie type="{k}"/>' for k in kinds) + "<voice>")
        slur = lambda way: f'<notations><slur type="{way}" number="1"/></notations>'
        document = made(tie(note("C", 4, 12, "quarter", slur("start")), "start") + tie(note("C", 4, 12, "quarter"), "stop", "start") + tie(note("C", 4, 12, "quarter"), "stop") + note("D", 4, 12, "quarter", slur("stop")))
        lay = lambda: {c[0]: c[1:] for c in jianpu.pages(jianpu.read(document, [0]), document.root, Paper(), PLAIN, {"title": PLAIN, "people": PLAIN})[0].curves}
        drawn = lay()
        (one, two), (big,) = [sorted(c for k, c in drawn.items() if k[0] == kind) for kind in ("tie", "slur")]
        self.assertLess(one[4], two[0])
        self.assertEqual(one[1], two[1])
        self.assertLess(max(big[1], big[5]), min(one[3], two[3]))
        key, staff = next(k for k in drawn if k[0] == "slur"), ET.tostring(document.parts[0])
        document.change(jianpu.move, document, key, (0, 10, 0, 10, 0))
        document.change(jianpu.move, document, key, (0, 0, 5, 0, 2))
        self.assertEqual(jianpu.moved(document.root), {key[:3]: (0, 10, 5, 10, 2)})
        self.assertLess(lay()[key][1], big[1])
        self.assertEqual(ET.tostring(document.parts[0]), staff)
        document.change(jianpu.move, document, key, None)
        self.assertEqual((jianpu.moved(document.root), lay()), ({}, drawn))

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

    def test_the_playhead_walks_through_silent_bars(self):
        """前奏、间奏、结尾里没有人唱，播放线也从第一小节起照拍子走。"""
        measure = lambda k, inside: f'<measure number="{k}">' + ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>" if k == 1 else "") + inside + "</measure>"
        rest = '<note><rest measure="yes"/><duration>4</duration><voice>1</voice></note>'
        sung = '<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type><lyric><text>la</text></lyric></note>'
        again = sung + '<barline location="right"><repeat direction="backward"/></barline>'
        root = ET.fromstring('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Soprano</part-name></score-part></part-list><part id="P1">'
                             + "".join(measure(k, inside) for k, inside in enumerate((rest, rest, sung, rest, again, rest), 1)) + "</part></score-partwise>")
        document = Document(root)
        score = document.score()
        path = jianpu.path(jianpu.pages(jianpu.read(document, [0]), document.root, Paper(), PLAIN, {"title": PLAIN, "people": PLAIN}), score)
        self.assertEqual(score.order, [0, 1, 2, 3, 4] * 2 + [5])
        self.assertEqual(path[0][0], 0)
        beat = score.seconds(1)
        starts = [round(at / beat) for at, *_ in path]
        for bar in (0, 1, 3, 5, 6, 8, 10):                   # 休止的小节，每一拍都有地方
            self.assertLessEqual({4 * bar + k for k in range(4)}, set(starts))
        first = [x for at, _, _, x in path if at < 8 * beat - .01]
        self.assertEqual(first, sorted(set(first)))

    def test_pages_and_files(self):
        document = Document(ET.parse(HOME / "examples" / "evening-wind.musicxml").getroot())
        pages = jianpu.pages(jianpu.read(document, [0, 1, 2, 3]), document.root, Paper(), PLAIN, {"title": PLAIN, "people": PLAIN})
        by_hand = jianpu.pages(jianpu.read(document, [0, 1, 2, 3]), document.root, Paper(auto=False), PLAIN, {"title": PLAIN, "people": PLAIN})
        self.assertEqual((len(pages), len(by_hand)), (1, 2))                 # 自动排版：不会最后剩一行单独一页
        self.assertGreater(by_hand[0].em, pages[0].em)
        kept = {}
        again = lambda: jianpu.pages(jianpu.read(document, [0, 1, 2, 3]), document.root, Paper(), PLAIN, {"title": PLAIN, "people": PLAIN}, kept=kept)[0].em
        self.assertEqual(again(), pages[0].em)
        kept[next(iter(kept))] = 1                                           # 挑过一次就照旧，改音符的时候不会忽大忽小
        self.assertEqual(again(), by_hand[0].em)
        kept.clear()
        self.assertEqual(again(), pages[0].em)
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
