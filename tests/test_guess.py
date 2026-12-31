"""没写歌词的音猜着唱什么。"""
import unittest

from choir_singer import guess
from choir_singer.document import Document
from choir_singer.score import load_tree


def note(step, length, word=None, more="", rest=False):
    """length 是几个八分音符。"""
    middle = "<rest/>" if rest else f"<pitch><step>{step}</step><octave>4</octave></pitch>"
    words = ""
    if word:
        kind = "begin" if word.endswith("-") else "single"
        words = f"<lyric number='1'><syllabic>{kind}</syllabic><text>{word.strip('-_')}</text>{'<extend/>' if word.endswith('_') else ''}</lyric>"
    return f"<note>{middle}<duration>{length}</duration><voice>1</voice>{more}{words}</note>"


def slur(kind):
    return f"<notations><slur type='{kind}' number='1'/></notations>"


def score(folder, **parts):
    names = {name: f"P{k}" for k, name in enumerate(parts, 1)}
    text = "<score-partwise version='4.0'><part-list>" + "".join(f"<score-part id='{x}'><part-name>{name}</part-name></score-part>" for name, x in names.items()) + "</part-list>"
    for name, bars in parts.items():
        text += f"<part id='{names[name]}'>" + "".join(
            f"<measure number='{k}'>" + ("<attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>" if k == 1 else "") + "".join(bar) + "</measure>"
            for k, bar in enumerate(bars, 1)) + "</part>"
    file = folder / "x.musicxml"
    file.write_text(text + "</score-partwise>", "utf-8")
    return Document(load_tree(file)).score()


def sung(found, k):
    return " ".join((n.lyric or "_") + "*" * n.guessed for n in found.lines[k].notes)


class GuessTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.holder = tempfile.TemporaryDirectory()
        self.addCleanup(self.holder.cleanup)
        self.folder = Path(self.holder.name)
        guess.on = True

    def test_doo_from_another_part(self):
        found = score(self.folder, Soprano=[[note("C", 1) for _ in range(8)], [note("C", 4, "Hel-"), note("D", 4, "lo")]],
                      Bass=[[note("C", 4, "doo"), note("D", 4)], [note("C", 8, "doo")]])
        self.assertEqual(sung(found, 0), " ".join(["doo*"] * 8) + " Hel lo")
        self.assertEqual(sung(found, 1), "doo doo* doo")

    def test_words_from_the_same_rhythm(self):
        found = score(self.folder, Soprano=[[note("C", 2, w) for w in ("you", "can", "lose", "sight")], [note("C", 8, "now")]],
                      Alto=[[note("A", 2) for _ in range(4)], [note("A", 8, "now")]])
        self.assertEqual(sung(found, 1), "you* can* lose* sight* now")

    def test_half_written_bar(self):
        found = score(self.folder, Soprano=[[note("C", 1, "let"), note("C", 2, "them"), note("C", 3, "show"), note("C", 2, "your")]],
                      Tenor=[[note("A", 1, "let"), note("A", 2), note("A", 3), note("A", 2, "your")]])
        self.assertEqual(sung(found, 1), "let them* show* your")

    def test_held_syllables_stay(self):
        """连线、延长线、没唱完的词和一两个紧接着的音，都还是拖着唱。"""
        others = [[note("C", 2, w) for w in ("one", "two", "three", "four")]] * 4
        found = score(self.folder, Soprano=others,
                      Alto=[[note("A", 2, "love", slur("start")), note("B", 2), note("A", 2), note("G", 2, None, slur("stop"))],
                            [note("A", 2, "love_"), note("B", 2), note("A", 2), note("G", 2)],
                            [note("A", 2, "A-"), note("B", 2), note("A", 2), note("G", 2)],
                            [note("A", 4, "men"), note("B", 2), note("A", 2)]])
        self.assertEqual(sung(found, 1), "love _ _ _ love _ _ _ A _ _ _ men _ _")

    def test_after_a_rest(self):
        found = score(self.folder, Soprano=[[note("C", 8, "home")], [note("C", 8, None, rest=True)], [note("C", 8)]], Alto=[[note("A", 8, "home")], [note("A", 8, None, rest=True)], [note("A", 8, None, rest=True)]])
        self.assertEqual(sung(found, 0), "home ooh*")
        found = score(self.folder, Soprano=[[note("C", 8, "家")], [note("C", 8, None, rest=True)], [note("C", 8)]])
        self.assertEqual(sung(found, 0), "家 啊*")

    def test_real_words_are_not_nonsense(self):
        self.assertIsNone(guess._nonsense(["to"]))
        self.assertIsNone(guess._nonsense(["so", "do"]))
        self.assertEqual(guess._nonsense(["Doo,", "doo"]), "pulse")
        self.assertEqual(guess._nonsense(["Ooh", "ah"]), "hold")

    def test_off(self):
        guess.on = False
        self.addCleanup(setattr, guess, "on", True)
        found = score(self.folder, Soprano=[[note("C", 4, "home"), note("C", 4, None, rest=True)], [note("C", 8)]])
        self.assertEqual(sung(found, 0), "home _")


if __name__ == "__main__":
    unittest.main()
