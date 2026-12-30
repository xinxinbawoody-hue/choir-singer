import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from choir_singer import check, i18n, midi
from choir_singer.document import Document
from choir_singer.marks import tempo_word
from choir_singer.score import DRUMS, ScoreError, _tool, level_at, load_tree, read_score, read_tree


def note(p, d=1, lyric="", chord=False, voice=1, extra="", syllabic="single"):
    ly = f"<lyric><syllabic>{syllabic}</syllabic><text>{lyric}</text></lyric>" if lyric else ""
    body = "<rest/>" if p is None else f"<pitch><step>{p[0]}</step><octave>{p[1]}</octave></pitch>"
    return f"<note>{'<chord/>' if chord else ''}{body}<duration>{d}</duration><voice>{voice}</voice>{extra}{ly}</note>"


def read(*parts):
    """parts：(声部名, 小节内容, 小节内容……)，速度是每拍 1 秒。"""
    xml = "<score-partwise><part-list>" + "".join(
        f'<score-part id="P{i}"><part-name>{p[0]}</part-name></score-part>' for i, p in enumerate(parts)) + "</part-list>"
    for i, (_, *measures) in enumerate(parts):
        xml += f'<part id="P{i}">'
        for k, body in enumerate(measures):
            head = '<attributes><divisions>1</divisions></attributes><direction><sound tempo="60"/></direction>'
            xml += f'<measure number="{k + 1}">{head if k == 0 else ""}{body}</measure>'
        xml += "</part>"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "a.musicxml"
        path.write_text(xml + "</score-partwise>", "utf-8")
        return read_score(path)


def read_lines(*parts):
    return read(*parts).lines


def sung(line):
    return "".join(n.lyric or "-" for n in line.notes)


class ScoreTest(unittest.TestCase):
    def test_two_voices_on_one_staff(self):
        lines = read_lines(("女声", note("C5", 2, "天") + "<backup><duration>2</duration></backup>"
                         + note("E4", 1, "大", voice=2) + note("F4", 1, "地", voice=2)))
        self.assertEqual([[(n.start, n.midi, n.lyric) for n in l.notes] for l in lines],
                         [[(0, 72, "天")], [(0, 64, "大"), (1, 65, "地")]])

    def test_chord_becomes_two_lines(self):
        lines = read_lines(("女声", note("E4", 1, "天") + note("C5", chord=True) + note("G4", 1, "地")))
        self.assertEqual([[(n.midi, n.lyric) for n in l.notes] for l in lines],
                         [[(72, "天"), (67, "地")], [(64, "天"), (67, "地")]])

    def test_borrow_lyrics_but_not_for_the_piano(self):
        score = read(("S", note("C5", 1, "天") + note("D5", 1, "地")),
                     ("B", note("C3") + note("D3")), ("钢琴", note("C4", 2)))
        self.assertEqual([(sung(l), l.piano) for l in score.lines], [("天地", False), ("天地", False), ("-", True)])
        self.assertEqual(len(score.warnings), 1)
        # 别人在长音中间换的字，晚一点也要唱出来；休止里错过的不补
        words = "".join(note("C5", 1, x) for x in "春眠不觉晓")
        late = read(("S", words), ("B", note("C3", 1.5) + note("D3", 1.5) + note("E3", 2)))
        self.assertEqual(sung(late.lines[1]), "春眠觉")
        rest = read(("S", words), ("B", note("C3") + note(None, 2.5) + note("D3", 1.5)))
        self.assertEqual(sung(rest.lines[1]), "春觉")

    def test_a_few_words_do_not_make_the_piano_sing(self):
        left = "<backup><duration>12</duration></backup>" + "".join(note("C3", voice=5, extra="<staff>2</staff>") for _ in range(12))
        for words, piano in ((0, True), (2, True), (6, False)):        # 十个音里有一个以上带歌词，是写在钢琴谱表上的合唱
            right = "".join(note("C5", lyric="啦" if i < words else "", extra="<staff>1</staff>") for i in range(12))
            self.assertEqual({line.piano for line in read_lines(("Piano", right + left))}, {piano})
        self.assertEqual([line.piano for line in read_lines(("Piano", note("C5", 1, "啦") + note("D5", 3)))], [False])

    def test_piano_keeps_both_hands_chords_and_pedal(self):
        pedal = lambda kind: f'<direction><direction-type><pedal type="{kind}"/></direction-type></direction>'
        score = read(("S", note("C5", 4, "天")),
                     ("Piano", pedal("start") + note("C4", 2) + note("E4", 2, chord=True) + pedal("stop") + note("G4", 2)
                      + "<backup><duration>4</duration></backup>" + note("C2", 4, voice=5)))
        piano = score.lines[1]
        self.assertEqual([(n.start, n.end, n.midi) for n in piano.notes], [(0, 4, 36), (0, 2, 60), (0, 2, 64), (2, 4, 67)])
        self.assertEqual((piano.pedal, piano.pedalled), ([(0, 2)], True))

    def test_pedal_and_strength_as_musescore_writes_them(self):
        pedal = lambda kind: f'<direction><direction-type><pedal type="{kind}" sign="yes"/></direction-type></direction>'
        piano, = read_lines(("Piano", pedal("resume") + note("C4", 2).replace("<note>", '<note dynamics="50">') + pedal("stop")
                             + pedal("resume") + note("G4", 2) + pedal("stop")))
        self.assertEqual(piano.pedal, [(0, 2), (2, 4)])
        self.assertEqual([n.strength for n in piano.notes], [45, None])

    def test_pedal_is_guessed_but_off_when_the_score_has_none(self):
        piano, = read_lines(("Piano", note("C2") + note("E4") + note("G2") + note("C4"), note("G2", 2) + note("B4", 2)))
        self.assertEqual((piano.pedal, piano.pedalled), ([(0, 4), (4, 8)], False))          # 低音换了，和声没换，就不用换踏板

    def test_bar_numbers_and_length(self):
        score = read(("S", note("C5", 2, "天"), note("D5", 3, "地")))
        self.assertEqual((score.bars, score.end), ([(0, "1"), (2, "2")], 5))

    def test_tie_and_melisma(self):
        lines = read_lines(("S", note("C5", 1, "天", extra='<tie type="start"/>')
                         + note("C5", extra='<tie type="stop"/>') + note("D5")))
        self.assertEqual([(n.start, n.end, n.lyric) for n in lines[0].notes], [(0, 2, "天"), (2, 3, None)])

    def test_stray_hyphen_does_not_glue_two_words(self):
        lines = read_lines(("S", note("C5", 1, "an", syllabic="begin") + note("C5", 1, "y", syllabic="end")
                            + note("C5", 1, "We're", syllabic="end") + note("C5", 1, "go")))
        self.assertEqual([n.joined for n in lines[0].notes], [False, True, False, False])

    def test_several_hanzi_on_one_note(self):
        lines = read_lines(("S", note("C5", 2, "天地")))
        self.assertEqual([(n.start, n.end, n.lyric) for n in lines[0].notes], [(0, 1, "天"), (1, 2, "地")])

    def test_repeat_uses_second_verse(self):
        two = ('<lyric number="1"><text>一</text></lyric><lyric number="2"><text>二</text></lyric>')
        lines = read_lines(("S", note("C5", 1, "头"), '<barline><repeat direction="forward"/></barline>' + note("D5", extra=two),
                         note("E5", 1, "三") + '<barline><repeat direction="backward"/></barline>', note("F5", 1, "尾")))
        self.assertEqual(sung(lines[0]), "头一三二三尾")
        self.assertEqual([n.start for n in lines[0].notes], list(range(6)))

    def test_first_and_second_ending(self):
        ending = lambda n, kind: f'<barline><ending number="{n}" type="{kind}"/></barline>'
        lines = read_lines(("S", note("C5", 1, "头"),
                         ending(1, "start") + note("D5", 1, "一")
                         + '<barline><ending number="1" type="stop"/><repeat direction="backward"/></barline>',
                         ending(2, "start") + note("E5", 1, "二") + ending(2, "stop"), note("F5", 1, "尾")))
        self.assertEqual(sung(lines[0]), "头一头二尾")

    def test_jumps(self):
        sign = lambda **k: "<direction><sound " + " ".join(f'{a}="{b}"' for a, b in k.items()) + "/></direction>"
        words = lambda text: f"<direction><direction-type><words>{text}</words></direction-type></direction>"
        mark = lambda kind: f"<direction><direction-type><{kind}/></direction-type></direction>"
        repeat = lambda way: f'<barline><repeat direction="{way}"/></barline>'
        ending = lambda number: f'<barline><ending number="{number}" type="start"/><ending number="{number}" type="stop"/></barline>'
        a, b, c, d, e = (note("C5", 1, x) for x in "甲乙丙丁戊")
        play = lambda *bars: sung(read_lines(("女声", *bars))[0])
        self.assertEqual(play(a, b + sign(fine="yes"), c + sign(dacapo="yes"), d), "甲乙丙甲乙")
        self.assertEqual(play(a, b + words("Fine"), c + words("D.C. al Fine")), "甲乙丙甲乙")
        self.assertEqual(play(a, sign(segno="x") + b + sign(tocoda="y"), c + sign(dalsegno="x"), sign(coda="y") + d), "甲乙丙乙丁")
        self.assertEqual(play(a, mark("segno") + b, c + mark("coda"), d + words("D.S. al Coda"), mark("coda") + words("Coda") + e), "甲乙丙丁乙丙戊")
        # 跳回去以后不再反复，只走最后一个结尾
        self.assertEqual(play(a, b + ending(1) + repeat("backward"), c + ending(2), d + sign(dacapo="yes")), "甲乙甲丙丁甲丙丁")
        # 第二遍换第二段歌词
        two = note("C5", 1, "春").replace("</lyric>", '</lyric><lyric number="2"><text>秋</text></lyric>')
        self.assertEqual(play(two + sign(fine="yes"), a + sign(dacapo="yes")), "春甲秋")
        lost = read(("女声", a, b + sign(dalsegno="x")))
        self.assertEqual((sung(lost.lines[0]), len(lost.warnings)), ("甲乙", 1))

    def test_fermata_is_held_once_and_the_tempo_comes_back(self):
        hold = "<notations><fermata/></notations>"
        score = read(("S", note("C5", 1, "a") + note("D5", 1, "b", extra=hold) + note("E5", 2, "c")),
                     ("B", note("C3", 1, "a") + note("D3", 1, "b", extra=hold) + note("E3", 2, "c", extra=hold)))
        for line in score.lines:
            self.assertEqual([(n.start, n.end) for n in line.notes], [(0, 1), (1, 3), (3, 6)])
        self.assertEqual((score.seconds(4), score.beat(3)), (6, 2))

    def test_instruments_are_played_and_voices_sung(self):
        for name, program, tool in (("Soprano", "1", None), ("Tenor", "49", None), ("Bass", "", None), ("Violin", "", 40), ("古典吉他", "1", 24), ("Organ", "1", 19), ("Alto Sax", "66", 65),
                                    ("Bass", "34", 33), ("小提琴", "41", 40), ("Piano", "", 0), ("Harpsichord", "7", 0), ("合唱", "53", None)):
            self.assertEqual(_tool(name, program), tool, name)
        score = read(("Soprano", note("C5", 1, "天") + note("D5", 1, "地")), ("Violin", note("C6") + note("D6")), ("Alto", note("E4") + note("F4")))
        self.assertEqual([(line.name, line.piano) for line in score.lines], [("Soprano", False), ("Violin", True), ("Alto", False)])
        self.assertEqual(sung(score.lines[2]), "天地")
        self.assertIn("Violin", str(score.warnings[0]))

    def test_percussion_needs_the_sounds_of_musescore(self):
        head = '<score-partwise><part-list><score-part id="P"><part-name>Drumset</part-name><midi-instrument id="P-I36"><midi-unpitched>36</midi-unpitched>' \
               '</midi-instrument></score-part></part-list><part id="P"><measure number="1"><attributes><divisions>1</divisions></attributes>'
        hit = "<note><unpitched><display-step>C</display-step><display-octave>5</display-octave></unpitched><duration>1</duration>{}<voice>1</voice></note>"
        text = head + hit.format('<instrument id="P-I36"/>') + hit.format("") + "</measure></part></score-partwise>"
        with mock.patch("choir_singer.score.band", lambda: None):
            score = read_tree(ET.fromstring(text))
        self.assertEqual((score.lines, "Drumset" in str(score.warnings[0])), ([], True))
        with mock.patch("choir_singer.score.band", lambda: "MS Basic.sf3"):
            score = read_tree(ET.fromstring(text))
        self.assertEqual(([n.midi for n in score.lines[0].notes], score.lines[0].tool), ([35, 38], DRUMS))
        self.assertIn(bytes([0x99, 35]), midi.write(score))

    def test_two_staves_without_words_are_the_accompaniment(self):
        staves = "<attributes><staves>2</staves></attributes>" + note("C4", 2)
        score = read(("S", note("C5", 2, "天")), ("Part 2", staves), ("Accomp.", note("C4", 2)))
        self.assertEqual([line.piano for line in score.lines], [False, True, True])
        self.assertEqual([line.piano for line in read_lines(("Part 1", staves), ("Women", staves))], [False, False])

    def test_transposing_instruments_sound_where_they_should(self):
        shift = "<attributes><transpose><chromatic>-2</chromatic><octave-change>-1</octave-change></transpose></attributes>"
        clarinet, piano = read_lines(("Clarinet", note("C5"), shift + note("C5")), ("Piano", note("C5"), note("C5")))
        self.assertEqual([n.midi for n in clarinet.notes + piano.notes], [72, 58, 72, 72])

    def test_written_tempo_words(self):
        says = lambda text, more="": f"<direction><direction-type><words>{text}</words></direction-type>{more}</direction>"
        bar = note("C5", 4, "a")
        tempo = lambda *bars: read(("S", *bars), ("B", *[bar] * len(bars))).tempos
        self.assertEqual(tempo(bar, bar), [(0, 60)])
        slow = tempo(bar, says("rit.") + bar)                          # 到结尾为止越来越慢
        self.assertEqual((slow[0], slow[1][0], slow[-1][0]), ((0, 60), 4, 7.5))
        self.assertEqual([b for _, b in slow], sorted((b for _, b in slow), reverse=True))
        self.assertTrue(42 < slow[-1][1] < 44)
        back = tempo(bar, says("poco rit.") + bar, says("a tempo") + bar, bar)
        self.assertEqual(back[-1], (8, 60))
        self.assertTrue(51 < back[-2][1] < 53)
        self.assertEqual(tempo(says("rall.") + bar, *[bar] * 9)[-1], (8, 60))          # 忘了写 a tempo
        self.assertEqual(tempo(says("rit.") + bar, says("Slow", '<sound tempo="40"/>') + bar)[-1], (4, 40))
        follow = tempo(bar, says("rit.") + bar, '<sound tempo="48"/>' + bar)               # 后面写了慢到多少，就慢到那里
        self.assertEqual((follow[-1], 48 < follow[-2][1] < 50), ((8, 48), True))
        twice = tempo(bar, says("rit.") + note("C5", .25, "a") + says("rit.") + note("C5", 3.75, "a"))
        self.assertTrue(41 < twice[-1][1] < 44)
        self.assertTrue(tempo(bar, says("cresc. e accel.") + bar)[-1][1] > 70)
        self.assertEqual(tempo(says("ritornello") + bar, says("rit.", '<sound tempo="50"/>') + bar), [(0, 60), (4, 50)])

    def test_tempo_without_playback_data(self):
        def tempo(what):
            part = f'<part id="P"><measure number="1"><attributes><divisions>1</divisions></attributes><direction><direction-type>{what}' \
                   f'</direction-type></direction>{note("C5", 4, "a")}</measure></part>'
            return read_tree(ET.fromstring(f'<score-partwise><part-list><score-part id="P"/></part-list>{part}</score-partwise>')).tempos[0][1]
        self.assertEqual(tempo("<metronome><beat-unit>quarter</beat-unit><per-minute>c. 72</per-minute></metronome>"), 72)
        self.assertEqual(tempo("<metronome><beat-unit>quarter</beat-unit><beat-unit-dot/><per-minute>60</per-minute></metronome>"), 90)
        self.assertEqual(tempo("<words>Allegro ma non troppo</words>"), 126)
        self.assertEqual(tempo("<words>espressivo</words>"), 90)
        self.assertEqual(tempo("<words>Allegro</words></direction-type></direction><sound tempo='100'/><direction><direction-type><words>Allegro</words>"), 100)

    def test_tempo_words_can_be_added_and_removed(self):
        d = Document(load_tree(Path(__file__).parents[1] / "examples" / "evening-wind.musicxml"))
        name = next(n for n in d.notes if d.place[n] == (2, 3))
        tempos = lambda: read_tree(d.root).tempos
        plain = tempos()
        tempo_word(d, [name], "rit.")
        slower = tempos()
        self.assertTrue(slower[-2][1] < plain[0][1] * .75 and slower[-1] == (20, plain[0][1]))
        tempo_word(d, [name], "accel.")                                # 换成别的，不是叠上去
        self.assertTrue(tempos()[-2][1] > plain[0][1] * 1.2)
        tempo_word(d, [name], "accel.")
        self.assertEqual(tempos(), plain)

    def test_written_cresc(self):
        loud = "<direction><direction-type><dynamics><{}/></dynamics></direction-type></direction>".format
        says = "<direction><direction-type><words>cresc.</words></direction-type></direction>"
        line, = read_lines(("S", loud("p") + note("C5", 4, "a"), says + note("C5", 4, "a"), loud("f") + note("C5", 4, "a")))
        self.assertTrue(level_at(line.loudness, 3) < level_at(line.loudness, 6) < level_at(line.loudness, 9))

    def test_rolled_chords_and_tremolo(self):
        roll = "<notations><arpeggiate/></notations>"
        shake = lambda kind, lines: f'<notations><ornaments><tremolo type="{kind}">{lines}</tremolo></ornaments></notations>'
        chord = lambda extra, d=1: note("C4", d, extra=extra) + note("G4", d, chord=True, extra=extra) + note("E4", d, chord=True, extra=extra)
        piano, = read_lines(("Piano", chord(roll)))
        self.assertEqual([(round(n.start, 2), n.end, n.midi) for n in piano.notes], [(0, 1, 60), (.08, 1, 64), (.16, 1, 67)])
        piano, = read_lines(("Piano", note("C4", 1, extra=shake("single", 2)) + note("D4", 1, extra="<type>quarter</type>")))
        self.assertEqual([(n.start, n.end, n.midi) for n in piano.notes], [(0, .25, 60), (.25, .5, 60), (.5, .75, 60), (.75, 1, 60), (1, 2, 62)])
        piano, = read_lines(("Piano", note("C4", 1, extra=shake("start", 1)) + note("E4", 1, extra=shake("stop", 1)) + note("G4", 1)))
        self.assertEqual([(n.start, n.midi) for n in piano.notes], [(0, 60), (.5, 64), (1, 60), (1.5, 64), (2, 67)])
        voice, = read_lines(("S", note("C4", 1, "a", extra=shake("single", 2)) + note("D4", 1, "b")))
        self.assertEqual(len(voice.notes), 2)

    def test_bad_file_gives_readable_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.musicxml"
            for words in "不是乐谱", "<html></html>", "<score-timewise/>":
                path.write_text(words, "utf-8")
                with self.assertRaises(ScoreError):
                    read_score(path)

    def test_bars_first_then_parts(self):
        """MusicXML 少见的那种写法。"""
        bar = lambda k: f'<measure number="{k}"><part id="A">{note("C5", 4, "啊")}</part><part id="B">{note("C4", 4, "哦")}</part></measure>'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.musicxml"
            path.write_text('<score-timewise><part-list><score-part id="A"><part-name>女</part-name></score-part><score-part id="B">'
                            f'<part-name>男</part-name></score-part></part-list>{bar(1)}{bar(2)}</score-timewise>', "utf-8")
            score = read_score(path)
        self.assertEqual([(line.name, sung(line)) for line in score.lines], [("女", "啊啊"), ("男", "哦哦")])
        self.assertEqual([number for _, number in score.bars], ["1", "2"])


class BarLineTest(unittest.TestCase):
    def test_a_bar_too_long_in_one_part_does_not_shift_the_others(self):
        one, two = read(("S", note("C5", 4, "la"), note("D5", 4, "la"), note("E5", 4, "la")),
                        ("B", note("C4", 4, "la"), note("D4", 4, "la") + note("D4", 3, "la"), note("E4", 4, "la"))).lines
        self.assertEqual(one.notes[-1].start, two.notes[-1].start)
        self.assertAlmostEqual(one.notes[-1].start, 11)


class CheckTest(unittest.TestCase):
    """四四拍，每拍 1 秒。"""
    def setUp(self):
        self.addCleanup(i18n.use, i18n.current)
        i18n.use("zh")

    def found(self, name, *bars):
        xml = (f'<score-partwise><part-list><score-part id="P"><part-name>{name}</part-name></score-part></part-list><part id="P">'
               '<measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
               '<direction><sound tempo="60"/></direction>')
        document = Document(ET.fromstring(xml + "".join(f'{body}</measure><measure number="{k}">' for k, body in enumerate(bars, 2)).rsplit("<", 1)[0] +
                                          "</part></score-partwise>"))
        return [(bar, words) for _, bar, _, words, _ in check.problems(read_tree(document.root), document)]

    def test_nothing_wrong(self):
        self.assertEqual(self.found("Soprano", note("C5", 3, "la") + note(None), note("D5", 4, "la")), [])

    def test_too_high_for_the_voice(self):
        self.assertEqual(self.found("Bass", note("C5", 4, "la")), [("1", "C5 太高了，一般唱到 E4")])
        self.assertEqual(self.found("Violin", note("C5", 4)), [])
        high, fine = note("C5", 4, "la"), note("C4", 4, "la")
        self.assertEqual([x for x in self.found("Bass", high, note("D5", 4, "la"), fine, note(None, 4), fine, fine, high) if "太高" in x[1]],
                         [("1–2", "2 个音太高了，最高到 D5，一般唱到 E4"), ("7", "C5 太高了，一般唱到 E4")])

    def test_crossed_parts(self):
        def found(high, low):
            body = lambda pitch: ('<measure number="1"><attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>' + note(pitch, 4, "la") + "</measure>")
            document = Document(ET.fromstring('<score-partwise><part-list><score-part id="P"><part-name>Soprano</part-name></score-part><score-part id="Q"><part-name>Alto</part-name>'
                                              f'</score-part></part-list><part id="P">{body(high)}</part><part id="Q">{body(low)}</part></score-partwise>'))
            return [(name, words) for _, _, name, words, _ in check.problems(read_tree(document.root), document)]
        self.assertEqual(found("C5", "A4"), [])
        self.assertEqual(found("A4", "A4"), [])
        self.assertEqual(found("G4", "A4"), [("Alto", "比上面的Soprano还高（A4 和 G4），两个声部交叉了")])

    def test_men_written_in_a_plain_treble_clef(self):
        def document(name, clef, step):
            return Document(ET.fromstring(f'''<score-partwise><part-list><score-part id="P"><part-name>{name}</part-name></score-part></part-list>
                <part id="P"><measure number="1"><attributes><divisions>1</divisions><clef><sign>G</sign><line>2</line>{clef}</clef></attributes>
                {note(step, 4, "la")}</measure></part></score-partwise>'''))
        small = "<clef-octave-change>-1</clef-octave-change>"
        for name, clef, step, found in (("T", "", "E5", [0]), ("T", "", "E4", []), ("T", small, "E5", []), ("Soprano", "", "A5", [])):
            self.assertEqual(check.too_high(document(name, clef, step)), found)
        d = document("男高音", "", "E5")
        look = d.clef(0, 0, "1")
        d.change(check.lower, d, [0])
        self.assertEqual((d.score().lines[0].notes[0].midi, look - d.clef(0, 0, "1"), check.too_high(d)), (64, 7, []))

    def test_nowhere_to_breathe(self):
        long = [note("C5", 4, "la")] * 4
        self.assertEqual(self.found("Soprano", *long), [("1", "连着唱 16 秒没有地方换气，可以加换气记号")])
        for mark in "<articulations><breath-mark/></articulations>", "<fermata/>":
            long[1] = note("C5", 4, "la", extra=f"<notations>{mark}</notations>")
            self.assertEqual(self.found("Soprano", *long), [])

    def test_missing_words_and_wrong_bars(self):
        bars = [note("C5", 4, "home"), note(None, 1) + note("D5", 3), note("C5", 5, "la"), note("C5", 4, "la")]
        self.assertEqual(self.found("Soprano", *bars), [("2", "休止以后的第一个音没有歌词"), ("3", "这一小节比拍号长，多了 1 拍")])


class LoadTest(unittest.TestCase):
    def test_verses_written_by_finale(self):
        lyric = lambda number, text: f'<lyric number="{number}"><syllabic>single</syllabic><text>{text}</text></lyric>'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.xml"
            path.write_text(f"""<score-partwise><part-list><score-part id="P1"><part-name>Alto
                two</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes>
                <note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration>{lyric("part2verse1", "one")}{lyric("part2verse2", "two")}</note>
                <barline location="right"><repeat direction="backward"/></barline></measure></part></score-partwise>""", "utf-8")
            line, = read_tree(load_tree(path)).lines
        self.assertEqual((line.name, [n.lyric for n in line.notes]), ("Alto two", ["one", "two"]))


if __name__ == "__main__":
    unittest.main()
