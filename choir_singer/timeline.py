"""时间轴：每个声部一行，上半是旋律，下半是可以拖动的力度曲线，外加小节号和播放线。"""
import tkinter as tk
from bisect import bisect_right

import customtkinter as ctk

from .score import DYNAMICS
from .theme import ACCENT, CARD, EDGE, FONT, SOFT, blend, shade

ROW, RULER = 108, 26                         # 一行和小节号那一条的高度（按 100% 缩放）
CURVE_TOP, CURVE_BOTTOM = 66, 100            # 力度曲线在一行里的位置
LOUDEST = 1.35


def level_name(level):
    """音量值对应的强弱记号，比如 0.55 是 p。"""
    return min(DYNAMICS, key=lambda name: abs(DYNAMICS[name] - level))


def grab(points, at, level, near):
    """按下鼠标：抓住附近的点；附近没有就在曲线上加一个。返回 (新的点列表, 抓住第几个)。"""
    points = list(points)
    close = [i for i, p in enumerate(points) if near(p)]
    if close:
        return points, min(close, key=lambda i: abs(points[i][1] - level))
    i = bisect_right([p[0] for p in points], at)
    points.insert(i, (at, level))
    return points, i


def drag(points, i, at, level):
    """拖动第 i 个点：左右不能越过相邻的点，第一个点只能上下动。"""
    points = list(points)
    left = points[i - 1][0] if i else 0.0
    right = points[i + 1][0] if i + 1 < len(points) else float("inf")
    points[i] = (points[0][0] if i == 0 else min(max(at, left), right), min(max(level, 0.0), LOUDEST))
    return points


class Timeline:
    """画在两块画布上：ruler 固定在上面显示小节号，body 是各个声部。"""

    def __init__(self, ruler_parent, body_parent, score, rows, on_seek, on_edit):
        self.score, self.rows, self.on_seek, self.on_edit = score, rows, on_seek, on_edit
        self.zoom, self.position, self.held = 1.0, 0.0, None
        self.s = ctk.ScalingTracker.get_widget_scaling(body_parent)
        look = dict(highlightthickness=0, borderwidth=0, width=200)
        self.ruler = tk.Canvas(ruler_parent, height=int(RULER * self.s), cursor="hand2", **look)
        self.body = tk.Canvas(body_parent, height=10, **look)
        self.body.bind("<Configure>", lambda e: self.redraw())
        self.body.bind("<Button-1>", self._press)
        self.body.bind("<B1-Motion>", self._move)
        self.body.bind("<ButtonRelease-1>", self._release)
        self.body.bind("<Button-3>", self._remove)
        self.body.bind("<Motion>", self._hover)
        for event in ("<Button-1>", "<B1-Motion>"):
            self.ruler.bind(event, lambda e: self.on_seek(self._time(self.ruler.canvasx(e.x))))
        for canvas in (self.ruler, self.body):
            canvas.bind("<Shift-MouseWheel>", lambda e: self.scroll("scroll", -1 if e.delta > 0 else 1, "units"))
            canvas.bind("<Control-MouseWheel>", lambda e: self.set_zoom(self.zoom * (1.25 if e.delta > 0 else .8)))
        ctk.AppearanceModeTracker.add(lambda mode: self.body.winfo_exists() and self.redraw(), self.body)

    # ---------- 坐标 ----------
    @property
    def width(self):
        return max(self.body.winfo_width(), 1) * self.zoom

    def _x(self, seconds):
        return seconds / self.score.end * (self.width - 12 * self.s) + 6 * self.s

    def _time(self, x):
        return min(max((x - 6 * self.s) / (self.width - 12 * self.s), 0), 1) * self.score.end

    def _y(self, r, level):
        return (r * ROW + CURVE_BOTTOM - level / LOUDEST * (CURVE_BOTTOM - CURVE_TOP)) * self.s

    def _locate(self, event):
        """鼠标在第几行、什么时间、力度多少、是不是在力度区。"""
        x, y = self.body.canvasx(event.x), self.body.canvasy(event.y) / self.s
        r = min(max(int(y // ROW), 0), len(self.rows) - 1)
        inside = y - r * ROW
        level = (CURVE_BOTTOM - inside) / (CURVE_BOTTOM - CURVE_TOP) * LOUDEST
        return r, self._time(x), min(max(level, 0), LOUDEST), inside >= CURVE_TOP - 6

    # ---------- 滚动和缩放 ----------
    def scroll(self, *args):
        self.ruler.xview(*args)
        self.body.xview(*args)

    def set_zoom(self, zoom):
        middle = self._time(self.body.canvasx(self.body.winfo_width() / 2))
        self.zoom = min(max(zoom, 1.0), max(1.0, self.score.end / 4))
        self.redraw()
        self.scroll("moveto", max(0, (self._x(middle) - self.body.winfo_width() / 2) / self.width))

    def move_to(self, seconds, follow=False):
        """移动播放线；follow 时画面跟着走。"""
        self.position = seconds
        x = self._x(seconds)
        self.body.coords("playhead", x, 0, x, ROW * self.s * len(self.rows))
        self.ruler.coords("playhead", x - 5 * self.s, RULER * self.s - 9 * self.s, x + 5 * self.s,
                          RULER * self.s - 9 * self.s, x, RULER * self.s)
        left, right = self.body.canvasx(0), self.body.canvasx(self.body.winfo_width())
        if follow and not left <= x <= right - 20 * self.s:
            self.scroll("moveto", max(0, x - 40 * self.s) / self.width)

    # ---------- 画图 ----------
    def redraw(self):
        for canvas, height in ((self.ruler, RULER), (self.body, ROW * len(self.rows))):
            canvas.delete("all")
            canvas.configure(background=shade(CARD), scrollregion=(0, 0, self.width, height * self.s))
        self._draw_bars()
        for r, row in enumerate(self.rows):
            self._draw_notes(r, row)
            self._draw_curve(r)
        self.body.create_line(0, 0, 0, 0, fill=shade(ACCENT), width=2 * self.s, tags="playhead")
        self.ruler.create_polygon(0, 0, 0, 0, 0, 0, fill=shade(ACCENT), tags="playhead")
        self.move_to(self.position)

    def _draw_bars(self):
        line, last = blend(shade(EDGE), shade(CARD), .35), -99
        for at, number in self.score.bars:
            x = self._x(at)
            if x - last < 30 * self.s:       # 太挤时跳过一些小节号
                continue
            last = x
            self.ruler.create_text(x + 3 * self.s, 9 * self.s, text=number, anchor="w", fill=shade(SOFT), font=(FONT, 8))
            self.ruler.create_line(x, 4 * self.s, x, RULER * self.s, fill=line)
            self.body.create_line(x, 0, x, ROW * self.s * len(self.rows), fill=line)
        for r in range(1, len(self.rows)):
            y = r * ROW * self.s
            self.body.create_line(0, y, self.width, y, fill=shade(EDGE))

    def _draw_notes(self, r, row):
        notes, s = row.line.notes, self.s
        low, high = min(n.midi for n in notes), max(n.midi for n in notes)
        step = 44 / max(high - low, 8)
        for n in notes:
            x0, x1 = self._x(n.start), self._x(n.end) - 1.5 * s
            y = (r * ROW + 9 + (high - n.midi) * step) * s
            self.body.create_rectangle(x0, y, max(x1, x0 + 2), y + max(4, min(step, 6)) * s, width=0, tags=f"notes{r}")
        self.paint(row)

    def paint(self, row):
        """合成好的部分是实色，没有合成的是浅色，静音的是灰色。"""
        r, full = self.rows.index(row), shade(row.color)
        pale = blend(full, shade(CARD), .62)
        if row.silent:
            full = pale = shade(EDGE)
        until = row.fraction * row.line.end + 1e-6
        for item, n in zip(self.body.find_withtag(f"notes{r}"), row.line.notes):
            self.body.itemconfigure(item, fill=full if row.fraction and n.end <= until else pale)

    def _draw_curve(self, r):
        tag, row, s = f"curve{r}", self.rows[r], self.s
        self.body.delete(tag)
        color = shade(EDGE) if row.silent else shade(row.color)
        points = [(self._x(min(at, self.score.end)), self._y(r, level)) for at, level in row.line.loudness]
        points.append((self._x(self.score.end), points[-1][1]))
        base = self._y(r, 0)
        self.body.create_polygon(points[0][0], base, *(c for p in points for c in p), points[-1][0], base,
                                 fill=blend(color, shade(CARD), .86), tags=tag)
        self.body.create_line(*(c for p in points for c in p), fill=color, width=1.5 * s, tags=tag)
        for x, y in points[:-1]:
            self.body.create_oval(x - 3 * s, y - 3 * s, x + 3 * s, y + 3 * s, fill=shade(CARD), outline=color,
                                  width=1.5 * s, tags=tag)
        self.body.tag_raise("playhead")

    # ---------- 鼠标 ----------
    def _near(self, r, event):
        x, y, reach = self.body.canvasx(event.x), self.body.canvasy(event.y), 9 * self.s
        return lambda p: abs(self._x(p[0]) - x) < reach and abs(self._y(r, p[1]) - y) < reach

    def _hover(self, event):
        self.body.configure(cursor="sb_v_double_arrow" if self._locate(event)[3] else "hand2")

    def _press(self, event):
        r, at, level, on_curve = self._locate(event)
        if not on_curve:
            self.on_seek(at)
        elif not self.rows[r].locked:
            line = self.rows[r].line
            line.loudness, i = grab(line.loudness, at, level, self._near(r, event))
            self.held = r, i
            self._show_level(r, i)

    def _move(self, event):
        if self.held is None:
            if not self._locate(event)[3]:
                self.on_seek(self._locate(event)[1])
            return
        r, i = self.held
        # 拖出这一行时仍然算这一行
        level = (CURVE_BOTTOM - (self.body.canvasy(event.y) / self.s - r * ROW)) / (CURVE_BOTTOM - CURVE_TOP) * LOUDEST
        line = self.rows[r].line
        line.loudness = drag(line.loudness, i, self._time(self.body.canvasx(event.x)), level)
        self._show_level(r, i)

    def _show_level(self, r, i):
        self._draw_curve(r)
        at, level = self.rows[r].line.loudness[i]
        self.body.create_text(self._x(at) + 8 * self.s, self._y(r, 0) - 8 * self.s, text=level_name(level), anchor="w",
                              fill=shade(self.rows[r].color), font=(FONT, 10, "bold italic"), tags=f"curve{r}")

    def _release(self, event):
        if self.held:
            r, self.held = self.held[0], None
            self._draw_curve(r)
            self.on_edit(self.rows[r])

    def _remove(self, event):
        r, _, level, on_curve = self._locate(event)
        points, row = self.rows[r].line.loudness, self.rows[r]
        close = [i for i, p in enumerate(points) if i and self._near(r, event)(p)]
        if on_curve and close and not row.locked:
            i = min(close, key=lambda i: abs(points[i][1] - level))
            row.line.loudness = points[:i] + points[i + 1:]
            self._draw_curve(r)
            self.on_edit(row)

    def refresh(self, row):
        self.paint(row)
        self._draw_curve(self.rows.index(row))
