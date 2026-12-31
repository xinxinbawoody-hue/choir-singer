"""练习视频：谱子跟着歌声走，存成 MP4。

画面一帧一帧自己画，压成视频交给 ffmpeg。它是另外一个软件（GPL），不放在安装包里：电脑上有就用，没有就问过用户再下载。
"""
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
import numpy as np
import soundfile as sf

from . import pack, rehearse
from .download import DownloadError, fetch
from .drawing import paint, texts, width_of
from .engraving import GAP, SCALE
from .i18n import Text, t
from .mixer import SR
from .playhead import place_at, trace
from .popup import Dialog
from .system import app_folder, put
from .theme import CARD, SOFT

SIZE, FPS = (1920, 1080), 30
TITLE, TAIL, SLIDE = 3, 1, .45               # 标题停几秒、唱完以后留几秒、换行滑多久
LINE = 0x3B, 0x52, 0xCC                      # 光标的颜色
SITE = "https://files.pythonhosted.org/packages/"
PACKS = {                                    # imageio-ffmpeg 0.8.2 里现成的 ffmpeg：(地址, 多少 MB, 校验码)
    ("win32", "amd64"): ("d9/07/73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl", 39,
                         "c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7"),
    ("win32", "arm64"): ("7f/d3/577da0f5ad1f7baec1e7c2052bf6a837de4799b634754a36374348da0184/imageio_ffmpeg-0.8.2-py3-none-win_arm64.whl", 38,
                         "bfff5584740caa1e84375f53d3e7dc2dd12051d5c56e3bc3611c76c6e2300c76"),
    ("darwin", "arm64"): ("dc/4d/6dd3d55215c69761ffcdd5042ac761cc8b70f2777f363e0e7850336523d0/imageio_ffmpeg-0.8.2-py3-none-macosx_12_0_arm64.whl", 23,
                          "113f7c0b6ea4bbc67005ddb0d8b63ed27a35b01c13c79ea9c459442f627aa4f3"),
    ("darwin", "x86_64"): ("9a/ba/3fec33193ac1ac28eb1a096d753955fa1db6cb09affc9eb935f3f6abbb2f/imageio_ffmpeg-0.8.2-py3-none-macosx_10_13_x86_64.whl", 27,
                           "f9cbd6416cf0238f0e94167d91b3326b22d4588eeae1fd788c2e7cac9fc0c7c5"),
    ("linux", "x86_64"): ("5d/14/3b70aad546d18016d41ab45f41046ea0ab857a9b353fdf12f3f07a7a6f15/imageio_ffmpeg-0.8.2-py3-none-manylinux_2_28_x86_64.whl", 68,
                          "4749aa8d7c46c0c194373e97d0dba0b8cee66cd1c4fcea84a91ac37d46f79dc1"),
}


# ---------- ffmpeg ----------
def _own():
    return app_folder() / "tools" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")


def tool():
    """ffmpeg 在哪里；没有就是 None。"""
    return str(_own()) if _own().exists() else shutil.which("ffmpeg")


def offered():
    """这台电脑可以下载哪一个：(地址, 多少 MB, 校验码)，没有合适的是 None。"""
    return PACKS.get((sys.platform, platform.machine().lower()))


def install(progress, cancelled):
    """下载 ffmpeg，放在声音旁边。"""
    address, size, wanted = offered()
    folder = _own().parent
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / address.rsplit("/", 1)[1]
    fetch(SITE + address, archive, lambda got, total: progress(got / (total or size * 1e6)), cancelled)
    try:
        if sha256(archive.read_bytes()).hexdigest() != wanted:
            raise DownloadError(Text("下载的文件不完整，请再试一次。"))
        half = _own().with_suffix(".half")
        with zipfile.ZipFile(archive) as z:
            inside = next(n for n in z.namelist() if n.startswith("imageio_ffmpeg/binaries/ffmpeg-"))
            with z.open(inside) as source, open(half, "wb") as target:
                shutil.copyfileobj(source, target)
        os.chmod(half, 0o755)
        put(half, _own())
    finally:
        archive.unlink(missing_ok=True)


# ---------- 画面 ----------
class Film:
    """把所有行接成一长条，镜头跟着唱到的那一行往下走。"""

    def __init__(self, pages, heads, times, end, fonts, marked=(), size=SIZE, silent=()):
        """pages 和 heads 同 drawing.save_pdf，marked 同 pack.marked，silent 同 playhead.trace。"""
        self.pages, self.fonts, self.size, self.end = pages, fonts, size, end
        self.sheets = [page for page, _ in pages]
        self.path = trace(self.sheets, times, silent=silent)
        self.starts = [at for at, *_ in self.path]
        self.marked, g = marked, GAP * SCALE
        self.gap, width, (wide, high) = g, self.sheets[0].width, size
        self.items = {}                      # (页, 行) -> (最上面, 最下面)，单位是纸上的
        for i, page in enumerate(self.sheets):
            for r, system in enumerate(page.systems):
                top, bottom = rehearse.reach(page, r, g)
                self.items[i, r] = min(top, system.top - 6.5 * g), bottom + g            # 上面还有速度和排练号
        self.side = .05 * width              # 纸两边的空白裁掉一些，谱子大一点
        self.scale = min(wide / (width - 2 * self.side), .94 * high / max((b - a for a, b in self.items.values()), default=high))
        self.shift = (wide - width * self.scale) / 2
        self.head, self.lead = self._title(heads), TITLE if heads else 1
        at, self.tops = float(high if heads else 0), {}
        for place, (a, b) in self.items.items():
            self.tops[place] = at
            at += (b - a) * self.scale
        self.cuts = [(-self.lead, 0.0 if heads else self._target(next(iter(self.items), None)))]      # 镜头：(从第几秒起, 停在多高)
        for place, spots in groupby(self.path, key=lambda p: p[1:3]):
            self.cuts.append((max(next(spots)[0], 0), self._target(place)))
        if len(self.cuts) > 1:
            self.cuts[1] = (0, self.cuts[1][1])
        self.room = np.empty((high, wide, 4), np.uint8)
        self.clean = self.drawn = None       # 没画光标的一帧，和它的镜头在多高

    def _title(self, heads):
        """标题和作者放在开头那一屏的正中间。"""
        if not heads:
            return None
        wide, high = self.size
        top, bottom = min(y - size for _, y, size, *_ in heads), max(y + size for _, y, size, *_ in heads)
        middle, spans = self.sheets[0].width / 2, []
        for x, _, size, anchor, words, _, own in heads:
            long = width_of(words, size, own)
            left = x - {"start": 0, "middle": long / 2, "end": long}[anchor]
            spans.append((left - middle, left + long - middle))
        # 纸上写在左右两边的作词、作曲，画面上往中间靠一些，不然离标题太远；再保证最宽的也整个在画面里
        aside = [(a, b) for a, b in spans if b < 0 or a > 0]
        outer, inner = (max(max(-a, b) for a, b in aside), min(min(abs(a), abs(b)) for a, b in aside)) if aside else (0, 0)
        pull = max(min(outer - .3 * 2 * middle, inner - 3 * max(size for _, _, size, *_ in heads[1:] or heads)), 0)
        sides = [pull if b < 0 else -pull if a > 0 else 0 for a, b in spans]
        heads = [(x + d, *rest) for (x, *rest), d in zip(heads, sides)]
        reach = max(1, *(max(-a - d, b + d) for (a, b), d in zip(spans, sides)))
        scale = min(1.35 * wide / self.sheets[0].width, .8 * high / (bottom - top), .45 * wide / reach)
        return texts(heads), (wide - self.sheets[0].width * scale) / 2, (high - (top + bottom) * scale) / 2, scale

    def _target(self, place):
        """唱到这一行时镜头停在多高：从它开始，能放下几行就放几行，摆在正中间。"""
        if place is None:
            return 0.0
        places, high = list(self.items), self.size[1]
        tall = lambda p: (self.items[p][1] - self.items[p][0]) * self.scale
        k, span = places.index(place), 0
        while k < len(places) and (not span or span + tall(places[k]) <= high):
            span += tall(places[k])
            k += 1
        return self.tops[place] - (high - span) / 2

    def camera(self, seconds):
        """第 seconds 秒镜头在多高。换行以前一点点就开始滑，唱到时已经停好了。"""
        now = self.cuts[0][1]
        for at, to in self.cuts[1:]:
            part = (seconds - at + SLIDE) / SLIDE
            if part <= 0:
                break
            part = min(part, 1)
            now += (to - now) * part * part * (3 - 2 * part)
        return now

    def _row_of(self, i, y):
        """第 i 页上 y 这么高的地方，离哪一行谱最近。"""
        return min(range(len(self.sheets[i].systems)), key=lambda r: max(self.sheets[i].systems[r].top - y, y - self.sheets[i].systems[r].bottom, 0))

    def _scene(self, y):
        """镜头在 y 时的谱子，没有光标。"""
        k, (wide, high), rows, under, over = self.scale, self.size, [], [], []
        still = any(y == to for _, to in self.cuts)          # 停着的时候，只露出一点点的那几行不画
        for (i, r), (top, bottom) in self.items.items():
            at = self.tops[i, r] - y         # 这一行最上面在画面里多高
            if at > high or at + (bottom - top) * k < 0 or still and (at < -1 or at + (bottom - top) * k > high + 1):
                continue
            drawing, down = self.pages[i][1][r]
            rows.append((drawing, self.shift, at + (down - top) * k, k))
            for strips, found in zip((under, over), self.marked[i] if self.marked else ((), ())):
                for x0, a, x1, b, color, part in found:
                    if r == self._row_of(i, (a + b) / 2):
                        strips.append((0 if x0 <= 0 else self.shift + x0 * k, at + (max(a, top) - top) * k, wide if x1 >= self.sheets[i].width else self.shift + x1 * k, at + (b - top) * k, color, part))
        head = None
        if self.head and y < high:
            picture, x, down, scale = self.head
            head = picture, x, down - y, scale
        paint(self.size, "#FFFFFF", [(*strip[:4], strip[4], strip[4]) for strip in under], rows, self.fonts, head, self.room, over)

    def frame(self, seconds):
        """第 seconds 秒的画面：(高, 宽, 4) 的数组，每点是红绿蓝和一个不用的。"""
        y = self.camera(seconds)
        if self.drawn != y:
            self._scene(y)
            self.clean, self.drawn = self.room.copy(), y
        else:
            np.copyto(self.room, self.clean)
        place = place_at(self.path, self.starts, self.sheets, self.end, seconds) if 0 <= seconds <= self.end else None
        if place:
            i, r, x = place
            system, (top, _) = self.sheets[i].systems[r], self.items[i, r]
            at = self.tops[i, r] - y
            a, b = (min(max(round(at + (v - top) * self.scale), 0), self.size[1]) for v in (system.top - 1.5 * self.gap, system.bottom + 1.5 * self.gap))
            middle, half = self.shift + (x + .5 * self.gap) * self.scale, self.size[0] / 900
            for column in range(max(int(middle - half) - 1, 0), min(int(middle + half) + 2, self.size[0])):
                cover = min(column + 1, middle + half) - max(column, middle - half)
                if cover > 0:
                    spot = self.room[a:b, column, :3]
                    spot[:] = spot * (1 - min(cover, 1)) + np.array(LINE) * min(cover, 1)
        return self.room


def make(path, film, block, length, progress=lambda fraction: None, cancelled=lambda: False, program=None):
    """存成视频。block(从第几个采样开始, 要几个) 是声音，length 是一共几个采样。"""
    total = round((film.lead + max(film.end, length / SR) + TAIL) * FPS)
    half = path.with_name(f"{path.stem}.part{path.suffix}")          # 写完再改名，中途停下也不会留下坏文件
    quiet = dict(creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS) if sys.platform == "win32" else {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        sound, said = Path(folder) / "sound.wav", Path(folder) / "said.txt"
        with sf.SoundFile(sound, "w", SR, 2) as f:
            f.write(np.zeros((round(film.lead * SR), 2), np.float32))
            for at in range(0, length, SR):
                if cancelled():
                    raise InterruptedError
                f.write(np.clip(block(at)[:length - at], -1, 1))
        order = [program or tool(), "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb0", "-s", "{}x{}".format(*film.size), "-r", str(FPS),
                 "-i", "-", "-i", str(sound), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                 "-movflags", "+faststart", str(half)]
        try:
            with open(said, "wb") as log:
                running = subprocess.Popen(order, stdin=subprocess.PIPE, stdout=log, stderr=log, **quiet)
                try:
                    for k in range(total):
                        if cancelled():
                            raise InterruptedError
                        running.stdin.write(film.frame(k / FPS - film.lead))
                        if k % 15 == 0:
                            progress(k / total)
                    running.stdin.close()
                    failed = running.wait()
                except BrokenPipeError:      # ffmpeg 自己先停了，原因在 said 里
                    failed = running.wait()
                finally:
                    if running.poll() is None:
                        running.kill()
                        running.wait()
            if failed:
                raise OSError(said.read_text("utf-8", "replace").strip()[-300:] or t("ffmpeg 没有存成视频"))
            put(half, path)
        finally:
            half.unlink(missing_ok=True)


# ---------- 窗口 ----------
def ask(app):
    """选视频里听谁的、存到哪里。返回 (文件位置, 哪个声部（pack.voices 里的，None 是完整的合唱）)；取消是 None。"""
    box = Dialog(app)
    box.title(t("练习视频"))
    box.transient(app)
    box.resizable(False, False)
    page, answer, now = ctk.CTkFrame(box, fg_color="transparent"), [], [0]
    found = [None] + [x for x in pack.voices(app) if all(row.track for row in x[2])]
    page.pack(padx=26, pady=22)
    app._label(page, t("谱子跟着歌声走，光标指着唱到的地方，存成 MP4，可以发到群里或者传到网上。"), wraplength=400, justify="left").pack(anchor="w", pady=(0, 12))
    app._menu(page, [t("完整的合唱")] + [t("练唱：{name}（自己的声部突出）", name=x[0]) for x in found[1:]], 0, 400, lambda i: now.__setitem__(0, i)).pack(anchor="w", pady=(0, 10))
    if any(row.voice and not row.recipe for row in app.rows):
        app._label(page, t("还有声部没唱好，视频里那些地方是简单音色。想要真唱，先点“开始演唱”。"), 12, color=SOFT, wraplength=400, justify="left").pack(anchor="w", pady=(0, 8))
    if not tool():
        card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
        card.pack(fill="x", pady=(0, 8))
        app._label(card, t("第一次要下载压缩视频用的 FFmpeg，约 {size} MB。它是免费的开源软件（GPL），从 Python 的官方软件库 pypi.org 下载，只放在本软件的文件夹里。", size=offered()[1]) if offered()
                   else t("这台电脑上没有 FFmpeg，请先自己安装。"), 12, wraplength=370, justify="left").pack(anchor="w", padx=14, pady=10)

    def finish():
        x = found[now[0]]
        path = filedialog.asksaveasfilename(parent=box, title=t("导出视频"), initialdir=str(app.path.parent), defaultextension=".mp4", filetypes=[("MP4", "*.mp4")],
                                            initialfile=app.path.stem + (f"_{x[0]}" if x else "") + ".mp4")
        if path:
            answer.append((Path(path) if path.lower().endswith(".mp4") else Path(path + ".mp4"), x))
            box.destroy()
    keys = ctk.CTkFrame(page, fg_color="transparent")
    keys.pack(fill="x", pady=(6, 0))
    go = app._button(keys, t("导出"), finish, main=True, width=120)
    go.pack(side="right")
    if not tool() and not offered():
        go.configure(state="disabled")
    app._button(keys, t("取消"), box.destroy, width=90).pack(side="right", padx=10)
    box.bind("<Escape>", lambda e: box.destroy())
    box.wait_visibility()
    box.grab_set()
    app.wait_window(box)
    return answer[0] if answer else None
