"""不需要下载声库的测试：歌词、乐句、混音。"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from choir_singer.lyrics import to_sounds
from choir_singer.render import Cancelled, Job, render
from choir_singer.score import Line, Note
from choir_singer.singer import SR, fit_durations, split_phrases
from choir_singer.voices import parse_dictionary

VOWELS = "a ang ong iao ay er ax ae uw iy ih ow eh".split()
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

    def test_durations_fill_every_group(self):
        d = fit_durations(np.array([5., 4, 10, 3, 6]), [2, 2, 1], [40, 30, 20])
        self.assertEqual([d[:2].sum(), d[2:4].sum(), d[4]], [40, 30, 20])

    def test_both_dictionary_styles(self):
        table, types = parse_dictionary('- {symbol: a, type: vowel}\n- symbol: zh/b\n  type: stop\n'
                                        '- {grapheme: "ba", phonemes: [b, a]}\n- grapheme: bai\n  phonemes:\n  - zh/b\n  - zh/ai')
        self.assertEqual(table, {"ba": ["b", "a"], "bai": ["zh/b", "zh/ai"]})
        self.assertEqual(types, {"a": "vowel", "zh/b": "stop"})


class RenderTest(unittest.TestCase):
    def fake(self, voice):
        def sing(ns, sounds, **kw):
            n = int((ns[-1].end - ns[0].start + .8) * SR)
            return ns[0].start - .5, np.sin(np.arange(n) * .05).astype(np.float32)
        return SimpleNamespace(**vars(BANK), sing=sing)

    def test_writes_mix_and_parts(self):
        jobs = [Job(Line("S/A", notes("长")), "qixuan"), Job(Line("B", notes("长")), "tiger")]
        with tempfile.TemporaryDirectory() as folder:
            seen = []
            target, _ = render(jobs, folder, progress=lambda f, text: seen.append(f), load_bank=self.fake)
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()), ["1_S_A.wav", "2_B.wav", "合唱.wav"])
            self.assertEqual(seen, sorted(seen))
            self.assertEqual(target.name, "合唱.wav")

    def test_cancel(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(Cancelled):
            render([Job(Line("S", notes("长")), "qixuan")], folder, load_bank=self.fake, cancelled=lambda: True)


if __name__ == "__main__":
    unittest.main()
