"""别的软件怎么让这个软件打开谱子：用它启动本软件，后面写上文件的位置。

软件已经开着的话，新启动的这一个把位置交给它就退出，谱子在原来的窗口里多开一个标签。
设置文件夹里的 program.json 写着怎么启动本软件：{"command": [程序, ...]}，后面接上文件的位置就行。
"""
import json
import os
import sys
import time
import uuid
from pathlib import Path

from . import settings
from .backup import _lock

held = None                                  # 开着的窗口占着的锁


def _folder():
    return settings.app_folder() / "open"


def command():
    """怎么启动这个软件。"""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, str(Path(sys.argv[0]).resolve())]


def announce():
    """窗口打开了：以后别的软件要打开谱子，都交给它。"""
    global held
    try:
        _folder().mkdir(parents=True, exist_ok=True)
        (settings.app_folder() / "program.json").write_text(json.dumps(dict(command=command()), ensure_ascii=False), "utf-8")
        held = _lock(_folder() / "window.lock")
        if held:
            take()                           # 上次没来得及收的，太旧了
    except OSError:
        pass                                 # 写不了只是不能互相打开，不影响使用


def hand_over(paths, patience=4):
    """已经开着窗口的话，请它打开这几份谱子。返回它有没有收下。"""
    try:
        _folder().mkdir(parents=True, exist_ok=True)
        free = _lock(_folder() / "window.lock")
        if free:
            free.close()
            return False
        note = _folder() / f"{uuid.uuid4().hex}.json"
        half = note.with_suffix(".part")
        half.write_text(json.dumps([os.path.abspath(p) for p in paths], ensure_ascii=False), "utf-8")
        half.replace(note)
        until = time.monotonic() + patience
        while note.exists():
            if time.monotonic() > until:     # 它没反应：自己打开
                note.unlink(missing_ok=True)
                return False
            time.sleep(.05)
        return True
    except OSError:
        return False


def take():
    """别人请我打开的谱子。"""
    global held
    if not held:
        held = _lock(_folder() / "window.lock")              # 原来那个窗口可能已经关了
        if not held:
            return []
    found = []
    for note in sorted(_folder().glob("*.json")):
        try:
            found += [Path(p) for p in json.loads(note.read_text("utf-8"))]
        except (OSError, ValueError, TypeError):
            pass
        try:
            note.unlink(missing_ok=True)
        except OSError:
            pass
    return found
