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
        return {title: inside(items) for title, items in menus._contents(app)}


def inside(items):
    """{名字: 子菜单里的；不是子菜单就是空的}。"""
    return {x[0].lstrip("✓"): inside(x[2]) if isinstance(x[2], list) else {} for x in items if isinstance(x, tuple)}


def everything(items):
    return [name for x, inner in items.items() for name in (x, *everything(inner))]


class MenuTest(unittest.TestCase):
    def test_every_place_named_in_the_help_exists(self):
        root = Path(__file__).parents[1]
        for language, text in (("zh", "\n".join([*i18n.ENGLISH, (root / "README.md").read_text("utf-8")])),
                               ("en", "\n".join([*i18n.ENGLISH.values(), (root / "README.en.md").read_text("utf-8")]))):
            found, seen = listed(language), 0
            titles = "|".join(found)
            pattern = rf"“({titles})(?: → |”→“|”菜单里的“)([^”…（，]+)" if language == "zh" else rf"\b({titles}) → ([A-Z][^”…(),.;:\n]+)"
            for menu, path in re.findall(pattern, text):
                if path.startswith(("导出", "Export")):           # 说的是 MuseScore 的菜单，或者“导出”窗口
                    continue
                seen, here = seen + 1, found[menu]
                with self.subTest(menu=menu, path=path):
                    for item in map(str.strip, path.split(" → ")):         # 子菜单也要写上：一层一层点下去真的找得到
                        there = next((x for x in here if (item in x if language == "zh" else item.startswith(re.split("…|,| and | \\(", x)[0]) or x.startswith(item))), None)
                        self.assertIsNotNone(there, item)
                        here = here[there]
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

    def test_menus_are_short(self):
        """第一层最多十五样，名字短，没有括号里的说明；一个功能只出现一次；英文界面里没有漏翻的中文。"""
        for language in "zh", "en":
            for title, items in listed(language).items():
                with self.subTest(title=title):
                    self.assertLess(len(items), 16)
                    whole = everything(items)
                    self.assertEqual(len(whole), len(set(whole)))
                    for name in whole:
                        self.assertLess(len(name), 17 if language == "zh" else 42, name)
                        self.assertNotRegex(name, "（(?!do)")
                        if language == "en":
                            self.assertNotRegex(name, "[一-鿿]")


if __name__ == "__main__":
    unittest.main()
