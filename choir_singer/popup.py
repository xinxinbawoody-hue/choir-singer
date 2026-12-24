"""弹出来的小面板和小窗口：顶端菜单、力度记号的选择都用它。点别处或按 Esc 就收起。"""
import sys
import tkinter as tk

import customtkinter as ctk

from .system import keys, veil
from .theme import ACCENT, CARD, EDGE, FONT, INK, ON_ACCENT, PAGE, QUIET, SOFT, shade


class Choices:
    """面板里的各种选项。Popup 和 Sheet 都有。"""

    room = 0                                 # 小标题最宽多少，再长就换行；0 是不换

    def font(self, size=13, **kw):
        return FONT, -round(size * self.s), *kw.get("style", ())

    def rows(self, items):
        """一行一个选项。items 是 (文字, 快捷键, 做什么)，None 是分隔线，只有文字的是小标题。

        做什么是 None 就点不了；文字前面有 ✓ 的是现在的选择。"""
        px = lambda n: round(n * self.s)
        tk.Frame(self, background=shade(CARD), height=px(5)).pack(fill="x")
        for item in items:
            if item is None:
                tk.Frame(self, background=shade(EDGE), height=1).pack(fill="x", padx=px(12), pady=px(5))
                continue
            if isinstance(item, str):
                tk.Label(self, text=item, font=self.font(11), background=shade(CARD), foreground=shade(SOFT), anchor="w").pack(
                    fill="x", padx=px(14), pady=(px(3), 0))
                continue
            words, key, action = item
            row = tk.Frame(self, background=shade(CARD), cursor="hand2" if action else "")
            row.pack(fill="x", padx=px(5))
            picked = words.startswith("✓")
            mark = tk.Label(row, text="✓" if picked else "", width=2, font=self.font(12), foreground=shade(ACCENT))
            label = tk.Label(row, text=words.lstrip("✓"), font=self.font(), anchor="w", foreground=shade(INK if action else EDGE))
            short = tk.Label(row, text=keys(key), font=self.font(12), anchor="e", foreground=shade(SOFT if action else EDGE))
            mark.pack(side="left", ipady=px(5))
            label.pack(side="left", padx=(0, px(36)))
            short.pack(side="right", padx=(0, px(12)))
            parts = row, mark, label, short

            def paint(color, parts=parts):
                for part in parts:
                    part.configure(background=shade(color))
            paint(CARD)
            if action:
                row.bind("<Enter>", lambda e, paint=paint: paint(QUIET))
                row.bind("<Leave>", lambda e, paint=paint: paint(CARD))
                for part in parts:
                    part.bind("<ButtonRelease-1>", lambda e, action=action: self.choose(action))
        tk.Frame(self, background=shade(CARD), height=px(5)).pack(fill="x")

    def grid_of(self, items, columns, title="", picked=None, plain=False):
        """一格一个选项，像 pp p mp mf。items 是 (文字, 做什么)。plain 是普通的字，不是谱上的斜体。"""
        px = lambda n: round(n * self.s)
        if title:
            tk.Label(self, text=title, font=self.font(11), background=shade(CARD), foreground=shade(SOFT), anchor="w", justify="left",
                     wraplength=self.room and px(self.room)).pack(fill="x", padx=px(12), pady=(px(8), 0))
        box = tk.Frame(self, background=shade(CARD))
        box.pack(padx=px(8), pady=px(6))
        for i, (words, action) in enumerate(items):
            on = words == picked
            look = dict(background=shade(ACCENT if on else QUIET), foreground=shade(ON_ACCENT if on else INK))
            cell = tk.Label(box, text=words, width=0 if plain else 4, cursor="hand2",
                            font=self.font(13) if plain else ("Times New Roman", -px(18), "bold italic"), **look)
            end = plain and i == len(items) - 1 and i % columns == 0 and columns > 1        # 最后剩一个就占满一行
            cell.grid(row=i // columns, column=i % columns, columnspan=columns if end else 1, padx=px(3), pady=px(3), ipady=px(4 if plain else 2), ipadx=px(8 if plain else 0),
                      sticky="ew")
            if not on:
                cell.bind("<Enter>", lambda e, cell=cell: cell.configure(background=shade(EDGE)))
                cell.bind("<Leave>", lambda e, cell=cell: cell.configure(background=shade(QUIET)))
            cell.bind("<ButtonRelease-1>", lambda e, action=action: self.choose(action))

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

    def show(self, x, y):
        """x 和 y 是屏幕上的位置；靠边放不下就往里挪。"""
        self.update_idletasks()
        app = self.app
        x = max(min(x, app.winfo_rootx() + app.winfo_width() - self.winfo_reqwidth() - 4), app.winfo_rootx() + 4)
        y = max(min(y, app.winfo_rooty() + app.winfo_height() - self.winfo_reqheight() - 4), app.winfo_rooty() + 4)
        self.geometry(f"+{x}+{y}")
        veil(self)
        self.deiconify()
        self.lift()
        self.update_idletasks()
        if self.before:
            self.before.destroy()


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

    def __init__(self, app, title, name, on_close, tall=False):
        """name 用来记住拖到了哪里；tall 的可以拉高拉矮。"""
        super().__init__(app, background=shade(CARD))
        self.withdraw()
        self.app, self.name, self.tall = app, name, tall
        self.title(title)
        self.transient(app)                  # 总在主窗口上面，跟着它一起最小化
        if sys.platform == "win32":
            self.attributes("-toolwindow", True)
        self.resizable(False, tall)
        self.protocol("WM_DELETE_WINDOW", on_close)
        self.inside = Sheet(app, self)
        self.inside.pack(fill="both", expand=True)
        self.bind("<Key>", self._pass_on)
        self.bind("<Configure>", self._moved)
        self.ready = False

    def show(self, right, top, height=None):
        """放在上次拖到的地方；没拖过就让右上角在主窗口里的 (right, top)。"""
        self.update_idletasks()
        app, wide, high = self.app, self.winfo_reqwidth(), height or self.winfo_reqheight()
        spot = places.get(self.name)
        x, y = (app.winfo_rootx() + spot[0], app.winfo_rooty() + spot[1]) if spot else (app.winfo_rootx() + right - wide, app.winfo_rooty() + top)
        left, up = self.winfo_vrootx(), self.winfo_vrooty()                 # 有的人有好几个屏幕
        x = max(min(x, left + max(self.winfo_vrootwidth(), self.winfo_screenwidth()) - wide), left)
        y = max(min(y, up + max(self.winfo_vrootheight(), self.winfo_screenheight()) - high - round(80 * self.inside.s)), up)
        self.geometry(f"{wide}x{high}+{x}+{y}" if self.tall else f"+{x}+{y}")
        self._dark()
        veil(self, 20)
        self.deiconify()
        self.after(300, self._settled)

    def _settled(self):
        self.ready = True

    def _moved(self, event):
        if event.widget is self and self.ready:
            places[self.name] = self.winfo_x() - self.app.winfo_rootx(), self.winfo_y() - self.app.winfo_rooty()

    def _dark(self):
        """深色界面时，标题栏也用深色。"""
        if sys.platform == "win32":
            try:
                import ctypes
                on = ctypes.c_int(ctk.get_appearance_mode() == "Dark")
                handle = ctypes.windll.user32.GetParent(self.winfo_id())
                ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(on), 4)
            except (OSError, AttributeError):
                pass

    def _pass_on(self, event):
        """点过这个小窗口以后，方向键、空格这些快捷键还是管五线谱。"""
        if isinstance(event.widget, tk.Entry) or self.app.view != "staff":
            return
        canvas = self.app.staff.canvas
        canvas.focus_force()
        canvas.event_generate(f"<KeyPress-{event.keysym}>", state=event.state)
        return "break"


class Dialog(ctk.CTkToplevel):
    """问话的窗口：里面都画好了才出来。"""

    def __init__(self, app):
        super().__init__(app, fg_color=PAGE)
        veil(self, 40)


places = {}                                  # 小窗口上次拖到了哪里（相对主窗口），下次还在那里打开


def close(app, event=None):
    """收起弹出来的面板。点在面板里面不算。返回刚才是不是开着。"""
    popup = getattr(app, "popup", None)
    if popup is None or event is not None and popup.inside(event.widget):
        return False
    app.popup = None
    popup.on_close()
    popup.destroy()
    return True
