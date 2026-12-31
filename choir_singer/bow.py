"""在五线谱上选中、拖动延音线和连音线。"""
from . import curves
from .drawing import knob, traced
from .i18n import t
from .system import Picture, density
from .theme import ACCENT, CARD, shade


class Touch:
    """选中一个记号时画上去的东西：蓝色的线，和两头能拉的小圆点。边都是光滑的。"""

    def __init__(self, view):
        self.view, self.look, self.made, self.shown = view, None, [], {}

    def knobs(self):
        """小圆点的两种样子：(空心, 实心)。"""
        view = self.view
        across = max(.95 * view.gap, 7 * view.s) * density()
        look = across, shade(ACCENT), shade(CARD)
        if self.look != look:
            self.look, self.made = look, [Picture(knob(across, .18 * across, look[1], inside), view.canvas) for inside in (look[2], look[1])]
        return self.made

    def knob(self, x, y, full=False, tags="mark"):
        """画一个能拉的小圆点。full 是正拉着、或者鼠标在上面。"""
        self.view.canvas.create_image(x, y, image=self.knobs()[full], tags=tags)

    def lines(self, lines, tags="mark", thick=None, color=None):
        """画几条折线，不说颜色就是蓝色：[[(x, y)]]，画布上的位置。"""
        c, n = self.view.canvas, density()
        thick = thick or max(.17 * self.view.gap, 1.5)
        picture, left, top = traced([[(x * n, y * n) for x, y in line] for line in lines], thick * n, color or shade(ACCENT))
        self.shown[tags] = Picture(picture, c)           # 同一种的只有一张，旧的已经擦掉了
        c.create_image(left / n, top / n, anchor="nw", image=self.shown[tags], tags=tags)


class Bow:
    """选中的那条线。拖两头挪一头，拖中间改弧度，拖线上别的地方整条挪。"""

    move = staticmethod(curves.move)         # 拖完记在哪里

    def __init__(self, view):
        self.touch, self.view, self.key, self.grab = Touch(view), view, None, None            # key 见 Page.curves；grab：(拖的是哪里, 按下时的 x, y, 挪了多少)

    def _found(self):
        """选中的线现在画在哪里：(第几页, 六个数)。"""
        return next(((i, c[2:]) for i, page in enumerate(self.view.pages) for c in page.curves if c[0] == self.key), None) if self.key else None

    def _spot(self, event):
        c = self.view.canvas
        x, y = c.canvasx(event.x), c.canvasy(event.y)
        i = self.view._page_at(y, x)
        return x, y - self.view.pages[i].top if i is not None else y, i

    def at(self, event):
        """鼠标下面的线：(线, 哪里：left、middle、right 或 all)；没有就是 None。选中的那条优先。"""
        x, y, i = self._spot(event)
        if i is None:
            return None
        g, found = self.view.gap, self._found()
        if found and found[0] == i:
            x0, y0, xm, ym, x1, y1 = found[1]
            near = [(abs(x - a) + abs(y - b), name) for a, b, name in self._handles(found[1])]
            if min(near)[0] < .9 * g:
                return self.key, min(near)[1]
        best = None
        for key, _, *spots in self.view.pages[i].curves:
            x0, y0, _, _, x1, y1 = spots
            if x0 < x < x1 and min(spots[1::2]) - g < y < max(spots[1::2]) + g:
                far = min((x - a) ** 2 + (y - b) ** 2 for a, b in _points(spots, 40)) ** .5
                if far < min(.45 * g, .2 * (x1 - x0) + 2) and (best is None or far < best[0]):
                    best = far, key
        return best and (best[1], "all")

    def _handles(self, spots):
        which = self.key[3]                  # 换行断开的那一头没有音，不能拖
        return [(x, y, name) for x, y, name in zip(spots[::2], spots[1::2], ("left", "middle", "right"))
                if not (which == "last" and name == "left" or which == "first" and name == "right")]

    def pick(self, key):
        self.key = key
        self.view.app.tell(t("选中了连线：拖线挪位置，拖中间的圆点改弧度，X 翻到另一边，双击放回原位，Delete 去掉"))
        self.view._mark()

    def clear(self):
        had, self.key, self.grab = self.key, None, None
        return had

    def press(self, event):
        """按在线上就选中它，准备拖。返回按到没有。"""
        found = self.at(event)
        if not found:
            return False
        if found[0] != self.key:
            self._alone()
            self.pick(found[0])
        if not self.view.app.blocked:
            x, y, _ = self._spot(event)
            self.grab = found[1], x, y, (0, 0, 0, 0, 0)
        return True

    def _alone(self):
        self.view.select([])
        self.view._unpick()

    def drag(self, event):
        where, x0, y0, _ = self.grab
        x, y, _ = self._spot(event)
        k = 10 / self.view.gap               # 记下来的单位是十分之一个谱线间
        right, up = round((x - x0) * k, 1), round((y0 - y) * k, 1)
        shift = {"left": (right, up, 0, 0, 0), "right": (0, 0, right, up, 0), "middle": (0, 0, 0, 0, up), "all": (right, up, right, up, 0)}[where]
        if self.key[3] == "first":           # 换行断开的线：另一头在别的行，跟着这一头走
            shift = *shift[:2], 0, 0, shift[4]
        elif self.key[3] == "last":
            shift = 0, 0, *shift[2:]
        self.grab = where, x0, y0, shift
        self.view._mark()

    def release(self):
        where, *_, shift = self.grab
        self.grab = None
        if any(abs(v) >= 1 for v in shift):
            self._change(lambda d, key: self.move(d, key, shift))
        else:
            self.view._mark()

    def reset(self):
        self._change(lambda d, key: self.move(d, key, None))

    def flip(self):
        found = self._found()
        if found:
            up = found[1][3] < (found[1][1] + found[1][5]) / 2
            self._change(lambda d, key: curves.flip(d, key, not up))

    def delete(self):
        key = self.key
        self._change(curves.drop)
        self.key = None if self.key == key else self.key
        self.view._mark()

    def leave(self):
        """不选了。"""
        if self.clear():
            self.view._mark()

    def _change(self, action):
        key, view = self.key, self.view
        if view.app.blocked or key[1] not in view.app.document.notes or key[2] not in view.app.document.notes:
            return
        view.app.edit(lambda d: action(d, key))
        self.key = key
        view._mark()

    def draw(self):
        """画上选中的样子，正在拖就画拖到的样子。"""
        found = self._found()
        if not found:
            return
        i, spots = found
        g, top = self.view.gap, self.view.pages[i].top
        if self.grab:
            a, b, d, e, bulge = (v * g / 10 for v in self.grab[3])
            x0, y0, xm, ym, x1, y1 = spots
            spots = x0 + a, y0 - b, xm + (a + d) / 2, ym - (b + e) / 2 - bulge, x1 + d, y1 - e
        self.touch.lines([[(x, y + top) for x, y in _points(spots, 24)]], thick=max(.24 * g, 2))
        for x, y, _ in self._handles(spots):
            self.touch.knob(x, top + y)


def _points(spots, count):
    """弧线上的点。中间那个点在线上，两边的弧度和谱上画的差不多。"""
    x0, y0, xm, ym, x1, y1 = spots
    bulge = (ym - (y0 + y1) / 2) * 4 / 3
    ax, ay, bx, by = x0 + .25 * (x1 - x0), y0 + .25 * (y1 - y0) + bulge, x0 + .75 * (x1 - x0), y0 + .75 * (y1 - y0) + bulge
    found = []
    for n in range(count + 1):
        k = n / count
        w = (1 - k) ** 3, 3 * k * (1 - k) ** 2, 3 * k * k * (1 - k), k ** 3
        found.append((w[0] * x0 + w[1] * ax + w[2] * bx + w[3] * x1, w[0] * y0 + w[1] * ay + w[2] * by + w[3] * y1))
    return found
