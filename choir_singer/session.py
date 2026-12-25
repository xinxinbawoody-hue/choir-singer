"""记住每份谱子的设置：声音、音量、人数、力度……下次打开还在。存在用户自己的电脑上，不改动谱子。"""
import hashlib
import json
import os
import sys
import time
import zipfile
import zlib
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

from . import i18n, settings, teams
from .feel import Style
from .system import put

KEPT = 200                                   # 最多记多少份谱子


def _folder():
    return settings.app_folder() / "scores"


def _file(path):
    name = os.path.normcase(os.path.abspath(path))
    return _folder() / (hashlib.sha1(name.encode()).hexdigest() + ".json")


def names(rows):
    """每一行的名字；重名的加上序号，读的时候才对得上。"""
    words = [" ".join([row.line.whole, *row.line.key.split(" ")[1:]]) for row in rows]
    return [f"{name}#{words[:i].count(name)}" for i, name in enumerate(words)]


def pack(rows, **choices):
    """所有设置，写成能存进 JSON 的样子。"""
    parts = {name: dict(voice=row.voice, volume=row.volume, people=row.people, team=row.team, section=row.section, muted=row.muted, solo=row.solo,
                        pedalled=row.line.pedalled, lively=row.line.lively, style=asdict(row.line.style), reverb=row.reverb, guessed=row.line.guessed, over=row.line.over, written=row.line.written, loudness=row.line.loudness if row.edited else None)
             for name, row in zip(names(rows), rows)}
    return dict(parts=parts, **choices)


def save(path, rows, **choices):
    try:
        _folder().mkdir(parents=True, exist_ok=True)
        half = _file(path).with_suffix(".part")          # 写完再改名，中途关机也不会留下坏文件
        half.write_text(json.dumps(dict(path=os.path.abspath(path), opened=time.time(), **pack(rows, **choices)), ensure_ascii=False), "utf-8")
        half.replace(_file(path))
    except OSError:
        pass                                 # 存不了不影响使用


def _read(file):
    try:
        data = json.loads(file.read_text("utf-8"))
        return data if isinstance(data, dict) and isinstance(data.get("parts"), dict) else {}
    except (OSError, ValueError):
        return {}


def restore(path, rows, score, given=None):
    """把上次的设置放回各行；given 是工程文件里存着的设置，有就用它。返回 (其他选择, 力度没法恢复的声部)：谱子的强弱记号改过，旧的力度曲线就对不上了。"""
    data, lost = given or _read(_file(path)), []
    _people(rows, data.get("parts", {}), score)
    for name, row in zip(names(rows), rows):
        saved = data.get("parts", {}).get(name)
        if not saved:
            continue
        try:
            voice = saved["voice"]
            if voice.startswith("sf2:") and row.line.piano and Path(voice[4:]).exists() or voice in dict(row.choices()):
                row.voice = voice
            row.volume = float(saved["volume"])
            row.muted, row.solo = bool(saved["muted"]), bool(saved["solo"])
            row.line.lively = row.line.piano and bool(saved.get("lively"))
            if row.line.piano:
                row.line.style = Style(**{k: float(v) for k, v in saved.get("style", {}).items() if k in Style.__dataclass_fields__})
                row.reverb = float(saved.get("reverb", 1))
            if row.line.pedal and saved.get("guessed", row.line.guessed) == row.line.guessed:         # 刚写上踏板线，就按写的来
                row.line.pedalled = bool(saved["pedalled"])
                row.line.use_auto(bool(saved.get("over")))
            if saved["loudness"]:
                if same_curve(saved["written"], row.line.written):
                    row.line.loudness = [(float(at), float(level)) for at, level in saved["loudness"]]
                else:
                    lost.append(row.line.name)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue                         # 这一行存坏了就用默认的
    return data, lost


def _people(rows, parts, score):
    """人数和哪些行是同一批。以前的版本没有分批，人数是每一行各记各的；后来只有大声部。没改过就用现在的办法分，改过的照旧。"""
    old, now, wide = {}, {}, {}
    for name, row in zip(names(rows), rows):
        saved = parts.get(name)
        try:
            if saved and not row.line.piano:
                now[id(row)] = max(1, int(saved["people"]))
                if isinstance(saved.get("team"), str) and isinstance(saved.get("section"), str):
                    row.team, row.section, row.people = saved["team"], saved["section"], now[id(row)]
                elif isinstance(saved.get("team"), str):
                    wide[id(row)] = saved["team"]
                else:
                    old.setdefault(teams.own(row.line), []).append(row)
        except (KeyError, TypeError, ValueError):
            continue
    if wide:
        whole = teams.people([SimpleNamespace(line=row.line, team=row.section, section=row.section) for row in rows], score)
        if any(wide.get(id(row), row.section) != row.section or now[id(row)] != whole.get(row.section) for row in rows if id(row) in wide):
            for row in rows:
                if id(row) in wide:
                    row.team = row.section = wide[id(row)]
                    row.people = now[id(row)]
    if any(now[id(row)] != max(1, round(teams.PEOPLE / len(mine))) for mine in old.values() for row in mine):
        for mine in old.values():
            for row in mine:                 # 同一行谱上的几条线合成一批，总人数不变
                row.team, row.section, row.people = teams.own(row.line), teams.own(row.line), sum(now[id(other)] for other in mine)


def same_curve(a, b):
    return len(a) == len(b) and all(abs(x - y) < .01 for p, q in zip(a, b) for x, y in zip(p, q))


def example():
    """跟着软件一起来的示例，和界面用同一种语言。找不到是 None。"""
    name, here = "wanfeng-zh.musicxml" if i18n.current == "zh" else "evening-wind.musicxml", Path(__file__).resolve().parent
    return next((folder / "examples" / name for folder in (here.parent, here.parent.parent, Path(sys.executable).parent)
                 if (folder / "examples" / name).exists()), None)


def recent(count=4):
    """最近打开过、现在还在的谱子，新的在前。顺便删掉太旧的记录。"""
    try:
        files = sorted(_folder().glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        for file in files[KEPT:]:
            file.unlink()
    except OSError:
        return []
    found = []
    for file in files[:KEPT]:
        path = _read(file).get("path")
        if path and Path(path).exists():
            found.append(Path(path))
            if len(found) == count:
                break
    return found


# ---------- 工程文件 ----------
def save_project(path, score, rows, **choices):
    """把谱子（MusicXML 文字）和所有设置存成一个文件。"""
    write_project(path, score, pack(rows, **choices))


def write_project(path, score, given):
    """工程文件其实是一个 zip。"""
    half = path.with_name(path.name + ".part")           # 写完再改名，存到一半出错也不会弄坏上次存好的
    try:
        with zipfile.ZipFile(half, "w", zipfile.ZIP_DEFLATED) as file:
            file.writestr("score.musicxml", score)
            file.writestr("settings.json", json.dumps(dict(version=1, **given), ensure_ascii=False))
        put(half, path)
    finally:
        half.unlink(missing_ok=True)


def open_project(path):
    """返回 (谱子的文字, 设置)。文件坏了会报 ValueError。"""
    try:
        with zipfile.ZipFile(path) as file:
            settings_ = json.loads(file.read("settings.json"))
            if not isinstance(settings_, dict) or not isinstance(settings_.get("parts"), dict):
                raise ValueError(path)
            return file.read("score.musicxml"), settings_
    except (zipfile.BadZipFile, zlib.error, EOFError, KeyError, UnicodeDecodeError) as e:
        raise ValueError(path) from e
