"""小图标：细线画的，跟着界面的颜色和大小。"""
from functools import lru_cache
from io import BytesIO

import resvg_py
from PIL import Image

from .system import Picture, density

LINES = {                                    # 24 × 24 的方格里，一笔一笔的线
    "page": '<path d="M6 3.5h8l4.5 4.5v12.5H6z"/><path d="M14 3.5V8h4.5M9 12.5h6.5M9 16h6.5"/>',
    "picture": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="9.8" r="1.6"/><path d="M4 17l5-4.5 3.5 3 3-2.5 4.5 4"/>',
    "print": '<path d="M7 8.5v-5h10v5M7 17H4.5V10a1.5 1.5 0 0 1 1.5-1.5h12a1.5 1.5 0 0 1 1.5 1.5v7H17"/><path d="M7 14h10v6.5H7z"/>',
    "numbers": '<path d="M4.5 8.5l2-1.7V17M10.5 9a2.1 2.1 0 1 1 3.6 1.6L10.4 17h4M17.4 7h3.6l-2.2 3.6a3 3 0 1 1-1.9 5.6"/>',
    "web": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c5 5.4 5 11.6 0 17M12 3.5c-5 5.4-5 11.6 0 17"/>',
    "pack": '<path d="M4 8l8-4.5L20 8v8.5L12 21l-8-4.5z"/><path d="M4 8l8 4.5L20 8M12 12.5V21M8 5.8l8 4.4"/>',
    "video": '<rect x="3.5" y="5" width="17" height="14" rx="2.2"/><path d="M10 9v6l5-3z"/>',
    "sound": '<path d="M4 10.5v3M7.2 7.5v9M10.4 4.5v15M13.6 8v8M16.8 6v12M20 10.5v3"/>',
    "file": '<path d="M8.5 7.5L4 12l4.5 4.5M15.5 7.5L20 12l-4.5 4.5M13.5 5l-3 14"/>',
    "keys": '<rect x="3.5" y="5" width="17" height="14" rx="1.6"/><path d="M9.2 13.5V19M14.8 13.5V19"/><path d="M7.6 5v8.5h3.2V5M13.2 5v8.5h3.2V5"/>',
    "open": '<path d="M3.5 18.5v-13h6l2 2.5h9v10.5z"/>',
    "new": '<path d="M6 3.5h8l4.5 4.5v12.5H6z"/><path d="M14 3.5V8h4.5M12.2 11v6M9.2 14h6"/>',
    "play": '<path d="M7.5 5v14l11-7z"/>',
    "voice": '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M9 21h6"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>'}


@lru_cache(200)
def drawing(name, size, color, thick):
    """size 是图片多少像素。底是透明的。"""
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}"><g fill="none" stroke="{color}" stroke-width="{thick}" stroke-linecap="round" stroke-linejoin="round">{LINES[name]}</g></svg>'
    return Image.open(BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg)))).convert("RGBA")


def icon(widget, name, size, color, thick=1.6):
    """给界面用的图片，size 是界面上的像素。要自己留着它，不然会被收走。"""
    return Picture(drawing(name, round(size * density()), color, thick), widget)
