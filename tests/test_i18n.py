import ast
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from choir_singer import i18n, settings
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

    def test_choice_is_remembered(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(settings, "app_folder", lambda: Path(folder) / "a"):
            i18n.use("en")
            i18n.save()
            i18n.use("zh")
            i18n.load()
            self.assertEqual(i18n.current, "en")


if __name__ == "__main__":
    unittest.main()
