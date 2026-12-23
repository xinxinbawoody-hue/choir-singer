"""记住唱过的句子。改了几个音再唱，或者下次打开同一份谱子，没变的句子直接拿来用。"""
import hashlib

import numpy as np

LIMIT = 1_000_000_000                        # 最多占约 1 GB，超出就删最久没用的


class Cache:
    """folder 为 None 时什么也不记。每一句存成一个文件：开头一个数是起音提前多少秒，后面是声音。"""

    def __init__(self, folder):
        self.folder = folder

    def _file(self, recipe):
        return self.folder / (hashlib.sha1(repr(recipe).encode()).hexdigest() + ".npy")

    def get(self, recipe):
        if self.folder:
            try:
                file = self._file(recipe)
                data = np.load(file)
                file.touch()
                return float(data[0]), data[1:].astype(np.float32)
            except (OSError, ValueError, IndexError):
                pass
        return None

    def put(self, recipe, ahead, wave):
        if self.folder:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                file = self._file(recipe)
                half = file.with_suffix(".part")     # 写完再改名，中途关机也不会留下坏文件
                with open(half, "wb") as f:
                    np.save(f, np.r_[ahead, wave].astype(np.float16))
                half.replace(file)
            except OSError:
                pass                         # 磁盘满了之类的问题不影响演唱

    def trim(self):
        if self.folder and self.folder.exists():
            try:
                files = sorted((f.stat().st_mtime, f.stat().st_size, f) for f in self.folder.iterdir())
                extra = sum(size for _, size, _ in files) - LIMIT
                for _, size, file in files:
                    if extra <= 0:
                        break
                    file.unlink()
                    extra -= size
            except OSError:
                pass
