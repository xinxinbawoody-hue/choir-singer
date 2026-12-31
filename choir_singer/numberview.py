"""“简谱”界面：看简谱，跟着播放走，点一个音就从那里开始放。改谱子在五线谱上改，这里马上跟着变。"""
import tkinter as tk
from types import SimpleNamespace

import customtkinter as ctk
import numpy as np
import skia

from . import heading, i18n, jianpu, playhead, rehearse
from .bow import Bow
from .drawing import _image, _rgb
from .i18n import t
from .system import CTRL, Picture, density, turned
from .theme import ACCENT, CARD, EDGE, FONT, NOTES, PAGE, SOFT, on_recolor, shade

GAP = 14                                     # 纸和纸、纸和窗口边隔多少


class Arcs(Bow):
    """在简谱上拖弧线，手法和五线谱上一样；位置记在简谱自己那里。"""
    move = staticmethod(jianpu.move)

    def __init__(self, numbers):
        super().__init__(self)
        self.numbers, self.app, self.canvas, self.s = numbers, numbers.app, numbers.canvas, numbers.s

    @property
    def gap(self):
        """记下来的单位的十倍，在屏幕上多大。"""
        n = self.numbers
        return 10 * jianpu.MOVE * n.pages[0].em * n.k

    @property
    def pages(self):
        n = self.numbers
        x, k = n._left(), n.k
        return [SimpleNamespace(top=n._top_of(i) - n.top, curves=[(key, 0, *(x + v * k if j % 2 == 0 else v * k for j, v in enumerate(spots))) for key, *spots in page.curves])
                for i, page in enumerate(n.pages)]

    def _page_at(self, y, x):
        n = self.numbers
        return next((i for i, page in enumerate(n.pages) if 0 <= y - n._top_of(i) + n.top <= page.height * n.k), None)

    def _alone(self):
        pass

    def pick(self, key):
        self.key = key
        self.app.tell(t("选中了弧线：拖线挪位置，拖中间的圆点改弧度，双击放回原位"))
        self._mark()

    def _mark(self):
        self.canvas.delete("mark")
        self.draw()

    def _change(self, action):
        super()._change(action)
        self.numbers.refresh()


class Numbers:
    def __init__(self, parent, app):
        self.app, self.frame = app, ctk.CTkFrame(parent, fg_color="transparent")
        self.pages, self.path, self.starts = [], [], []
        self.key = self.photo = self.shown = self.waiting = None
        self.zoom, self.top, self.left, self.clicked, self.following = 1.0, 0.0, 0.0, False, True
        self.s = ctk.ScalingTracker.get_widget_scaling(parent)
        self.frame.rowconfigure(0, weight=1)
        self.frame.columnconfigure(0, weight=1)
        self.canvas = c = tk.Canvas(self.frame, highlightthickness=0, borderwidth=0, background=shade(PAGE), takefocus=True)
        c.grid(row=0, column=0, sticky="nsew")
        self.bar = ctk.CTkScrollbar(self.frame, width=14, command=self._drag)
        self.bar.grid(row=0, column=1, sticky="ns", padx=(4, 6))
        c.bind("<Configure>", lambda e: self.app.view == "numbers" and self.draw())
        self.arcs = Arcs(self)
        c.bind("<Button-1>", self._press)
        c.bind("<B1-Motion>", lambda e: self.arcs.grab and self.arcs.drag(e))
        c.bind("<ButtonRelease-1>", lambda e: self.arcs.grab and self.arcs.release())
        c.bind("<Double-Button-1>", self._twice)
        c.bind("<Escape>", lambda e: self.arcs.leave())
        c.bind("<MouseWheel>", lambda e: self.scroll(-turned(e) * .8))
        c.bind("<Shift-MouseWheel>", lambda e: self.scroll(0, -turned(e) * .8))
        c.bind(f"<{CTRL}-MouseWheel>", lambda e: self.set_zoom(1.15 ** (turned(e) / 120), e.y))
        for button, step in ((4, -90), (5, 90)):
            c.bind(f"<Button-{button}>", lambda e, step=step: self.scroll(step))
            c.bind(f"<{CTRL}-Button-{button}>", lambda e, step=step: self.set_zoom(1.15 if step < 0 else 1 / 1.15, e.y))
        for key, step in {"<Prior>": -.9, "<Next>": .9, "<Up>": -.1, "<Down>": .1, "<Home>": -1e6, "<End>": 1e6}.items():
            c.bind(key, lambda e, step=step: self.scroll(step * c.winfo_height()))
        on_recolor(c, self._recolor)

    # ---------- 大小和位置 ----------
    @property
    def k(self):
        """纸上的一点（七十二分之一英寸）在屏幕上多大。平常和窗口一样宽，但不会大得离谱。"""
        fit = (self.canvas.winfo_width() - 2 * GAP * self.s) / self.pages[0].width
        return max(min(fit, 1.7 * self.s), .3) * self.zoom

    def _top_of(self, i):
        return GAP * self.s + i * (self.pages[0].height * self.k + GAP * self.s)

    def _left(self):
        spare = self.canvas.winfo_width() - self.pages[0].width * self.k
        return spare / 2 if spare > 0 else -self.left

    def _hold(self):
        """不翻到外面去。"""
        c = self.canvas
        self.top = max(0, min(self.top, self._top_of(len(self.pages)) - c.winfo_height()))
        self.left = max(0, min(self.left, self.pages[0].width * self.k - c.winfo_width()))

    def scroll(self, down, across=0):
        if self.pages:
            self.top, self.left, self.following = self.top + down, self.left + across, False
            self.draw()

    def _drag(self, kind, amount, unit=None):
        if self.pages:
            self.following = False
            self.top = float(amount) * self._top_of(len(self.pages)) if kind == "moveto" else self.top + float(amount) * 30
            self.draw()

    def set_zoom(self, times, y=0):
        """放大缩小，鼠标下面的地方不动。"""
        if self.pages:
            old, self.zoom = self.k, max(.4, min(self.zoom * times, 4))
            self.top = (self.top + y) * self.k / old - y
            self.draw()

    # ---------- 内容 ----------
    def refresh(self):
        """谱子、纸、字体变了就重新排；没变就什么都不做，所以可以随时叫。"""
        app = self.app
        key = app.document, app.document.version, app.paper, app.fonts, app.spacing.air, i18n.current, shade(NOTES), heading.called(), app.work.mine, tuple(
            heading.font_of(place, app.fonts) for place in ("title", "people"))
        if key == self.key:
            return
        self.key = key
        self.pages = jianpu.of_app(app, shade(NOTES), rehearse.parts(app), shade(CARD))
        self.path = playhead.trace(self.pages, app.score.times)
        self.starts = [x[0] for x in self.path]
        if not any(c[0] == self.arcs.key for page in self.pages for c in page.curves):
            self.arcs.clear()
        self.draw()

    def draw(self):
        """画看得见的那一块。"""
        c = self.canvas
        wide, high = c.winfo_width(), c.winfo_height()
        c.delete("empty")
        if wide < 10 or not self.pages:
            c.delete("all")
            self.photo = None
            c.create_text(wide / 2, high / 2, text=t("这份谱子没有人声，没有简谱可以看"), fill=shade(SOFT), font=(FONT, round(-15 * self.s)), tags="empty")
            return
        self._hold()
        n, k = density(), self.k
        pixels = np.empty((high * n, wide * n, 4), np.uint8)
        canvas = skia.Surface(pixels, colorType=skia.kRGBA_8888_ColorType).getCanvas()
        canvas.clear(skia.Color(*_rgb(shade(PAGE))))
        canvas.scale(n, n)
        for i, page in enumerate(self.pages):
            y = self._top_of(i) - self.top
            if y > high or y + page.height * k < 0:
                continue
            canvas.save()
            canvas.translate(round(self._left()), round(y))
            canvas.scale(k, k)
            box = skia.Rect.MakeWH(page.width, page.height)
            canvas.drawRect(box, skia.Paint(Color=skia.Color(*_rgb(shade(CARD)))))
            canvas.drawRect(box, skia.Paint(Color=skia.Color(*_rgb(shade(EDGE))), Style=skia.Paint.kStroke_Style, StrokeWidth=1 / k))
            canvas.drawPicture(page.picture)
            canvas.restore()
        picture = _image(pixels)
        if self.photo is None or self.photo.size != picture.size:
            self.photo = Picture(picture, c)
            c.delete("sheet")
            c.create_image(0, 0, image=self.photo, anchor="nw", tags="sheet")
            c.tag_lower("sheet")
        else:
            self.photo.paste(picture)
        whole = self._top_of(len(self.pages))
        self.bar.set(self.top / whole, min((self.top + high) / whole, 1))
        self._mark()
        self.arcs._mark()

    def _recolor(self):
        self.canvas.configure(background=shade(PAGE))
        if self.app.view == "numbers":
            self.refresh()
            self.draw()

    # ---------- 播放 ----------
    def _box(self, place):
        i, r, x = place
        system, k = self.pages[i].systems[r], self.k
        y = self._top_of(i) - self.top
        return self._left() + x * k, y + system.top * k, y + system.bottom * k

    def _mark(self):
        c = self.canvas
        place = self.path and playhead.place_at(self.path, self.starts, self.pages, self.app.score.end, self.app.timeline.position)
        if not place or not (self.app.sounding or self.clicked):
            c.delete("playhead")
            return None
        x, top, low = self._box(place)
        if c.find_withtag("playhead"):
            c.coords("playhead", x, top, x, low)
        else:
            c.create_line(x, top, x, low, fill=shade(ACCENT), width=2 * self.s, tags="playhead")
        return top, low

    def move_to(self, seconds, follow=False):
        """播放到哪里了。timeline 已经先移到 seconds。"""
        if not self.pages:
            return
        spot = self._mark()
        high = self.canvas.winfo_height()
        if spot and follow and self.following and not (spot[0] >= 0 and spot[1] <= high):
            self.top += spot[0] - .06 * high
            self.draw()

    def _press(self, event):
        """按在弧线上就选中它，准备拖；别的地方是从那个音开始放。"""
        self.canvas.focus_set()
        if self.pages and not self.arcs.press(event):
            self.arcs.leave()
            self._click(event)

    def _twice(self, event):
        if self.pages and self.arcs.key and self.arcs.at(event):
            self.arcs.grab = None
            self.arcs.reset()

    def _click(self, event):
        """从点的那个音开始放。"""
        if not self.path:
            return
        def far(spot):
            x, top, low = self._box(spot[1:])
            return max(top - event.y, event.y - low, 0), abs(x - event.x), abs(spot[0] - self.app.timeline.position)
        at = min(self.path, key=far)[0]
        self.app._seek(at, show=False)
        self.flash()

    def flash(self):
        """没在播放的时候，光标只出来一下，让人看见会从哪里开始，然后就收起来。"""
        if self.waiting:
            self.canvas.after_cancel(self.waiting)
        self.clicked, self.waiting = True, self.canvas.after(1200, self._hide)
        self._mark()

    def _hide(self):
        self.clicked, self.waiting = False, None
        self._mark()
