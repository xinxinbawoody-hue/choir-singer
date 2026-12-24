"""新版本和出错记录。"""
import errno
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from choir_singer import about
from choir_singer.system import put


class AboutTest(unittest.TestCase):
    def test_newest_version_for_this_computer(self):
        release = lambda tag, *names, **more: dict(tag_name=tag, html_url=tag, assets=[dict(name=f"ChoirSinger-{n}.zip") for n in names], **more)
        found = [release("v0.9.1", "Windows", "Mac"), release("v0.10.0", "Windows"), release("v1.0", "Windows", draft=True), release("v2.0")]
        self.assertEqual(about.newest(found, "Windows"), ((0, 10, 0), "v0.10.0"))
        self.assertEqual(about.newest(found, "Mac"), ((0, 9, 1), "v0.9.1"))
        self.assertIsNone(about.newest([], "Mac"))

    def test_errors_are_kept(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(about, "app_folder", lambda: Path(folder) / "a"), \
                mock.patch.object(sys, "stderr", None):
            for words in "first", "second":
                try:
                    raise ValueError(words)
                except ValueError as e:
                    about.remember(type(e), e, e.__traceback__)
            text = about.errors().read_text("utf-8")
        self.assertTrue(all(words in text for words in ("first", "second", about.VERSION, "test_about")))

    def test_reasons_in_plain_words(self):
        gone, locked, full = (OSError(code, "x", "C:/歌/春.choir.part") for code in (errno.ENOENT, errno.EACCES, errno.ENOSPC))
        self.assertIn("“春.choir”", about.explain(gone))
        self.assertIn("“春.choir”", about.explain(locked))
        self.assertNotIn("Errno", about.explain(full))

    def test_a_file_held_for_a_moment_is_still_saved(self):
        tries = []

        class Half:
            def replace(self, path):
                tries.append(path)
                if len(tries) < 3:
                    raise PermissionError
        put(Half(), "a")
        self.assertEqual(tries, ["a"] * 3)


if __name__ == "__main__":
    unittest.main()
