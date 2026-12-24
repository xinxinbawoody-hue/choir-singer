import ast
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from choir_singer import i18n, settings, theme
from choir_singer.app import LATIN, QUALITY, SKIP, SKIP_PIANO, VIEWS
from choir_singer.menus import HELP
from choir_singer.staffview import NAMES, SPACES
from choir_singer.voices import VOICES

SOURCE = Path(i18n.__file__).parent


class LanguageTest(unittest.TestCase):
    def tearDown(self):
        i18n.use("zh")

    def test_every_text_has_an_english_translation(self):
        keys = {*(w for title, lines in HELP for w in (title, *lines)), SKIP, SKIP_PIANO, *QUALITY, *LATIN, *VIEWS.values(), *NAMES.values(), *SPACES, *(v.name for v in VOICES.values()), *(v.terms for v in VOICES.values())}
        for file in SOURCE.glob("*.py"):
            for call in ast.walk(ast.parse(file.read_text("utf-8"))):
                if isinstance(call, ast.Call) and getattr(call.func, "id", "") in ("t", "Text", "ScoreError", "DownloadError", "EditError",
                                                                                      "PianoError", "PlayerError"):
                    keys |= {c.value for a in call.args for c in ast.walk(a)
                             if isinstance(c, ast.Constant) and isinstance(c.value, str) and re.search("[\u4e00-\u9fff]", c.value)}
        self.assertEqual(sorted(keys - set(i18n.ENGLISH)), [])
        fields = lambda s: sorted(re.findall(r"\{\w+\}", s))
        for zh, en in i18n.ENGLISH.items():
            self.assertEqual(fields(zh), fields(en), zh)

    def test_text_follows_a_later_language_change(self):
        text = i18n.Text("没有找到 MuseScore。{hint}", hint=i18n.Text("取消"))
        self.assertEqual(str(text), "没有找到 MuseScore。取消")
        i18n.use("en")
        self.assertEqual(str(text), "MuseScore was not found. Cancel")

    def test_one_is_not_a_plural(self):
        i18n.use("en")
        self.assertEqual(i18n.t("选中 {count} 个音", count=1), "1 note selected")
        self.assertEqual(i18n.t("选中 {count} 个音", count=11), "11 notes selected")
        self.assertEqual(i18n.t("{count} 人", count=1), "1 person")
        self.assertIn("1 note is high", i18n.t("{count} 个音太高了，最高到 {note}，一般唱到 {limit}", count=1, note="C6", limit="A5"))

    def test_choice_is_remembered(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(settings, "app_folder", lambda: Path(folder) / "a"):
            i18n.use("en")
            i18n.save()
            i18n.use("zh")
            i18n.load()
            self.assertEqual(i18n.current, "en")


class FoldTest(unittest.TestCase):
    def test_chinese_fills_the_line(self):
        font = SimpleNamespace(measure=lambda words: sum(1 if c < "\x7f" else 2 for c in words))
        found = theme.fold("按住 Shift 再点另一个音，中间的就都选中了。\n好", 20, font).split("\n")
        self.assertEqual("".join(found).replace(" ", ""), "按住Shift再点另一个音，中间的就都选中了。好")
        self.assertEqual(found[-1], "好")
        for line in found:
            self.assertLessEqual(font.measure(line), 20)
            self.assertNotIn(line[0], "，。")
        self.assertIn("Shift", found[0])


if __name__ == "__main__":
    unittest.main()
