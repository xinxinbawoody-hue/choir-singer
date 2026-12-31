"""画软件的图标，存成 choir_singer/data/icon.ico。

每种大小都单独画：色条的边正好落在整个的点上，所以小图标也是清楚的，不是从大图缩出来的。
"""
import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw

SIZES = 16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 56, 60, 64, 72, 80, 96, 128, 256       # Windows 放大 100% 到 300% 时标题栏、任务栏、桌面要的
BACK = "#2B3A8F"
BARS = ("#FF7F9D", 0, .5), ("#F6B74A", .3, 1), ("#4FC9AE", 0, .7), ("#7FAEFF", .42, 1)     # (颜色, 从哪里到哪里)，四个声部


def heights(size):
    """(色条多高, 中间空多少)，都是整数，粗细的比例在每种大小里都尽量一样：标题栏和任务栏上看起来才是同一个图标。"""
    return min(((h, g) for h in range(2, size // 4) for g in range(1, size // 8 + 1)), key=lambda x: 2 * abs(x[0] / size - .105) + abs(x[1] / size - .07))


def draw(size):
    big = 8                                  # 圆角先画成八倍大再缩小；直的边在整数上，缩小以后还是清楚的
    image = Image.new("RGBA", (size * big, size * big))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((0, 0, size * big - 1, size * big - 1), .22 * size * big, BACK)
    high, gap = heights(size)
    top, left = (size - 4 * high - 3 * gap) // 2, round(.19 * size)
    wide = size - 2 * left
    for k, (color, a, b) in enumerate(BARS):
        y, x0, x1 = top + k * (high + gap), left + round(a * wide), left + round(b * wide)
        pen.rounded_rectangle((x0 * big, y * big, x1 * big - 1, (y + high) * big - 1), min(high / 2, 1 + size / 24) * big if size > 24 else big * .6, color)
    return image.resize((size, size), Image.BOX)


def main():
    pieces = []
    for size in SIZES:
        file = io.BytesIO()
        draw(size).save(file, "ICO", sizes=[(size, size)], bitmap_format="png" if size > 96 else "bmp")
        entry = file.getvalue()[6:22]
        pieces.append((entry[:8], file.getvalue()[22:]))
    at, head, body = 6 + 16 * len(pieces), struct.pack("<HHH", 0, 1, len(pieces)), b""
    for entry, data in pieces:
        head += entry + struct.pack("<II", len(data), at + len(body))
        body += data
    (Path(__file__).parents[1] / "choir_singer" / "data" / "icon.ico").write_bytes(head + body)


if __name__ == "__main__":
    main()
