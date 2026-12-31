"""几个声部写在同一行谱上：SA、TB。"""
import unittest
import xml.etree.ElementTree as ET

from choir_singer import rehearse, teams
from choir_singer.document import _short
from choir_singer.engraving import Page, System
from choir_singer.score import read_tree
from choir_singer.shared import _names, members

GONE = '<note print-object="no"><rest measure="yes"/><duration>4</duration><voice>1</voice></note>'
REST = '<note><rest measure="yes"/><duration>4</duration><voice>1</voice></note>'


def note(pitch, length=1, word="", voice=1, chord=False, tie="", extra=""):
    if pitch == "r":
        return f"<note{extra}><rest/><duration>{length}</duration><voice>{voice}</voice></note>"
    return (f"<note>{'<chord/>' * chord}<pitch><step>{pitch[0]}</step><octave>{pitch[1]}</octave></pitch><duration>{length}</duration>"
            + "".join(f'<tie type="{x}"/>' for x in tie.split()) + f"<voice>{voice}</voice>" + (f"<lyric><text>{word}</text></lyric>" if word else "") + "</note>")


def back(length=4):
    return f"<backup><duration>{length}</duration></backup>"


def score(**parts):
    """声部名里的 _ 是斜线。"""
    names = "".join(f'<score-part id="P{k}"><part-name>{name.replace("_", "/")}</part-name></score-part>' for k, name in enumerate(parts))
    body = "".join(f'<part id="P{k}">' + "".join(f'<measure number="{m + 1}">' + ("<attributes><divisions>1</divisions></attributes>" if not m else "") + bar + "</measure>"
                                                   for m, bar in enumerate(bars)) + "</part>" for k, bars in enumerate(parts.values()))
    return read_tree(ET.fromstring(f"<score-partwise><part-list>{names}</part-list>{body}</score-partwise>"))


def sung(line, beat=60 / 90):
    return [(round(n.start / beat, 3), round((n.end - n.start) / beat, 3), n.midi, n.lyric) for n in line.notes]


class SharedTest(unittest.TestCase):
    def test_names(self):
        for name, want in {"SA": ["S", "A"], "S/A": ["S", "A"], "S.A.T.B.": ["S", "A", "T", "B"], "SSA": ["S 1", "S 2", "A"], "Tenor 1 & 2": ["Tenor 1", "Tenor 2"],
                           "Soprano/Alto": ["Soprano", "Alto"], "女高音、女低音": ["女高音", "女低音"]}.items():
            self.assertEqual(_names(members(name)), want, name)
        for name in ("BASS", "Bass", "TAB", "Alto", "Soprano 1", "Piano", "Sax", "B.", "Tenor 1 div.", "Violin"):
            self.assertEqual(members(name), [], name)

    def test_short_names(self):
        for name, want in {"SA": "SA", "Soprano/Alto": "SA", "S.A.T.B.": "SATB", "Alto": "A.", "Bass": "B.", "Violin II": "Vln. II", "1st Violin": "Vln. 1",
                           "Trumpet 3": "Tpt. 3", "Bass Clarinet": "B. Cl.", "Bass 2": "B. 2", "Timpani": "Timp."}.items():
            self.assertEqual(_short(name), want)

    def test_silence_only(self):
        """分到的都是休止的声部，不会多出一条空的线。"""
        s = score(Soprano=[GONE], SA=[note("C5", 4, "a") + back() + note("r", 4, voice=2)], Alto=[GONE])
        self.assertEqual([line.whole for line in s.lines], ["Soprano"])

    def test_bands_when_empty_staves_are_left_out(self):
        page = Page(400, 300, {}, systems=[System(50, 150, 30, 370, [(50, 80), (120, 150)], hems=[80, 150], which=[4, 6])])
        found = rehearse.bands(page, 0, list(range(7)), {1, 4}, 5)
        self.assertEqual(len(found), 1)
        self.assertLess(found[0][1], 120)
        page.systems[0].which = None
        self.assertEqual(rehearse.bands(page, 0, list(range(7)), {1, 4}, 5), [])

    def test_sa_goes_to_soprano_and_alto(self):
        """四行变成 SA、TB 两行，再变回来：一直是同样四条线，人数不变。"""
        s = score(Soprano=[note("C5", 4, "one", tie="start"), GONE, note("G4", 4, "four")], Alto=[note("A4", 4, "one"), GONE, note("E4", 4, "four")],
                  Tenor=[note("C4", 4, "one"), GONE, REST], Bass=[note("C3", 4, "one"), GONE, note("C3", 4, "four")],
                  SA=[GONE, note("C5", 2, tie="stop") + note("A4", 2, chord=True) + note("B4", 2, "three"), GONE], TB=[GONE, note("E3", 4, "two"), GONE])
        self.assertEqual([line.whole for line in s.lines], ["Soprano", "Alto", "Tenor", "Bass"])
        top, alto, tenor, bass = s.lines
        self.assertEqual(sung(top), [(0, 6, 72, "one"), (6, 2, 71, "three"), (8, 4, 67, "four")])         # 连音线跨过换行，还是一个音
        self.assertEqual([x[2] for x in sung(alto)], [69, 69, 71, 64])
        self.assertEqual(sung(tenor)[1], (4, 4, 52, "two"))
        self.assertEqual(sung(bass)[1], (4, 4, 52, "two"))
        self.assertEqual(top.also, ["P4"])
        self.assertEqual([line.away for line in s.lines], [[], [], [], []])
        self.assertEqual(teams.guess(s)[0], {f"P{k}/1": f"P{k}/1" for k in range(4)})

    def test_only_sa(self):
        s = score(SA=[note("C5", 2, "a") + note("G4", 2, chord=True) + note("B4", 2, "b")], TB=[note("C4", 4, "a")])
        self.assertEqual([line.whole for line in s.lines], ["S", "A", "T", "B"])
        self.assertEqual([[x[2] for x in sung(line)] for line in s.lines], [[72, 71], [67, 71], [60], [60]])
        self.assertEqual(len({teams.own(line) for line in s.lines}), 4)

    def test_two_voices(self):
        """第二个声部写着休止符就不唱；什么都没写、或者休止符看不见，就和另一个唱一样的。"""
        up = note("C5", 2, "a") + note("D5", 2, "b")
        s = score(SA=[up + back() + note("E4", 2, "a", 2) + note("r", 2, voice=2)])
        self.assertEqual([[x[2] for x in sung(line)] for line in s.lines], [[72, 74], [64]])
        for gap in ("", note("r", 2, voice=2, extra=' print-object="no"')):
            s = score(SA=[up + back() + note("E4", 2, "a", 2) + gap])
            self.assertEqual([[x[2:] for x in sung(line)] for line in s.lines], [[(72, "a"), (74, "b")], [(64, "a"), (74, "b")]])

    def test_other_rhythm_same_words(self):
        s = score(SA=[note("C5", 3, "to") + note("B4", 1, "ge") + back() + note("C4", 1, voice=2) + note("D4", 3, voice=2)])
        self.assertEqual([x[3] for x in sung(s.lines[1])], ["to", "ge"])

    def test_three_notes(self):
        s = score(SA=[note("C5", 4, "a") + note("A4", 4, chord=True) + note("F4", 4, chord=True), note("C5", 4, "b")])
        self.assertEqual([(line.name, line.whole, [x[2] for x in sung(line)]) for line in s.lines], [("S 1", "S", [72, 72]), ("S 2", "S", [69, 72]), ("A", "A", [65, 72])])

    def test_someone_busy(self):
        """Soprano 自己那一行也有音：SA 那一行只有 Alto 唱得了。两个人都忙，就留着自己一条线，不会漏掉。"""
        s = score(Soprano=[note("G5", 4, "x"), note("G5", 4, "x")], Alto=[REST, note("E4", 4, "x")], SA=[note("C5", 4, "y"), note("D5", 4, "z")])
        self.assertEqual([(line.whole, [x[2] for x in sung(line)]) for line in s.lines], [("Soprano", [79, 79]), ("Alto", [72, 64]), ("SA", [74])])

    def test_two_staves(self):
        """一个声部两行谱，叫 SATB：上面一行是 S 和 A。"""
        low = note("C3", 4, "a").replace("</voice>", "</voice><staff>2</staff>")
        s = score(SATB=["<attributes><staves>2</staves></attributes>" + note("C5", 4, "a") + note("E4", 4, chord=True) + back() + low])
        self.assertEqual([(line.whole, line.notes[0].midi) for line in s.lines], [("S", 72), ("A", 64), ("T", 48), ("B", 48)])

    def test_words_between_the_staves(self):
        """歌词只在 SA 和 TB 中间印一次。TB 自己的字还在拖着的时候不借。"""
        s = score(SA=[note("C5", 2, "la") + note("D5", 2, "lo"), note("C5", 4, "mi")], TB=[note("C4", 2) + note("D4", 2), note("C4", 4)])
        self.assertEqual([x[3] for x in sung(s.lines[3])], ["la", "lo", "mi"])
        s = score(SA=[note("C5", 4, "la"), note("C5", 4, "mi")], TB=[note("C4", 4, "oo"), note("D4", 4)])
        self.assertEqual([x[3] for x in sung(s.lines[3])], ["oo", None])

    def test_loudness_and_solo(self):
        loud = '<direction><direction-type><dynamics><{0}/></dynamics></direction-type></direction>'
        s = score(Soprano=[loud.format("p") + note("C5", 4, "a"), GONE, note("C5", 4, "c")], Alto=[note("A4", 4, "a"), GONE, note("A4", 4, "c")], SA=[GONE, loud.format("ff") + note("C5", 4, "b"), GONE])
        self.assertEqual(s.lines[0].loudness[-1][1], 1.15)
        self.assertEqual(s.lines[0].loudness[0][1], .55)


if __name__ == "__main__":
    unittest.main()
