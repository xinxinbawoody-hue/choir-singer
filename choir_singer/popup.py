"""弹出来的小面板和小窗口：顶端菜单、力度记号的选择都用它。点别处或按 Esc 就收起。"""
import sys
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk

from .system import dress, in_front, keys, only_close, veil
from .theme import ACCENT, CARD, EDGE, FONT, INK, ON_ACCENT, PAGE, QUIET, SOFT, shade


class Choices:
    """面板里的各种选项。Popup 和 Sheet 都有。

    全部画在一块画布上，一次贴到屏幕上。以前每个字是一个部件，慢一点的电脑上看得见它们一个一个冒出来。
    """

    blocks = ()
    room = 0                                 # 小标题最宽多少，再长就换行；0 是不换
    board = None
    tips = {}                                # 第几个选项停上去要说明什么

    def font(self, size=13, **kw):
        return FONT, -round(size * self.s), *kw.get("style", ())

    def rows(self, items):
        """一行一个选项。items 是 (文字, 快捷键, 做什么)，None 是分隔线，只有文字的是小标题。

        做什么是 None 就点不了，是一列就是子菜单；文字前面有 ✓ 的是现在的选择。第四样是停上去才出来的说明。"""
        self._add(self._draw_rows, items)

    def grid_of(self, items, columns, title="", picked=None, plain=False):
        """一格一个选项，像 pp p mp mf。items 是 (文字, 做什么)。plain 是普通的字，不是谱上的斜体。"""
        self._add(self._draw_grid, items, columns, title, picked, plain)

    def clear(self):
        """里面的东西都拿掉，重新放。"""
        self.blocks = []

    def say(self, words, room):
        """一段话，最宽 room。"""
        self._add(self._draw_words, words, room)

    def _add(self, *block):
        if self.board is None:
            self.board = tk.Canvas(self, background=shade(CARD), highlightthickness=0, borderwidth=0)
            self.board.pack(fill="both", expand=True)
            self.board.bind("<Motion>", lambda e: self._point(self._spot(e.x, e.y)))
            self.board.bind("<Leave>", lambda e: self._point(None))
            self.board.bind("<ButtonRelease-1>", self._release)
            self.blocks = []
        self.spots, self.tips, self.lit = [], {}, None
        self.blocks.append(block)
        wide, high = max(draw(0, 0, *rest)[0] for draw, *rest in self.blocks), 0        # 先画一遍量宽度，再按最宽的那块画
        self.board.delete("all")
        self.spots, self.tips, self.lit = [], {}, None      # spots：[(框, 做什么, 平时的底色, 指着时的底色, 文字)]
        for draw, *rest in self.blocks:
            high += draw(high, wide, *rest)[1]
        self.board.configure(width=wide, height=high)

    def fold(self, limit):
        """太高了，屏幕上放不下：分成几栏。菜单在分隔线那里分开。"""
        if self.board is None or int(self.board.cget("height")) <= limit:
            return
        blocks = []
        for draw, *rest in self.blocks:
            if draw == self._draw_rows:
                group = []
                for item in rest[0] + [None]:
                    if item is None:
                        if group:
                            blocks.append((draw, group))
                        group = []
                    else:
                        group.append(item)
            else:
                blocks.append((draw, *rest))
        sizes = [draw(0, 0, *rest) for draw, *rest in blocks]
        total = sum(high for _, high in sizes)
        for count in range(2, len(blocks) + 1):              # 几栏差不多高
            goal, columns = total / count, [[]]
            for block, size in zip(blocks, sizes):
                now = sum(high for _, (_, high) in columns[-1])
                if columns[-1] and len(columns) < count and now + size[1] / 2 > goal:
                    columns.append([])
                columns[-1].append((block, size))
            if max(sum(high for _, (_, high) in column) for column in columns) <= limit:
                break
        self.board.delete("all")
        self.spots, self.tips, self.lit, left, low = [], {}, None, 0, 0
        for column in columns:
            wide, y, seen, had = max(need for _, (need, _) in column), 0, set(self.board.find_all()), len(self.spots)
            for (draw, *rest), _ in column:
                y += draw(y, wide, *rest)[1]
            for item in set(self.board.find_all()) - seen:
                self.board.move(item, left, 0)
            self.spots[had:] = [((a + left, b, c + left, d), *more) for (a, b, c, d), *more in self.spots[had:]]
            left, low = left + wide, max(low, y)
        self.board.configure(width=left, height=low)

    def _draw_words(self, top, wide, words, room):
        px, c = lambda n: round(n * self.s), self.board
        text = c.create_text(px(16), top + px(9), text=words, font=self.font(12), fill=shade(INK), anchor="nw", width=px(room))
        box = c.bbox(text)
        return box[2] + px(16), box[3] - top + px(9)

    def _draw_rows(self, top, wide, items):
        """从 top 往下画，画成 wide 宽。返回 (至少要多宽, 多高)。"""
        px, c = lambda n: round(n * self.s), self.board
        words, small = tkfont.Font(c, self.font()), tkfont.Font(c, self.font(12))
        head = tkfont.Font(c, self.font(11)).metrics("linespace") + 4 + px(3)
        y, need, tall = top + px(5), 0, words.metrics("linespace") + 4 + 2 * px(5)
        for item in items:
            if item is None:
                c.create_line(px(12), y + px(5), wide - px(12), y + px(5), fill=shade(EDGE))
                y += 2 * px(5) + 1
            elif isinstance(item, str):
                text = c.create_text(px(16), y + px(3) + 2, text=item, font=self.font(11), fill=shade(SOFT), anchor="nw")
                need = max(need, c.bbox(text)[2] + px(14))
                y += head
            else:
                name, key, action, *tip = item
                inner = isinstance(action, list)
                if inner and not any(isinstance(x, tuple) and x[2] for x in action):
                    action = None            # 里面一样都点不了，就不用打开了
                middle, bare = y + tall / 2, name.lstrip("✓")
                if action:
                    self._button((px(5), y, wide - px(5), y + tall), action, CARD, QUIET, bare)
                    if tip:
                        self.tips[len(self.spots) - 1] = tip[0]
                if bare != name:
                    c.create_text(px(16), middle, text="✓", font=self.font(12), fill=shade(ACCENT))
                c.create_text(px(28), middle, text=bare, font=self.font(), fill=shade(INK if action else EDGE), anchor="w")
                if inner:
                    x, ink = wide - px(20), shade(SOFT if action else EDGE)
                    c.create_line(x - px(4), middle - px(4), x, middle, x - px(4), middle + px(4), fill=ink, width=max(px(1.4), 1))
                c.create_text(wide - px(18), middle, text=keys(key), font=self.font(12), fill=shade(SOFT if action else EDGE), anchor="e")
                need = max(need, px(28) + words.measure(bare) + px(38) + small.measure(keys(key)) + px(18))
                y += tall
        return need, y + px(5) - top

    def _draw_grid(self, top, wide, items, columns, title, picked, plain):
        px, c, y = lambda n: round(n * self.s), self.board, top
        if title:
            text = c.create_text(px(13), y + px(8), text=title, font=self.font(11), fill=shade(SOFT), anchor="nw", width=self.room and px(self.room))
            y = c.bbox(text)[3]
        y += px(6)
        look = self.font() if plain else ("Times New Roman", -px(18), "bold italic")
        font = tkfont.Font(c, look)
        tall = font.metrics("linespace") + 2 + 2 * px(5 if plain else 2)
        cells = [font.measure(words) + 2 * px(9) if plain else max(font.measure("0000"), font.measure(words)) + 2 for words, _ in items]
        alone = plain and columns > 1 and len(items) % columns == 1        # 最后剩一个就占满一行
        widths = [max(cells[k:len(cells) - alone:columns], default=0) + 2 * px(3) for k in range(columns)]
        full, left = sum(widths), max((wide - sum(widths)) // 2, px(8))
        for i, (words, action) in enumerate(items):
            row, k = divmod(i, columns)
            x, y0 = left + sum(widths[:k]), y + row * (tall + 2 * px(3)) + px(3)
            right = left + (full if alone and i == len(items) - 1 else sum(widths[:k + 1])) - px(3)
            on = words == picked
            self._button((x + px(3), y0, right, y0 + tall), action, ACCENT if on else QUIET, ACCENT if on else EDGE, words)
            c.create_text((x + px(3) + right) / 2, y0 + tall / 2, text=words, font=look, fill=shade(ON_ACCENT if on else INK))
        rows = -(-len(items) // columns)
        return full + 2 * px(8), y + rows * (tall + 2 * px(3)) + px(6) - top

    def _button(self, box, action, rest, lit, words):
        self.board.create_rectangle(*box, width=0, fill=shade(rest), tags=f"box{len(self.spots)}")
        self.spots.append((box, action, rest, lit, words))

    def _spot(self, x, y):
        return next((k for k, (box, *_) in enumerate(self.spots) if box[0] <= x < box[2] and box[1] <= y < box[3]), None)

    def _point(self, k):
        """鼠标指着第几个选项。"""
        if k != self.lit:
            for which, look in (self.lit, 2), (k, 3):
                if which is not None:
                    self.board.itemconfigure(f"box{which}", fill=shade(self.spots[which][look]))
            self.lit = k
            self.board.configure(cursor="" if k is None else "hand2")

    def _release(self, event):
        k = self._spot(event.x, event.y)
        if k is not None:
            self.choose(self.spots[k][1])

    def choose(self, action):
        close(self.app)
        action()

    def inside(self, widget):
        while widget is not None:
            if widget in (self, self.owner):
                return True
            widget = getattr(widget, "master", None)
        return False


class Popup(Choices, tk.Toplevel):
    """弹出来的面板，点了选项就收起。

    它自己是一个没有边框的窗口，不画在主窗口里面：不然收起来的时候，下面被挡住的地方要一块一块重画，会留下残影。
    """

    def __init__(self, app, owner=None):
        """owner 是点了哪里弹出来的；点它自己不算点了别处。"""
        self.before = getattr(app, "popup", None)            # 换成另一个菜单时，新的画好了旧的才收
        if self.before:
            self.before.on_close()
        super().__init__(app, background=shade(CARD), highlightthickness=1, highlightbackground=shade(EDGE), highlightcolor=shade(EDGE))
        self.withdraw()
        self.overrideredirect(True)
        self.transient(app)
        self.app, self.owner = app, owner
        self.s = ctk.ScalingTracker.get_widget_scaling(app)
        self.on_close = lambda: None
        app.popup = self
        self._begin()

    def _begin(self):
        self.child = self.waiting = self.hint = None         # 打开着的子菜单：(第几个选项, 窗口)；等着做的事；说明

    # ---------- 子菜单和说明 ----------
    def _point(self, k):
        if k == self.lit:
            return
        super()._point(k)
        self._quiet()
        if k is None or self.child and self.child[0] == k:
            return                           # 指到子菜单里去了：开着
        inner = isinstance(self.spots[k][1], list)
        if inner or self.child:              # 斜着移过去会经过别的选项，等一下再换
            self.waiting = self.after(220 if self.child else 90, self._unfold, k)
        elif k in self.tips:
            self.waiting = self.after(600, self._tell, k)

    def _quiet(self):
        if self.waiting:
            self.after_cancel(self.waiting)
        if self.hint:
            self.hint.destroy()
        self.waiting = self.hint = None

    def _tell(self, k):
        self.waiting = None
        self.hint = hint(self, ((self.tips[k], 12, INK),), self.spots[k][0][1], right=True)

    def _unfold(self, k):
        """收起开着的子菜单；第 k 个选项有子菜单就打开。"""
        self.waiting = None
        if self.child and self.child[0] == k:
            return
        if self.child:
            self.child[1].destroy()
            self.child = None
        if isinstance(self.spots[k][1], list):
            opened = SubMenu(self, k)
            self.child = k, opened
            opened.rows(self.spots[k][1])
            opened.show_beside(self.spots[k][0])
        elif k in self.tips:
            self.waiting = self.after(400, self._tell, k)

    def choose(self, action):
        if isinstance(action, list):
            self._quiet()
            self._unfold(next(k for k, spot in enumerate(self.spots) if spot[1] is action))
        else:
            super().choose(action)

    def show(self, x, y):
        """x 和 y 是屏幕上的位置；靠边放不下就往里挪。"""
        self.fold(self.app.winfo_height() - 12)
        self.update_idletasks()
        app = self.app
        x = max(min(x, app.winfo_rootx() + app.winfo_width() - self.winfo_reqwidth() - 4), app.winfo_rootx() + 4)
        y = max(min(y, app.winfo_rooty() + app.winfo_height() - self.winfo_reqheight() - 4), app.winfo_rooty() + 4)
        self.geometry(f"+{x}+{y}")
        veil(self, self._alone)
        self.deiconify()
        self.lift()
        self.update_idletasks()

    def _alone(self):
        """新的露出来了，才收上一个菜单，中间不会空一下。"""
        before, self.before = self.before, None
        if before:
            before.destroy()

    def destroy(self):
        self._quiet()
        self._alone()
        super().destroy()


class SubMenu(Popup):
    """菜单里再打开的一层。它算在上一层里面：上一层收起，它也收起。"""

    def __init__(self, parent, k):
        tk.Toplevel.__init__(self, parent, background=shade(CARD), highlightthickness=1, highlightbackground=shade(EDGE), highlightcolor=shade(EDGE))
        self.withdraw()
        self.overrideredirect(True)
        self.transient(parent)
        self.app, self.owner, self.s, self.before, self.on_close = parent.app, None, parent.s, None, lambda: None
        self._begin()
        self.bind("<Enter>", lambda e: self._arrived(parent, k))

    def _arrived(self, parent, k):
        """鼠标到这里来了：上一层不要再换，还亮着打开它的那一项。"""
        parent._quiet()
        Choices._point(parent, k)

    def show_beside(self, box):
        """box 是上一层里打开它的那一项在哪里。"""
        parent, app = self.master, self.app
        self.fold(app.winfo_height() - 12)
        self.update_idletasks()
        x, left = parent.winfo_rootx() + parent.winfo_width() - 3, parent.winfo_rootx() - self.winfo_reqwidth() + 3
        self.show(left if x + self.winfo_reqwidth() > app.winfo_rootx() + app.winfo_width() and left > app.winfo_rootx() else x, parent.winfo_rooty() + box[1] - round(5 * self.s))


class Tip:
    """鼠标在按钮上停一会儿，旁边出来一句话说明它是做什么的。above 是出在按钮上面，不然在下面。"""

    def __init__(self, widget, text, above=False):
        self.widget, self.text, self.above, self.waiting, self.box = widget, text, above, None, None
        self.area = None                     # 一块画布上有好几个按钮：现在说的是哪一块 (左, 上, 宽, 高)，见 point
        widget.bind("<Enter>", self.come, add="+")
        for event in "<Leave>", "<Button-1>", "<Destroy>", "<Unmap>":
            widget.bind(event, self.go, add="+")

    def come(self, event=None):
        self.go()
        if self.text:
            self.waiting = self.widget.after(450, self.show)

    def point(self, text, area):
        """画布上，鼠标移到了另一个按钮。"""
        self.text, self.area = text, area
        self.come()

    def go(self, event=None):
        if self.waiting:
            self.widget.after_cancel(self.waiting)
        if self.box:
            self.box.destroy()
        self.waiting = self.box = None

    def show(self):
        self.waiting, w = None, self.widget
        x, y = w.winfo_pointerxy()
        left, top, wide, high = w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()
        if self.area:
            left, top, wide, high = left + self.area[0], top + self.area[1], self.area[2], self.area[3]
        if not w.winfo_viewable() or not in_front() or not (left <= x < left + wide and top <= y < top + high):
            return
        scale = ctk.ScalingTracker.get_widget_scaling(w)
        px = lambda n: round(n * scale)
        box = self.box = tk.Toplevel(w, background=shade(EDGE))
        box.withdraw()
        box.overrideredirect(True)
        box.transient(w.winfo_toplevel())
        name, extra = self.text if isinstance(self.text, tuple) else (self.text, "")
        inside = tk.Frame(box, background=shade(CARD))
        inside.pack(padx=1, pady=1)
        for k, (words, size, ink) in enumerate(((name, 12, INK), (extra, 11, SOFT))):
            if words:
                tk.Label(inside, text=words, font=(FONT, -px(size)), foreground=shade(ink), background=shade(CARD), justify="left", wraplength=px(260),
                         borderwidth=0).pack(anchor="w", padx=px(9), pady=(px(6) if not k else 0, px(6) if k or not extra else px(1)))
        box.update_idletasks()
        window = w.winfo_toplevel()
        x = min(max(left + (wide - box.winfo_reqwidth()) // 2, window.winfo_rootx() + 4), window.winfo_rootx() + window.winfo_width() - box.winfo_reqwidth() - 4)
        box.geometry(f"+{x}+{top - box.winfo_reqheight() - px(7) if self.above else top + high + px(7)}")
        veil(box)
        box.deiconify()
        box.lift()
        self.waiting = w.after(8000, self.go)


def hint(window, lines, y, right=False):
    """面板旁边的小说明，返回那个小窗口。lines 是 (文字, 多大, 颜色)，y 是面板里的高度；right 是先放右边，放不下再放左边。"""
    px = lambda n: round(n * window.s)
    box = tk.Toplevel(window, background=shade(CARD), highlightthickness=1, highlightbackground=shade(EDGE))
    box.withdraw()
    box.overrideredirect(True)
    box.transient(window.winfo_toplevel())
    words = tk.Frame(box, background=shade(CARD))
    words.pack(padx=px(9), pady=px(6))
    for text, size, ink in lines:
        if text:
            tk.Label(words, text=text, font=(FONT, -px(size)), foreground=shade(ink), background=shade(CARD), justify="left", wraplength=px(230), borderwidth=0).pack(anchor="w", pady=1)
    box.update_idletasks()
    board, wide = window.board, box.winfo_reqwidth()
    before, after = board.winfo_rootx() - wide - px(8), board.winfo_rootx() + board.winfo_width() + px(8)
    beyond = window.winfo_vrootx() + max(window.winfo_vrootwidth(), window.winfo_screenwidth())
    x = (before if after + wide > beyond else after) if right else after if before < window.winfo_vrootx() else before
    box.geometry(f"+{x}+{board.winfo_rooty() + y}")
    veil(box)
    box.deiconify()
    box.lift()
    return box


class Sheet(Choices, tk.Frame):
    """小窗口里面的一块面板：点了选项也不收起来。"""

    room = 270

    def __init__(self, app, parent):
        tk.Frame.__init__(self, parent, background=shade(CARD))
        self.app, self.owner, self.on_close = app, None, lambda: None
        self.s = ctk.ScalingTracker.get_widget_scaling(app)

    def choose(self, action):
        action()


class ToolWindow(tk.Toplevel):
    """一直开着的小窗口，像 MuseScore 的面板：由 Windows 自己移动，所以拖的时候不留影子，也能拖到主窗口外面。"""

    def __init__(self, app, title, name, on_close, tall=False, inside=None):
        """name 用来记住拖到了哪里；tall 的可以拉高拉矮；inside 是里面用哪种面板。"""
        super().__init__(app, background=shade(CARD))
        self.withdraw()
        self.app, self.name, self.tall = app, name, tall
        self.title(title)
        only_close(self)
        if sys.platform == "win32":
            dress(self)
        self.transient(app)                  # 总在主窗口上面，跟着它一起最小化
        self.resizable(False, tall)
        self.protocol("WM_DELETE_WINDOW", on_close)
        self.inside = (inside or Sheet)(app, self)
        self.inside.pack(fill="both", expand=True)
        self.bind("<Key>", self._pass_on)
        self.bind("<Button-1>", lambda e: close(app, e), add="+")            # 主窗口的菜单开着时，点这里也算点了别处
        self.bind("<Configure>", self._moved)
        self.ready = False

    def show(self, right, top, height=None):
        """放在上次拖到的地方；没拖过就让右上角在主窗口里的 (right, top)。"""
        if not self.tall:
            self.inside.fold(self.winfo_screenheight() - round(110 * self.inside.s))         # 留出标题栏和任务栏
        self.update_idletasks()
        app, wide, high = self.app, self.winfo_reqwidth(), height or self.winfo_reqheight()
        spot = places.get(self.name)
        x, y = (app.winfo_rootx() + spot[0], app.winfo_rooty() + spot[1]) if spot else (app.winfo_rootx() + right - wide, app.winfo_rooty() + top)
        left, up = self.winfo_vrootx(), self.winfo_vrooty()                 # 有的人有好几个屏幕
        x = max(min(x, left + max(self.winfo_vrootwidth(), self.winfo_screenwidth()) - wide), left)
        y = max(min(y, up + max(self.winfo_vrootheight(), self.winfo_screenheight()) - high - round(80 * self.inside.s)), up)
        self.geometry(f"{wide}x{high}+{x}+{y}" if self.tall else f"+{x}+{y}")
        title_bar(self)
        veil(self)
        self.deiconify()
        self.after(300, self._settled)

    def _settled(self):
        self.ready = True

    def _moved(self, event):
        if event.widget is self and self.ready:
            places[self.name] = self.winfo_x() - self.app.winfo_rootx(), self.winfo_y() - self.app.winfo_rooty()

    def _pass_on(self, event):
        """点过这个小窗口以后，方向键、空格这些快捷键还是管五线谱。"""
        if isinstance(event.widget, tk.Entry) or self.app.view != "staff":
            return
        canvas = self.app.staff.canvas
        canvas.focus_force()
        canvas.event_generate(f"<KeyPress-{event.keysym}>", state=event.state)
        return "break"


def title_bar(window):
    """标题栏跟着界面：深色时用深色；Windows 11 上和窗口里面同一个颜色，看起来是一整块。"""
    if sys.platform == "win32":
        try:
            import ctypes
            handle = ctypes.c_void_p(ctypes.windll.user32.GetParent(ctypes.c_void_p(window.winfo_id())))
            red, green, blue = (value >> 8 for value in window.winfo_rgb(shade(PAGE)))
            for what, value in ((20, ctk.get_appearance_mode() == "Dark"), (35, red | green << 8 | blue << 16)):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, what, ctypes.byref(ctypes.c_int(value)), 4)
        except (OSError, AttributeError):
            pass                             # 老一点的系统没有


class Dialog(ctk.CTkToplevel):
    """问话的窗口：里面都画好了，才在主窗口中间淡入。拖到过别处的，下次还在那里。自己用 geometry 说了位置的不动。"""
    put, shown = False, False                # 自己说了位置；露出来以后在哪里

    def __init__(self, app):
        super().__init__(app, fg_color=PAGE)
        self.app = app
        only_close(self)
        self.bind("<Button-1>", lambda e: close(app, e), add="+")
        self.bind("<Configure>", self._moved, add="+")
        if sys.platform != "linux":
            self.attributes("-alpha", 0.0)
        if sys.platform == "win32":
            dress(self)
        self.after(10, self._reveal)

    def geometry(self, wanted=None):
        self.put = self.put or wanted is not None and "+" in wanted
        return super().geometry(wanted)

    def _reveal(self, tries=0, before=None):
        """窗口真的出来了，大小也定了，再叫它画完露出来。最多等半秒。"""
        size = self.winfo_width(), self.winfo_height(), self.winfo_reqwidth(), self.winfo_reqheight()
        if tries > 50 or self.winfo_viewable() and size == before and size[0] >= size[2] and size[1] >= size[3]:
            if not self.put:
                self._centre()
            title_bar(self)
            veil(self, self._settled, fade=True)
        else:
            self.after(10, self._reveal, tries + 1, size)

    def _centre(self):
        app, wide, high = self.app, self.winfo_width(), self.winfo_height()
        dx, dy = places.get(self._name_of()) or ((app.winfo_width() - wide) // 2, max((app.winfo_height() - high) * 2 // 5, 0))      # 比正中间高一点，看着才在中间
        bar = round(80 * ctk.ScalingTracker.get_window_scaling(self))       # 标题栏和任务栏
        left, up = self.winfo_vrootx(), self.winfo_vrooty()
        x = max(min(app.winfo_rootx() + dx, left + max(self.winfo_vrootwidth(), self.winfo_screenwidth()) - wide), left)
        y = max(min(app.winfo_rooty() + dy, up + max(self.winfo_vrootheight(), self.winfo_screenheight()) - high - bar), up)
        super().geometry(f"+{x}+{y}")

    def _name_of(self):
        return "dialog", self.title()

    def ask(self, field=None, whole=False):
        """露出来，等它关上。field 是一开始就能打字的格子，whole 是把里面的字先选中。

        还没露出来就被关掉的（手快连按两下），当作取消，不算出错。"""
        try:
            self.wait_visibility()
            self.grab_set()
            (field or self).focus_set()
            if whole:
                field.select_range(0, "end")
            self.app.wait_window(self)
        except tk.TclError:
            if self.winfo_exists():
                raise

    def _settled(self):
        self.shown = self.winfo_exists() and (self.winfo_x(), self.winfo_y())

    def _moved(self, event):
        """用户拖走了，记住拖到哪里（相对主窗口）。"""
        if event.widget is self and self.shown and not self.put and (event.x, event.y) != self.shown:
            self.shown = event.x, event.y
            places[self._name_of()] = self.winfo_x() - self.app.winfo_rootx(), self.winfo_y() - self.app.winfo_rooty()


places = {}                                  # 小窗口上次拖到了哪里（相对主窗口），下次还在那里打开


def close(app, event=None):
    """收起弹出来的面板。点在面板里面不算。返回刚才是不是开着。"""
    popup = getattr(app, "popup", None)
    if popup is None or event is not None and popup.inside(event.widget):
        return False
    app.popup = None
    try:
        popup.on_close()
    finally:
        popup.destroy()
        app.after_idle(app.keep_keys)
    return True
