"""记住每份谱子的设置：声音、音量、人数、力度……下次打开还在。存在用户自己的电脑上，不改动谱子。"""
import hashlib
import json
import os
import time
from pathlib import Path

from . import settings

KEPT = 200                                   # 最多记多少份谱子


def _folder():
    return settings.app_folder() / "scores"


def _file(path):
    name = os.path.normcase(os.path.abspath(path))
    return _folder() / (hashlib.sha1(name.encode()).hexdigest() + ".json")


def _names(rows):
    """每一行的名字；重名的加上序号，读的时候才对得上。"""
    names = [row.line.name for row in rows]
    return [f"{name}#{names[:i].count(name)}" for i, name in enumerate(names)]


def save(path, rows, **choices):
    parts = {name: dict(voice=row.voice, volume=row.volume, people=row.people, muted=row.muted, solo=row.solo,
                        pedalled=row.line.pedalled, written=row.line.written, loudness=row.line.loudness if row.edited else None)
             for name, row in zip(_names(rows), rows)}
    try:
        _folder().mkdir(parents=True, exist_ok=True)
        half = _file(path).with_suffix(".part")          # 写完再改名，中途关机也不会留下坏文件
        half.write_text(json.dumps(dict(path=os.path.abspath(path), opened=time.time(), parts=parts, **choices),
                                   ensure_ascii=False), "utf-8")
        half.replace(_file(path))
    except OSError:
        pass                                 # 存不了不影响使用


def _read(file):
    try:
        data = json.loads(file.read_text("utf-8"))
        return data if isinstance(data, dict) and isinstance(data.get("parts"), dict) else {}
    except (OSError, ValueError):
        return {}


def restore(path, rows):
    """把上次的设置放回各行。返回 (其他选择, 力度没法恢复的声部)：谱子的强弱记号改过，旧的力度曲线就对不上了。"""
    data, lost = _read(_file(path)), []
    for name, row in zip(_names(rows), rows):
        saved = data.get("parts", {}).get(name)
        if not saved:
            continue
        try:
            voice = saved["voice"]
            if voice.startswith("sf2:") and row.line.piano and Path(voice[4:]).exists() or voice in dict(row.choices()):
                row.voice = voice
            row.volume, row.people = float(saved["volume"]), int(saved["people"])
            row.muted, row.solo = bool(saved["muted"]), bool(saved["solo"])
            if row.line.pedal:
                row.line.pedalled = bool(saved["pedalled"])
            if saved["loudness"]:
                if _same_curve(saved["written"], row.line.written):
                    row.line.loudness = [(float(at), float(level)) for at, level in saved["loudness"]]
                else:
                    lost.append(row.line.name)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue                         # 这一行存坏了就用默认的
    return data, lost


def _same_curve(a, b):
    return len(a) == len(b) and all(abs(x - y) < .01 for p, q in zip(a, b) for x, y in zip(p, q))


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
