"""做“合唱练习”的固定网页：团员打开它，再选手机里的练习文件，就能用麦克风。

安卓的 Chrome 不给直接打开的本地文件用麦克风，https 的网页才可以。网页只有程序，没有谱子；选的文件不上传。
用法：python packaging/make_opener.py 放在哪个文件夹
"""
import json
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from choir_singer import webpage  # noqa: E402


def script(value):
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def make(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    page = (HERE.parent / "choir_singer" / "data" / "practice.html").read_text("utf-8")
    opener = (HERE / "opener" / "index.html").read_text("utf-8")
    assert opener.count("/*PAGE*/null") == opener.count("/*WORDS*/null") == 1 and page.count("/*DATA*/null") == 1
    (folder / "index.html").write_text(opener.replace("/*WORDS*/null", script(webpage.words())).replace("/*PAGE*/null", script(page)), "utf-8")
    (folder / "sw.js").write_text((HERE / "opener" / "sw.js").read_text("utf-8"), "utf-8")
    icon = Image.open(HERE.parent / "choir_singer" / "data" / "icon.ico")
    icon.size = max(icon.info["sizes"])
    icon.convert("RGBA").resize((192, 192), Image.LANCZOS).save(folder / "icon.png")
    (folder / ".nojekyll").touch()


if __name__ == "__main__":
    make(sys.argv[1])
