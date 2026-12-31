"""练习网页：谱子和每个声部的声音装在一个 HTML 文件里，发给团员，用浏览器打开就能练，不用装软件，也不用上网。

这里只准备材料，网页本身在 data/practice.html。
"""
import base64
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import customtkinter as ctk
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
from .popup import Dialog
from .system import put
from .theme import SOFT

RATE = 32000                                 # 网页里声音的采样率。手机内存小，这样已经听不太出差别
SHEET, OWN = (150, 297), (120, 297)           # 排给网页看的纸有多大（毫米）：总谱的，只有一个声部的。窄一点，手机上看得清
WIDE, WIDE_OWN = (270, 297), (230, 297)       # 横版的：一行更宽，小节更多
DOTS, WIDE_DOTS = 1500, 2400                 # 每行谱的图片有多宽


def parts(app):
    """谱子里的每个声部：[(名字, 第几个声部, 是不是钢琴之类的, [(这条线的名字, 音轨)])]。一个声部分成几条线的，每条线单独有声音，团员可以只选自己的。静音的也放进去。"""
    found = {}
    for row in app.rows:
        if row.track:
            found.setdefault((app._part_of(row), row.line.named), []).append(row)
    return [(named or app.document.title(p), p, rows[0].line.piano, [(row.line.name, row.track) for row in rows])
            for (p, named), rows in sorted(found.items(), key=lambda x: x[0][0])]


def lines(pages, table, times, fonts, refs, silent=(), dots=DOTS):
    """每一行谱：图片、光标走的路 [(秒, 横着在哪里)]、每个声部占哪些高度、每个音在哪里。位置都是图片的几分之几。

    table 是每行谱表属于第几个声部，times 是 {音: [什么时候响]}，refs 是 {音: 号码}，网页里用号码。"""
    made, path, g = [], trace([page for page, _ in pages], times, silent=silent), GAP * SCALE
    for i, (page, rows) in enumerate(pages):
        k = dots / page.width
        for r, (system, (drawing, down)) in enumerate(zip(page.systems, rows)):
            top, bottom = rehearse.reach(page, r, g)
            top, bottom = min(top, system.top - 6.5 * g, *(m[4] - .8 * g for m in page.marks if m[1] == r)), bottom + g         # 上面还有速度和排练号
            high = bottom - top
            picture = np.asarray(paint((dots, max(round(high * k), 1)), "#FFFFFF", [], [(drawing, 0, (down - top) * k, k)], fonts))[..., :3].copy()
            file, share = io.BytesIO(), lambda y: round(float((y - top) / high), 4)
            Image.fromarray(picture).convert("L").quantize(16).save(file, "PNG", optimize=True)
            above, begin = rehearse.crown(page, r, g)
            made.append(dict(
                crown=[[round(float(v / page.width), 4) if k % 2 == 0 else max(share(v), 0) for k, v in enumerate(box)] for box in above], begin=share(begin),
                image=base64.b64encode(file.getvalue()).decode(), size=[dots, picture.shape[0]],
                path=[[round(float(at), 3), round(float((x + .5 * g) / page.width), 4)] for at, a, b, x in path if (a, b) == (i, r)],
                right=round(float(system.right / page.width), 4), staff=[share(system.top - 1.5 * g), share(system.bottom + 1.5 * g)],
                heads={refs[name]: [round(float((x + .62 * g) / page.width), 4), share(y)] for name, (x, y, row) in page.spots.items() if row == r and name in refs},
                bands={p: [[share(a), share(b)] for a, b in rehearse.bands(page, r, table, {p}, g)] for p in dict.fromkeys(table)}))
    return made


def sound(track, length, master, cancelled=lambda: False):
    """一条旋律线的声音，存成单声道的 MP3：(MP3, 左右各多响)。"""
    file, power, tail = io.BytesIO(), np.zeros(2), np.zeros(0, np.float32)
    whole = []
    for at in range(0, length, SR):
        if cancelled():
            raise InterruptedError
        part = np.zeros((min(SR, length - at), 2), np.float32)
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


WORDS = dict(
    choose="我唱", all="听合唱", mine="突出我的", only="只听我的", without="不放我的", play="播放", pause="暂停", speed="速度", loop="循环", bar="第 {a} 到 {b} 小节", crop="只看我的谱子",
    pitch="给我起音", volumes="各声部音量", quiet="全部静音", restore="全部恢复", mute="静音", solo="只听这个", letters="M 是静音，S 是只听这个", auto="自动", wide="横版", tall="竖版", loading="正在准备声音……", failed="声音打不开。请换一个浏览器试试，最好是 Chrome、Edge 或 Safari。",
    hint="点谱子上的任何地方，就从那里开始唱。", keys="空格键是播放和暂停。", silent="iPhone 没有声音的话，看看侧面的静音开关。", divided="分声部的地方我唱", both="都要",
    sing="听我唱得准不准", offer="戴上耳机跟着唱，每个音准不准马上看得见，唱完有分数。", whose="你唱哪个声部？", trying="试一试", leave="关闭",
    start="开始跟唱", stop="停下来看分数", again="从头开始", guide="我的声部也小声放出来", listening="正在听……唱高或唱低一个八度都可以。",
    earphones="请戴耳机，不然麦克风会把伴奏也听进去。声音只用来听音高，不会录下来，也不会上传。", asking="请允许使用麦克风。",
    denied="浏览器没有让这个网页用麦克风。请在地址栏左边的图标里把麦克风改成“允许”，再点一次“开始跟唱”。",
    inside="这是在别的软件里预览，用不了麦克风。请先把这个文件下载下来，再用浏览器打开：安卓用 Chrome，电脑用 Chrome 或 Edge。",
    dismissed="刚才没有点“允许”。再点一次“开始跟唱”，浏览器问的时候点“允许”。", unplugged="没有找到麦克风。插好耳机或麦克风，再点一次“开始跟唱”。", busy="麦克风打不开，可能别的软件正在用它。关掉通话、录音这些软件，再点一次“开始跟唱”。",
    android="这个浏览器没有让网页用麦克风。请换成 Chrome：在手机的“文件”里长按这个网页，选“打开方式”，再选 Chrome。", chrome="Chrome 没有拿到麦克风。看看这两个地方是不是允许，再重新打开这个网页：Chrome 的 ⋮ → 设置 → 网站设置 → 麦克风，手机的 设置 → 应用 → Chrome → 权限 → 麦克风。", nomic="这个浏览器不让网页用麦克风，所以打不了分，别的都能用。请在电脑上用 Chrome 或 Edge 打开这个文件。",
    nothing="还没有听到你唱的音。跟着放出来的声音唱久一点再停。", points="分", right="准", high="偏高", low="偏低", wrong="唱成了别的音", missed="没唱到",
    sharp="整体偏高 {cents} 音分（100 音分是一个半音）", flat="整体偏低 {cents} 音分（100 音分是一个半音）", practise="先练这几个地方（点一下就翻过去）：", place="第 {number} 小节：{what}")


def words():
    """网页上的字，中文和英文的都放进去，团员自己换。"""
    return dict(zh=WORDS, en={key: i18n.ENGLISH[said] for key, said in WORDS.items()})


def write(path, title, views, table, score, fonts, found, also, mixed, length, master, progress=lambda fraction: None, cancelled=lambda: False, first="", silent=(), wide=None):
    """存成网页。found 是 parts 给的。also 是 {第几个声部: 它的音写在哪几个声部}，mixed 是几个声部合写的那几行上的音。views 是排好的谱子：{"all": 总谱, 第几个声部: 只有这个声部的}。first 是打开时先选好哪个声部，silent 是哪些音是整小节的休止。wide 和 views 一样，是横版的。"""
    stems, listed = [(name, bool(piano), track) for _, _, piano, rows in found for name, track in rows], []
    refs, sounds = {}, []
    with ThreadPoolExecutor(max(min((os.cpu_count() or 2) // 2, 4), 1)) as hands:           # 几条线一起压缩，快很多
        waiting = [hands.submit(sound, track, length, master, cancelled) for *_, track in stems]
        made = []
        for k, one in enumerate(waiting):
            progress(k / (len(stems) + 1))
            made.append(one.result())
    for (name, piano, track), (data, sides) in zip(stems, made):
        notes = [] if piano else [[round(float(n.start), 3), round(float(n.end), 3), n.midi, refs.setdefault(n.ref, len(refs)), n.lyric or ""] for n in track.line.notes if not n.spoken]
        sounds.append(dict(name=name, piano=piano, sides=sides, notes=notes, mixed=[] if piano else sorted({refs[n.ref] for n in track.line.notes if n.ref in mixed and n.ref in refs}), sound=base64.b64encode(data).decode()))
    at = 0
    for name, p, piano, rows in found:
        listed.append(dict(name=name, part=p, bands=sorted(also.get(p, {p})), piano=bool(piano), sounds=list(range(at, at + len(rows)))))
        at += len(rows)
    progress(len(stems) / (len(stems) + 1))
    drawn = {}, {}
    for kept, given, dots in (drawn[0], views, DOTS), (drawn[1], wide or views, WIDE_DOTS):
        for name, pages in given.items():
            if cancelled():
                raise InterruptedError
            kept[name] = lines(pages, table if name == "all" else [], score.times, fonts, refs, silent, dots)
    data = dict(title=title, language=i18n.current, first=first, rate=RATE, end=round(float(score.end), 3), parts=listed, sounds=sounds, views=drawn[0], wide=drawn[1], words=words(),
                bars=[[round(float(at), 3), str(number)] for at, number in score.bars])
    page = (Path(__file__).parent / "data" / "practice.html").read_text("utf-8")
    escaped = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    half = path.with_name(f"{path.stem}.part{path.suffix}")                  # 写完再改名，中途停下也不会留下坏文件
    try:
        half.write_text(page.replace("LANGUAGE", "zh-CN" if i18n.current == "zh" else "en").replace("/*DATA*/null", escaped), "utf-8")
        put(half, path)
    finally:
        half.unlink(missing_ok=True)


def ask(app, found):
    """导出以前问一下：打开网页时先选好哪个声部。返回 write 要的 first；取消是 None。"""
    box = Dialog(app)
    box.title(t("练习网页"))
    box.transient(app)
    box.resizable(False, False)
    page, answer, now = ctk.CTkFrame(box, fg_color="transparent"), [], [0]
    page.pack(padx=26, pady=22)
    picks = [(t("让团员自己选（发给所有人）"), "")]
    for name, _, piano, rows in found:
        if not piano:
            picks.append((name, name))
            if len(rows) > 1:
                picks += [(f"    {words}", f"{name}\n{k}") for k, (words, _) in enumerate(rows)]
    app._label(page, t("存成一个网页文件，所有声部都在里面。团员用浏览器打开，选自己的声部，跟着唱，还能知道唱得准不准。"), wraplength=400, justify="left").pack(anchor="w", pady=(0, 12))
    app._label(page, t("打开的时候先选好"), 13, True).pack(anchor="w", pady=(0, 6))
    app._menu(page, [words for words, _ in picks], 0, 400, lambda i: now.__setitem__(0, i)).pack(anchor="w", pady=(0, 10))
    if any(row.voice and not row.recipe for row in app.rows):
        app._label(page, t("还有声部没唱好，网页里那些地方是简单音色。想要真唱，先点“开始演唱”。"), 12, color=SOFT, wraplength=400, justify="left").pack(anchor="w", pady=(0, 8))
    keys = ctk.CTkFrame(page, fg_color="transparent")
    keys.pack(fill="x", pady=(6, 0))
    app._button(keys, t("选文件夹并导出"), lambda: (answer.append(picks[now[0]][1]), box.destroy()), main=True, width=150).pack(side="right")
    app._button(keys, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    box.bind("<Escape>", lambda e: box.destroy())
    box.ask()
    return answer[0] if answer else None
