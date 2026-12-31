"""时间轴：每个声部一行，上半是旋律，下半是可以拖动的力度曲线，外加小节号和播放线。"""
import tkinter as tk
from bisect import bisect_right

import customtkinter as ctk

from .score import DYNAMICS
from .system import CTRL, RIGHT
from .theme import ACCENT, CARD, EDGE, FONT, SOFT, blend, on_recolor, shade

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


def clip(points, left, right):
    """折线在 left 到 right 之间的那一段，两头切断的地方补上点。"""
    def level(x):
        i = min(max(bisect_right([p[0] for p in points], x), 1), len(points) - 1)
        (x0, y0), (x1, y1) = points[i - 1], points[i]
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 > x0 else y1
    inside = [p for p in points if left <= p[0] <= right]
    if points[0][0] < left:
        inside.insert(0, (left, level(left)))
    if points[-1][0] > right:
        inside.append((right, level(right)))
    return inside


class Timeline:
    """画在两块画布上：ruler 固定在上面显示小节号，body 是各个声部。"""

    def __init__(self, ruler_parent, body_parent, score, rows, on_seek, on_edit):
        self.score, self.rows, self.on_seek, self.on_edit = score, rows, on_seek, on_edit
        self.zoom, self.position, self.held = 1.0, 0.0, None
        self.following = True                # 播放时画面跟着播放线走；用户自己拖开了就先不跟
        self.drawn, self.shown_width, self.waiting = (0, 0), 0, None      # 画好了哪一段、上次的宽度、排着队的重画
        self.s = ctk.ScalingTracker.get_widget_scaling(body_parent)
        look = dict(highlightthickness=0, borderwidth=0, width=200)
        self.ruler = tk.Canvas(ruler_parent, height=int(RULER * self.s), cursor="hand2", **look)
        self.body = tk.Canvas(body_parent, height=10, **look)
        self.body.bind("<Configure>", self._resized)
        self.body.bind("<Button-1>", self._press)
        self.body.bind("<B1-Motion>", self._move)
        self.body.bind("<ButtonRelease-1>", self._release)
        for click in RIGHT:
            self.body.bind(click, self._remove)
        self.body.bind("<Motion>", self._hover)
        for event in ("<Button-1>", "<B1-Motion>"):
            self.ruler.bind(event, lambda e: self.on_seek(self._time(self.ruler.canvasx(e.x))))
        for canvas in (self.ruler, self.body):
            canvas.bind("<Shift-MouseWheel>", lambda e: self.look("scroll", -1 if e.delta > 0 else 1, "units"))
            canvas.bind(f"<{CTRL}-MouseWheel>", lambda e: self.set_zoom(self.zoom * (1.25 if e.delta > 0 else .8)))
        on_recolor(self.body, self.redraw)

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
        left, right = self._view()
        if left < self.drawn[0] or right > self.drawn[1]:
            self._draw()

    def look(self, *args):
        """用户自己左右移动画面：播放线不在画面里了，就停在用户看的地方。"""
        self.scroll(*args)
        self.following = self._sees(self.position)

    def _sees(self, seconds):
        left, right = self._view()
        return left <= self._x(seconds) <= right - 20 * self.s

    def set_zoom(self, zoom):
        zoom = min(max(zoom, 1.0), max(1.0, self.score.end / 4))
        if zoom == self.zoom:
            return
        middle = self._time(self.body.canvasx(self.body.winfo_width() / 2))
        self.zoom = zoom
        self._resize()
        start = max(0, (self._x(middle) - self.body.winfo_width() / 2) / self.width)
        for canvas in (self.ruler, self.body):
            canvas.xview("moveto", start)
        self.following = self._sees(self.position)
        self._draw_soon()

    def move_to(self, seconds, follow=False):
        """移动播放线；follow 时画面跟着走。"""
        self.position = seconds
        x = self._x(seconds)
        self.body.coords("playhead", x, 0, x, ROW * self.s * len(self.rows))
        self.ruler.coords("playhead", x - 5 * self.s, RULER * self.s - 9 * self.s, x + 5 * self.s,
                          RULER * self.s - 9 * self.s, x, RULER * self.s)
        if self._sees(seconds):
            self.following = True            # 播放线又走进画面里，接着跟
        elif follow and self.following:
            self.scroll("moveto", max(0, x - 40 * self.s) / self.width)

    def _view(self):
        """现在看得见的是哪一段，单位是像素。"""
        return self.body.canvasx(0), self.body.canvasx(self.body.winfo_width())

    def _resized(self, event):
        """拉窗口大小时，这里每秒会被叫很多次：只有宽度变了才要重画，连着来的几次合成一次。"""
        if event.width != self.shown_width:
            self.shown_width = event.width
            self._draw_soon()

    def _draw_soon(self):
        if not self.waiting:
            self.waiting = self.body.after(15, self.redraw)

    # ---------- 画图 ----------
    def _resize(self):
        for canvas, height in ((self.ruler, RULER), (self.body, ROW * len(self.rows))):
            canvas.configure(background=shade(CARD), scrollregion=(0, 0, self.width, height * self.s))

    def redraw(self):
        if self.waiting:
            self.body.after_cancel(self.waiting)
            self.waiting = None
        self._resize()
        self._draw()

    def _draw(self):
        """只画看得见的这一段和左右各半屏。整首歌有几千个音符，全部画出来会卡住。"""
        self.ruler.delete("all")
        self.body.delete("all")
        left, right = self._view()
        spare = (right - left) / 2
        self.drawn = max(0, left - spare), min(self.width, right + spare)
        # 已经到头的一边不用再往外画
        self.drawn = (self.drawn[0] or float("-inf"), float("inf") if self.drawn[1] >= self.width - 1 else self.drawn[1])
        self._draw_bars()
        for r, row in enumerate(self.rows):
            self.paint(row)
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
            if not self.drawn[0] <= x <= self.drawn[1]:
                continue
            self.ruler.create_text(x + 3 * self.s, 9 * self.s, text=number, anchor="w", fill=shade(SOFT), font=(FONT, 8))
            self.ruler.create_line(x, 4 * self.s, x, RULER * self.s, fill=line)
            self.body.create_line(x, 0, x, ROW * self.s * len(self.rows), fill=line)
        for r in range(1, len(self.rows)):
            y = r * ROW * self.s
            self.body.create_line(0, y, self.width, y, fill=shade(EDGE))

    def paint(self, row):
        """画一个声部的音符。合成好的部分是实色，没有合成的是浅色，静音的是灰色。"""
        if self.drawn == (0, 0):             # 还没显示过，等显示时一起画
            return
        r, s, notes, full = self.rows.index(row), self.s, row.line.notes, shade(row.color)
        pale = blend(full, shade(CARD), .62)
        if row.silent:
            full = pale = shade(EDGE)
        until = row.fraction * row.line.end + 1e-6
        low, high = min(n.midi for n in notes), max(n.midi for n in notes)
        step = 44 / max(high - low, 8)
        thick = max(4, min(step, 6)) * s
        begin, end = self.drawn
        commands = []
        for n in notes:
            x0, x1 = self._x(n.start), self._x(n.end) - 1.5 * s
            if x1 >= begin and x0 <= end:
                y = (r * ROW + 9 + (high - n.midi) * step) * s
                color = full if row.fraction and n.end <= until else pale
                commands.append(f"{self.body} create rectangle {x0:.1f} {y:.1f} {max(x1, x0 + 2):.1f} {y + thick:.1f}"
                                f" -width 0 -fill {color} -tags notes{r}")
        self.body.delete(f"notes{r}")
        # 合成一条命令交给界面库，比一个一个画快得多，播放声音的线程也不用等
        self.body.tk.eval("\n".join(commands))
        self.body.tag_raise("playhead")

    def _draw_curve(self, r):
        tag, row, s = f"curve{r}", self.rows[r], self.s
        self.body.delete(tag)
        if self.drawn == (0, 0):
            return
        color = shade(EDGE) if row.silent else shade(row.color)
        points = [(self._x(min(at, self.score.end)), self._y(r, level)) for at, level in row.line.loudness]
        points.append((self._x(self.score.end), points[-1][1]))
        points = clip(points, *self.drawn)
        if len(points) < 2:                  # 谱子短得只剩一个点
            return
        base = self._y(r, 0)
        self.body.create_polygon(points[0][0], base, *(c for p in points for c in p), points[-1][0], base,
                                 fill=blend(color, shade(CARD), .86), tags=tag)
        self.body.create_line(*(c for p in points for c in p), fill=color, width=1.5 * s, tags=tag)
        for at, level in row.line.loudness:
            x, y = self._x(min(at, self.score.end)), self._y(r, level)
            if self.drawn[0] <= x <= self.drawn[1]:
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
        elif self.rows and not self.rows[r].locked:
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
        if not self.rows:                    # 声部都删光了
            return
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
