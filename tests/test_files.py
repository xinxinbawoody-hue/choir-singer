"""同时打开几份谱子、自动加踏板、别的软件送谱子来打开。"""
import copy
import json
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from choir_singer import blank, extract, heading, link, marks, pedal, repeats, settings
from choir_singer.document import Document, EditError
from choir_singer.render import default_voice
from choir_singer.score import load_tree, read_tree
from choir_singer.tabs import same_file, shorten, titles

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


class TabsTest(unittest.TestCase):
    def test_same_names_show_their_folder(self):
        works = [SimpleNamespace(path=Path(p), name=Path(p).name) for p in ("a/song.xml", "b/song.xml", "b/other.xml")]
        self.assertEqual(titles(works), ["song.xml  ·  a", "song.xml  ·  b", "other.xml"])

    def test_long_names_keep_both_ends(self):
        self.assertEqual(shorten("short.xml", lambda s: len(s) < 12), "short.xml")
        short = shorten("a very long name of a song.musicxml", lambda s: len(s) <= 14)
        self.assertLessEqual(len(short), 14)
        self.assertTrue(short.startswith("a very") and short.endswith("xml"), short)

    def test_one_file_written_two_ways(self):
        self.assertTrue(same_file(EXAMPLE, EXAMPLE.parent / ".." / "examples" / EXAMPLE.name))
        self.assertFalse(same_file(EXAMPLE, EXAMPLE.with_name("wanfeng-zh.musicxml")))


class BlankTest(unittest.TestCase):
    def test_every_kind_can_be_opened_and_written(self):
        for kind, parts in blank.KINDS.items():
            with self.subTest(kind):
                d = Document(blank.make(parts, "送别", "某人", -3, (6, 8), 72, 5))
                score = read_tree(d.root)
                self.assertEqual((score.lines, score.warnings, len(score.bars)), ([], [], 5))
                self.assertGreater(score.end, score.bars[-1][0])
                for p in range(len(parts)):
                    d.change(d.write_note, next(n for n, place in d.place.items() if place == (p, 0)), "G", "eighth")
                lines = read_tree(d.root).lines
                self.assertEqual([line.piano for line in lines], [clef is None for _, clef in parts])
                self.assertAlmostEqual(lines[0].notes[0].end, 60 / 72 / 2, 3)
                self.assertEqual({sum(e.length for e in d.events(d.measure(p, 0), "1")) for p in range(len(parts))}, {3 * d.divisions(0, 0)})

    def test_file_names(self):
        self.assertEqual(blank.file_name(" 送别: 第1/2版? "), "送别 第1 2版")
        self.assertEqual(blank.file_name("..."), "新谱子")

    def test_voices_follow_the_names(self):
        low = lambda name: SimpleNamespace(whole=name, piano=False, middle=50)
        self.assertEqual([default_voice(low(name)) for name in ("女低", "Alto 2", "男高", "Voice", "T", "S")], ["qixuan", "qixuan", "tiger", "tiger", "tiger", "qixuan"])
        self.assertEqual(default_voice(SimpleNamespace(whole="Tenor", piano=False, middle=72)), "tiger")


class PedalTest(unittest.TestCase):
    def setUp(self):
        self.document = Document(load_tree(EXAMPLE))
        self.piano = len(self.document.parts) - 1

    def spans(self):
        return [line for line in read_tree(self.document.root).lines if line.piano][0].pedal

    def test_added_lines_are_read_back_and_do_not_overlap(self):
        pedal.clear(self.document, self.piano)
        self.assertEqual(pedal.written(self.document, self.piano), 0)
        count = pedal.add(self.document, self.piano)
        self.assertGreater(count, 7)         # 每小节至少换一次
        self.assertEqual(pedal.written(self.document, self.piano), count)
        spans = self.spans()
        self.assertEqual(len(spans), count)
        self.assertTrue(all(a < b for a, b in spans))
        self.assertTrue(all(b <= c + 1e-6 for (_, b), (c, _) in zip(spans, spans[1:])))

    def test_own_lines_are_kept_unless_replaced(self):
        before = pedal.written(self.document, self.piano)
        self.assertGreater(before, 0)
        pedal.add(self.document, self.piano)
        self.assertGreaterEqual(pedal.written(self.document, self.piano), before)
        count = pedal.add(self.document, self.piano, replace=True)
        self.assertEqual(pedal.written(self.document, self.piano), count)

    def test_written_pedal_first_then_the_users_choice(self):
        line = next(line for line in read_tree(self.document.root).lines if line.piano)
        self.assertTrue(line.pedalled and not line.guessed and line.pedal == line.own and not line.drawn)
        line.use_auto(True)
        self.assertTrue(line.over and line.pedal == line.auto and line.drawn)
        pedal.clear(self.document, self.piano)
        line = next(line for line in read_tree(self.document.root).lines if line.piano)
        line.use_auto(True)                  # 没有写的，就没有要盖过去的
        self.assertTrue(line.guessed and not line.over and line.pedal == line.auto and not line.pedalled)

    def test_nothing_to_pedal(self):
        with self.assertRaises(EditError):
            pedal.add(self.document, self.piano, chosen=set())

    def test_change_when_the_harmony_changes(self):
        note = lambda at, midi: (at, at + 1, midi, False, False, (int(at // 4), at % 4), (int(at // 4), at % 4 + 1))
        c, g = (48, 60, 64, 67), (43, 59, 62, 67)
        notes = [note(at, midi) for at in range(4) for midi in (c if at < 2 else g)]
        self.assertEqual([start for start, _ in pedal.plan(notes, [0])], [(0, 0), (0, 2)])
        notes = [note(at, midi) for at in range(4) for midi in c]
        self.assertEqual(len(pedal.plan(notes, [0])), 1)
        self.assertEqual(pedal.plan([(*n[:4], True, *n[5:]) for n in notes], [0]), [])        # 断音不踩

    def test_lifts_early_when_running_notes_would_blur(self):
        half = Fraction(1, 2)
        bass = [(Fraction(0), Fraction(4), 48, False, False, 0, 4)]
        run = lambda midis: bass + [(k * half, (k + 1) * half, midi, False, False, k * half, (k + 1) * half) for k, midi in enumerate(midis)]
        self.assertEqual(pedal.plan(run((60, 64, 67, 72, 67, 64, 60, 64)), [0]), [(0, 4)])
        spans = pedal.plan(run((60, 62, 64, 65, 67, 69, 71, 72)), [0])
        self.assertTrue(spans and all(up - down < 3 for down, up in spans))


class RepeatsTest(unittest.TestCase):
    def setUp(self):
        self.document = Document(load_tree(EXAMPLE))
        self.end = read_tree(self.document.root).end
        self.bar = self.end / 8

    def note(self, m):
        return next(n for n, place in self.document.place.items() if place == (0, m))

    def bars(self):
        return "".join(number for _, number in read_tree(self.document.root).bars)

    def change(self, action, first, last, *more):
        self.document.change(lambda d: action(d, [self.note(first), self.note(last)], *more), self.document)
        return self.bars()

    def test_repeat_on_and_off(self):
        plain = self.document.text()
        self.assertEqual(self.change(repeats.repeat, 1, 2), "1232345678")
        self.assertEqual(self.change(repeats.repeat, 1, 2), "12345678")
        self.assertEqual(self.document.text(), plain)

    def test_two_endings(self):
        self.change(repeats.ending, 1, 1, 1)
        self.assertEqual(self.change(repeats.ending, 2, 2, 2), "1213" + "45678")
        self.assertEqual(self.change(repeats.clear, 0, 7), "12345678")
        for order in ((1, 1, 1), (2, 2, 2), (3, 3, 3)), ((3, 3, 3), (2, 2, 2), (1, 1, 1)):       # 三个结尾，先写哪个都一样
            for each in order:
                self.change(repeats.ending, *each)
            self.assertEqual(self.change(lambda document, names: names, 0, 0), "1213145678")
            self.assertEqual(self.change(repeats.clear, 0, 7), "12345678")

    def test_second_verse_is_sung_the_second_time(self):
        self.change(repeats.repeat, 0, 0)
        name = self.note(0)
        self.document.change(lambda d: d.set_lyric(name, "third", verse=3), self.document)
        self.document.change(lambda d: d.set_lyric(name, "Mor", True, verse=2), self.document)
        self.assertEqual([self.document.lyric(name, k) for k in (1, 2, 3, 4)], [("Eve", True), ("Mor", True), ("third", False), ("", False)])
        self.assertEqual(self.document.verses(name), [1, 2, 3])
        self.assertEqual([x.get("number") for x in self.document.notes[name].findall("lyric")], ["1", "2", "3"])
        notes = read_tree(self.document.root).lines[0].notes
        self.assertEqual([n.lyric for n in notes if n.ref == name], ["Eve", "Mor"])
        self.document.change(lambda d: d.set_lyric(name, "", verse=2), self.document)
        self.assertEqual(self.document.verses(name), [1, 3])

    def test_a_file_with_mistakes(self):
        root = ET.fromstring(self.document.text())
        bars = root.find("part").findall("measure")
        ET.SubElement(ET.SubElement(bars[0], "backup"), "duration").text = "9999"
        bars[0].append(copy.deepcopy(bars[0].find("note")))
        bars[0].find("attributes/time/beat-type").text = "x"
        bars[1].find("note/duration").text += ".0"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wrong.musicxml"
            ET.ElementTree(root).write(path)
            score = read_tree(load_tree(path))
        self.assertGreaterEqual(min(n.start for line in score.lines for n in line.notes), 0)
        self.assertEqual(len(score.bars), 8)

    def test_decimal_durations(self):
        root = ET.fromstring(self.document.text())
        for x in [*root.iter("divisions"), *root.iter("duration")]:
            x.text = str(int(x.text) / 16)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "decimal.musicxml"
            ET.ElementTree(root).write(path)
            document = Document(load_tree(path))
        line = lambda score: [(round(n.start, 6), round(n.end, 6), n.midi) for n in score.lines[0].notes]
        self.assertEqual(line(document.score()), line(self.document.score()))
        name = next(n for n, place in document.place.items() if place == (0, 1))
        document.change(lambda d: d.move([name], 1), document)

    def test_jumps(self):
        self.change(repeats.jump, 1, 1, "fine")
        self.assertEqual(self.change(repeats.jump, 3, 3, "dacapo"), "123412")
        self.assertIn("D.C. al Fine", self.document.text())
        self.assertEqual(self.change(repeats.jump, 3, 3, "dacapo"), "12345678")
        self.change(repeats.clear, 0, 7)
        for m, kind in ((1, "segno"), (2, "tocoda"), (5, "coda"), (4, "dalsegno")):
            order = self.change(repeats.jump, m, m, kind)
        self.assertEqual(order, "1234523678")


class ExtractTest(unittest.TestCase):
    def test_one_part_keeps_its_notes_and_the_marks_for_everyone(self):
        document = Document(load_tree(EXAMPLE))
        marks.set_tempo(document, (3, 1), 60)
        marks.tempo_word(document, [next(n for n in document.notes if document.place[n] == (0, 6))], "rit.")
        before = document.text()
        whole = read_tree(document.root)
        self.assertEqual(extract.names(document.root), ["Soprano", "Alto", "Tenor", "Bass", "Piano"])
        for i, line in enumerate(whole.lines):
            alone = extract.take(document.root, [i])
            score = read_tree(alone.root)
            self.assertEqual([(n.start, n.end, n.midi, n.lyric) for n in score.lines[0].notes],
                             [(n.start, n.end, n.midi, n.lyric) for n in line.notes])
            self.assertEqual((len(alone.parts), score.tempos, score.bars), (1, whole.tempos, whole.bars))
        self.assertEqual(document.text(), before)

    def test_two_parts(self):
        two = extract.take(load_tree(EXAMPLE), [1, 3])
        self.assertEqual(extract.names(two.root), ["Alto", "Bass"])
        self.assertEqual(heading.read(two.root)["subtitle"], "Alto · Bass")


class LinkTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patch = mock.patch.object(settings, "app_folder", lambda: self.folder)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.let_go)
        link.held = None

    def let_go(self):
        if link.held:
            link.held.close()
        link.held = None

    def test_no_window_means_open_it_yourself(self):
        self.assertFalse(link.hand_over([EXAMPLE]))

    def test_the_open_window_gets_the_files(self):
        link.announce()
        self.assertTrue(json.loads((self.folder / "program.json").read_text("utf-8"))["command"])
        done = []
        other = threading.Thread(target=lambda: done.append(link.hand_over([EXAMPLE, "谱子.musicxml"])))
        other.start()
        found = []
        while other.is_alive():
            found += link.take()
        self.assertEqual((done, found), ([True], [EXAMPLE.absolute(), Path("谱子.musicxml").absolute()]))

    def test_a_pdf_goes_to_the_other_program(self):
        with mock.patch.object(settings, "app_folder", lambda: self.folder / "ChoirSinger"):
            self.assertFalse(link.convert("谱子.pdf"))
            other = self.folder / "PdfToMusicXML"
            other.mkdir()
            got = self.folder / "got.txt"
            (other / "main.py").write_text("import sys; open(sys.argv[1], 'w', encoding='utf-8').write(sys.argv[2])", "utf-8")
            for command, there in ([str(self.folder / "没有"), "x"], False), ([sys.executable, str(other / "main.py"), str(got)], True):
                (other / "program.json").write_text(json.dumps(dict(command=command)), "utf-8")
                self.assertEqual(link.convert("谱子.pdf"), there)
            until = time.monotonic() + 10
            while not (got.exists() and got.read_text("utf-8")) and time.monotonic() < until:
                time.sleep(.05)
            self.assertEqual(got.read_text("utf-8"), str(Path("谱子.pdf").absolute()))

    def test_a_window_that_does_not_answer(self):
        link.announce()
        self.assertFalse(link.hand_over([EXAMPLE], patience=.1))
        self.assertEqual(link.take(), [])


if __name__ == "__main__":
    unittest.main()
