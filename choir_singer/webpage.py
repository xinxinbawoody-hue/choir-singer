"""练习网页：谱子和每个声部的声音装在一个 HTML 文件里，发给团员，用浏览器打开就能练，不用装软件，也不用上网。

这里只准备材料，网页本身在 data/practice.html。
"""
import base64
import io
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image
from scipy.signal import resample_poly

from . import i18n, rehearse
from .drawing import paint
from .engraving import GAP, SCALE
from .i18n import t
from .mixer import SR
from .playhead import trace
from .system import put

RATE = 32000                                 # 网页里声音的采样率。手机内存小，这样已经听不太出差别
SHEET = 150, 297                             # 排给网页看的纸有多大（毫米）。窄一点，手机上看得清
DOTS = 1500                                  # 每行谱的图片有多宽


def parts(app):
    """谱子里的每个声部：[(名字, 第几个声部, 是不是钢琴之类的, 这个声部的几条音轨)]。静音的也放进去，团员可以自己选。"""
    found = {}
    for row in app.rows:
        if row.track:
            found.setdefault(app._part_of(row), []).append(row)
    return [(app.document.title(p), p, rows[0].line.piano, [row.track for row in rows]) for p, rows in sorted(found.items())]


def lines(pages, table, times, fonts):
    """每一行谱：图片、光标走的路 [(秒, 横着在哪里)]、每个声部占哪些高度。位置都是图片的几分之几。

    table 是每行谱表属于第几个声部，times 是 {音: [什么时候响]}。"""
    made, path, g = [], trace([page for page, _ in pages], times), GAP * SCALE
    for i, (page, rows) in enumerate(pages):
        k = DOTS / page.width
        for r, (system, (drawing, down)) in enumerate(zip(page.systems, rows)):
            top, bottom = rehearse.reach(page, r, g)
            top, bottom = min(top, system.top - 6.5 * g), bottom + g         # 上面还有速度和排练号
            high = bottom - top
            picture = np.asarray(paint((DOTS, max(round(high * k), 1)), "#FFFFFF", [], [(drawing, 0, (down - top) * k, k)], fonts))[..., :3].copy()
            file, share = io.BytesIO(), lambda y: round(float((y - top) / high), 4)
            Image.fromarray(picture).convert("L").quantize(16).save(file, "PNG", optimize=True)
            made.append(dict(
                image=base64.b64encode(file.getvalue()).decode(), size=[DOTS, picture.shape[0]],
                path=[[round(float(at), 3), round(float((x + .5 * g) / page.width), 4)] for at, a, b, x in path if (a, b) == (i, r)],
                right=round(float(system.right / page.width), 4), staff=[share(system.top - 1.5 * g), share(system.bottom + 1.5 * g)],
                bands={p: [[share(a), share(b)] for a, b in rehearse.bands(page, r, table, {p}, g)] for p in dict.fromkeys(table)}))
    return made


def sound(tracks, length, master, cancelled=lambda: False):
    """一个声部的声音，存成单声道的 MP3：(MP3, 左右各多响)。"""
    file, power, tail = io.BytesIO(), np.zeros(2), np.zeros(0, np.float32)
    whole = []
    for at in range(0, length, SR):
        if cancelled():
            raise InterruptedError
        part = np.zeros((min(SR, length - at), 2), np.float32)
        for track in tracks:
            own = track.block(at, len(part))
            part[:len(own)] += own
        power += (part.astype(float) ** 2).sum(0)
        whole.append(part.mean(1) * master)
    wave = resample_poly(np.concatenate(whole or [tail]), RATE // 100, SR // 100).astype(np.float32)
    peak = float(np.abs(wave).max(initial=0))
    wave = wave * (.9 / peak) if peak > 1e-4 else wave                       # 轻的声部也用足 MP3 的精度，音量写在旁边
    with sf.SoundFile(file, "w", RATE, 1, format="MP3", bitrate_mode="VARIABLE", compression_level=.5) as f:
        f.write(wave)
    sides = np.sqrt(power / max(power.mean(), 1e-9)) if power.any() else np.ones(2)
    return file.getvalue(), [round(float(side) * (peak / .9 if peak > 1e-4 else 1), 4) for side in sides]


def words():
    """网页上的字。"""
    return dict(
        choose=t("我唱"), all=t("听合唱"), mine=t("突出我的"), only=t("只听我的"), without=t("不放我的"), play=t("播放"), pause=t("暂停"), speed=t("速度"),
        loop=t("循环"), bar=t("第 {a} 到 {b} 小节", a="{a}", b="{b}"), crop=t("只看我的谱子"), pitch=t("给我起音"), volumes=t("音量"), loading=t("正在准备声音……"),
        failed=t("声音打不开。请换一个浏览器试试，最好是 Chrome、Edge 或 Safari。"), hint=t("点谱子上的任何地方，就从那里开始唱。空格键是播放和暂停。"),
        silent=t("iPhone 没有声音的话，看看侧面的静音开关。"))


def write(path, title, pages, table, score, fonts, found, length, master, progress=lambda fraction: None, cancelled=lambda: False):
    """存成网页。found 是 parts 给的。"""
    made = []
    for k, (name, p, piano, tracks) in enumerate(found):
        progress(k / (len(found) + 1))
        data, sides = sound(tracks, length, master, cancelled)
        made.append(dict(name=name, part=p, piano=bool(piano), sides=sides, notes=[[[round(float(n.start), 2), n.midi] for n in track.line.notes if not n.spoken] for track in tracks],
                         sound=base64.b64encode(data).decode()))
    progress(len(found) / (len(found) + 1))
    data = dict(title=title, rate=RATE, end=round(float(score.end), 3), parts=made, lines=lines(pages, table, score.times, fonts), words=words(),
                bars=[[round(float(at), 3), str(number)] for at, number in score.bars])
    page = (Path(__file__).parent / "data" / "practice.html").read_text("utf-8")
    escaped = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    half = path.with_name(f"{path.stem}.part{path.suffix}")                  # 写完再改名，中途停下也不会留下坏文件
    try:
        half.write_text(page.replace("LANGUAGE", "zh-CN" if i18n.current == "zh" else "en").replace("/*DATA*/null", escaped), "utf-8")
        put(half, path)
    finally:
        half.unlink(missing_ok=True)
