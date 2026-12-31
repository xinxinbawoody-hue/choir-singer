"""五线谱编辑：改谱子、边改边听、排版、记住设置。"""
import re
import tempfile
import threading
import time
import unittest
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import replace
from fractions import Fraction
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import soundfile as sf
from PIL import Image

from choir_singer import backup, draft, ghost, heading, piano, session, settings, teams
from choir_singer.app import Base, Row
from choir_singer.document import STEPS, VALUES, Document, EditError, midi_of, pitch_of, syllables
from choir_singer.drawing import paint, read_path, read_row, save, save_pdf
from choir_singer.engraving import Engraver, _part_pedals
from choir_singer.fonts import installed, single
from choir_singer.marks import add_line, add_words, change_dynamic, delete_mark, marks, moment, step_from, next_rehearsal, pushed_rehearsals, rehearsals, set_dynamic, set_rehearsal, set_strength, set_tempo, set_words, strength, stretch, tempos
from choir_singer.mixer import SR, Mixer, Track
from choir_singer.paper import OWN, Paper
from choir_singer.pieces import shift
from choir_singer.player import Player
from choir_singer.render import Countdown, _double, _pitch
from choir_singer.score import Line, Note, Score, load_tree, read_tree
from choir_singer.spacing import Spacing
from choir_singer.signatures import METERS, fifths_at, set_key, set_time, signs, transpose

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


def note(pitch, beats=1, kind="quarter", lyric="", extra=""):
    what = f"<pitch><step>{pitch[0]}</step><octave>{pitch[1]}</octave></pitch>" if pitch else "<rest/>"
    words = f"<lyric><syllabic>single</syllabic><text>{lyric}</text></lyric>" if lyric else ""
    return f"<note>{what}<duration>{int(beats * 2)}</duration>{extra}<voice>1</voice><type>{kind}</type>{words}</note>"


def document(*measures, key=0):
    first = (f"<attributes><divisions>2</divisions><key><fifths>{key}</fifths></key>"
             "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>")
    bars = "".join(f'<measure number="{i + 1}">{first if not i else ""}{m}</measure>' for i, m in enumerate(measures))
    return Document(ET.fromstring('<score-partwise><part-list><score-part id="P1"><part-name>S</part-name></score-part></part-list>'
                                  f'<part id="P1">{bars}</part></score-partwise>'))


def tune(d):
    """[(开始拍, 结束拍, 音高, 歌词)]，没写速度时一分钟 90 拍。"""
    return [(round(n.start * 1.5, 3), round(n.end * 1.5, 3), n.midi, n.lyric) for n in read_tree(d.root).lines[0].notes]


FOUR = "".join(note(p, lyric=w) for p, w in (("C4", "la"), ("D4", "le"), ("E4", "li"), ("F4", "lo")))
EMPTY = note(None, 4, "whole")


class DocumentTest(unittest.TestCase):
    def names(self, d):
        return [n.get("id") for n in d.root.iter("note")]

    def test_moves_by_semitone_octave_and_step(self):
        d = document(FOUR, key=1)            # G 大调：F 要升
        a = self.names(d)
        d.change(d.move, [a[0]], 1)
        d.change(d.move, [a[1]], 0, 1)
        d.change(lambda: d.move([a[2]], steps=1))
        self.assertEqual([x[2] for x in tune(d)], [61, 74, 66, 65])
        self.assertEqual([n.findtext("accidental") for n in d.root.iter("note")], ["sharp", None, None, "natural"])

    def test_shorter_leaves_a_rest_and_longer_covers_what_follows(self):
        d = document(FOUR, EMPTY)
        a = self.names(d)
        d.change(d.set_length, a[0], "eighth")
        self.assertEqual(tune(d)[:2], [(0, .5, 60, "la"), (1, 2, 62, "le")])
        d.change(d.set_length, a[1], "half")
        self.assertEqual(tune(d)[1:], [(1, 3, 62, "le"), (3, 4, 65, "lo")])

    def test_long_note_is_tied_into_the_next_measure(self):
        d = document(FOUR, EMPTY)
        d.change(d.set_length, self.names(d)[3], "half")
        self.assertEqual(tune(d)[-1], (3, 5, 65, "lo"))

    def test_a_long_note_at_the_end_gets_a_new_measure(self):
        d = document(FOUR)
        d.change(d.set_length, self.names(d)[3], "whole")
        self.assertEqual(tune(d)[-1], (3, 7, 65, "lo"))
        self.assertEqual(len(d.parts[0].findall("measure")), 2)

    def test_failed_edit_changes_nothing(self):
        d = document(FOUR)
        before, version = tune(d), d.version

        def halfway(d):                      # 改到一半才发现不行
            d.move(self.names(d), semitones=2)
            d.set_length(self.names(d)[3], "half")
            raise EditError("")
        with self.assertRaises(EditError):
            d.change(halfway, d)
        self.assertEqual((tune(d), d.version, d.unsaved), (before, version, False))

    def test_writes_deletes_ties_and_undoes(self):
        d = document(EMPTY, FOUR)
        chosen = d.change(d.write_note, self.names(d)[0], "G", "quarter")
        self.assertEqual(tune(d)[0][:3], (0, 1, 55))     # 离后面的 C4 最近的 G
        beside = d.around(chosen[0], 1)
        d.change(d.write_note, beside, "G", "quarter")
        d.change(d.tie, chosen[:1])
        self.assertEqual(tune(d)[0][:3], (0, 2, 55))
        version = d.version
        d.change(d.delete, chosen)
        self.assertEqual(tune(d)[0][:3], (1, 2, 55))
        self.assertFalse(any(True for _ in d.root.iter("tie")))
        d.go_to(version)
        self.assertEqual(tune(d)[0][:3], (0, 2, 55))

    def test_lyrics_join_syllables(self):
        d = document(FOUR)
        a = self.names(d)
        d.change(d.set_lyric, a[0], "ri", True)
        d.change(d.set_lyric, a[1], "ver", False)
        kinds = [x.findtext("syllabic") for x in d.root.iter("lyric")]
        self.assertEqual((kinds[:2], d.lyric(a[0])), (["begin", "end"], ("ri", True)))

    def test_copy_and_measures(self):
        d = document(FOUR, EMPTY)
        a = self.names(d)
        d.change(d.paste, a[4], d.copy(a[:2]))
        self.assertEqual([x[:3] for x in tune(d)[4:]], [(4, 5, 60), (5, 6, 62)])
        d.change(d.add_measure, a[0])
        self.assertEqual(tune(d)[4][0], 8)
        d.change(d.delete_measure, a[0])
        self.assertEqual(tune(d)[0][:3], (4, 5, 60))

    def test_saved_file_reads_the_same(self):
        d = Document(load_tree(EXAMPLE))
        with tempfile.TemporaryDirectory() as folder:
            for name in "a.musicxml", "a.mxl":
                d.export(Path(folder) / name)
                self.assertEqual(read_tree(load_tree(Path(folder) / name)).lines, read_tree(d.root).lines)
            with zipfile.ZipFile(Path(folder) / "a.mxl") as file:        # 规定的样子：mimetype 在最前面，不压缩
                self.assertEqual((file.namelist()[0], file.infolist()[0].compress_type), ("mimetype", zipfile.ZIP_STORED))


class PhrasingTest(unittest.TestCase):
    def names(self, d):
        return [n.get("id") for n in d.root.iter("note")]

    def slurs(self, d):
        return [(n.get("id"), x.get("type")) for n in d.root.iter("note") for x in n.findall("notations/slur")]

    def test_slur_is_added_removed_and_goes_with_its_note(self):
        d = document(FOUR, FOUR)
        a = self.names(d)
        d.change(d.slur, a[1:6])
        self.assertEqual(self.slurs(d), [(a[1], "start"), (a[5], "stop")])
        d.change(d.slur, a[1:6])
        self.assertEqual(self.slurs(d), [])
        d.change(d.slur, a[:3])
        d.change(d.delete, [a[2]])
        self.assertEqual(self.slurs(d), [])
        d.change(d.slur, a[:1])              # 只选一个音：连到下一个
        self.assertEqual(self.slurs(d), [(a[0], "start"), (a[1], "stop")])
        with self.assertRaises(EditError):
            d.change(d.slur, self.names(d)[-1:])

    def test_chord_notes_without_a_voice(self):
        """有些软件只给和弦的第一个音写声部和谱表。"""
        first = note("E3", 4, "whole").replace("<voice>1", "<voice>3").replace("</note>", "<staff>2</staff></note>")
        root = document(first + note("G3", 4, "whole").replace("<note>", "<note><chord/>").replace("<voice>1</voice>", "")).root
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.musicxml"
            path.write_text(ET.tostring(root, encoding="unicode"), "utf-8")
            d = Document(load_tree(path))
        upper = list(d.notes)[1]
        self.assertEqual([x.tag for x in d.notes[upper]], ["chord", "pitch", "duration", "voice", "type", "staff"])
        self.assertEqual(len(d.event(upper)[3].notes), 2)

    def test_a_tie_ends_before_the_next_begins(self):
        """MuseScore 按先后读，反过来写会丢掉后一条连音线。"""
        d = document(note("C4") + note("C4") + note("C4", 2, "half"))
        d.tie(list(d.notes)[:3])
        middle = list(ET.fromstring(d.text()).iter("note"))[1]
        self.assertEqual([x.get("type") for x in middle.iter("tied")], ["stop", "start"])

    def test_tie_joins_the_chosen_notes(self):
        d = document(FOUR, EMPTY)
        a = self.names(d)
        d.change(d.set_length, a[0], "half")
        d.change(d.paste, a[2], d.copy(a[:1]))
        a, before = self.names(d), tune(d)
        self.assertEqual([x[:3] for x in before], [(0, 2, 60), (2, 4, 60)])
        d.change(d.tie, a[:2])               # 选中两个：连的是这两个，不是最后一个和它后面的
        self.assertEqual([x[:3] for x in tune(d)], [(0, 4, 60)])
        d.change(d.tie, a[:2])
        self.assertEqual([x[:3] for x in tune(d)], [(0, 2, 60), (2, 4, 60)])

    def test_deleting_a_range_joins_the_rests(self):
        bits = "".join(note(p, .5, "eighth") for p in ("B4", "C5", "C4", "D4", "E4", "F4"))
        d = document(bits + note("G4"), FOUR)
        a = self.names(d)
        kinds = lambda: [(n.findtext("type"), n.find("rest") is not None) for n in d.root.iter("note")]
        self.assertEqual(d.change(d.delete, a[:6]), a[:1])
        self.assertEqual(kinds()[:3], [("half", True), ("quarter", True), ("quarter", False)])     # 三拍：二分加四分
        d.change(d.delete, self.names(d)[:3])
        self.assertEqual(kinds()[:2], [("whole", True), ("quarter", False)])
        b = self.names(d)[1:]
        for name in b[:2]:                   # 一个一个删的不合；再选中一起按一次就合起来
            d.change(d.delete, [name])
        self.assertEqual(len(kinds()), 5)
        d.change(d.delete, b[:2])
        self.assertEqual(kinds()[1:], [("half", True), ("quarter", False), ("quarter", False)])

    def test_flip_turns_the_whole_beam(self):
        beamed = "".join(note(p, .5, "eighth", extra="") for p in ("B4", "C5")) + "".join(note(p) for p in ("C4", "D4", "E4"))
        d = document(beamed)
        a = self.names(d)
        d.change(d.set_length, a[1], "eighth")       # 重新连一次符尾
        stems = lambda: [n.findtext("stem") for n in d.root.iter("note")]
        d.change(d.flip, a[:1])              # 高的音本来朝下；连在一起的两个一起翻
        self.assertEqual(stems(), ["up", "up", None, None, None])
        d.change(d.flip, [a[1], a[2]])
        self.assertEqual(stems(), ["down", "down", "down", None, None])

    def test_long_note_does_not_double_the_slur(self):
        d = document(FOUR, EMPTY)
        a = self.names(d)
        d.change(d.slur, a[2:4])
        d.change(d.set_length, a[3], "whole")
        self.assertEqual([kind for _, kind in self.slurs(d)], ["start", "stop"])

    def test_staccato_sings_shorter_and_accent_louder(self):
        d = document(FOUR)
        a = self.names(d)
        d.change(d.articulate, a[:1], "staccato")
        d.change(d.articulate, a[1:2], "accent")
        self.assertEqual(tune(d)[:2], [(0, .55, 60, "la"), (1, 2, 62, "le")])
        self.assertTrue(read_tree(d.root).lines[0].pushes)
        d.change(d.articulate, a[:1], "staccato")
        d.change(d.articulate, a[1:2], "accent")
        self.assertEqual(tune(d)[0], (0, 1, 60, "la"))
        self.assertIsNone(d.root.find(".//notations"))

    def test_triplet_and_back(self):
        d = document(FOUR)
        a, before = self.names(d), tune(d)
        d.change(d.triplet, a[1])
        d.change(d.write_note, d.around(a[1], 1), "E", "eighth")
        self.assertEqual([x[:3] for x in tune(d)[1:4]], [(1, 1.333, 62), (1.333, 1.667, 64), (2, 3, 64)])
        self.assertEqual([x.get("type") for x in d.root.iter("tuplet")], ["start", "stop"])
        d.change(d.triplet, a[1])
        self.assertEqual(tune(d), before)
        self.assertIsNone(d.root.find(".//time-modification"))

    def test_deleting_the_first_note_of_a_chord_keeps_its_signs(self):
        d = document(FOUR)
        a = self.names(d)
        d.change(d.add_above, a[1], "A")
        d.change(d.triplet, a[1])
        d.change(d.articulate, [a[1]], "staccato")
        d.change(d.slur, [a[1], a[2]])
        signs = lambda: sorted(x.tag for x in d.root.findall(".//notations//*"))
        before, chord = signs(), d.event(a[1])[3].notes
        self.assertEqual(len(chord), 2)
        d.change(d.delete, [chord[0].get("id")])
        self.assertEqual(signs(), before)

    def test_lines_across_a_bar_that_is_added_or_deleted(self):
        bar = "".join(f"<note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration>{x}</note>" for x in ("", "{}"))
        pedal = '<direction><direction-type><pedal type="{}"/></direction-type></direction>'
        d = document("<attributes><divisions>1</divisions></attributes>" + pedal.format("start") + bar.format("") + "</measure><measure number='2'>"
                     + bar.format("") + pedal.format("stop") + "</measure><measure number='3'>" + bar.format(""))
        a = self.names(d)
        d.change(d.tie, [a[1]])
        d.change(d.slur, [a[0], a[2]])
        d.change(d.add_measure, a[0])
        self.assertEqual(d.root.findall(".//tie"), [])
        self.assertEqual([x.get("type") for x in d.root.iter("slur")], ["start", "stop"])
        d.change(d.delete_measure, a[2])
        self.assertEqual(d.root.findall(".//slur"), [])
        where = [(i, x.get("type")) for i, m in enumerate(d.root.iter("measure")) for x in m.iter("pedal")]
        self.assertEqual(where, [(0, "start"), (2, "stop")])

    def test_copying_a_triplet(self):
        d = document(FOUR)
        a = self.names(d)
        d.change(d.triplet, a[0])
        d.change(d.paste, a[2], d.copy([a[0]]))              # 选中一个音，整组一起复制
        bar = d.events(d.measure(0, 0), "1")
        self.assertEqual([e.tuplet for e in bar], [True] * 3 + [False] + [True] * 3 + [False])
        self.assertEqual(sum(e.length for e in bar), 4 * d.divisions(0, 0))
        self.assertEqual([x.get("type") for x in d.root.iter("tuplet")], ["start", "stop"] * 2)
        self.assertEqual(d.lyric(bar[4].notes[0].get("id")), d.lyric(a[0]))

    def test_rests_take_the_length_asked_for(self):
        d = document(note(None, 2, "half") + note("G4") + note("A4"))
        a = self.names(d)
        shape = lambda: [(e.rest, e.length, e.notes[0].findtext("type"), len(e.notes[0].findall("dot"))) for e in d.events(d.measure(0, 0), "1")]
        self.assertEqual(d.change(d.set_length, a[0], "eighth"), [a[0]])
        self.assertEqual(shape(), [(True, 1, "eighth", 0), (True, 1, "eighth", 0), (True, 2, "quarter", 0), (False, 2, "quarter", 0), (False, 2, "quarter", 0)])
        d.change(d.set_length, a[0], "half", 1)              # 变长时盖住后面的音；附点照着写
        self.assertEqual(shape(), [(True, 6, "half", 1), (False, 2, "quarter", 0)])
        d.change(d.set_length, a[0], "whole", 1)             # 到小节末尾为止
        self.assertEqual(shape(), [(True, 8, "whole", 0)])

    def test_after_deleting_from_a_chord_the_next_lower_note_is_chosen(self):
        for which, then in ((0, 62), (1, 60), (2, 62)):
            d = document(note("C4", lyric="la") + note("E4") * 3)
            a = self.names(d)
            d.change(d.add_above, a[0], "G")
            d.change(d.write_at, 0, 0, "1", 0, 29, "quarter")          # D 写在最后，却在中间
            low, *_ = d.events(d.measure(0, 0), "1")
            chord = sorted(low.notes, key=midi_of)
            self.assertEqual([midi_of(n) for n in chord], [60, 62, 67])
            chosen = d.change(d.delete, [chord[which].get("id")])
            self.assertEqual([midi_of(d.notes[n]) for n in chosen], [then])

    def test_a_harmony_note_follows_the_tie(self):
        d = document(note("C4") * 3 + note("D4"), note("D4", 4, "whole"), note("E4", 4, "whole"))
        a = self.names(d)
        d.change(d.tie, [a[3]])
        d.change(d.add_above, a[3], "F")
        self.assertEqual(tune(d)[3][:3], (3, 8, 65))         # 新的音也是一个长音
        self.assertEqual([len(e.notes) for m in range(3) for e in d.events(d.measure(0, m), "1")], [1, 1, 1, 2, 2, 1])
        self.assertEqual([x.get("type") for x in d.root.iter("tie")].count("start"), 2)
        d.change(d.add_above, a[4], "A")     # 从后面那个音加，不往前补
        self.assertEqual([len(e.notes) for m in range(2) for e in d.events(d.measure(0, m), "1")], [1, 1, 1, 2, 3])

    def test_ties_and_slurs_are_copied(self):
        d = document(note("C4") + note("C4") + note("D4") + note("E4"), note("G4") + EMPTY.replace("<duration>8", "<duration>6"), EMPTY)
        a = self.names(d)
        d.change(d.tie, [a[0]])
        d.change(d.slur, a[:4])
        before = tune(d)[:3]
        d.change(d.paste, a[5], d.copy(a[:4]))               # 从第二小节第二拍开始，跨过小节线
        self.assertEqual([(s - 5, e - 5, m) for s, e, m, _ in tune(d)[4:]], [x[:3] for x in before])
        self.assertEqual([x.get("type") for x in d.root.iter("slur")], ["start", "stop"] * 2)
        d.change(d.paste, a[0], d.copy(a[:1]))               # 只复制了一头，就不带线
        self.assertEqual([x.get("type") for x in d.measure(0, 0).iter("tie")], [])
        d = document(note("C4", 3, "half", extra="") + note("C4"), EMPTY, EMPTY)
        a = self.names(d)
        d.change(d.tie, [a[0]])
        last = d.change(d.set_length, a[2], "half", 1)       # 三拍休止，再从第四拍贴：长音自己也跨小节
        d.change(d.paste, d.around(last[0], 1), d.copy(a[:2]))
        self.assertEqual([x[:3] for x in tune(d)], [(0, 4, 60), (7, 11, 60)])

    def test_several_staves_at_once(self):
        d = Document(ET.fromstring('<score-partwise><part-list><score-part id="P1"><part-name>S</part-name></score-part><score-part id="P2">'
                                   '<part-name>A</part-name></score-part></part-list>' + "".join(
                                       f'<part id="{p}"><measure number="1"><attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type>'
                                       f'</time></attributes>{bar}</measure><measure number="2">{EMPTY}</measure></part>' for p, bar in (
                                           ("P1", note("C5") + note("D5") + note("E5") + note("F5")), ("P2", note("C4", 2, "half") + note("G4") + note("A4")))) +
                                   "</score-partwise>"))
        a = self.names(d)
        self.assertEqual(d.between(a[1], a[7]), a[1:4] + a[6:8])
        self.assertEqual(d.between(a[7], a[1]), a[1:4] + a[6:8])          # 从哪个角开始都一样
        self.assertEqual(d.between(a[0], a[2]), a[:3])
        d.change(d.paste, a[4], d.copy(d.between(a[1], a[7])))
        lines = lambda: [[(round(n.start * 1.5, 3), n.midi) for n in line.notes if n.start * 1.5 > 3.9] for line in read_tree(d.root).lines]
        self.assertEqual(lines(), [[(4, 74), (5, 76), (6, 77)], [(5, 67), (6, 69)]])
        with self.assertRaises(EditError):   # 从第二行开始，下面没有第三行
            d.change(d.paste, d.events(d.measure(1, 0), "1")[0].notes[0].get("id"), d.copy(d.between(a[1], a[7])))

    def test_only_the_lyrics_are_pasted(self):
        bars = lambda *lines: Document(ET.fromstring(
            "<score-partwise><part-list>" + "".join(f'<score-part id="P{k}"><part-name>{k}</part-name></score-part>' for k in range(len(lines))) + "</part-list>" + "".join(
                f'<part id="P{k}"><measure number="1"><attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
                f'{bar}</measure></part>' for k, bar in enumerate(lines)) + "</score-partwise>"))
        words = lambda d, p: [d.lyric(e.notes[0].get("id"))[0] for e in d.events(d.measure(p, 0), "1")]
        first = note("C5", lyric="佳") + note("D5") + note("E5", lyric="奶") + note("F5", lyric="蛋")
        d = bars(first, note("C4") + note("D4", lyric="旧") + note("E4") + note("F4"), note("C3") * 4, note("C3", 3, "half") + note("D3"))
        a = self.names(d)
        d.change(d.shift_words, a[:1], 2)
        clip = d.copy(a[:4])
        self.assertEqual(d.change(lambda: d.paste_lyrics(a[4:12], clip)[0]), a[4:5] + a[6:9] + a[10:12])     # 选中了两行，两行都贴
        self.assertEqual([words(d, p) for p in range(3)], [["佳", "", "奶", "蛋"]] * 3)
        self.assertEqual([midi_of(d.notes[n]) for n in a[4:8]], [60, 62, 64, 65])
        self.assertEqual([x.get("relative-y") for x in d.root.iter("lyric")].count(None), 8)
        self.assertEqual(d.paste_lyrics(a[12:13], clip)[1], 1)             # 长音里面的字没有地方写
        self.assertEqual(words(d, 3), ["佳", "蛋"])
        d = bars(first, note(None, 1.5, "quarter") + note("C4", .5, "eighth") + note("D4", .5, "eighth") + note("E4", 1.5, "quarter"))
        a = self.names(d)
        d.paste_lyrics(a[5:6], d.copy(a[:4]))                # 节奏对不上：一个音一个字
        self.assertEqual(words(d, 1), ["", "佳", "奶", "蛋"])

    def test_new_time_signature_next_to_ties_and_triplets(self):
        bar = "".join(f"<note><pitch><step>{x}</step><octave>4</octave></pitch><duration>1</duration></note>" for x in "CDEF")
        d = document("<attributes><divisions>1</divisions></attributes>" + bar + "</measure><measure number='2'>" + bar.replace("C<", "F<", 1))
        a = self.names(d)
        d.change(d.tie, [a[3]])
        d.change(set_time, d, a[0], 3, 4, 0)     # 只改第一小节：分成两小节，后面补了休止符
        self.assertEqual(d.root.findall(".//tie"), [])
        d = document(FOUR)
        a = self.names(d)
        d.change(d.set_length, a[0], "half")
        d.change(d.triplet, a[2])
        d.change(d.triplet, d.change(d.set_length, a[0], "whole")[0])
        with self.assertRaises(EditError):       # 新的小节线会落在三连音中间
            d.change(set_time, d, a[0], 2, 4)

    def test_lengths_inside_a_triplet(self):
        d = document(FOUR)
        a = self.names(d)
        d.change(d.triplet, a[1])            # 一拍分成三个八分音符
        d.change(d.write_note, d.around(a[1], 1), "E", "eighth")
        d.change(d.set_length, a[1], "quarter")
        times = lambda: [x[:3] for x in tune(d)[1:4]]
        self.assertEqual(times(), [(1, 1.667, 62), (2, 3, 64), (3, 4, 65)])
        self.assertEqual([x.get("type") for x in d.root.iter("tuplet")], ["start", "stop"])
        d.change(d.write_note, d.around(a[1], 1), "E", "eighth")
        self.assertEqual(times(), [(1, 1.667, 62), (1.667, 2, 64), (2, 3, 64)])
        d.change(d.set_length, a[1], "16th")
        self.assertEqual(times(), [(1, 1.167, 62), (1.667, 2, 64), (2, 3, 64)])
        with self.assertRaises(EditError):
            d.change(d.set_length, a[1], "half")
        self.assertEqual(times()[0], (1, 1.167, 62))
        last = d.events(d.measure(0, 0), "1")[4].notes[0].get("id")
        d.change(d.set_length, last, "16th")  # 改短最后一个音，括号要包住后面补的休止符
        self.assertEqual([e.notes[0].find("notations/tuplet") is not None for e in d.events(d.measure(0, 0), "1") if e.tuplet],
                         [True] + [False] * (sum(e.tuplet for e in d.events(d.measure(0, 0), "1")) - 2) + [True])
        d.change(d.triplet, a[1])            # 还能合回一个音
        self.assertEqual(times()[0], (1, 2, 62))
        self.assertIsNone(d.root.find(".//time-modification"))

    def test_a_rest_over_a_chord_in_a_triplet(self):
        """三连音里的和弦整个换成休止符；和弦音自己写着别的长度的文件，去掉第一个音也不让小节变长。"""
        d = document(FOUR)
        a = self.names(d)
        d.change(d.triplet, a[1])
        top, = d.change(d.add_above, a[1], "G")
        end = d.events(d.measure(0, 0), "1")[-1].end
        event = d.event(a[1])[3]
        self.assertEqual(len(event.notes), 2)
        event.notes[1].find("duration").text = str(int(event.notes[1].findtext("duration")) + 7)
        before = d.version
        d.change(d.delete, [event.notes[0].get("id")])
        self.assertEqual(d.events(d.measure(0, 0), "1")[-1].end, end)
        d.go_to(before)
        rest, = d.change(d.write_rest, a[1], "eighth")
        self.assertTrue(d.event(rest)[3].rest)
        self.assertEqual(d.events(d.measure(0, 0), "1")[-1].end, end)

    def test_grace_note_takes_time_and_the_lyric_from_the_main_note(self):
        d = document(FOUR)
        a, before = self.names(d), tune(d)
        grace, = d.change(d.add_grace, [a[1]])
        self.assertEqual(tune(d)[1:3], [(1, 1.15, 64, "le"), (1.15, 2, 62, None)])
        self.assertEqual((d.beside(a[0], 1), d.beside(grace, 1), d.beside(grace, -1)), (grace, a[1], a[0]))
        d.change(d.move, [grace], 1)
        self.assertEqual(tune(d)[1][2], 65)
        with self.assertRaises(EditError):
            d.change(d.set_length, grace, "half")
        self.assertEqual(d.change(d.delete, [grace]), [a[1]])
        self.assertEqual(tune(d), before)
        d.change(d.add_grace, [a[1]], False)
        self.assertEqual(tune(d)[1:3], [(1, 1.5, 64, "le"), (1.5, 2, 62, None)])
        d.change(d.delete, [a[1]])               # 主音删了，倚音也没有了
        self.assertIsNone(d.root.find(".//grace"))

    def test_ornaments_use_the_notes_of_the_key(self):
        d = document(FOUR, key=2)                # D 大调：上面是 F♯
        a = self.names(d)
        d.change(d.articulate, a[2:3], "inverted-mordent", "ornaments")
        self.assertEqual([x[2] for x in tune(d)[2:5]], [64, 66, 64])
        d.change(d.articulate, a[2:3], "trill-mark", "ornaments")
        self.assertEqual([x.tag for x in d.root.find(".//ornaments")], ["trill-mark"])
        self.assertEqual([x[2] for x in tune(d)[2:-1]], [64, 66, 64, 66, 64, 66, 64])
        self.assertEqual([x[3] for x in tune(d)[2:4]], ["li", None])
        d.change(d.articulate, a[2:3], "trill-mark", "ornaments")
        self.assertEqual(len(tune(d)), 4)

    def test_tempo(self):
        d = document(FOUR, FOUR)
        d.change(set_tempo, d, (1, 0), 45)
        self.assertEqual((tempos(d), read_tree(d.root).end), ({(1, 0): 45}, 8.0))
        d.change(set_tempo, d, (1, 0), None)
        self.assertEqual(tempos(d), {})


class SignatureTest(unittest.TestCase):
    def music(self, d):
        return [(line.name, sorted((round(n.start, 3), round(n.end, 3), n.midi, n.lyric or "") for n in line.notes),
                 [(round(at, 3), level) for at, level in line.loudness]) for line in read_tree(d.root).lines]

    def test_new_time_signature_keeps_the_music(self):
        for beats, kind in METERS:
            for bar in (0, 3):
                d = Document(load_tree(EXAMPLE))
                before, name = self.music(d), d.measure(0, bar).find("note").get("id")
                d.change(lambda: set_time(d, name, beats, kind))
                self.assertEqual(self.music(d), before, (beats, kind, bar))
                for m in range(bar, len(d.parts[0].findall("measure"))):
                    self.assertEqual(sum(e.length for e in d.events(d.measure(0, m), "1")), d.divisions(0, m) * 4 * beats / kind)

    def test_long_notes_are_split_and_joined_again(self):
        d = document(note("C4", 4, "whole", "la"), FOUR)
        name = d.root.find("part/measure/note").get("id")
        d.change(lambda: set_time(d, name, 3, 4))
        self.assertEqual([(n.findtext("type"), len(n.findall("dot")), len(n.findall("tie"))) for n in d.root.iter("note")][:2],
                         [("half", 1, 1), ("quarter", 0, 1)])
        d.change(lambda: set_time(d, name, 4, 4))
        self.assertEqual([n.findtext("type") for n in d.measure(0, 0).findall("note")], ["whole"])

    def test_new_key_signature_keeps_the_pitches(self):
        d = document(FOUR, FOUR)
        before, name = self.music(d), d.measure(0, 1).find("note").get("id")
        d.change(lambda: set_key(d, name, 2))
        self.assertEqual(self.music(d), before)
        self.assertEqual([n.findtext("accidental") for n in d.root.iter("note")], [None] * 4 + ["natural", None, None, "natural"])
        self.assertEqual((fifths_at(d, 0, 0), fifths_at(d, 0, 1)), (0, 2))


class DraftTest(unittest.TestCase):
    def line(self, *items):
        return Line("S", [Note(a, b, m, "la") for a, b, m in items])

    def test_finds_what_changed(self):
        a = self.line((0, 1, 60), (1, 2, 62), (2, 3, 64)).notes
        self.assertIsNone(draft.compare(a, self.line((0, 1, 60), (1, 2, 62), (2, 3, 64)).notes))
        self.assertEqual(draft.compare(a, self.line((0, 1, 60), (1, 2, 63), (2, 3, 64)).notes), (1, 2, 2, 0))
        self.assertEqual(draft.compare(a, self.line((0, 1, 60), (3, 4, 62), (4, 5, 64)).notes)[3], 2)
        self.assertEqual(draft.compare(a, self.line((0, 1, 60), (2, 3, 64)).notes), (1, 2, 2, 0))

    def test_patch_far_past_the_old_end(self):
        """在很后面写了新的音：原来的声音没有这么长，也要听得到。"""
        line, new = self.line((0, 1, 60)), self.line((0, 1, 60), (12, 13, 64))
        made = draft.patch(draft.track(line, 3), new, draft.compare(line.notes, new.notes))
        self.assertGreater(abs(made.sound[12 * SR:13 * SR]).max(), 100)
        self.assertGreater(abs(made.sound[:SR]).max(), 100)
        self.assertEqual(abs(made.sound[4 * SR:11 * SR]).max(), 0)

    def test_only_the_changed_part_gets_new_sound(self):
        line = self.line((0, 1, 60), (1, 2, 62), (2, 3, 64))
        base = Track(line, np.random.default_rng(1).normal(0, .1, 5 * SR).astype(np.float32))
        new = self.line((0, 1, 60), (1, 2, 69), (2, 3, 64))
        made = draft.patch(base, new, draft.compare(line.notes, new.notes))
        self.assertTrue((made.sound[:int(.9 * SR)] == base.sound[:int(.9 * SR)]).all())
        self.assertTrue((made.sound[int(2.4 * SR):] == base.sound[int(2.4 * SR):]).all())
        middle = made.sound[int(1.3 * SR):int(1.3 * SR) + 4410, 0].astype(float)
        self.assertAlmostEqual(np.abs(np.fft.rfft(middle)).argmax() * 10, 440, delta=10)

    def test_inserted_measure_moves_the_rest(self):
        line = self.line((0, 1, 60), (1, 2, 62))
        base = Track(line, np.random.default_rng(1).normal(0, .1, 4 * SR).astype(np.float32))
        new = self.line((0, 1, 60), (3, 4, 62))
        made = draft.patch(base, new, draft.compare(line.notes, new.notes))
        self.assertTrue((made.sound[int(3.3 * SR):int(3.9 * SR)] == base.sound[int(1.3 * SR):int(1.9 * SR)]).all())

    def test_phrases_are_heard_as_soon_as_they_are_sung(self):
        row = Row(self.line((0, 1, 60), (3, 4, 62), (6, 7, 64)), "#000000")
        row.voice = "tiger"
        row.base = Base(row.line, "tiger", draft.track(row.line, 8), None)
        row.fit()
        plain = row.base.track.sound.copy()
        sung = lambda: Track(row.line, np.random.default_rng(1).normal(size=2 * SR).astype(np.float32) * .1)
        row.pieces = [(3, 4, 2.9, sung()), (6, 7, 5.9, sung())]
        row.fit()
        noise = lambda at: np.abs(np.diff(row.track.block(int(at * SR), SR // 2)[:, 0].astype(float))).mean()    # 噪声代表真唱
        self.assertGreater(noise(3.2), 20 * noise(.2))
        self.assertGreater(noise(6.2), 20 * noise(.2))
        np.testing.assert_array_equal(row.base.track.sound, plain)           # 简单音色自己那一份没有变
        row.take_line(self.line((0, 1, 60), (3, 4, 65), (6, 7, 64)))          # 改了中间那个音：它变回简单音色，后面那句留着
        row.fit()
        self.assertEqual([x[0] for x in row.pieces], [6])
        self.assertLess(noise(3.2), noise(6.2) / 10)
        row.base = Base(row.line, "tiger", sung(), ("tiger",))
        row.fit()
        self.assertEqual((row.pieces, row.track is row.base.track), ([], True))

    def test_undo_brings_the_sung_sound_back(self):
        row = Row(self.line((0, 1, 60), (1, 2, 62)), "#000000")
        sung = Track(row.line, np.ones(3 * SR, np.float32))
        row.base = Base(row.line, row.voice, sung, (row.voice,))
        row.take_line(self.line((0, 1, 60), (1, 2, 65)))
        row.fit()
        self.assertTrue(row.track is not sung and row.recipe is None)
        row.take_line(self.line((0, 1, 60), (1, 2, 62)))
        row.fit()
        self.assertTrue(row.track is sung and row.recipe == (row.voice,))


    def test_clicking_writes_on_the_beat_and_keeps_lyrics(self):
        d = document(EMPTY, FOUR)
        chosen = d.change(d.write_at, 0, 0, "1", 2, 4 * 7 + 1, "quarter")           # 第三拍写 D4
        self.assertEqual(tune(d)[0][:3], (2, 3, 62))
        self.assertEqual(d.change(d.write_at, 0, 0, "1", 2, 4 * 7 + 1, "eighth"), chosen)      # 点在原来的音上就是改它的长短
        self.assertEqual(tune(d)[0][:3], (2, 2.5, 62))
        d.change(d.write_at, 0, 1, "1", 0, 4 * 7 + 4, "quarter")
        self.assertEqual(tune(d)[1], (4, 5, 67, "la"))

    def test_writing_at_the_same_place_makes_a_chord(self):
        d = document(FOUR)
        events = lambda: d.events(d.measure(0, 0), "1")
        first = events()[0].notes[0].get("id")
        new, = d.change(d.write_at, 0, 0, "1", 0, 4 * 7 + 2, "half")          # C4 上面加 E4，长短跟着 C4
        self.assertEqual([n.get("id") for n in events()[0].notes], [first, new])
        above, = d.change(d.add_above, first, "C")
        self.assertEqual([midi_of(n) for n in events()[0].notes], [60, 64, 72])
        self.assertEqual([len(e.notes) for e in events()], [3, 1, 1, 1])
        lines = read_tree(d.root).lines
        self.assertEqual([line.notes[0].midi for line in lines], [72, 64, 60])
        self.assertEqual({line.notes[0].lyric for line in lines}, {"la"})
        d.change(d.delete, [first]), d.change(d.delete, [above])
        self.assertEqual([midi_of(n) for n in events()[0].notes], [64])
        self.assertEqual((tune(d)[0][3], len(read_tree(d.root).lines)), ("la", 1))
        with self.assertRaises(EditError):
            second = events()[1].notes[0].get("id")
            d.change(d.delete, [second])
            d.add_above(second, "C")

    def test_undo_restores_only_what_changed(self):
        d = document(FOUR, FOUR, FOUR)
        first, bars = d.xml, list(d.root.iter("measure"))
        d.change(d.move, [d.measure(0, 1).find("note").get("id")], 1)
        self.assertEqual(d.xml.differs(first), {1})
        d.go_to(0)
        self.assertEqual((d.xml.differs(first), tune(d)[4][2]), (set(), 60))
        self.assertIs(list(d.root.iter("measure"))[2], bars[2])

    def test_key_change_can_replace_later_ones(self):
        d = document(FOUR, FOUR, FOUR, FOUR)
        name = lambda m: d.measure(0, m).find("note").get("id")
        d.change(set_key, d, name(2), 2, 3)
        d.change(set_key, d, name(0), -4, 1)
        self.assertEqual(signs(d, "key"), [(0, -4), (2, 2)])
        d.change(set_key, d, name(1), 1, 1)
        self.assertEqual(signs(d, "key"), [(0, -4), (1, 1), (2, 2)])
        d.change(set_key, d, name(0), -4, 3)
        self.assertEqual(signs(d, "key"), [(0, -4)])
        self.assertEqual([x[2] for x in tune(d)], [60, 62, 64, 65] * 4)

    def test_transposing_keeps_the_place_in_the_key(self):
        d = document("<attributes><divisions>1</divisions><key><fifths>-5</fifths></key></attributes>" + "".join(
            f"<note><pitch><step>{s}</step><alter>{a}</alter><octave>4</octave></pitch><duration>1</duration></note>" for s, a in (("D", -1), ("G", -1), ("G", 0), ("B", -1))))
        spelled = lambda: [pitch_of(n) for n in d.notes.values()]
        before = spelled()
        d.change(transpose, d, 2)                # 降 D 大调到降 E 大调
        self.assertEqual((signs(d, "key"), spelled()), ([(0, -3)], [("E", -1, 4), ("A", -1, 4), ("A", 0, 4), ("C", 0, 5)]))
        d.change(transpose, d, -2)
        self.assertEqual((signs(d, "key"), spelled()), ([(0, -5)], before))
        with self.assertRaises(EditError):
            d.change(transpose, d, 60)
        self.assertEqual(spelled(), before)
        d = document(FOUR)                       # 没写调号
        d.change(transpose, d, -1)
        self.assertEqual((signs(d, "key"), [x[2] for x in tune(d)]), ([(0, 5)], [59, 61, 63, 64]))

    def test_time_change_for_a_few_bars(self):
        d = document(*[FOUR] * 6)
        d.change(set_time, d, d.measure(0, 1).find("note").get("id"), 2, 4, 2)
        self.assertEqual(signs(d, "time"), [(0, (4, 4)), (1, (2, 4)), (5, (4, 4))])
        self.assertEqual([x[2] for x in tune(d)], [60, 62, 64, 65] * 6)

    def test_every_pedal_is_released_for_musescore(self):
        pedal = lambda kind: f'<direction><direction-type><pedal type="{kind}" line="yes" sign="yes"/></direction-type></direction>'
        d = document(pedal("resume") + note("C4", 2, "half") + pedal("resume") + note("C4", 2, "half") + pedal("stop"), pedal("start") + EMPTY)
        d.root.find(".//score-part").append(ET.fromstring("<midi-instrument><midi-program>1</midi-program></midi-instrument>"))
        saved = ET.fromstring(d.text().split("\n", 2)[2])
        self.assertEqual([x.get("type") for x in saved.iter("pedal")], ["start", "stop", "start", "stop", "start", "stop"])
        self.assertEqual(read_tree(saved).lines[0].pedal, read_tree(d.root).lines[0].pedal)


def unbroken():
    """示例谱子，去掉它自己的换行。"""
    root = load_tree(EXAMPLE)
    for measure in root.iter("measure"):
        for item in measure.findall("print"):
            measure.remove(item)
    return Document(root)


class EngravingTest(unittest.TestCase):
    def test_every_note_has_a_place(self):
        d, engraver, look = Document(load_tree(EXAMPLE)), Engraver(), (Spacing().options, "#000000", "#FFFFFF", (None, None), Paper().units)
        self.addCleanup(engraver.close)
        first = engraver.ask(d.xml, look)
        kind, _, pages, _ = engraver.wait_for(first)
        self.assertEqual(kind, "whole")
        self.assertEqual(set().union(*(p.spots for p in pages)), set(d.notes))
        self.assertEqual({(p.width, p.height) for p in pages}, {(1034, 1462)})        # 每一页都一样大
        drawing, down = engraver.wait_for(engraver.ask_row(first, (0, 0)))[4:]
        white = (None, None)
        for scale in (1, 2.5):               # 画出来的线就在记下的位置上
            top, _ = pages[0].systems[0].staves[0]
            left, right = pages[0].systems[0].measures[0]
            strip = paint((round((right - left) * scale), 9), "#FFFFFF", [], [(drawing, -left * scale, (down - top) * scale + 4.5, scale)], white)
            self.assertLess(np.asarray(strip.convert("L")).min(axis=0).max(), 200)
        # 改一个音，只重排它那一行，位置不动
        row = [n for n, spot in pages[0].spots.items() if spot[2] == 1]
        bars = [d.place[n][1] for n in row]
        name = next(n for n in row if d.notes[n].find("pitch") is not None)
        for r in range(2):                   # 什么都没改就单独重排，每个音都要在原处，不然改音时整行会抖一下
            here = [n for n, spot in pages[0].spots.items() if spot[2] == r]
            at = [d.place[n][1] for n in here]
            alone = engraver.wait_for(engraver.ask_system(d.xml, look, first, (0, r), min(at), max(at)))[4]
            self.assertLess(max(abs(alone.spots[n][0] - pages[0].spots[n][0]) for n in here), .5)
        d.change(d.set_length, name, "eighth")
        asked = engraver.ask_system(d.xml, look, first, (0, 1), min(bars), max(bars))
        kind, _, layout, place, page, drawing, down = engraver.wait_for(asked)
        self.assertEqual((kind, layout, place, len(page.systems)), ("system", first, (0, 1), 1))
        self.assertEqual(set(page.spots), set(row))
        self.assertAlmostEqual(page.spots[name][0], pages[0].spots[name][0], delta=2)
        # 单独重排的这一行，和以后再要这一行，画出来一模一样
        kept, moved = engraver.wait_for(engraver.ask_row(first, (0, 1)))[4:]
        top = pages[0].systems[1].top
        made = [paint((1239, 300), "#FFFFFF", [], [(x, 0, y - top + 20, 1)], (None, None)).tobytes() for x, y in ((drawing, down), (kept, moved))]
        self.assertEqual(*made)

    def test_chosen_fonts_change_the_picture(self):
        """英文换了字体，位置按它的字宽留；中文只换样子。"""
        fonts = installed()
        latin = next(n for n in ("Courier New", "DejaVu Sans Mono") if n in fonts[1])
        for name, files in ((latin, fonts[1][latin]), *list(fonts[0].items())[:3]):
            for file in files:
                self.assertIn(single(file, name)[:4], (b"\0\1\0\0", b"OTTO", b"true"))
        engraver, d = Engraver(), Document(load_tree(EXAMPLE))
        self.addCleanup(engraver.close)
        d.change(d.set_lyric, next(iter(d.notes)), "晚风wind")
        made = []
        for chosen in ((None, None), (None, (latin, tuple(fonts[1][latin])))):
            asked = engraver.ask(d.xml, (Spacing().options, "#000000", "#FFFFFF", chosen, Paper().units))
            page = engraver.wait_for(asked)[2][0]
            drawing, down = engraver.wait_for(engraver.ask_row(asked, (0, 0)))[4:]
            made.append((paint((1239, 600), "#FFFFFF", [], [(drawing, 0, down, 1)], chosen).tobytes(), page.words))
        self.assertNotEqual(made[0][0], made[1][0])
        self.assertNotEqual(made[0][1], made[1][1])

    def test_the_previewed_note_is_the_engraved_one(self):
        """写音时鼠标下面的音符，和写下去以后排出来的一样：每种长短、带不带附点、符干朝上朝下。"""
        notes = "".join(f'<measure number="{k}">{"" if k else "<attributes><divisions>32</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"}<note><pitch><step>{step}</step><octave>{octave}</octave></pitch>'
                        f'<duration>{int(VALUES[value] * 32 * (3 if dots else 2) / 2)}</duration><type>{value}</type>{"<dot/>" * dots}</note></measure>'
                        for k, (value, dots, (step, octave)) in enumerate(product(VALUES, (0, 1), (("F", 4), ("D", 5), ("B", 5)))))
        root = ET.fromstring('<score-partwise version="3.1"><part-list><score-part id="P1"><part-name>S</part-name></score-part></part-list>'
                             f'<part id="P1">{notes}</part></score-partwise>')
        d, engraver, look = Document(root), Engraver(), (Spacing().options, "#000000", "#FFFFFF", (None, None), Paper().units)
        self.addCleanup(engraver.close)
        known, seen = lambda p: (p.kind, *(round(v) for v in p.numbers), re.sub(r" ?([A-Z]) ?", r"\1", p.glyph[0]) if p.glyph else ""), 0
        for _, rows in engraver.wait_for(engraver.ask_print(d.xml, look))[2]:
            for drawing, _ in rows:
                pieces, staves = drawing.loose[1], drawing.loose[3]
                for head in (p for p in pieces if p.kind == "head"):
                    name, seen = head.owners[0], seen + 1
                    value, dots = d.notes[name].findtext("type"), len(d.notes[name].findall("dot"))
                    made = ghost.note(*head.numbers[:2], staves[0], value, dots)
                    lines = [p for p in pieces if p.kind == "ledger" and abs(p.numbers[0] - head.numbers[0]) < 60]
                    self.assertEqual(sorted(map(known, made)), sorted(map(known, [p for p in pieces if name in p.owners] + lines)), (value, dots))
        self.assertEqual(seen, 42)

    def test_piano_keys_for_clicking(self):
        """音源不在就说打不开；声音一响就换，前一个很快收掉。"""
        with self.assertRaises(piano.PianoError):
            piano.keys("x")
        player = Player(Mixer())
        with mock.patch.object(player, "_do"):
            player.ping(np.ones((3000, 2), np.float16))
            self.assertEqual(player.next_block()[-1, 0], 1)
            player.ping(np.zeros((3000, 2), np.float16))
        out = player.next_block()
        self.assertEqual((out[0, 0], out[399, 0], out[-1, 0]), (1, 0, 0))

    def test_space_between_verses(self):
        """几段歌词之间的距离和 Spacing 说的一样；最下面一段不碰到下一条五线谱。"""
        d = Document(load_tree(EXAMPLE))
        names = [n for n in d.notes if d.place[n][0] == 0 and d.lyric(n)[0]][:6]
        d.change(lambda d: [d.set_lyric(n, "风", verse=v) for n in names for v in (2, 3)] and [], d)
        d.change(lambda d: d.move(names[1:3], octaves=-1), d)        # 符干朝下伸得很低，歌词要让开
        for spacing in Spacing(), Spacing(lyric=120, verses=150):
            engraver = Engraver()
            self.addCleanup(engraver.close)
            asked = engraver.ask(d.xml, (spacing.options, "#000000", "#FFFFFF", (None, None), Paper().units))
            page = engraver.wait_for(asked)[2][0]
            drawing, down = engraver.wait_for(engraver.ask_row(asked, (0, 0)))[4:]
            staves = page.systems[0].staves
            gap, first = (staves[0][1] - staves[0][0]) / 4, page.words[names[0]][1]
            last = first + 2 * spacing.verse * gap
            self.assertLess(last + .3 * gap, staves[1][0])
            picture = paint((round(page.words[names[0]][0]) + 4, round(staves[1][0]) + 20), "#FFFFFF", [], [(drawing, 0, down, 1)], (None, None))
            ink = np.asarray(picture.convert("L"))[round(first + .8 * gap):round(staves[1][0] - 1), round(page.words[names[0]][0]):] < 160
            rows = np.flatnonzero(ink.any(1)) + round(first + .8 * gap)
            self.assertAlmostEqual(rows.max(), last, delta=.85 * gap)

    def test_names_get_their_jobs(self):
        """作者前面写上“作词：”；自己写过的不重复写；英文谱子写英文，也可以自己选。"""
        d = Document(load_tree(EXAMPLE))
        put = lambda **new: d.change(lambda d: heading.write(d, dict.fromkeys(heading.FIELDS, "") | new), d) or [x.text for x in heading.lines(d.root)]
        with mock.patch.object(settings, "get", lambda name: None):
            self.assertEqual(put(title="晚风", lyricist="甲", composer="乙", arranger="丙 编曲"), ["晚风", "作词：甲", "作曲：乙", "丙 编曲"])
            self.assertEqual(put(title="Wind", lyricist="A", composer="Music by B", arranger="C"), ["Wind", "Words by A", "Music by B", "Arranged by C"])
            left, right = [[x.y for x in heading.lines(d.root) if x.side == side][0] for side in ("left", "right")]
            self.assertEqual(left, right)    # 两边从同一行开始
        with mock.patch.object(settings, "get", lambda name: False):
            self.assertEqual(put(title="晚风", lyricist="甲"), ["晚风", "甲"])
        with mock.patch.object(settings, "get", lambda name: "en"):
            self.assertEqual(put(title="晚风", lyricist="甲", arranger="乙"), ["晚风", "Words by 甲", "Arranged by 乙"])

    def test_moved_notes_look_engraved(self):
        """改了音高，先挪一下的样子和重新排好的一模一样：符头、符干、加线、升降号、延音线。"""
        d, engraver = unbroken(), Engraver()
        self.addCleanup(engraver.close)
        look = Spacing().options, "#000000", "#FFFFFF", (None, None), Paper().units
        rows = lambda: engraver.wait_for(engraver.ask_print(d.xml, look))[2][0][1]
        looks = lambda: {n: (STEPS.index(step) + 7 * octave, note.findtext("accidental") or "") for n, note in d.notes.items()
                         if note.find("pitch") is not None for step, _, octave in (pitch_of(note),)}
        paper = lambda drawing: np.asarray(paint((2478, 700), "#FFFFFF", [], [(drawing, 0, -200, 2)], (None, None)).convert("L")).astype(int)
        name = next(n for n in d.notes if d.place[n][:2] == (0, 1) and d.notes[n].find("pitch") is not None)      # 单独的二分音符
        drawing = rows()[0][0]
        for step in (1, 2, 3, -4, -6):       # 在调里的音上走，没有升降号就不会挪动左右的位置
            before = looks()
            d.change(lambda: d.move([name], steps=step))
            changes = {n: (before[n][0] - height, sign) for n, (height, sign) in looks().items() if before[n] != (height, sign)}
            quick, real = paper(drawing.altered(lambda pieces, staves: shift(pieces, staves, changes))), paper(rows()[0][0])
            self.assertGreater((abs(paper(drawing) - real) > 60).sum(), 100)
            self.assertLess((abs(quick - real) > 60).sum(), 12, step)
            drawing = rows()[0][0]

    def test_seconds_stand_side_by_side(self):
        """和弦里的音变成二度，符头马上左右错开，不再是二度又回到一列；符干、升降号、附点、加线都和重新排好的一样。"""
        note = lambda h, first, kind, long: (f'<note>{"" if first else "<chord/>"}<pitch><step>{STEPS[h % 7]}</step><octave>{h // 7}</octave></pitch><duration>{long}</duration>'
                                             f'<voice>1</voice><type>{kind}</type></note>')
        for kind, long, heights in ("quarter", 1, (35, 37)), ("quarter", 1, (28, 31, 33)), ("whole", 4, (31, 33)), ("half", 2, (41, 43, 45)):
            chord = "".join(note(h, not k, kind, long) for k, h in enumerate(heights))
            d = Document(ET.fromstring('<score-partwise><part-list><score-part id="P1"><part-name>S</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions>'
                                       '<time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>' + chord * (4 // long) + "</measure></part></score-partwise>"))
            engraver = Engraver()
            self.addCleanup(engraver.close)
            look = Spacing().options, "#000000", "#FFFFFF", (None, None), Paper().units
            drawing = lambda: engraver.wait_for(engraver.ask_print(d.xml, look))[2][0][1][0][0]
            name = list(d.notes)[-1]         # 最后一个和弦的最高音：它变了，前面的位置不受影响
            now, seen = drawing(), set()
            for step in (-1, 1, 1, -1):
                d.change(lambda: d.move([name], steps=step))
                quick, real = now.altered(lambda pieces, staves: shift(pieces, staves, {name: (-step, "")})), drawing()
                found = []
                for shown in quick, real:
                    pieces, top = shown.loose[1], shown.loose[3][0][0]
                    base = min(p.numbers[0] for p in pieces if p.kind == "head" and p.owners[0] in list(d.notes)[:1])
                    last = [p for p in pieces if p.kind in ("head", "stem", "ledger", "dot", "sign") and p.numbers[0] > base + (600 if long < 4 else -600)]
                    right = max(p.numbers[0] for p in last if p.kind == "head")
                    found.append(sorted((p.kind, *(round((v - (top if i % 2 else right)) / 5) for i, v in enumerate(p.numbers[:4 if p.kind in ("stem", "ledger") else 2]))) for p in last))
                self.assertEqual([x[0] for x in found[0]], [x[0] for x in found[1]])
                self.assertLessEqual(max(abs(a - b) for x, y in zip(*found) for a, b in zip(x[1:], y[1:])), 2, (kind, heights, step))
                seen.add(len({p.numbers[0] for p in real.loose[1] if p.kind == "head" and p.owners[0] in list(d.notes)[-len(heights):]}))
                now = real
            self.assertEqual(seen, {1, 2}, (kind, heights))

    def test_beams_follow_their_notes(self):
        """连着的八分音符：动了一个音，横杠的高低、斜度、在上面还是下面，和重新排好的一样；几根符干都接得上。"""
        note = lambda p, beam: (f'<note><pitch><step>{p[0]}</step><octave>{p[1]}</octave></pitch><duration>1</duration><voice>1</voice>'
                                f'<type>eighth</type><beam number="1">{beam}</beam></note>')
        bar = lambda *names: "".join(note(p, beam) for p, beam in zip(names, ("begin", "continue", "continue", "end")))
        d = Document(ET.fromstring(
            '<score-partwise><part-list><score-part id="P1"><part-name>S</part-name></score-part></part-list><part id="P1"><measure number="1">'
            '<attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>'
            + bar("F4", "A4", "G4", "B4") + bar("D5", "E5", "C5", "F5") + "</measure></part></score-partwise>"))
        engraver = Engraver()
        self.addCleanup(engraver.close)
        look = Spacing().options, "#000000", "#FFFFFF", (None, None), Paper().units
        drawing = lambda: engraver.wait_for(engraver.ask_print(d.xml, look))[2][0][1][0][0]
        numbers = lambda pieces, kind: sorted(tuple(round(v) for v in p.numbers[:8]) for p in pieces if p.kind == kind)
        names, now, turned = list(d.notes), drawing(), 0
        for k, step in ((0, -2), (1, 3), (3, 5), (4, -3), (7, 2), (2, 6), (0, 9), (5, -8), (6, -4), (4, -5)):
            d.change(lambda: d.move([names[k]], steps=step))
            quick, real = now.altered(lambda pieces, staves: shift(pieces, staves, {names[k]: (-step, "")})), drawing()
            for kind in ("bar", "stem"):
                was, a, b = (numbers(x.loose[1], kind) for x in (now, quick, real))
                self.assertEqual(len(a), len(b))
                self.assertLess(np.abs(np.array(a) - np.array(b)).max(), 5, (kind, k, step))
                turned += kind == "bar" and any((x[5] > x[1]) != (y[5] > y[1]) for x, y in zip(was, b))
            now = real
        self.assertGreater(turned, 0)        # 其中有换到另一边的

    def test_paper_and_pdf(self):
        self.assertEqual((Paper().units, Paper("A4", True, 200).units), ((2720, 3847), (1923, 1360)))
        self.assertEqual([round(v) for v in Paper("Letter").points], [612, 792])
        d, engraver = unbroken(), Engraver()
        self.addCleanup(engraver.close)
        counts = []
        for paper in (Paper(), Paper("A5", size=160), Paper(OWN, size=60, width=400, height=300)):
            look = Spacing().options, "#000000", "#FFFFFF", (None, None), paper.units
            pages = engraver.wait_for(engraver.ask_print(d.xml, look))[2]
            self.assertAlmostEqual(pages[0][0].width / pages[0][0].height, paper.mm[0] / paper.mm[1], delta=.01)
            self.assertTrue(all(len(rows) == len(page.systems) for page, rows in pages))
            with tempfile.TemporaryDirectory() as folder:
                file = Path(folder) / "晚风.pdf"
                save_pdf(file, pages, paper.points, [(100, 40, 30, "start", "晚风 Wind", False, (None, None))], (None, None), "晚风")
                data = file.read_bytes()
            self.assertTrue(data.startswith(b"%PDF"))
            self.assertEqual(data.count(b"/Type /Page\n"), len(pages))
            counts.append(sum(len(rows) for _, rows in pages))
        self.assertGreater(counts[1], counts[0])     # 纸小，一行放得下的小节少，行数就多
        self.assertGreater(counts[0], counts[2])

    def test_heading_and_line_breaks(self):
        """有谱头时五线谱往下挪；自己定的换行照做，单独重排一行也还在原处。"""
        d, engraver, look = unbroken(), Engraver(), (Spacing().options, "#000000", "#FFFFFF", (None, None), Paper().units)
        self.addCleanup(engraver.close)
        d.change(heading.write, d, dict.fromkeys(heading.FIELDS, ""))
        rows = lambda pages: [sorted({d.place[n][1] for n, s in p.spots.items() if s[2] == r}) for p in pages for r in range(len(p.systems))]
        plain = engraver.wait_for(engraver.ask(d.xml, look))[2]
        self.assertAlmostEqual(plain[0].systems[0].top, heading.PLAIN, delta=1)
        for lines in (1, 4):
            d.change(heading.write, d, dict(heading.read(d.root), title="晚风", composer="\n".join("abcd"[:lines])))
            top = engraver.wait_for(engraver.ask(d.xml, look))[2][0].systems[0].top
            self.assertAlmostEqual(top, heading.staff_top(d.root), delta=2)
        wide = Spacing(margins=140, heading=150)             # 自己调过页边距和标题的距离
        page = engraver.wait_for(engraver.ask(d.xml, (wide.options, *look[1:])))[2][0]
        self.assertAlmostEqual(page.systems[0].top, heading.staff_top(d.root, wide.air), delta=3)
        self.assertAlmostEqual(page.width - page.systems[0].right, heading.SIDE * 1.4, delta=3)
        self.assertGreater(heading.staff_top(d.root, wide.air), top + 25)
        name = next(n for n, place in d.place.items() if place == (0, 1))
        d.change(d.toggle_break, name)
        first = engraver.ask(d.xml, look)
        pages = engraver.wait_for(first)[2]
        self.assertEqual(rows(pages)[0], [0, 1])
        self.assertEqual(rows(pages)[1][0], 2)
        for r, bars in enumerate(rows(pages[:1])):
            alone = engraver.wait_for(engraver.ask_system(d.xml, look, first, (0, r), bars[0], bars[-1]))[4]
            here = [n for n, s in pages[0].spots.items() if s[2] == r]
            self.assertLess(max(abs(alone.spots[n][0] - pages[0].spots[n][0]) for n in here), .5)
        again = Document(ET.fromstring(d.text().split("\n", 2)[2]))
        self.assertEqual(again.xml.breaks(), {2})
        self.assertEqual(heading.read(again.root), heading.read(d.root))
        d.change(d.toggle_break, name)
        self.assertEqual(d.xml.breaks(), set())
        with self.assertRaises(EditError):
            d.change(d.toggle_break, list(d.notes)[-1])

    def test_a_picture_can_be_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            save(paint((4, 3), "#102030", [], [], (None, None)), Path(folder) / "a.png")
            with Image.open(Path(folder) / "a.png") as image:
                self.assertEqual((image.size, image.getpixel((1, 1))), ((4, 3), (16, 32, 48)))

    def test_paths_and_text_are_read(self):
        """SVG 里各种写法的线都认得；字体里没有的字换别的字体写。"""
        box = lambda text: [round(v, 1) for v in (lambda b: (b.left(), b.top(), b.right(), b.bottom()))(read_path(text).getBounds())]
        self.assertEqual(box("M 1 2 L5 2 V 8 H1 Z"), [1, 2, 5, 8])
        self.assertEqual(box("m1,2 l4,0 v6 h-4z"), [1, 2, 5, 8])
        self.assertEqual(box("M0 0C0 0 4-4 8 0S12 4 16 0"), box("M0 0C0 0 4 -4 8 0C12 4 12 4 16 0"))
        self.assertEqual(box("M0 0Q4 4 8 0T16 0"), box("M0 0Q4 4 8 0Q12 -4 16 0"))
        row = ('<g id="s" class="system"><g class="tempo"><text x="50" y="50" text-anchor="{}" font-size="0px"><tspan font-size="30px">'
               'a 晚♩</tspan></text></g><g class="placeholder"><rect x="0" y="0" width="100" height="100" /></g>')
        head = '<defs /><svg width="100" viewBox="0 0 100 100"><g class="page-margin">'
        ink = []
        for anchor in ("start", "end"):
            drawing = read_row(head, row.format(anchor) + "</g>", "#000000")
            dark = np.asarray(paint((100, 100), "#FFFFFF", [], [(drawing, 0, 0, 1)], (None, None)).convert("L")) < 128
            ink.append((dark[:, :49].sum(), dark[:, 51:].sum()))
        self.assertEqual((ink[0][0], ink[1][1]), (0, 0))
        self.assertGreater(min(ink[0][1], ink[1][0]), 100)

    def test_pedal_lines_do_not_touch(self):
        line = lambda *x: 'class="pedal"><polyline points="{},10 {},20 {},20 {},10 " /></g>'.format(x[0], x[0], x[1], x[1])
        made = _part_pedals("<g " + line(100, 900) + "<g " + line(900, 1500))
        self.assertIn("764,10", made)
        self.assertIn("1500,10", made)


class MarksTest(unittest.TestCase):
    def setUp(self):
        self.d = Document(load_tree(EXAMPLE))
        self.names = [n for n, place in self.d.place.items() if place == (0, 1) and self.d.notes[n].find("pitch") is not None]

    def kinds(self, kind):
        return [m for m in marks(self.d, 0) if m.kind == kind]

    def test_dynamics_can_be_written_changed_and_removed(self):
        d, before = self.d, self.kinds("dynamics")
        d.change(set_dynamic, d, self.names, "p")
        new = next(m for m in self.kinds("dynamics") if m.start[0] == 1)
        soft = read_tree(d.root).lines[0].loudness
        d.change(change_dynamic, d, new, "ff")
        self.assertEqual(next(m for m in self.kinds("dynamics") if m.start == new.start).text, "ff")
        self.assertNotEqual(read_tree(d.root).lines[0].loudness, soft)
        d.change(delete_mark, d, replace(new, text="ff"))
        self.assertEqual([m for m in self.kinds("dynamics")], [m for m in before if m.start != new.start])

    def test_octave_lines(self):
        """8va 和 8vb：加上、换掉、拉长、复制小节；两只手的号码不一样，只排一行时从上一行连过来、连到下一行去。"""
        from choir_singer import bars
        from choir_singer.blank import KINDS, make
        from choir_singer.engraving import excerpt, tidy
        from choir_singer.marks import octaves_at
        d = Document(make(next(x for x in KINDS.values() if len(x) == 5), bars=6))
        d.change(lambda d: [d.write_note(d.measure(4, m).find("note").get("id"), "C", "whole", 0) for m in range(6)] and [], d)
        name = lambda m, staff="1": next(n.get("id") for n in d.measure(4, m).findall("note") if n.findtext("staff") == staff)
        before = [midi_of(d.notes[name(m)]) for m in range(6)]
        d.change(lambda d: add_line(d, [name(0), name(3)], "8va"), d)
        d.change(lambda d: add_line(d, [name(1, "2"), name(2, "2")], "8vb"), d)
        found = [m for m in marks(d, 4) if m.kind == "octave"]
        self.assertEqual([(m.text, m.staff, m.start[0], m.end) for m in found], [("8vb", "2", 1, (2, 4)), ("8va", "1", 0, (3, 4))])
        self.assertEqual([octaves_at(found, "1", (m, 0)) for m in range(6)], [1, 1, 1, 1, 0, 0])
        self.assertEqual([octaves_at(found, "2", (m, 0)) for m in range(4)], [0, -1, -1, 0])
        self.assertEqual([midi_of(d.notes[name(m)]) for m in range(6)], before)
        root = excerpt(tidy(d.xml.lines(1, 2).tree()), 1, 2)
        shifts = [(m, x.get("type"), x.get("number")) for m, measure in enumerate(root.findall("part")[4].findall("measure")) for x in measure.iter("octave-shift")]
        self.assertEqual(shifts, [(0, "down", "1"), (1, "up", "2"), (2, "stop", "2"), (3, "stop", "1")])
        d.change(lambda d: bars.paste_bars(d, 4, 4, bars.copy_bars(d, (4, 5, 1, 2))) and [], d)      # 8va 没有整条在里面，只有 8vb 跟着
        self.assertEqual([(m.text, m.start[0]) for m in marks(d, 4) if m.kind == "octave"], [("8vb", 1), ("8va", 0), ("8vb", 4)])
        mark = next(m for m in marks(d, 4) if m.text == "8va")
        d.change(lambda d: stretch(d, mark, (1, Fraction(2)), (2, Fraction(2))), d)
        d.change(lambda d: add_line(d, [name(2)], "8vb"), d)
        self.assertEqual([(m.text, m.start, m.end) for m in marks(d, 4) if m.staff == "1"],
                         [("8va", (1, 2), (2, 0)), ("8vb", (2, 0), (2, 4))])
        d.score()

    def test_lines_never_overlap_and_can_be_stretched(self):
        d = self.d
        for text in ("pedal", "crescendo"):
            kind = "pedal" if text == "pedal" else "wedge"
            d.change(add_line, d, self.names, text)
            line = self.kinds(kind)[0]
            self.assertEqual((line.start[0], line.text), (1, text))
            d.change(stretch, d, line, line.start, (2, Fraction(1)))
            self.assertEqual(self.kinds(kind)[0].end, (2, Fraction(1)))
            d.change(add_line, d, self.names[-1:], text)             # 压在上面再画一条
            lines = self.kinds(kind)
            self.assertTrue(all(a.end <= b.start for a, b in zip(lines, lines[1:])))
            self.assertGreater(len(lines), 1)
        again = Document(ET.fromstring(d.text().split("\n", 2)[2]))
        self.assertEqual(marks(again, 0), marks(d, 0))

    def test_pedal_lines_share_their_border(self):
        """拖两条挨着的踏板中间那个地方，旁边的跟着走，不留空也不叠；整条被盖住的就没有了。写的先后和时间一样，排版才画得对。"""
        from choir_singer.blank import KINDS, make
        d = Document(make(next(x for x in KINDS.values() if len(x) == 5), bars=6))
        d.change(lambda d: [d.write_note(d.measure(4, m).find("note").get("id"), "C", "whole", 0) for m in range(6)] and [], d)
        name = lambda m: next(n.get("id") for n in d.measure(4, m).findall("note") if n.findtext("staff") == "1")
        for m in range(4):
            d.change(lambda d: add_line(d, [name(m)], "pedal"), d)
        lines = lambda: [(m.start, m.end) for m in marks(d, 4) if m.kind == "pedal"]
        pick = lambda k: [m for m in marks(d, 4) if m.kind == "pedal"][k]
        d.change(stretch, d, pick(1), (1, Fraction(0)), (2, Fraction(1)))
        self.assertEqual([(moment(d, 4, a), moment(d, 4, b)) for a, b in lines()], [((0, 0), (1, 0)), ((1, 0), (2, 1)), ((2, 1), (3, 0)), ((3, 0), (4, 0))])
        d.change(stretch, d, pick(1), (0, Fraction(2)), pick(1).end)
        self.assertEqual(lines()[0], ((0, 0), (0, 2)))
        d.change(stretch, d, pick(1), pick(1).start, (3, Fraction(2)))
        self.assertEqual([(a, moment(d, 4, b)) for a, b in lines()], [((0, 0), (0, 2)), ((0, 2), (3, 2)), ((3, 2), (4, 0))])
        kinds = [x.get("type") for x in d.parts[4].iter("pedal")]
        self.assertEqual(kinds, ["start", "stop"] * 3)
        self.assertEqual([step_from(d, 4, (1, Fraction(0)), 1), step_from(d, 4, (1, Fraction(4)), -1), step_from(d, 4, (0, Fraction(0)), -1)], [(2, 0), (1, 0), None])
        self.assertEqual(step_from(d, 4, (5, Fraction(0)), 1), (5, 4))       # 最后一个小节的结尾

    def test_strength_of_one_note(self):
        d, name = self.d, self.names[0]
        d.change(set_strength, d, [name], 120)
        self.assertEqual(strength(d, [name]), 120)
        line = read_tree(d.root).lines[0]
        note = next(n for n in line.notes if n.ref == name)
        gain = lambda at: float(np.interp(at, *zip(*line.pushes)))
        self.assertGreater(gain((note.start + note.end) / 2), 1.5)
        self.assertEqual(gain(line.end + 1), 1)
        self.assertIsNone(draft.compare(line.notes, read_tree(load_tree(EXAMPLE)).lines[0].notes))      # 只变音量，不用重唱
        d.change(set_strength, d, [name], None)
        self.assertEqual(read_tree(d.root).lines[0].pushes, [])

    def test_extender_after_a_word(self):
        d, name = self.d, self.names[0]
        d.change(d.set_lyric, name, "风", False, True)
        self.assertTrue(d.extended(name))
        d.change(d.set_lyric, name, "雨")                             # 只改字，线还在
        self.assertTrue(d.extended(name))
        d.change(d.extend, name, False)
        self.assertEqual((d.lyric(name)[0], d.extended(name)), ("雨", False))

    def test_words_on_the_score(self):
        d = Document(load_tree(EXAMPLE))
        words = lambda d: [m for m in marks(d, 0) if m.kind == "words"]
        before, name = len(words(d)), next(n for n, (p, m) in d.place.items() if (p, m) == (0, 1))
        add_words(d, [name], "More intense")
        mark = next(m for m in words(d) if m.text == "More intense")
        self.assertEqual((mark.start, len(words(d))), ((1, 0), before + 1))
        set_words(d, mark, "Andante")
        mark = next(m for m in words(d) if m.text == "Andante")
        direction = next(x for x in d.root.iter("direction") if x.findtext("direction-type/words") == "Andante")
        direction.append(ET.Element("sound", tempo="80"))
        set_words(d, mark, "dolce")                          # 不再是速度了，也不能再照原来的速度唱
        self.assertEqual((direction.find("sound").get("tempo"), direction.findtext("direction-type/words")), (None, "dolce"))
        set_words(d, next(m for m in words(d) if m.text == "dolce"), "")
        self.assertEqual(len(words(d)), before)

    def test_new_notes_follow_the_accidentals_of_the_bar(self):
        """同一小节前面写了 F♯，后面再写 F 还是 F♯，和谱子上看到的一样；下一小节、别的八度不管。"""
        d = document(note("F4") + note(None) + note(None) + note(None), note(None, 4, "whole"))
        a = list(d.notes)
        d.change(lambda: d.move([a[0]], semitones=1))
        d.change(d.write_note, a[1], "F", "quarter")
        d.change(d.write_at, 0, 0, "1", 2, 3 + 7 * 4, "quarter")
        d.change(d.write_at, 0, 0, "1", 3, 3 + 7 * 5, "quarter")
        d.change(d.write_at, 0, 1, "1", 0, 3 + 7 * 4, "quarter")
        self.assertEqual([midi_of(n) for n in d.root.iter("note") if n.find("pitch") is not None], [66, 66, 66, 77, 65])
        self.assertEqual([n.findtext("accidental") for n in d.root.iter("note") if n.find("pitch") is not None], ["sharp"] + [None] * 4)

    def test_steps_that_change_nothing_are_not_kept(self):
        """删一个休止符，谱子没变：撤回时不多出一步。贴一个休止符，贴的地方还选中着。"""
        d = document(FOUR)
        a = list(d.notes)
        rest, = d.change(d.delete, [a[1]])
        before = d.version
        self.assertEqual(d.change(d.delete, [rest]), [rest])
        self.assertEqual(d.version, before)
        there, = d.change(d.paste, a[2], d.copy([rest]))
        self.assertTrue(d.event(there)[3].rest)
        self.assertNotEqual(d.version, before)

    def test_rehearsal_marks_move_along(self):
        d = document(*[note("C4") * 4] * 7)
        for m, text in ((1, "A"), (3, "B"), (4, "副歌"), (5, "C"), (6, "E")):
            set_rehearsal(d, (m, 0), text)
        self.assertEqual(pushed_rehearsals(d, (2, 0), "B"), [((3, 0), "C"), ((5, 0), "D")])       # E 本来就空着一个，不用动
        self.assertEqual(pushed_rehearsals(d, (2, 0), "X"), [])
        self.assertEqual(pushed_rehearsals(d, (6, 0), "E"), [])

    def test_rehearsal_marks(self):
        d = document(*[note("C4") * 4] * 4)
        self.assertEqual(next_rehearsal(d, 1), "A")
        set_rehearsal(d, (1, 0), "A")
        set_rehearsal(d, (2, 0), "副歌 9")
        self.assertEqual((next_rehearsal(d, 2), next_rehearsal(d, 3)), ("B", "副歌 10"))
        set_rehearsal(d, (1, 0), "E1")                       # 换字，不会多出一个
        again = Document(ET.fromstring(d.text()[d.text().index("<score-partwise"):]))
        self.assertEqual(rehearsals(again), {(1, 0): "E1", (2, 0): "副歌 9"})
        tempo = ET.fromstring("<direction-type><words>Allegro</words></direction-type>")
        [x for x in again.root.iter("direction") if x.find("direction-type/rehearsal") is not None][0].append(tempo)
        set_rehearsal(again, (1, 0), None)                   # 和速度写在一起的，只去掉排练记号
        self.assertEqual((rehearsals(again), len(list(again.root.iter("words")))), ({(2, 0): "副歌 9"}, 1))


class SessionTest(unittest.TestCase):
    def test_settings_come_back(self):
        make = lambda: Row(Line("S", [Note(0, 1, 60, "la")], written=[(0.0, .85)]), "#000000")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(settings, "app_folder", lambda: Path(folder)):
            path = Path(folder) / "a.musicxml"
            path.write_text("x")
            row = make()
            row.volume, row.people, row.muted, row.line.loudness = .5, 7, True, [(0.0, 1.0)]
            session.save(path, [row], quality=2)
            fresh = make()
            choices, lost = session.restore(path, [fresh], None)
            self.assertEqual((fresh.volume, fresh.people, fresh.muted, fresh.line.loudness), (.5, 7, True, [(0.0, 1.0)]))
            self.assertEqual((choices["quality"], lost, session.recent()), (2, [], [path]))
            changed = make()
            changed.line.written = [(0.0, .4)]   # 谱子的强弱改过，旧曲线不能用了
            self.assertEqual(session.restore(path, [changed], None)[1], ["S"])

    def test_backup_is_found_only_after_the_app_is_gone(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(settings, "app_folder", lambda: Path(folder)):
            keep = backup.Backup()
            self.assertTrue(keep.write("歌.musicxml", "<a>啊</a>", dict(parts={})))
            self.assertEqual(backup.lost(), [])          # 软件还开着
            keep.held.close()                            # 软件意外关掉时，系统会放开锁
            (file, original, _), = backup.lost()
            self.assertEqual((original, session.open_project(file)[0].decode()), (Path("歌.musicxml"), "<a>啊</a>"))
            keep.held = None
            keep.drop()
            self.assertEqual((backup.lost(), list((Path(folder) / "backup").iterdir())), ([], []))
            self.assertFalse(keep.write("歌.musicxml", "<a/>", dict(parts={})))

    def test_old_head_counts_of_two_lines_on_one_staff(self):
        make = lambda k: Row(Line(f"S {k}", [Note(0, 1, 60, "la")], part=("P1", "1"), key=f"P1 1-{k}"), "#000000")
        rows, score = [make(1), make(2)], Score([], [], [(0.0, "1")])
        parts = {name: dict(voice="", volume=1, people=n, muted=False, solo=False) for name, n in zip(session.names(rows), (4, 3))}
        session._people(rows, parts, score)
        self.assertEqual([(row.people, row.team) for row in rows], [(7, rows[0].team)] * 2)
        teams.share(rows, score)

    def test_project_keeps_the_score_and_the_settings(self):
        row = Row(Line("S", [Note(0, 1, 60, "la")], written=[(0.0, .85)]), "#000000")
        row.volume, row.people = .5, 7
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "歌.choir"
            session.save_project(path, "<a>啊</a>", [row], quality=0)
            text, saved = session.open_project(path)
            fresh = Row(Line("S", [Note(0, 1, 60, "la")], written=[(0.0, .85)]), "#000000")
            choices, _ = session.restore(path, [fresh], None, saved)
            self.assertEqual((text.decode(), choices["quality"], fresh.volume, fresh.people), ("<a>啊</a>", 0, .5, 7))
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["歌.choir"])
            session.save_project(path, "啊" * 9 + "abcdefg" * 99, [row], quality=0)
            whole = bytearray(path.read_bytes())
            at = whole.index(b"score.musicxml") + 16
            whole[at:at + 9] = b"\xff" * 9        # 压缩的内容坏了，外壳还在
            for damaged in (bytes(whole), b"broken"):
                path.write_bytes(damaged)
                with self.assertRaises(ValueError):
                    session.open_project(path)


class SmallThingsTest(unittest.TestCase):
    def test_sung_phrases_find_their_place_after_an_edit(self):
        """唱的时候改了谱子：改过的地方那一句不要，前面的照放，后面的跟着移动。"""
        line = lambda *notes: Line("S", [Note(a, b, m, "la") for a, b, m in notes], written=[(0.0, .85)])
        old, new = line((0, 1, 60), (3, 4, 62), (6, 7, 64)), line((0, 1, 60), (3, 5, 62), (7, 8, 64))
        row = Row(new, "#000000")
        sung = lambda a, b: (a, b, a, "sound")
        self.assertEqual(row.now_at(old, sung(0, 1)), sung(0, 1))
        self.assertIsNone(row.now_at(old, sung(3, 4)))
        self.assertEqual(row.now_at(old, sung(6, 7)), sung(7, 8))
        self.assertEqual(row.now_at(new, sung(3, 5)), sung(3, 5))

    def test_slow_sound_card_does_not_hold_up_the_window(self):
        player = Player(SimpleNamespace(length=SR, master=1, block=lambda at, count, *_: np.zeros((count, 2), np.float32)))
        with mock.patch.object(player, "_open", lambda: time.sleep(.5)):
            began = time.monotonic()
            player.ping(np.ones(9, np.float32))
            player.toggle()
            self.assertLess(time.monotonic() - began, .2)
            self.assertTrue(player.starting)
            player.toggle()                          # 还没打开就又按了一下：不放了
            time.sleep(1.2)
            self.assertFalse(player.playing or player.starting)
            self.assertEqual(np.abs(player.next_block()).max(), 0)       # 太晚了，不响了

    def test_countdown(self):
        now = SimpleNamespace(at=0.0)
        c = Countdown(clock=lambda: now.at)
        self.assertEqual(c.left(.5), "")
        now.at = 6
        self.assertEqual(c.left(.5), "")     # 前几秒不算
        now.at = 66
        self.assertIn("5", c.left(.6))       # 每分钟一成，还剩四成，说得宽一点

    def test_mp3(self):
        mixer = Mixer()
        mixer.tracks = [Track(Line("S", [Note(0, 1, 69)]), (np.sin(np.arange(2 * SR) * .06) * .2).astype(np.float32))]
        with tempfile.TemporaryDirectory() as folder:
            mixer.export({Path(folder) / "a.mp3": None})
            sound, rate = sf.read(Path(folder) / "a.mp3")
        self.assertEqual((rate, round(len(sound) / rate)), (SR, 2))
        self.assertGreater(np.abs(sound).max(), .5)

    def test_loop_goes_back_to_the_beginning(self):
        player = Player(SimpleNamespace(length=SR, master=1, block=lambda at, count, *_: np.full((count, 2), at / SR, np.float32)))
        player.set_loop(.1, .15)
        with mock.patch.object(player, "_open"), mock.patch.object(player, "_do", lambda job: job()):
            player.play()
        self.assertEqual(player.position, int(.1 * SR))
        feeder = threading.Thread(target=player._feed, daemon=True)
        player.feeder = feeder
        feeder.start()
        heard = []
        until = time.monotonic() + 5
        while len(heard) < 8 and time.monotonic() < until:
            if player.belt.waiting:
                heard.append(float(player.next_block(1024)[0, 0]))
        player.closed.set()
        self.assertEqual(len({round(x, 4) for x in heard}), 3)
        self.assertTrue(all(.099 < x < .15 for x in heard))

    def test_second_singer_has_an_own_vibrato(self):
        t = np.arange(4 * SR) / SR
        bend = lambda t: .4 * np.sin(2 * np.pi * 5.5 * t)
        wave = np.sin(2 * np.pi * np.cumsum(440 * 2 ** (bend(t) / 12)) / SR).astype(np.float32) * .3
        notes = [Note(0, 4, 69)]
        first, second = (_pitch(w, notes, 0)[0][60:360] - 69 for w in (wave, _double(wave, 1, notes, 0, False)))
        self.assertGreater(first.std(), .2)
        self.assertLess(max(np.corrcoef(first, np.roll(second, k))[0, 1] for k in range(-4, 5)), .5)
        self.assertLess(abs(np.median(second)), .1)

    def test_second_person_stays_in_tune(self):
        """快慢时早时晚，音高不能跟着偏：以前最多偏 40 音分，两个人唱同一个音就打架。"""
        notes = [Note(k * .6, k * .6 + .6, m) for k, m in enumerate((69, 74, 72, 70, 69, 69, 65, 69))]
        t = np.arange(int(4.8 * SR)) / SR
        midi = np.array([n.midi for n in notes])[np.minimum((t / .6).astype(int), 7)]
        phase = 2 * np.pi * np.cumsum(440 * 2 ** ((midi - 69) / 12)) / SR
        wave = (sum(np.sin(k * phase) / k for k in range(1, 9)) * .1).astype(np.float32)
        for person in range(1, 7):
            made = _double(wave, person, notes, 0)
            sung, written = _pitch(made, notes, 0)
            for n in notes:
                here = slice(int(n.start * 100) + 12, int(n.end * 100) - 10)
                self.assertLess(abs(np.nanmedian((sung - written)[here])), .15, (person, n))
            self.assertLess(np.abs(np.diff(made, 2)).max(), 1.6 * np.abs(np.diff(wave, 2)).max())     # 接缝处没有咔嗒声

    def test_ping_sounds_while_paused(self):
        player = Player(Mixer())
        with mock.patch.object(player, "_open"), mock.patch.object(player, "_do", lambda job: job()):
            player.ping(np.ones(1500, np.float32))
        first, second = (player.next_block() for _ in range(2))
        self.assertEqual((first.sum(), second.sum()), (2048, 952))


class RenameTest(unittest.TestCase):
    def test_a_part_can_be_renamed_and_put_back(self):
        d = Document(load_tree(EXAMPLE))
        names = lambda: [line.name for line in read_tree(d.root).lines]
        before, keys, first = names(), [line.key for line in read_tree(d.root).lines], d.version
        d.change(d.rename, 0, " 女高音 & 1 ")
        self.assertEqual(d.title(0), "女高音 & 1")
        self.assertEqual(names(), ["女高音 & 1"] + before[1:])
        self.assertEqual([line.key for line in read_tree(d.root).lines], keys)
        self.assertIsNone(d.xml.differs(d.kept[first]))
        self.assertIn("女高音 &amp; 1", d.text())
        self.assertEqual([line.name for line in read_tree(d.xml.tree()).lines][0], "女高音 & 1")
        after = d.version
        d.go_to(first)
        self.assertEqual(names(), before)
        d.go_to(after)
        self.assertEqual(d.title(0), "女高音 & 1")
        with self.assertRaises(EditError):
            d.change(d.rename, 0, "  ")
        self.assertEqual(d.title(0), "女高音 & 1")

    def test_a_renamed_piano_is_still_a_piano(self):
        d = Document(load_tree(EXAMPLE))
        p = len(d.parts) - 1
        for about in d.root.iter("score-part"):
            for tag in ("midi-instrument", "score-instrument", "midi-device"):
                for item in about.findall(tag):
                    about.remove(item)
        self.assertTrue(read_tree(d.root).lines[-1].piano)
        d.change(d.rename, p, "Keys")
        line = read_tree(d.root).lines[-1]
        self.assertEqual((line.name, line.piano), ("Keys", True))

    def test_a_whole_line_of_lyrics(self):
        for text, wanted in (("晚风，轻轻", ["晚", "风，", "轻", "轻"]), ("“我说：好！”", ["“我", "说：", "好！”"]), ("啊--我们", ["啊", "", "", "我", "们"]),
                             ("Eve-ning wind, don't stop", ["Eve+", "ning", "wind,", "don't", "stop"]), ("a--men la_", ["a+", "", "men", "la", ""]),
                             ("好。Love 你", ["好。", "Love", "你"]), ("…… --", [])):
            self.assertEqual([word + "+" * joined for word, joined in syllables(text)], wanted)
        d = Document(load_tree(EXAMPLE))
        names = [n for n in d.notes if d.place[n][0] == 0 and d.notes[n].find("pitch") is not None]
        filled, left = d.fill_lyrics(names[2], "eve-ning 我--")
        self.assertEqual((filled, left), (names[2:7], 0))
        self.assertEqual([d.lyric(n) for n in filled], [("eve", True), ("ning", False), ("我", False), ("", False), ("", False)])
        self.assertEqual(d.fill_lyrics(names[-1], "一二三"), ([names[-1]], 2))

    def test_reading_only_what_changed(self):
        """改过以后只重读改过的小节，读出来的要和从头读的一样。"""
        for path in sorted(Path("examples").glob("*.musicxml")):
            d = Document(load_tree(path))
            for i in range(12):
                name = list(d.notes)[i * 5]
                d.change(d.delete, [name]) if i % 3 == 0 else d.change(d.move, [name], 1)
                fast, slow = d.score(), read_tree(d.root)
                self.assertEqual([[(n.midi, n.lyric, n.ref) for n in line.notes] for line in fast.lines],
                                 [[(n.midi, n.lyric, n.ref) for n in line.notes] for line in slow.lines])
                for one, two in zip(fast.lines, slow.lines):
                    np.testing.assert_allclose([(n.start, n.end) for n in one.notes], [(n.start, n.end) for n in two.notes], atol=1e-6)


if __name__ == "__main__":
    unittest.main()
