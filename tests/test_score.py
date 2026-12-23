import tempfile
import unittest
from pathlib import Path

from choir_singer.score import ScoreError, read_score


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
        self.assertEqual((piano.pedal, piano.pedalled), ([(0, 2), (2, 4), (4, 8)], False))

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

    def test_bad_file_gives_readable_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.musicxml"
            path.write_text("不是乐谱", "utf-8")
            with self.assertRaises(ScoreError):
                read_score(path)


if __name__ == "__main__":
    unittest.main()
