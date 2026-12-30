"""练习网页：声音装得对，谱子上的位置是几分之几，文字里的尖括号不会弄坏网页。"""
import base64
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Fake

import numpy as np
import soundfile as sf

from choir_singer import webpage
from choir_singer.drawing import Drawing
from choir_singer.engraving import Page, System
from choir_singer.mixer import SR


def tone(pitch, left, right):
    wave = .2 * np.sin(2 * np.pi * pitch * np.arange(2 * SR) / SR)[:, None] * (left, right)
    return Fake(line=Fake(notes=[Fake(start=.5, end=1, midi=60, spoken=False, ref='00', lyric='风'), Fake(start=1, end=2, midi=62, spoken=True, ref='01', lyric=None)]), block=lambda at, count: wave[at:at + count].astype(np.float32))


class WebpageTest(unittest.TestCase):
    def test_sound(self):
        both, (one, two) = tone(440, 1, .5), (tone(440, 1, .5), tone(660, 1, .5))
        both.block = lambda at, count: one.block(at, count) + two.block(at, count)
        data, sides = webpage.sound(both, 2 * SR, 2)
        wave, rate = sf.read(io.BytesIO(data))
        self.assertEqual((rate, wave.ndim), (webpage.RATE, 1))
        self.assertAlmostEqual(len(wave) / rate, 2, delta=.1)
        self.assertAlmostEqual(sides[0] / sides[1], 2, 2)
        self.assertAlmostEqual(wave[8000:40000].std() * np.hypot(*sides), .4 * np.hypot(1, .5), delta=.03)           # 乘上旁边写的音量，和原来一样响
        with self.assertRaises(InterruptedError):
            webpage.sound(tone(440, 1, 1), SR, 1, lambda: True)
        self.assertEqual(webpage.sound(Fake(block=lambda at, count: np.zeros((count, 2), np.float32)), SR, 1)[1], [1, 1])

    def test_file(self):
        rows = [System(50 + 200 * r, 150 + 200 * r, 30, 370, [(50 + 200 * r, 80 + 200 * r), (120 + 200 * r, 150 + 200 * r)],
                       hems=[80 + 200 * r, 150 + 200 * r]) for r in range(2)]
        spots = {f"{r}{k}": (100 + 150 * k, 60 + 200 * r, r) for r in range(2) for k in range(2)}
        blank = Drawing(None, [], "#000000", (None, [], (1, 0, 0, 0, 1, 0, 0, 0, 1), ()))
        times = {name: [2 * int(name[0]) + int(name[1])] for name in spots}
        times["00"].append(4)                # 反复，再唱一遍
        name = "</script><b>'风\u2028"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "晚风.html"
            pages = [(Page(400, 450, spots, systems=rows), [(blank, 0)] * 2)]
            webpage.write(path, name, {"all": pages, 0: pages}, [0, 1], Fake(times=times, end=5.0, bars=[(0.0, 1), (2.0, "2")]),
                          (None, None), [(name, 0, False, [("1", tone(440, 1, 1)), ("2", tone(550, 1, 1))]), ("Piano", 1, True, [("Piano", tone(220, 1, 1))])], {}, {"00"}, 2 * SR, 1)
            page = path.read_text("utf-8")
            self.assertEqual(list(Path(folder).iterdir()), [path])
        self.assertEqual(page.count("</script>"), 1)
        self.assertNotIn("LANGUAGE", page)
        data = json.loads(re.search(r"^const D = (.*);$", page, re.M)[1])
        self.assertEqual((data["title"], data["parts"][0]["name"], data["bars"]), (name, name, [[0, "1"], [2, "2"]]))
        self.assertEqual([part["sounds"] for part in data["parts"]], [[0, 1], [2]])
        self.assertEqual([sound["notes"] for sound in data["sounds"]], [[[.5, 1, 60, 0, "风"]]] * 2 + [[]])
        self.assertEqual(set(data["words"]["zh"]), set(data["words"]["en"]))
        self.assertEqual(set(data["views"]), {"all", "0"})
        self.assertEqual([list(line["heads"]) for line in data["views"]["all"]], [["0"], []])
        self.assertEqual([[at for at, _ in line["path"]] for line in data["views"]["all"]], [[0, 1, 4], [2, 3]])
        for line in data["views"]["all"]:
            self.assertTrue(base64.b64decode(line["image"]).startswith(b"\x89PNG"))
            self.assertTrue(0 <= line["bands"]["0"][0][0] < line["bands"]["0"][0][1] <= line["bands"]["1"][0][0] < line["bands"]["1"][0][1] <= 1)
            self.assertTrue(0 < line["staff"][0] < line["staff"][1] <= 1)


if __name__ == "__main__":
    unittest.main()
