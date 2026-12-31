import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import make_opener  # noqa: E402


class Opener(unittest.TestCase):
    def test_the_page_carries_the_practice_page_and_reaches_no_network(self):
        with tempfile.TemporaryDirectory() as folder:
            make_opener.make(folder)
            text = (Path(folder) / "index.html").read_text("utf-8")
            page = json.JSONDecoder().raw_decode(text[text.index("const PAGE = ") + 13:])[0]
            self.assertEqual(page, (Path(make_opener.HERE.parent) / "choir_singer" / "data" / "practice.html").read_text("utf-8"))
            self.assertIn("connect-src 'none'", text)
            self.assertNotRegex(re.sub(r"http://www\.w3\.org/\S+", "", text), r"https?://")
            self.assertEqual({x.name for x in Path(folder).iterdir()}, {"index.html", "sw.js", "icon.png", ".nojekyll"})


if __name__ == "__main__":
    unittest.main()
