"""练习视频和练习包：镜头停在唱到的那一行，光标跟着走，文件名不重复。"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Fake
from unittest import mock

import numpy as np

from choir_singer import pack, video
from choir_singer.drawing import Drawing
from choir_singer.engraving import Page, System
from choir_singer.mixer import SR


def film(heads=(), marked=(), rows=3):
    """一页纸，每行两个音，每行 2 秒。"""
    systems = [System(50 + 200 * r, 150 + 200 * r, 30, 370, [(50 + 200 * r, 80 + 200 * r), (120 + 200 * r, 150 + 200 * r)], hems=[80 + 200 * r, 150 + 200 * r]) for r in range(rows)]
    spots = {f"{r}{k}": (100 + 150 * k, 60 + 200 * r, r) for r in range(rows) for k in range(2)}
    blank = Drawing(None, [], "#000000", (None, [], (1, 0, 0, 0, 1, 0, 0, 0, 1), ()))
    times = {name: [2 * int(name[0]) + int(name[1])] for name in spots}
    return video.Film([(Page(400, 200 * rows + 50, spots, systems=systems), [(blank, 0)] * rows)], heads, times, 2 * rows, (None, None), marked, (320, 180))


class FilmTest(unittest.TestCase):
    def test_the_camera_stands_still_while_a_line_is_sung(self):
        f = film()
        self.assertEqual(f.camera(.1), f.camera(1.4))
        self.assertLess(f.camera(1.4), f.camera(1.8))
        self.assertAlmostEqual(f.camera(2), f.camera(3.4))
        self.assertGreater(f.camera(4), f.camera(2))

    def test_the_line_moves_with_the_song(self):
        f, seen = film(), []
        for at in (0, .5, 1, 1.5):
            blue = (f.frame(at)[..., 2].astype(int) - f.frame(at)[..., 0]) > 60
            self.assertTrue(blue.any())
            seen.append(np.nonzero(blue.any(0))[0].mean())
        self.assertEqual(seen, sorted(seen))
        self.assertFalse(((f.frame(-.5)[..., 2].astype(int) - f.frame(-.5)[..., 0]) > 60).any())        # 还没开始

    def test_the_title_comes_first(self):
        f = film([(200, 40, 20, "middle", "Wind", False, (None, None))])
        self.assertEqual((f.lead, f.camera(-3)), (video.TITLE, 0))
        self.assertLess(f.frame(-3)[..., 0].min(), 100)
        self.assertGreater(f.camera(0), 100)

    def test_credits_at_both_sides_are_whole(self):
        """作词在纸的最左边、编曲在最右边：标题那一屏上都要整个看得见，左右两边留着空。"""
        fonts = (None, None)
        f = film([(200, 40, 20, "middle", "Wind", False, fonts), (12, 80, 14, "start", "Words by Someone", False, fonts), (388, 80, 14, "end", "Arranged by Someone Else", False, fonts)])
        dark = np.nonzero((f.frame(-3)[..., 0] < 128).any(0))[0]
        self.assertGreater(dark.min(), 6)
        self.assertLess(dark.max(), 314)
        self.assertLess(abs(dark.min() - (319 - dark.max())), 40)

    def test_one_part_stands_out(self):
        document = Fake(parts=[0, 1], staves=lambda p: 1)
        plain = film()
        under, over = pack.marked(plain.pages, document, {1})[0]
        self.assertEqual((len(under), len(over)), (3, 6))                    # 每行上面的一截单独蒙，中间要给速度留出空
        self.assertTrue(all(a[1] >= b[3] - .1 for a, b in zip(under, over[1::2])))          # 上面的声部蒙住，下面的露出来
        marked = film(marked=[(under, over)]).frame(-.5)
        self.assertTrue(((marked[..., 2].astype(int) - marked[..., 0]) > 10).any())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "no ffmpeg")
    def test_a_real_file(self):
        f = film(rows=1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "晚风.mp4"
            video.make(path, f, lambda at: np.zeros((SR, 2), np.float32), 2 * SR, program=shutil.which("ffmpeg"))
            told = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
            self.assertIn("h264,4.0", told)
            self.assertIn("aac,3.0", told)
            with self.assertRaises(InterruptedError):
                video.make(Path(folder) / "b.mp4", f, lambda at: np.zeros((SR, 2), np.float32), 2 * SR, cancelled=lambda: True, program="ffmpeg")
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["晚风.mp4"])


class ToolTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("CHECK_DOWNLOADS"), "only on the build machines")
    def test_ffmpeg_can_be_fetched_and_works(self):
        """真的下载一次 ffmpeg，再真的存一个视频。"""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, mock.patch("choir_singer.video.app_folder", lambda: Path(folder)):
            video.install(lambda fraction: None, lambda: False)
            self.assertTrue(video.tool().startswith(folder))
            path = Path(folder) / "晚风 1.mp4"
            video.make(path, film(rows=1), lambda at: np.zeros((SR, 2), np.float32), 2 * SR)
            self.assertGreater(path.stat().st_size, 2000)


class PackTest(unittest.TestCase):
    def test_file_names(self):
        self.assertEqual(pack.names([("女高音", 0, []), ("Alto 1/2", 1, [])], [True, False]), [("1_女高音.mp3", "1_女高音.pdf"), (None, "2_Alto_1_2.pdf")])


if __name__ == "__main__":
    unittest.main()
