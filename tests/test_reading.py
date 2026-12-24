"""多音字和繁体字的读音。"""
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

from choir_singer.document import Document
from choir_singer.lyrics import _sentences, to_sounds
from choir_singer.reading import read
from choir_singer.score import Note, load_tree, read_tree

EXAMPLE = Path(__file__).parent.parent / "examples" / "wanfeng-zh.musicxml"

LINES = {
    "轻轻地我走了": "qing qing de wo zou le", "落地": "luo di", "白茫茫大地": "bai mang mang da di", "温柔地弹琴": "wen rou de tan qin",
    "路很长": "lu hen chang", "慢慢长大": "man man zhang da", "长夜漫漫": "chang ye man man", "长满青草": "zhang man qing cao",
    "看着你": "kan zhe ni", "睡不着": "shui bu zhao", "着急": "zhao ji", "看著你": "kan zhe ni", "著名": "zhu ming",
    "花落下": "hua luo xia", "两行泪": "liang hang lei", "同行": "tong xing", "万重山": "wan chong shan", "重量": "zhong liang",
    "还给我": "huan gei wo", "还有你": "hai you ni", "快乐声中": "kuai le sheng zhong", "音樂": "yin yue", "乾坤": "qian kun",
    "乾淨": "gan jing", "彷彿": "fang fu", "彷徨": "pang huang", "綠色": "lv se", "夜太长 在梦里": "ye tai chang zai meng li",
}


class ReadingTest(unittest.TestCase):
    def test_common_words_in_songs(self):
        for text, sounds in LINES.items():
            self.assertEqual(" ".join(read(text)), sounds, text)

    def test_a_rest_ends_the_sentence(self):
        self.assertEqual(_sentences([Note(0, 1, 60, "长"), Note(1, 2, 60, "夜"), Note(3, 4, 60, "，晚"), Note(4, 5, 60)]), "长夜  晚")


    def test_a_reading_of_ones_own(self):
        """歌词写成 地=de：谱子上只有“地”，唱的是 de。"""
        d = Document(load_tree(EXAMPLE))
        name = next(iter(d.notes))
        d.change(d.set_lyric, name, "地＝de")
        note = d.notes[name]
        self.assertEqual((note.findtext("lyric/text"), d.lyric(name)[0]), ("地", "地=de"))
        self.assertEqual(read_tree(ET.fromstring(d.text())).lines[0].notes[0].lyric, "地=de")
        d.change(d.set_lyric, name, "地")
        self.assertEqual((d.lyric(name)[0], note.find("lyric").get("name")), ("地", None))

    def test_the_singer_uses_it(self):
        bank = SimpleNamespace(chinese={"de": ["d", "e"], "di": ["d", "i"], "a": ["a"]}, english={"red": ["r", "eh", "d"], "read": ["r", "iy", "d"]},
                               vowels={"a", "e", "i", "eh", "iy"}, glides=set(), english_symbol=str)
        notes = [Note(0, 1, 60, "地"), Note(1, 2, 60, "地=de"), Note(2, 3, 60, "read"), Note(3, 4, 60, "read=red")]
        self.assertEqual([s.body[0] for s in to_sounds(notes, bank)[0]], ["i", "e", "iy", "eh"])


if __name__ == "__main__":
    unittest.main()
