"""不需要下载声库的测试：歌词、乐句、混音。"""
import copy
import struct
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import soundfile as sf

from choir_singer.lyrics import _chinese_count, _spoken, church, guess_reading, to_sounds
from choir_singer import draft, languages, piano, teams
from choir_singer.app import Row
from choir_singer.document import Document, syllables
from choir_singer.cache import Cache
from choir_singer.feel import Style
from choir_singer.exporting import file_names, practices
from choir_singer.headers import decibels, read_number
from choir_singer.history import History
from choir_singer.mixer import Mixer, Track
from choir_singer.player import Player
from choir_singer.render import Cancelled, Job, default_voice, positions, render
from choir_singer.score import Line, Note, Score, read_tree, seats
from choir_singer.singer import FRAME, LAYOUTS, SR, fit_durations, split_long, split_phrases, tune
from choir_singer.timeline import clip, drag, grab
from choir_singer.voices import VOICES, completed, parse_dictionary

VOWELS = "a aa ang ong iao ay er ax ae uw iy ih ow eh".split()
BANK = SimpleNamespace(
    chinese={"a": ["a"], "chang": ["ch", "ang"], "zhang": ["zh", "ang"], "zhong": ["zh", "ong"], "xiao": ["x", "iao"],
             "liang": ["l", "y", "ang"]},
    english={}, english_symbol=lambda p: p, vowels=set(VOWELS), glides={"y", "w"})


def notes(*items):
    """每个音一拍；"-" 表示延续，开头的 + 表示和前面是同一个单词。"""
    return [Note(i, i + 1, 60, None if t == "-" else t.lstrip("+"), t.startswith("+")) for i, t in enumerate(items)]


def spell(*items, **kw):
    sounds, unknown = to_sounds(notes(*items), BANK, **kw)
    return [s and (" ".join(s.before), " ".join(s.body)) for s in sounds], unknown


class LyricsTest(unittest.TestCase):
    def test_hanzi_uses_context_for_polyphones(self):
        self.assertEqual(spell("长", "大")[0][0], ("zh", "ang"))
        self.assertEqual(spell("长", "江")[0][0], ("ch", "ang"))

    def test_glide_belongs_to_the_beat(self):
        self.assertEqual(spell("两")[0], [("l", "y ang")])

    def test_word_over_several_notes(self):
        self.assertEqual(spell("Hal", "+le", "+lu", "-", "+jah")[0],
                         [("hh", "ae"), ("l", "ax"), ("l", "uw"), None, ("y", "ax")])

    def test_stuttered_word_repeats_its_own_opening(self):
        opening = ("r", "ay")
        self.assertEqual(spell("ri", "+ri", "+ri", "+rise")[0], [opening] * 3 + [("r", "ay z")])
        # 后面断掉的重复，跟着前面唱过的那个单词
        self.assertEqual(spell("ri", "+rise", "ri", "+ri", "till")[0][2:4], [opening] * 2)
        self.assertEqual(spell("no", "+no", "+where")[0], [("n", "ow"), ("n", "ow"), ("w", "eh r")])
        self.assertEqual(spell("ke", "+ke", "+keep")[0], [("k", "iy"), ("k", "iy"), ("k", "iy p")])

    def test_dont_split_over_two_notes(self):
        self.assertEqual(spell("don'", "t")[0], [("d", "ow n t"), None])

    def test_old_words_are_derived_and_typing_slips_mended(self):
        for word, body in (("seest", "iy s t"), ("fadeth", "ey d"), ("perceiv'st,", "er")):
            found, unknown = spell(word)
            self.assertEqual((bool(found[0]), unknown), (True, []), word)
        sounds, unknown = spell("Con", "sumed")                          # 谱上漏了连字符
        self.assertEqual((unknown, all(sounds)), ([], True))
        self.assertEqual(spell("take,Death's")[1], [])
        self.assertEqual(spell("blorgth,", "blorgth", "blorgth!")[1], ["blorgth"])      # 同一个词只说一次

    def test_every_character_stays_on_its_own_note(self):
        """中英文紧挨着、一字多音、漏了连字符，混在一起也不能错开一个音。"""
        random = np.random.default_rng(1)
        pieces = (["长"], ["两"], ["soul"], ["Hal", "+le"], ["-"], ["Con", "sumed"], ["ri", "+ri", "+rise"], ["+两"])
        for _ in range(300):
            line = [x for k in random.integers(0, len(pieces), 12) for x in pieces[k]]
            for word, sound in zip(line, spell(*line)[0]):
                if word.strip("+") in "长两":
                    self.assertIn(sound, [("l", "y ang")] if "两" in word else [("ch", "ang"), ("zh", "ang")], line)
                elif word == "-":
                    self.assertIsNone(sound)

    def test_ordinary_words_are_not_stutters(self):
        self.assertEqual(spell("Ma", "+ma")[0], [("m", "aa"), ("m", "ax")])
        self.assertEqual(spell("la", "+la", "+la")[0], [("l", "aa")] * 3)

    def test_word_on_fewer_notes_than_vowels(self):
        self.assertEqual(spell("fire,")[0], [("f", "ay er")])

    def test_unknown_word_is_reported(self):
        sounds, unknown = spell("Zzyx")
        self.assertEqual(unknown, ["Zzyx"])
        self.assertTrue(sounds[0])

    def test_pinyin(self):
        self.assertEqual(spell("xiao", latin="pinyin"), ([("x", "iao")], []))


class SingerTest(unittest.TestCase):
    def test_rest_and_breath_split_phrases(self):
        ns = notes("长", "长", "长")
        ns[0].breath, ns[2].start, ns[2].end = True, 3, 4
        phrases = split_phrases(ns, to_sounds(ns, BANK)[0])
        self.assertEqual([len(p[0]) for p in phrases], [1, 1, 1])
        self.assertAlmostEqual(ns[0].end, .75)

    def test_phrase_starting_without_a_word_keeps_the_vowel(self):
        ns = notes("长", "-")
        ns[1].start, ns[1].end = 2, 3
        self.assertEqual(split_phrases(ns, to_sounds(ns, BANK)[0])[1][1][0].body, ["ang"])

    def test_two_characters_on_one_note(self):
        bank = SimpleNamespace(**vars(BANK) | {"chinese": {"a": ["a"], "ni": ["n", "iy"], "hao": ["h", "ao"], "la": ["l", "a"]}})
        said = lambda *items: [s and " ".join(s.before + s.body) for s in to_sounds(notes(*items), bank)[0]]
        self.assertEqual(said("你好", "OK啦", "你/好", "好(hao)"), ["n iy h ao", "ow k ey l a", "n iy h ao", "h ao"])
        self.assertEqual(said("你好" * 9)[0].count("n iy"), 3)          # 一拍里放不下那么多

    def test_japanese(self):
        said = lambda *items: [s and " ".join(s.before + s.body) for s in to_sounds(notes(*items), BANK)[0]]
        self.assertEqual(said("さ", "く", "ら", "ー", "っ", "きゃ", "チ", "ふぁ"), ["s aa", "k uw", "~r aa", None, None, "k y aa", "ch iy", "f aa"])
        self.assertEqual(spell("さ", "く", "月", "月=つき", "が")[1], ["月"])
        self.assertEqual(said("月=つき"), ["t s uw k iy"])
        self.assertEqual([x for x, _ in syllables("さくらー、きょう がっこう")], ["さ", "く", "ら", "ー、", "きょ", "う", "がっ", "こ", "う"])
        bank = SimpleNamespace(**vars(BANK) | {"tokens": {"dur": {"ja/s", "ja/a", "ja/ky", "ja/o"}}})
        self.assertEqual([languages.japanese(x, bank) for x in ("さ", "きょ")], [["ja/s", "ja/a"], ["ja/ky", "ja/o"]])

    def test_syllables_missing_from_a_dictionary(self):
        made = completed({"cang": ["ts", "aa", "ng"], "zong": ["dz", "oo", "ng"], "han": ["hx", "a", "xn"], "zou": ["dz", "ow"], "cou": ["own"]})
        self.assertEqual((made["cong"], made["an"], made["cou"], "xun" in made), (["ts", "oo", "ng"], ["a", "xn"], ["own"], False))

    def test_numbers_signs_and_accents(self):
        said = lambda *items, **kw: [s and s[0] + " " + s[1] for s in spell(*items, **kw)[0]]
        for written, wanted in (("24", ["twenty", "four"]), ("2nd", ["second"]), ("21st", ["twenty", "first"]), ("20th", ["twentieth"]), ("1999", ["nineteen", "ninety", "nine"]),
                                ("2005", ["two", "thousand", "five"]), ("1905", ["nineteen", "o", "five"]), ("&", ["and"])):
            self.assertEqual(" ".join(_spoken(written).split()), " ".join(wanted))
        self.assertEqual(said("1", "&", "2"), said("one", "and", "two"))
        self.assertEqual([s[1] for s in spell("长", "2", "长")[0]], ["ang", "a", "ang"])          # 二不在这个小词典里
        self.assertEqual([_chinese_count(x) for x in ("7", "10", "12", "20", "21", "100", "2010", "07")],
                         ["七", "十", "十二", "二十", "二十一", "一百", "二零一零", "零七"])
        self.assertEqual(spell("长", "…", "—")[0][1:], [None, None])
        self.assertEqual(said("café"), said("cafe"))
        self.assertTrue(said("rosé")[0].endswith("z ey") and said("rose")[0].endswith("z"))
        self.assertEqual((said("NYC")[0], said("whisperin'")[0].split()[-2:], spell("Kyrie", "vibin'")[1]), (" eh n w ay s iy", ["ih", "n"], []))

    def test_church_latin(self):
        for word, wanted in (("Grátia", "g r aa t s iy aa"), ("cælum", "ch eh l uw m"), ("Agnus", "aa n y uw s"), ("mihi", "m iy k iy"), ("Jesu", "y eh s uw"),
                             ("requiem", "r eh k w iy eh m"), ("excelsis", "eh k sh eh l s iy s"), ("Israel", "iy s r aa eh l"), ("hostia", "ao s t iy aa"),
                             ("alleluia", "aa l eh l uw y aa"), ("exsultate", "eh k s uw l t aa t eh"), ("noel", "n ao eh l"), ("poëta", "p ao eh t aa"), ("..", "")):
            self.assertEqual(" ".join(church(word)), wanted)

    def test_guessing_how_to_read_the_letters(self):
        for words, wanted in (("Kyrie eleison Christe eleison", "latin"), ("Ave Maria gratia plena Dominus tecum benedicta tu", "latin"),
                              ("wan feng qing qing chui guo chuang qian yue guang", "pinyin"), ("the moonlight rests upon your finger", "english"),
                              ("Angels we have heard on high sweetly singing Gloria in excelsis Deo et", "english"), ("晚 风", "english"), ("la la", "english")):
            line = SimpleNamespace(piano=False, notes=[SimpleNamespace(lyric=x, joined=False) for x in words.split()])
            self.assertEqual(guess_reading([line]), wanted, words)

    def test_a_short_glide_leaves_the_time_to_the_open_vowel(self):
        """CHiAKi 的 ian：iE 只是带过，长出来的时间给后面更开的元音。"""
        d = fit_durations(np.array([5., 4, 10, 30, 6]), [2, 3], [40, 200], np.array([False, False, False, True, False]))
        self.assertLessEqual(d[2], 13)
        self.assertGreater(d[3], 170)

    def test_durations_fill_every_group(self):
        d = fit_durations(np.array([5., 4, 10, 3, 6]), [2, 2, 1], [40, 30, 20], np.array([False, False, True, False, True]))
        self.assertEqual([d[:2].sum(), d[2:4].sum(), d[4]], [40, 30, 20])

    def test_a_long_note_does_not_stretch_consonants(self):
        """长音估短了，多的时间给元音；一个音上唱两个音节的，两个元音一起变长。"""
        fit = lambda *kinds: fit_durations(np.array([5., 20, 10, 20, 10]), [1, 4], [5, 600], np.array([False, *kinds]))[1:].tolist()
        self.assertEqual(fit(True, False, False, False), [548, 13, 26, 13])
        self.assertEqual(fit(True, False, True, False), [287, 13, 287, 13])

    def test_a_very_long_vowel_is_sung_in_pieces(self):
        parts, pieces = split_long([43, 689, 26])
        self.assertEqual((parts.tolist(), pieces[0], pieces[-1], pieces.sum()), ([1, 2, 1], 43, 26, 43 + 689 + 26))
        self.assertEqual(split_long([43, 300, 26])[1].tolist(), [43, 300, 26])

    def test_tuning_keeps_vibrato_and_slides(self):
        t = np.arange(200) * FRAME
        vibrato = .3 * np.sin(2 * np.pi * 5.5 * t)
        pitch = 60 + vibrato - .5            # 一直低半个半音，带颤音
        pitch[100:] += 4                     # 后一个音高四个半音
        vowel = np.ones(200, bool)
        vowel[90:100] = False                # 中间是辅音
        tuned = tune(pitch, [(0, 100, 60), (100, 200, 64)], vowel, 1)
        self.assertLess(abs(np.mean(tuned[20:70]) - 60), .05)
        self.assertGreater(np.ptp(tuned[20:70]), .45)                     # 颤音还在
        self.assertLess(abs(np.mean(tuned[120:180]) - 64), .05)
        self.assertGreaterEqual(tuned[90:100].min(), 59.4 - 1e-9)         # 辅音那里不会掉得太低
        self.assertLess(np.abs(np.diff(tuned[:90])).max(), .3)            # 没有突然跳一下

    def test_both_dictionary_styles(self):
        table, types = parse_dictionary('- {symbol: a, type: vowel}\n- symbol: zh/b\n  type: stop\n'
                                        '- {grapheme: "ba", phonemes: [b, a]}\n- grapheme: bai\n  phonemes:\n  - zh/b\n  - zh/ai')
        self.assertEqual(table, {"ba": ["b", "a"], "bai": ["zh/b", "zh/ai"]})
        self.assertEqual(types, {"a": "vowel", "zh/b": "stop"})
        # CHiAKi 的词典里逗号后面有时有两个空格
        self.assertEqual(parse_dictionary("- {grapheme: che,  phonemes: [zh/ch, zh/e]}")[0], {"che": ["zh/ch", "zh/e"]})

    def test_every_voice_can_be_loaded_and_defaults_stay(self):
        self.assertEqual(set(VOICES) - {"piano"}, set(LAYOUTS))
        for middle, voice in ((72, "qixuan"), (64, "qixuan"), (60, "tiger"), (48, "tiger")):
            self.assertEqual(default_voice(SimpleNamespace(whole="", piano=False, middle=middle)), voice)


def tiny_soundfont():
    """只有一个采样（正弦波）的最小 SF2 音源。"""
    chunk = lambda name, data: name + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)
    name = lambda text: text.encode().ljust(20, b"\0")
    wave = (np.sin(np.arange(SR) * 2 * np.pi * 262 / SR) * 20000).astype("<i2").tobytes() + bytes(92)
    pdta = [(b"phdr", name("Piano") + struct.pack("<HHHIII", 0, 0, 0, 0, 0, 0) + name("EOP") + struct.pack("<HHHIII", 0, 0, 1, 0, 0, 0)),
            (b"pbag", struct.pack("<4H", 0, 0, 1, 0)), (b"pmod", bytes(10)), (b"pgen", struct.pack("<4H", 41, 0, 0, 0)),
            (b"inst", name("Piano") + struct.pack("<H", 0) + name("EOI") + struct.pack("<H", 1)),
            (b"ibag", struct.pack("<4H", 0, 0, 1, 0)), (b"imod", bytes(10)), (b"igen", struct.pack("<4H", 53, 0, 0, 0)),
            (b"shdr", name("Sine") + struct.pack("<5IBbHH", 0, SR, 0, SR, SR, 60, 0, 0, 1) + name("EOS") + bytes(26))]
    parts = [chunk(b"LIST", b"INFO" + chunk(b"ifil", struct.pack("<HH", 2, 1))), chunk(b"LIST", b"sdta" + chunk(b"smpl", wave)),
             chunk(b"LIST", b"pdta" + b"".join(chunk(*p) for p in pdta))]
    return chunk(b"RIFF", b"sfbk" + b"".join(parts))


class RenderTest(unittest.TestCase):
    def fake(self, voice):
        def sing(ns, sounds, **kw):
            n = int((ns[-1].end - ns[0].start + .8) * SR)
            return ns[0].start - .5, np.sin(np.arange(n) * .05).astype(np.float32)
        return SimpleNamespace(**vars(BANK), sing=sing)

    def test_writes_mix_and_parts(self):
        jobs = [Job(Line("S/A", notes("长")), "qixuan", -.5), Job(Line("B", notes("长")), "tiger", .5)]
        seen, mixer = [], Mixer()
        mixer.tracks, unknown = render(jobs, 1, progress=lambda f, text: seen.append(f), load_bank=self.fake)
        self.assertEqual((unknown, seen), ([], sorted(seen)))
        with tempfile.TemporaryDirectory() as folder:
            target = mixer.save(folder)
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["1_S_A.wav", "2_B.wav", "合唱.wav"])
            self.assertEqual(target.name, "合唱.wav")
            self.assertAlmostEqual(np.abs(sf.read(target)[0]).max(), .89, 2)

    def test_same_phrase_is_sung_once(self):
        ns = notes("长", "长", "长", "长")
        ns[2].start, ns[2].end, ns[3].start, ns[3].end = 3, 4, 4, 5       # 休止后又唱一遍同样的两个音
        sings = []

        def load(voice):
            bank = self.fake(voice)
            return SimpleNamespace(**{**vars(bank), "sing": lambda *a, **kw: sings.append(1) or bank.sing(*a, **kw)})
        lines = [Line("T1", ns), Line("T2", copy.deepcopy(ns))]
        seen = []
        tracks, _ = render([Job(line, "tiger") for line in lines], 5, singers=2, real=2, load_bank=load,
                           progress=lambda f, text: seen.append(f))
        self.assertEqual(len(sings), 2)
        self.assertAlmostEqual(max(seen[:-1]), 1)
        heard = np.abs(tracks[1].sound[:, 0].astype(int))
        self.assertTrue(heard[SR:2 * SR].any() and heard[4 * SR:5 * SR].any())
        np.testing.assert_array_equal(tracks[0].sound, tracks[1].sound)

    def test_split_part_singing_the_same_line_is_not_one_loud_person(self):
        t = np.arange(4 * SR) / SR
        wave = np.sin(2 * np.pi * np.cumsum(300 + 8 * np.sin(2 * np.pi * 5 * t)) / SR).astype(np.float32)
        load = lambda voice: SimpleNamespace(**vars(BANK), sing=lambda ns, sounds, **kw: (ns[0].start, wave[:3 * SR]))
        lines = [Line("S1", [Note(0, 3, 60, "长")], part="S"), Line("S2", [Note(0, 3, 60, "长")], part="S")]
        a, b = render([Job(line, "qixuan", seat=seat) for line, seat in zip(lines, seats(lines))], 3, singers=1, load_bank=load)[0]
        self.assertFalse(np.array_equal(a.sound, b.sound))

    def test_the_phrase_being_written_comes_first(self):
        ns = [Note(at, at + 1, 60 + at, "长") for at in (0, 3, 6)]
        lines, came = [Line("S", ns), Line("A", copy.deepcopy(ns))], []
        sing = lambda **more: render([Job(line, "tiger") for line in lines], 8, load_bank=self.fake,
                                     piece=lambda part, start, end, begin, track: came.append((part, start)), **more)[0]
        tracks = sing(near=3.5, wanted=lambda part, start, end: part or start < 6)
        self.assertEqual(came, [(0, 3), (1, 3), (1, 6), (0, 0), (1, 0)])
        came.clear()
        for a, b in zip(tracks, sing()):     # 先后不一样，唱出来的一样
            np.testing.assert_array_equal(a.sound, b.sound)
        self.assertEqual(came, [(0, 0), (0, 3), (0, 6), (1, 0), (1, 3), (1, 6)])

    def test_piano_goes_first_and_finished_parts_survive_an_error(self):
        kept = []
        jobs = [Job(Line("S", notes("长")), "qixuan"), Job(Line("P", notes("长"), piano=True), "没有.sf2")]
        with self.assertRaises(piano.PianoError):
            render(jobs, 1, load_bank=self.fake, finished=lambda i, track: kept.append(i))
        self.assertEqual(kept, [])

        def broken(voice):
            return SimpleNamespace(**{**vars(self.fake(voice)), **({"sing": None} if voice == "tiger" else {})})
        jobs[1] = Job(Line("B", notes("长")), "tiger")
        with self.assertRaises(TypeError):
            render(jobs, 1, load_bank=broken, finished=lambda i, track: kept.append(i))
        self.assertEqual(kept, [0])

    def test_sung_phrases_are_remembered(self):
        sings = []

        def load(voice):
            bank = self.fake(voice)
            return SimpleNamespace(**{**vars(bank), "sing": lambda *a, **kw: sings.append(1) or bank.sing(*a, **kw)})
        with tempfile.TemporaryDirectory() as folder:
            run = lambda **kw: render([Job(Line("S", notes("长")), "qixuan")], 1, load_bank=load,
                                      cache=Cache(Path(folder) / "c"), **kw)[0][0].sound
            first, second = run(singers=1), run(singers=1)
            self.assertEqual(len(sings), 1)
            self.assertLess(np.abs(first.astype(int) - second).max(), 40)
            run(singers=2)                   # 多出来的人由第一个人变化出来，不用再唱
            self.assertEqual(len(sings), 1)
            run(singers=1, steps=20)
            self.assertEqual(len(sings), 2)
            with mock.patch("choir_singer.cache.LIMIT", 0):
                Cache(Path(folder) / "c").trim()
            self.assertEqual(list((Path(folder) / "c").iterdir()), [])

    def test_a_phrase_copied_to_another_part_is_not_sung_again(self):
        """换到别的声部、别的小节都不用重唱；变出来的第二个人在同一个时间也不用再算。"""
        sings = []

        def load(voice):
            bank = self.fake(voice)
            return SimpleNamespace(**{**vars(bank), "sing": lambda *a, **kw: sings.append(1) or bank.sing(*a, **kw)})
        moved = [replace(n, start=n.start + 1.3, end=n.end + 1.3) for n in notes("长")]
        with tempfile.TemporaryDirectory() as folder, mock.patch("choir_singer.render._double", side_effect=lambda wave, *a, **kw: wave) as doubled:
            run = lambda *job: render([Job(*job)], 3, singers=2, load_bank=load, cache=Cache(Path(folder) / "c"))
            run(Line("A", notes("长")), "qixuan")
            run(Line("S", notes("长")), "qixuan")
            self.assertEqual((len(sings), doubled.call_count), (1, 1))
            run(Line("S", moved), "qixuan")
            self.assertEqual((len(sings), doubled.call_count), (1, 2))
            low = [replace(n, midi=n.midi + 24) for n in notes("长")]            # 声部的平均音高不影响男声怎么唱
            run(Line("B", notes("长")), "tiger")
            run(Line("T", notes("长") + [replace(n, start=n.start + 2, end=n.end + 2) for n in low]), "tiger")
            self.assertEqual(len(sings), 3)

    def test_cancel(self):
        with self.assertRaises(Cancelled):
            render([Job(Line("S", notes("长")), "qixuan")], 1, load_bank=self.fake, cancelled=lambda: True)

    def test_singers_stand_from_left_to_right(self):
        lines = [Line("S", notes("长")), Line("P", notes("长"), piano=True), Line("B", notes("长"))]
        self.assertEqual(positions(lines), [-.6, 0, .6])


class PlayingTest(unittest.TestCase):
    def setUp(self):
        self.mixer = Mixer()
        self.mixer.tracks = [Track(Line("S", notes("长")), np.ones(SR, np.float32) * .1),
                             Track(Line("P", notes("长"), piano=True), np.ones((SR, 2), np.float32) * .1)]
        self.mixer.measure()

    def level(self):
        return float(np.abs(self.mixer.block(SR // 2, 100)).max())

    def test_mute_solo_and_volume(self):
        voice, piano_track = self.mixer.tracks
        voice.solo = True
        self.assertEqual(self.mixer.audible(), [voice])
        before = self.level()
        voice.volume = .5
        self.assertAlmostEqual(self.level(), before / 2, 4)
        voice.muted = True
        self.assertEqual(self.level(), 0)

    def test_dynamics_change_a_singer_at_once_but_not_the_piano(self):
        voice, piano_track = self.mixer.tracks
        for track, factor in ((voice, .5), (piano_track, 1)):
            track.line.loudness = [(0, 1.0)]
            before = np.abs(track.block(0, 100)).max()
            track.line.loudness = [(0, .5)]
            self.assertAlmostEqual(np.abs(track.block(0, 100)).max(), before * factor, 4)

    def test_player_seeks_stops_at_the_end_and_never_clips(self):
        player = Player(self.mixer)
        self.assertEqual(np.abs(player.next_block()).max(), 0)
        player.playing = True
        self.mixer.tracks[0].volume = 10
        player.seek(.5)
        self.assertLess(np.abs(player.next_block()).max(), 1)
        player.seek(9)
        player.next_block()
        self.assertEqual((player.playing, player.seconds), (False, 1))

    def test_twice_as_many_people_are_three_decibels_louder(self):
        voice, piano_track = self.mixer.tracks
        for track, factor in ((voice, 2 ** .5), (piano_track, 1)):
            before = np.abs(track.block(0, 100)).max()
            track.people *= 2
            self.assertAlmostEqual(np.abs(track.block(0, 100)).max(), before * factor, 4)

    def test_sound_is_mixed_ahead_and_a_jump_drops_it(self):
        player = Player(self.mixer)
        player.speaker = SimpleNamespace(open=lambda: None, close=lambda: None)
        player.feeder = 1
        player._do = lambda job: job()
        player.play()
        self.assertEqual((np.abs(player.next_block()).max(), player.position, player.starved), (0, 0, 1))      # 还没混好：静音，不往前走
        feeder = threading.Thread(target=player._feed, daemon=True)
        feeder.start()
        until = time.time() + 5
        while not player.belt.waiting and time.time() < until:
            time.sleep(.01)
        np.testing.assert_array_equal(player.next_block(1024), self.mixer.block(0, 1024))
        player.seek(.5)
        player.belt.drop()
        while not player.belt.waiting and time.time() < until:
            time.sleep(.01)
        np.testing.assert_array_equal(player.next_block(1024), self.mixer.block(SR // 2, 1024))
        player.close()
        feeder.join(2)
        self.assertFalse(feeder.is_alive())

    def test_export_only_what_was_chosen(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder) / "新文件夹"
            names = file_names("歌", [(None, None), ("S/A", self.mixer.tracks[0]), ("S A", self.mixer.tracks[1])])
            self.assertEqual(list(names), ["歌.wav", "歌_S_A.wav", "歌_S_A_2.wav"])
            self.mixer.export({folder / n: track for n, track in names.items() if n != "歌_S_A.wav"})
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["歌.wav", "歌_S_A_2.wav"])

    def test_practice_tracks(self):
        voice, piano_track = self.mixer.tracks
        rows = [SimpleNamespace(line=track.line, track=track) for track in self.mixer.tracks]
        (name, how), = practices(rows, lambda row: "女高")
        self.assertEqual((name, how.own, how.gain(voice), how.gain(piano_track)), ("女高_练唱", [voice], 1, .5))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.wav"
            self.mixer.export({path: how})
            wanted = (voice.block(0, 1000) + piano_track.block(0, 1000) * .5 * how.soft) * how.master
            np.testing.assert_allclose(sf.read(path)[0][:1000], wanted, atol=1e-3)
        level = lambda track: float(np.sqrt((track.block(0, self.mixer.length) ** 2).mean())) * how.gain(track)
        for volume in .1, 1, 3:              # 自己的声部本来很轻，也要盖过别的
            voice.volume = volume
            self.mixer.balance(how)
            self.assertGreater(level(voice), 1.9 * level(piano_track))
            loudest = max(np.abs(self.mixer.part(how, at, SR)).max() for at in range(0, self.mixer.length, SR))
            self.assertAlmostEqual(float(loudest), .89, places=3)

    def test_voices_sound_equally_loud(self):
        """电平一样时，泛音少的声音听着轻一点，所以多给一点；最多差 3 分贝。"""
        now = np.arange(3 * SR) / SR
        voice = lambda parts: sum(np.sin(2 * np.pi * 300 * k * now + k * k) for k in parts).astype(np.float32)
        level = lambda sound: Track(Line("S", [Note(0, 3, 62)]), sound).balance * float(np.sqrt((sound ** 2).mean()))
        thin, full = level(voice((1, 2))), level(voice(range(1, 14)))
        self.assertGreater(thin, full * 1.1)
        self.assertLess(thin, full * 2.01)
        self.assertAlmostEqual(level(voice((1, 2)) * .1), thin, delta=.02 * thin)            # 录得轻还是响都一样

    def test_all_muted_export_is_silent(self):
        for track in self.mixer.tracks:
            track.volume = 0
        self.mixer.measure()
        self.assertEqual(self.mixer.master, 1)


class PianoTest(unittest.TestCase):
    def test_pedal_holds_until_it_is_lifted(self):
        ns = [Note(0, 1, 60, None), Note(1, 2, 64, None), Note(3, 4, 60, None)]
        self.assertEqual(piano.hold_with_pedal(ns, [(0, 2.5)]), [2.5, 2.5, 4])

    def test_chord_ending_at_a_pedal_change_does_not_ring_into_the_next(self):
        ns = [Note(0, 1, 60), Note(1, 1.4, 62), Note(1.5, 2, 64)]
        self.assertEqual(piano.hold_with_pedal(ns, [(0, 1), (1, 2)]), [1, 2, 2])

    def test_soft_notes_are_as_soft_as_in_musescore(self):
        """力度小一半，声音轻 12 分贝，音源格式就是这样规定的。"""
        loud = []
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.sf2"
            path.write_bytes(tiny_soundfont())
            for strength in (40, 80):
                line = Line("P", [Note(0, 1, 60, strength=strength)], [(0, .85)], piano=True, written=[(0, .85)])
                loud.append(piano.play(line, path, SR // 2).std())
            lines = [Line("P", [Note(0, .9, 60, strength=n)], [(0, .85)], piano=True, written=[(0, .85)]) for n in (90, 40, 40)]
            _, second, third = piano.play_all(lines, path, SR)               # 音源只打开一次，前一遍不影响后一遍
            np.testing.assert_allclose(second, third, atol=1e-4)
        self.assertAlmostEqual(20 * np.log10(loud[1] / loud[0]), 12, delta=.5)

    def test_piano_alone_is_not_thinned_for_the_singers(self):
        """只听钢琴时是音源本来的声音，和人声一起时把中低音让出来。"""
        at = np.arange(SR * 2) / SR
        low = Track(Line("P", [], piano=True), np.stack([.2 * np.sin(2 * np.pi * 350 * at)] * 2, 1).astype(np.float32))
        voice = Track(Line("S", [], [(0, .85)]), np.zeros(SR * 2, np.float32))
        mixer = Mixer()
        mixer.tracks = [low, voice]
        together = mixer.block(SR // 2, SR).std()
        low.solo = True
        self.assertGreater(mixer.block(SR // 2, SR).std(), together * 1.3)
        rough = draft.track(Line("P", [Note(0, 1, 60)], piano=True), 2)       # 刚打开谱子时的简单音色是单声道的
        self.assertEqual(rough.block(0, SR, alone=True).shape, (SR, 2))

    def test_reverb_follows_the_slider_and_has_no_seams(self):
        wave = np.zeros((SR * 4, 2), np.float32)
        wave[SR // 2:SR // 2 + 4000] = np.random.default_rng(1).normal(size=(4000, 2)) * .1
        track = Track(Line("P", [], piano=True), wave)
        whole = track.block(0, SR * 3, alone=True)
        parts = np.concatenate([track.block(at, min(777, SR * 3 - at), alone=True) for at in range(0, SR * 3, 777)])
        np.testing.assert_allclose(parts, whole, atol=1e-6)
        tail = lambda: np.abs(track.block(SR, SR, alone=True)).max()
        usual = tail()
        track.reverb = 2
        self.assertAlmostEqual(tail() / usual, 2, 2)
        track.reverb = 0
        self.assertEqual(tail(), 0)

    def test_switching_the_piano_fades(self):
        """播放中换一种弹法，声音不能突然跳一下。"""
        now = np.arange(3 * SR) / SR
        tracks = [Track(Line("P", [], [(0, .85)], piano=True), np.repeat((level * np.sin(2 * np.pi * 220 * now))[:, None], 2, 1).astype(np.float32), balance=1) for level in (.2, -.4)]
        mixer = Mixer()
        mixer.tracks = tracks[:1]
        player = Player(mixer)
        player._do = lambda job: None
        player.play()
        player.playing, player.feeder = True, 1
        while player._step():
            pass
        self.assertGreater(player.belt.waiting, 60)          # 一秒多的声音已经放上去了
        out = [player.next_block() for _ in range(3)]
        mixer.tracks, player.looked = tracks[1:], 0
        for _ in range(200):
            player._step()
        out = np.concatenate(out + [player.next_block() for _ in range(60)])[:, 0]
        old, new = (track.block(0, len(out), True)[:, 0] for track in tracks)
        np.testing.assert_allclose(out[:8 * 1024], old[:8 * 1024], atol=1e-5)
        np.testing.assert_allclose(out[9 * 1024:], new[9 * 1024:], atol=1e-5)          # 不用等那一秒多放完，很快就换过去了
        self.assertLess(np.abs(np.diff(out)).max(), np.abs(np.diff(new)).max() * 1.2)

    def test_the_piano_is_played_in_another_process(self):
        """弹出来的和在这里弹的一样；中途可以叫停；音源不对会说；进程没了会再开一个。"""
        from choir_singer.pianist import Pianist
        line = Line("P", [Note(0, .9, 60, strength=90)], [(0, .85)], piano=True, written=[(0, .85)])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "钢琴.sf2"
            path.write_bytes(tiny_soundfont())
            here, keys, helper = piano.play(line, path, SR), piano.keys(path), Pianist()
            with mock.patch.object(piano, "helper", helper):
                np.testing.assert_allclose(piano.play(line, path, SR), here, atol=1e-6)
                np.testing.assert_allclose(piano.keys(path), keys, atol=1e-3)
                np.testing.assert_allclose(piano.play(line, path, SR), here, atol=1e-4)
                with self.assertRaises(InterruptedError):
                    piano.play(line, path, SR * 60, lambda: True)
                with self.assertRaises(piano.PianoError):
                    piano.play(line, Path(folder) / "没有.sf2", SR)
                helper.process.kill()
                np.testing.assert_allclose(piano.play(line, path, SR), here, atol=1e-6)
            helper.close()

    def test_piano_options(self):
        notes = [Note(at / 2, at / 2 + .4, midi, hand=hand) for at in range(32) for midi, hand in ((45, "2"), (69 + at % 3, "1"))]
        line = Line("P", notes, [(0, .5), (8, .5), (8.01, 1.1)], piano=True, pedal=[(0, 2)], written=[(0, .85)], grid=[(at, at * 2, 4) for at in range(0, 16, 2)])
        hands = lambda: [np.mean([piano.touch(line, n, more) for n, *_, more in piano.performed(line) if n.hand == hand]) for hand in "12"]
        halves = lambda: [np.mean([piano.touch(line, n, more) for n, *_, more in piano.performed(line) if (n.start < 8) == first]) for first in (True, False)]
        line.lively = True
        right, left = hands()
        soft, loud = halves()
        line.style = Style(hands=1)
        self.assertGreater(hands()[0] - hands()[1], right - left + 15)
        line.style = Style(contrast=1)
        self.assertGreater(halves()[1] - halves()[0], (loud - soft) * 1.5)
        line.style = Style(wave=0, loose=0)
        self.assertTrue(all(begin == n.start and not more for n, begin, _, more in piano.performed(line)))
        line.lively, line.style = False, Style(hold=.5)
        self.assertEqual(piano.pressed(line), [(0, 1)])

    def test_lively_piano_moves_a_little_and_keeps_written_strengths(self):
        chords = [Note(at / 2, at / 2 + .4, midi, hand=hand, strength=50 if at == 3 else None)
                  for at in range(32) for midi, hand in ((45, "2"), (60, "1"), (64, "1"), (69 + at % 3, "1"))]
        line = Line("P", chords, piano=True, written=[(0, .85)], grid=[(at, at * 2, 4) for at in range(0, 16, 2)])
        plain = piano.performed(line)
        self.assertTrue(all(begin == n.start and not more for n, begin, _, more in plain))
        line.lively = True
        made = piano.performed(line)
        self.assertEqual(made, piano.performed(line))
        self.assertTrue(all(abs(begin - n.start) < .03 and begin < end for n, begin, end, _ in made))
        self.assertTrue(all(piano.touch(line, n, more) == 50 for n, _, _, more in made if n.strength))
        self.assertGreater(np.std([more for *_, more in made]), 5)
        self.assertLess(abs(np.mean([more for *_, more in made])), 1.5)

    def test_written_strength_is_kept_and_the_curve_still_works(self):
        line = Line("P", [], [(0, .85)], True, written=[(0, .85)])
        self.assertEqual(piano.touch(line, Note(0, 1, 60, strength=40)), 40)
        line.loudness = [(0, 1.05)]
        self.assertEqual(piano.touch(line, Note(0, 1, 60, strength=40)), 59)

    def test_louder_marks_are_played_harder(self):
        soft, loud = piano.velocity(.4, False), piano.velocity(1.2, False)
        self.assertLess(soft, loud)
        self.assertLessEqual(piano.velocity(1.35, True), 127)

    def test_sound_source_in_a_chinese_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "钢琴谱" / "D274 音源.sf2"
            path.parent.mkdir()
            path.write_bytes(tiny_soundfont())
            line = Line("P", notes("长"), piano=True)
            self.assertGreater(np.abs(piano.play(line, path, SR)).max(), .01)
            with mock.patch.object(piano.ctypes, "windll", create=True) as windll, mock.patch.object(piano.sys, "platform", "win32"):
                windll.kernel32.GetShortPathNameW.return_value = 0        # 关闭了短路径的电脑
                self.assertGreater(np.abs(piano.play(line, path, SR)).max(), .01)

    def test_broken_sound_source(self):
        with tempfile.NamedTemporaryFile(suffix=".sf2") as f, self.assertRaises(piano.PianoError):
            piano.play(Line("P", notes("长"), piano=True), f.name, SR)


class PeopleTest(unittest.TestCase):
    def rows(self, lines, bars=8, hides=False):
        """每小节两秒。lines 是 {名字: (第一小节到最后一小节唱不唱, 有哪几小节没印)}。"""
        made = []
        for k, (name, (sings, gone)) in enumerate(lines.items()):
            made.append(Line(name.strip("'"), [Note(2 * i, 2 * i + 1.9, 60, "la") for i, c in enumerate(sings) if c == "#"], part=(f"P{k}", "1"), key=f"P{k}",
                             away=[(2 * i, 2 * i + 2) for i in gone]))
        score = Score(made, [], [(2 * i, str(i + 1)) for i in range(bars)], hides=hides)
        (team, section), rows = teams.guess(score), [Row(line, "") for line in made]
        for row in rows:
            row.team, row.section = team[teams.own(row.line)], section[teams.own(row.line)]
        for row in rows:
            row.people = teams.people(rows, score)[row.team]
        teams.share(rows, score)
        self.score = score
        return rows

    def at(self, row, bar):
        """第 bar 小节里这一行有几个人在唱。"""
        return round(float(np.interp(2 * bar + 1, *zip(*row.share))) * row.people, 2)

    def test_singers_join_the_other_staff_when_theirs_is_not_printed(self):
        one, two, three, alto = self.rows({"T": ("########", []), "T'": ("####.##.", [7]), "T''": ("..##....", [0, 1, 4, 5, 6, 7]), "A": ("########", [])}, hides=True)
        self.assertEqual((one.people, three.people, alto.people), (8, 8, 4))       # 平时是两行
        self.assertEqual([self.at(one, i) for i in range(8)], [4, 4, 2.67, 2.67, 4, 4, 4, 8])      # 第 5 小节印着休止符：真的休息
        self.assertEqual([self.at(two, 0), self.at(two, 2), self.at(three, 3), self.at(alto, 7)], [4, 2.67, 2.67, 4])

    def test_divided_staff_shares_with_the_one_it_came_from(self):
        one, div, two = self.rows({"Tenor 1": ("########", []), "Tenor 1 div.": ("..###...", [0, 1, 6, 7]), "Tenor 2": ("######..", [6, 7])}, hides=True)
        self.assertEqual((one.team == div.team, one.team == two.team, one.section == two.section), (True, False, True))
        self.assertEqual((one.people, div.people, two.people), (4, 4, 4))
        self.assertEqual([self.at(one, i) for i in range(8)], [4, 4, 2, 2, 2, 4, 8, 8])       # 第 6 小节印着休止，可是还没有分开的必要
        self.assertEqual([self.at(two, i) for i in range(6)], [4] * 6)
        one.people = div.people = 9                          # 除不尽也照样平分
        teams.share([one, div, two], self.score)
        self.assertEqual([self.at(x, 3) for x in (one, div, two)] + [self.at(one, 7)], [4.5, 4.5, 4, 13])

    def test_long_silence_counts_as_joining_when_the_score_does_not_say(self):
        one, two = self.rows({"T": ("########", []), "T'": ("##.#....", [])})
        self.assertEqual([self.at(one, i) for i in (0, 2, 3, 5)], [4, 4, 4, 8])
        one, two = self.rows({"Tenor 1": ("########", []), "Tenor 2": ("##.#....", [])})      # 名字分得清楚：不猜
        self.assertEqual((one.team != two.team, self.at(one, 5)), (True, 4))

    def test_two_voices_on_one_staff(self):
        root = ET.fromstring('''<score-partwise><part-list><score-part id="P1"><part-name>S</part-name></score-part></part-list><part id="P1">
            <measure number="1"><attributes><divisions>1</divisions></attributes><note><pitch><step>A</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice><lyric><text>la</text></lyric></note></measure>
            <measure number="2"><note><pitch><step>A</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice></note><backup><duration>4</duration></backup>
                <note><pitch><step>F</step><octave>4</octave></pitch><duration>4</duration><voice>2</voice></note></measure></part></score-partwise>''')
        score = read_tree(root)
        rows = [Row(line, "") for line in score.lines]
        teams.share(rows, score)
        self.assertEqual([round(float(np.interp(at, *zip(*rows[0].share))), 2) for at in (1, 4)], [1, .5])
        self.assertEqual(seats(score.lines), [0, 1])

    def test_hidden_rests_survive_saving(self):
        note = lambda extra: f'<note{extra}><rest measure="yes"/><duration>4</duration><voice>1</voice></note>'
        text = ('<score-partwise><part-list><score-part id="P1"><part-name>T</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes>'
                '<note><pitch><step>A</step><octave>3</octave></pitch><duration>4</duration><voice>1</voice><lyric><text>la</text></lyric></note></measure>'
                f'<measure number="2">{note(" print-object=\"no\"")}</measure><measure number="3">{note("")}</measure></part></score-partwise>')
        for _ in range(2):
            document = Document(ET.fromstring(text))
            self.assertIsNone(document.root.find(".//note[@print-object]"))         # 在软件里看得见，才能点
            score, text = document.score(), document.text()
            self.assertEqual((score.hides, len(score.lines[0].away)), (True, 1))
            self.assertEqual(text.count('print-object="no"'), 1)

    def test_typed_numbers(self):
        self.assertEqual([read_number(w) for w in ("-3.5", "−6 dB", "＋2", "4人", "1,5", "abc", "")], [-3.5, -6, 2, 4, 1.5, None, None])

    def test_decibels(self):
        self.assertEqual([decibels(v) for v in (1, 2, .5, 0)], ["0 dB", "+6.0 dB", "−6.0 dB", "−∞ dB"])


class HistoryTest(unittest.TestCase):
    def test_undo_redo(self):
        history = History("a")
        for state in "bbc":                  # 没有变化的那一步不算
            history.add(state)
        self.assertEqual([history.move(-1), history.move(-1), history.move(-1), history.move(1)], ["b", "a", None, "b"])
        history.add("d")
        self.assertFalse(history.can_redo)
        self.assertEqual((history.move(-1), history.move(1)), ("b", "d"))


class CurveTest(unittest.TestCase):
    def test_only_the_visible_part_is_drawn(self):
        points = [(0, 0), (10, 10), (20, 0)]
        self.assertEqual(clip(points, 5, 15), [(5, 5), (10, 10), (15, 5)])
        self.assertEqual(clip(points, 12, 14), [(12, 8), (14, 6)])
        self.assertEqual(clip(points, float("-inf"), float("inf")), points)

    def test_click_adds_a_point_and_drag_stays_between_neighbours(self):
        points, i = grab([(0, .5), (4, 1)], 2, .7, lambda p: False)
        self.assertEqual((points, i), ([(0, .5), (2, .7), (4, 1)], 1))
        self.assertEqual(drag(points, 1, 9, 5)[1], (4, 1.35))
        self.assertEqual(drag(points, 0, 3, .2)[0], (0, .2))
        self.assertEqual(grab(points, 2, .7, lambda p: p[0] == 2), (points, 1))


if __name__ == "__main__":
    unittest.main()
