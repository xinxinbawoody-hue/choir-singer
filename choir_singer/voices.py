"""可用的声库：从哪里下载、怎么读它们的文件。声库不属于本项目，由用户从作者那里下载。"""
import io
import json
import os
import re
import shutil
import tarfile
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

from .download import DownloadError, fetch
from .i18n import Text, t
from .system import app_folder
from .turns import keeping


@dataclass(frozen=True)
class VoiceInfo:
    id: str
    name: str
    size_mb: int
    urls: dict          # 子文件夹 -> 下载地址
    terms: str
    terms_url: str
    sings: bool = True


VOICES = {v.id: v for v in (
    VoiceInfo("qixuan", "绮萱（女声）", 475, {
        "bank": "https://github.com/yqzhishen/qixuan-diffsinger/releases/download/v2.7.0/Qixuan_v2.7.0_DiffSinger_OpenUtau.zip",
        "vocoder": "https://github.com/openvpi/vocoders/releases/download/pc-nsf-hifigan-44.1k-hop512-128bin-2025.02/pc_nsf_hifigan_44.1k_hop512_128bin_2025.02.oudep",
    }, "公开发布作品时，要注明由 AI 合成，并写出“绮萱”和“DiffSinger”。声码器（OpenVPI）仅限非商业用途。",
        "https://github.com/yqzhishen/qixuan-diffsinger/blob/main/terms_of_use/Terms_of_Use.zh-CN.md"),
    VoiceInfo("chiaki", "CHiAKi（女声）", 451, {
        "bank": "https://huggingface.co/chiakic/chiaki-diffsinger/resolve/v1.8.2/Chiaki.zip",
    }, "可以免费使用，也可以商用。公开发布作品时，请注明“Vocal: CHiAKi (DiffSinger)”。",
        "https://chiaki.ch/en/character/chiaki"),
    VoiceInfo("tiger", "TIGER（男声）", 530, {
        "bank": "https://github.com/spicytigermeat/tiger_diffsinger/releases/download/v106/TIGER_DS_v106_PACK.zip",
    }, "仅限非商业用途，请注明声库“TIGER”（作者 tigermeat）。商用需要向作者购买授权。",
        "https://github.com/spicytigermeat/tiger_diffsinger/blob/main/LICENSE.md"),
    VoiceInfo("piano", "钢琴（自动下载）", 37, {
        "bank": "https://freepats.zenvoid.org/Piano/YDP-GrandPiano/YDP-GrandPiano-SF2-20160804.tar.bz2",
    }, "雅马哈三角钢琴采样（FreePats / Zenph Studios），CC BY 3.0：可以自由使用，公开发布时注明来源。",
        "https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html", sings=False),
)}


def voices_folder():
    return Path(os.environ.get("CHOIR_SINGER_VOICES") or app_folder() / "voices")


def is_installed(voice_id):
    return (voices_folder() / voice_id / "ready").exists()


def install(voice_id, progress=lambda fraction: None, cancelled=lambda: False):
    """下载并解压。中途断了或者取消了，下好的部分留着，再来一次就接着下。"""
    info, folder = VOICES[voice_id], voices_folder() / voice_id
    folder.mkdir(parents=True, exist_ok=True)
    had = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())    # 上次下好的，不用再占一次
    need, free = info.size_mb * 3e6 - had, shutil.disk_usage(folder).free    # 压缩包和解压出来的要同时放得下
    if free < need:
        raise DownloadError(Text("硬盘空间不够：装“{name}”要空出 {need} GB，现在只剩 {free} GB。", name=t(info.name),
                                 need=f"{need / 1e9:.1f}", free=f"{free / 1e9:.1f}"))
    whole, before = info.size_mb * 1_000_000, 0
    for sub, url in info.urls.items():
        archive, done = folder / f"{sub}.download", folder / f"{sub}.done"
        if not done.exists():
            if not archive.exists():
                fetch(url, archive, lambda got, total: progress(min(.95, (before + got) / whole * .95)), cancelled)
            shutil.rmtree(folder / sub, ignore_errors=True)
            try:
                _unzip(archive, folder / sub)
            except (zipfile.BadZipFile, tarfile.TarError, zlib.error, EOFError) as e:
                archive.unlink()
                raise DownloadError(Text("下载的文件坏了，已经删掉。请再点一次“开始演唱”重新下载。")) from e
            done.write_text(str(archive.stat().st_size))
            archive.unlink()
        before += int(done.read_text() or 0)
    (folder / "ready").write_text("ok")
    progress(1.0)


def _unzip(archive, folder):
    if tarfile.is_tarfile(archive):
        with tarfile.open(archive) as z:
            z.extractall(folder, filter="data")
        return
    with zipfile.ZipFile(archive) as z:
        z.extractall(folder)
    for inner in list(folder.rglob("*.zip")):      # TIGER 的声库是压缩包里的压缩包
        with zipfile.ZipFile(inner) as z:
            z.extractall(folder / "inner")
        inner.unlink()


@keeping()
def completed(chinese):
    """TIGER 的字典漏了几个音节，“从”“安”“寻”都读不了：声母和韵母从别的音节里各取一半，拼出来。"""
    for syllable, first, second in ("an", "", "han"), ("cong", "cang", "zong"), ("cou", "cang", "zou"), ("cu", "cang", "zu"), ("xun", "xuan", "jun"), ("zan", "zang", "can"):
        if syllable not in chinese and second in chinese and (not first or first in chinese):
            chinese[syllable] = chinese.get(first, [])[:1] + chinese[second][1:]
    return chinese


def parse_dictionary(text):
    """读声库的发音字典（dsdict）。文件很大，通用 YAML 解析很慢，所以按固定格式读。

    返回 (字典, {音素: 类型})。
    """
    table, types, name, current = {}, {}, None, None
    clean = lambda s: s.strip().strip("'\"")
    for line in io.StringIO(text):           # 不用 splitlines：几 MB 的文字一次分开，界面会停一下
        line = line.rstrip("\n")
        if m := re.match(r"- \{grapheme: (.+),\s+phonemes: \[(.*)\]\}", line):
            table[clean(m[1])] = [clean(p) for p in m[2].split(",")]
        elif m := re.match(r"- \{symbol: (.+), type: (\w+)\}", line):
            types[clean(m[1])] = m[2]
        elif line.startswith("- grapheme:"):
            current = table[clean(line[11:])] = []
        elif line.startswith("- symbol:"):
            name = clean(line[9:])
        elif line.startswith("  type:"):
            types[name] = clean(line[7:])
        elif line.startswith("  - ") and current is not None:
            current.append(clean(line[4:]))
    return table, types


def read_phonemes(path):
    """音素表：json 是 {音素: 编号}，txt 是一行一个、行号就是编号。"""
    if path.suffix == ".json":
        return json.loads(path.read_text("utf-8"))
    return {p.strip(): i for i, p in enumerate(path.read_text("utf-8").splitlines())}
