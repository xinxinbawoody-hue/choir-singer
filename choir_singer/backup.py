"""自动备份：每隔一会儿把还没保存的谱子存一份。软件意外关掉，下次打开就能找回来。

每个开着的软件占着一个锁文件；软件没了，系统会自动放开锁，由此知道哪些备份是没人要的。
"""
import os
import threading
import time
import uuid
from pathlib import Path

from . import session, settings

DAYS = 14                                    # 太旧的备份就不留了


def _folder():
    return settings.app_folder() / "backup"


def _lock(file):
    """占住一个锁文件，占不到就返回 None。"""
    try:
        opened = open(file, "a+b")
    except OSError:
        return None
    try:
        if os.name == "nt":
            import msvcrt
            opened.seek(0)
            msvcrt.locking(opened.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(opened, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return opened
    except OSError:
        opened.close()
        return None


class Backup:
    def __init__(self):
        self.file, self.held, self.over = _folder() / f"{uuid.uuid4().hex}.choir", None, False
        self.busy = threading.Lock()         # 后台正写着的时候，前台可能刚好说不要了

    def write(self, original, score, pack):
        """original 是谱子原来的位置；score 是谱子的文字；pack 是所有设置。存不了不影响使用。返回有没有存好。"""
        with self.busy:
            if self.over:
                return False
            try:
                _folder().mkdir(parents=True, exist_ok=True)
                self.held = self.held or _lock(self.file.with_suffix(".lock"))
                session.write_project(self.file, score, pack | dict(original=str(original), backed=time.time()))
            except OSError:
                return False
            return True

    def drop(self):
        """已经保存了，或者用户说不要了。以后不能再用。"""
        with self.busy:
            self.over = True
            if self.held:
                self.held.close()
                self.held = None
            remove(self.file)


def remove(file):
    for path in (file, file.with_suffix(".lock")):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def lost():
    """上次没来得及保存的谱子，新的在前：[(备份文件, 谱子原来的位置, 什么时候备份的)]。"""
    found = []
    for file in _folder().glob("*.choir"):
        held = _lock(file.with_suffix(".lock"))
        if held is None:                     # 另一个窗口正开着它
            continue
        held.close()
        try:
            _, given = session.open_project(file)
            original, at = Path(given["original"]), float(given["backed"])
        except (OSError, ValueError, KeyError, TypeError):
            remove(file)
            continue
        if time.time() - at > DAYS * 86400:
            remove(file)
        else:
            found.append((file, original, at))
    return sorted(found, key=lambda x: -x[2])
