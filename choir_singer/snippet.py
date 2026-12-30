"""把选中的几个小节做成一张图片，放进剪贴板，可以直接贴到聊天里。"""
import io
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from .drawing import paint
from .extract import _groups

GAP = 24                                     # 两行谱之间、图片四边留多少（屏幕上的点）


def cut(root, clip, excerpt):
    """只留下 clip = (第几小节, 到第几小节, 留下哪些声部的编号)。excerpt 是 engraving 里的那个：前面的谱号调号会补上。"""
    first, last, kept = clip
    for part in root.findall("part"):
        if part.get("id") not in kept:
            root.remove(part)
    listed = root.find("part-list")
    for item in listed.findall("score-part"):
        if item.get("id") not in kept:
            listed.remove(item)
    _groups(listed)
    excerpt(root, first, last, pad=0)
    for part in root.findall("part"):        # 后面多留的一小节不要：不然短短一小节也会拉得和纸一样宽
        bars = part.findall("measure")
        if len(bars) > last - first + 1:
            part.remove(bars[-1])
            bars[-2].extend(x for x in bars[-1].findall("direction") if any(y.get("type") == "stop" for y in x.findall("direction-type/*")))


def picture(pages, fonts, scale=2):
    """把排好的几行谱竖着接起来，裁掉四周的白边。"""
    lines = [(page, drawing, down) for page, rows in pages for drawing, down in rows]
    found = []
    for page, drawing, down in lines:
        size = round(page.width * scale), round(page.height * scale)
        image = np.asarray(paint(size, "#FFFFFF", [], [(drawing, 0, down * scale, scale)], fonts))[..., :3]
        ink = image.min(2) < 250
        down, across = np.flatnonzero(ink.any(1)), np.flatnonzero(ink.any(0))
        if len(down):
            found.append((across[0], image[down[0]:down[-1] + 1, :across[-1] + 1]))
    left, gap = min(x for x, _ in found), GAP * scale
    found = [image[:, left:] for _, image in found]
    whole = np.full((sum(len(x) + gap for x in found) + gap, max(x.shape[1] for x in found) + 2 * gap, 3), 255, np.uint8)
    at = gap
    for image in found:
        whole[at:at + len(image), gap:gap + image.shape[1]] = image
        at += len(image) + gap
    return Image.fromarray(whole)


def put(image):
    """放进剪贴板。放不进去就抛 OSError。"""
    if sys.platform == "win32":
        _windows(image)
        return
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "score.png"
        image.save(path)
        words = ["osascript", "-e", f'set the clipboard to (read (POSIX file "{path}") as «class PNGf»)'] if sys.platform == "darwin" else [
            "xclip", "-selection", "clipboard", "-t", "image/png", "-i", str(path)]
        try:
            subprocess.run(words, check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.SubprocessError as e:
            raise OSError(str(e)) from e


def _windows(image):
    """同时放两种：DIB 哪里都能贴，PNG 有的软件更喜欢。"""
    import ctypes
    from ctypes import wintypes as w
    user, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = ctypes.c_void_p
    kernel.GlobalAlloc.argtypes = [w.UINT, ctypes.c_size_t]
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = kernel.GlobalFree.argtypes = [ctypes.c_void_p]
    user.OpenClipboard.argtypes = [w.HWND]
    user.SetClipboardData.argtypes, user.SetClipboardData.restype = [w.UINT, ctypes.c_void_p], ctypes.c_void_p
    user.RegisterClipboardFormatW.argtypes = [w.LPCWSTR]
    bitmap, png = io.BytesIO(), io.BytesIO()
    image.save(bitmap, "BMP")
    image.save(png, "PNG")
    for _ in range(20):                      # 别的软件可能正开着剪贴板
        if user.OpenClipboard(None):
            break
        kernel.Sleep(20)
    else:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        user.EmptyClipboard()
        for kind, data in (8, bitmap.getvalue()[14:]), (user.RegisterClipboardFormatW("PNG"), png.getvalue()):       # 8 是 CF_DIB
            block = kernel.GlobalAlloc(2, len(data))
            ctypes.memmove(kernel.GlobalLock(block), data, len(data))
            kernel.GlobalUnlock(block)
            if not user.SetClipboardData(kind, block):
                kernel.GlobalFree(block)
                raise ctypes.WinError(ctypes.get_last_error())
    finally:
        user.CloseClipboard()
