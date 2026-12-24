"""多音字和繁体字的读音。"""
import unittest

from choir_singer.reading import read
from choir_singer.lyrics import _sentences
from choir_singer.score import Note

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


if __name__ == "__main__":
    unittest.main()
