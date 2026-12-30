"""选中的小节复制成图片。"""
import sys
import unittest

import numpy as np
from PIL import Image, ImageGrab

from choir_singer import snippet
from choir_singer.document import Document
from choir_singer.engraving import excerpt
from choir_singer.score import load_tree


class SnippetTest(unittest.TestCase):
    def test_only_those_bars(self):
        document = Document(load_tree("examples/evening-wind.musicxml"))
        names = [part.get("id") for part in document.parts]
        root = document.xml.tree()
        snippet.cut(root, (2, 4, tuple(names[1:3])), excerpt)
        self.assertEqual([part.get("id") for part in root.findall("part")], names[1:3])
        self.assertEqual([p.get("id") for p in root.iter("score-part")], names[1:3])
        for part in root.findall("part"):
            bars = part.findall("measure")
            self.assertEqual([bar.get("number") for bar in bars], ["3", "4", "5"])
            for tag in "divisions", "key", "clef":           # 前面写过的补上了
                self.assertIsNotNone(bars[0].find(f"attributes/{tag}"), tag)
            opened = [x.get("type") for x in part.iter("wedge")]
            self.assertEqual(len([x for x in opened if x != "stop"]), opened.count("stop"))      # 线都有头有尾

    @unittest.skipUnless(sys.platform in ("win32", "darwin"), "只有 Windows 和苹果电脑")
    def test_clipboard(self):
        image = Image.fromarray(np.random.default_rng(1).integers(0, 255, (37, 53, 3), np.uint8))
        snippet.put(image)
        got = ImageGrab.grabclipboard()
        self.assertEqual(got.size, image.size)
        if sys.platform == "win32":          # 苹果电脑会按屏幕的颜色换算
            np.testing.assert_array_equal(np.asarray(got.convert("RGB")), np.asarray(image))


if __name__ == "__main__":
    unittest.main()
