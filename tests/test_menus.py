"""说明里提到的“某个菜单 → 某一项”都要真的在那个菜单里。"""
import re
import unittest
from pathlib import Path
from unittest import mock

from choir_singer import i18n, menus


class Any:
    """什么都有的假窗口：只为了把菜单列出来。"""

    def __getattr__(self, name):
        return Any()

    def __call__(self, *args, **more):
        return Any()

    def __iter__(self):
        return iter(())

    def __getitem__(self, key):
        return Any()

    def __len__(self):
        return 2

    def __round__(self, digits=None):
        return 100

    def __mul__(self, other):
        return self


def listed(language):
    app = Any()
    app.working = app.blocked = app.silent = False
    app.view, app.works, app.rows, app.score, app.staff = "staff", [1], [Any()], Any(), Any()
    app.staff.sideways = False
    app.score.lines = [mock.Mock(piano=True)]
    with mock.patch.object(i18n, "current", language), mock.patch.object(menus, "titles", lambda works: [""]), mock.patch.object(menus.showing, "unseen", lambda app: ()), \
            mock.patch.object(menus, "has_pedal", lambda line: True):
        return {title: [x[0].lstrip("✓") for x in items if isinstance(x, tuple)] for title, items in menus._contents(app)}


class MenuTest(unittest.TestCase):
    def test_every_place_named_in_the_help_exists(self):
        root = Path(__file__).parents[1]
        for language, text in (("zh", "\n".join([*i18n.ENGLISH, (root / "README.md").read_text("utf-8")])),
                               ("en", "\n".join([*i18n.ENGLISH.values(), (root / "README.en.md").read_text("utf-8")]))):
            found, seen = listed(language), 0
            names = "|".join(found)
            pattern = rf"“({names})(?: → |”→“|”菜单里的“)([^”→…（，]+)" if language == "zh" else rf"\b({names}) → ([A-Z][^”→…(),.;:\n]+)"
            for menu, item in re.findall(pattern, text):
                if item.strip() in ("导出", "Export"):         # 说的是 MuseScore 的菜单
                    continue
                seen += 1
                with self.subTest(menu=menu, item=item):
                    if language == "zh":
                        self.assertTrue(any(item.strip() in x for x in found[menu]))
                    else:
                        self.assertTrue(any(re.split(r"[ ,…]", x)[0] == item.split()[0] for x in found[menu]))
            self.assertGreater(seen, 20)
            with mock.patch.object(i18n, "current", language):
                app = Any()
                app.view, app.working, app.blocked, app.silent, app.rows, app.score = "staff", False, False, False, [Any()], Any()
                app.score.lines = [mock.Mock(piano=True)]
                names = [x[0] for _, items in menus.exports(app) for x in items]
            self.assertEqual(len(names), len(set(names)))
            found = re.findall(r"“导出 → ([^”]+)”" if language == "zh" else r"(?<!File → )Export → ([A-Z]\w+(?: [a-zA-Z]+)?)", text)
            self.assertGreater(len(found), 5)
            for name in found:
                if name != "MusicXML”，再":
                    with self.subTest(export=name):
                        self.assertTrue(any(x.startswith(name) or name.startswith(x) or x.split(" ")[0] == name.split(" ")[0] for x in names), names)

    def test_no_menu_is_too_long(self):
        for language in "zh", "en":
            for title, items in listed(language).items():
                self.assertLess(len(items), 25, title)
                self.assertEqual(len(items), len(set(items)), title)


if __name__ == "__main__":
    unittest.main()
