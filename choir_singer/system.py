"""苹果电脑和 Windows 不一样的地方：快捷键、滚轮、清晰的屏幕、证书。"""
import ctypes
import itertools
import os
import struct
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font
from collections import deque
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from PIL import ImageTk

from .turns import give_way

MAC = sys.platform == "darwin"
CTRL = "Command" if MAC else "Control"       # 快捷键用的那个键，写在 bind 里
COMMAND_BIT = 0x8 if MAC else 0x4            # 按键事件里，这个键按着时 state 的那一位
RIGHT = ("<Button-2>", "<Control-Button-1>") if MAC else ("<Button-3>",)      # 点右键


def alone(action):
    """给单个字母的快捷键用：同时按着 Ctrl（苹果是 Command）就不算，留给 Ctrl+S 这样的快捷键。
    Tk 里绑了 s，按 Ctrl+S 也会当成 s。"""
    return lambda event: None if event.state & COMMAND_BIT else (action(), "break")[1]


def _register(self, func, subst=None, needcleanup=1, numbers=itertools.count()):
    """tkinter 用内存地址给回调起名字，地址会重复用：控件关掉以后，它还没到点的 after 会叫到后来别人的回调。
    这里给每个回调一个不重复的名字。"""
    name = f"call{next(numbers)}{getattr(func, '__name__', '')}"
    self.tk.createcommand(name, tk.CallWrapper(func, subst, self).__call__)
    if needcleanup:
        if self._tclCommands is None:
            self._tclCommands = []
        self._tclCommands.append(name)
    return name


tk.Misc._register = tk.Misc.register = _register


left = deque()                               # 别的线程里收到的，等界面线程来扔


def _delete_on_main(kind):
    """字体、图片这些东西没人用了，Python 会在碰巧轮到的线程里扔掉它们，可是只有界面线程能和界面说话，
    在别的线程里扔会一直卡住。所以先存着，由 sweep 来扔。"""
    delete = kind.__del__

    def __del__(self):
        if threading.current_thread() is threading.main_thread():
            delete(self)
        else:
            left.append((delete, self))
    kind.__del__ = __del__


def sweep():
    """界面线程隔一会儿叫一次。"""
    while left:
        delete, thing = left.popleft()
        try:
            delete(thing)
        except tk.TclError:
            pass


def keys(words):
    """说明里的快捷键，苹果电脑上写成 ⌘。"""
    return words.replace("Ctrl+", "⌘").replace("Ctrl", "⌘") if MAC else words


def turned(event):
    """滚轮转了多少，Windows 的一格是 120。苹果电脑上报的是行数，触摸板一次只有一两行。"""
    return event.delta * 40 if MAC else event.delta


@lru_cache(1)
def density():
    """屏幕上一个点有几个像素。苹果的高清屏是 2，别的系统按像素算，总是 1。"""
    if "CHOIR_SINGER_DENSITY" in os.environ:           # 自动检查用
        return int(os.environ["CHOIR_SINGER_DENSITY"])
    if not MAC:
        return 1
    try:
        objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
        ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
        objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
        get = lambda kind, thing, name: ctypes.CFUNCTYPE(kind, ctypes.c_void_p, ctypes.c_void_p)(send)(thing, objc.sel_registerName(name))
        screens = get(ctypes.c_void_p, objc.objc_getClass(b"NSScreen"), b"screens")
        pick = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(send)
        screens = [pick(screens, objc.sel_registerName(b"objectAtIndex:"), i) for i in range(get(ctypes.c_long, screens, b"count"))]
        # 接了几块屏幕就按最清楚的那块画，窗口拖到哪块都不糊
        return max([1] + [round(get(ctypes.c_double, screen, b"backingScaleFactor")) for screen in screens])
    except (OSError, AttributeError):
        return 1


class Picture:
    """画布或按钮上的图片。高清屏上，Tk 自己的图片会被放大一倍、变模糊，所以换成系统画的（sharp.py）。"""

    def __init__(self, picture, master):
        """picture 的宽和高都是屏幕上的 density() 倍。"""
        self.size, self.tk, self.native = picture.size, master.tk, None
        if density() > 1:
            from . import sharp
            if sharp.ready(master.tk):
                self.native = sharp.Sharp(master.tk, picture, density())
                self.name = self.native.name
                return
        self.photo = ImageTk.PhotoImage(self._small(picture), master=master)
        self.name = str(self.photo)

    def _small(self, picture):
        return picture.reduce(density()) if density() > 1 else picture

    def paste(self, picture):
        """换成同样大小的另一张。"""
        if self.native:
            self.native.paste(picture, density())
        else:
            self.photo.paste(self._small(picture))

    def __str__(self):
        return self.name

    def __del__(self):
        if self.native:
            try:
                self.tk.call("image", "delete", self.name)
            except (tk.TclError, RuntimeError):
                pass                         # 窗口已经关了


def put_pixels(widget, pixels):
    """Windows：把画好的一屏（蓝绿红排的 numpy 数组）直接放到窗口上，不经过 Tk 的图片：一屏不到 1 毫秒，Tk 要 20 毫秒。

    Tk 不知道画过，下次它自己重画这个部件时就盖掉了，所以只在动画里用。别的系统返回 False。"""
    if sys.platform != "win32":
        return False
    user, gdi, high, wide = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), *pixels.shape[:2]
    pointer, number = ctypes.c_void_p, ctypes.c_int
    user.GetDC.restype, user.GetDC.argtypes, user.ReleaseDC.argtypes = pointer, [pointer], [pointer, pointer]
    gdi.SetDIBitsToDevice.argtypes = [pointer, number, number, ctypes.c_uint, ctypes.c_uint, number, number, ctypes.c_uint, ctypes.c_uint, pointer, pointer, ctypes.c_uint]
    # BITMAPINFOHEADER：从上往下（高是负的），32 位。颜色要按 Windows 自己的先后（蓝绿红）排，别的排法要一点一点地换，反而更慢
    head = struct.pack("<IiiHHIIiiII", 40, wide, -high, 1, 32, 0, 0, 0, 0, 0, 0)
    window = widget.winfo_id()
    context = user.GetDC(window)
    if not context:
        return False
    try:
        return gdi.SetDIBitsToDevice(context, 0, 0, wide, high, 0, 0, 0, high, pixels.ctypes.data, head, 0) > 0
    finally:
        user.ReleaseDC(window, context)


def own_clicks(widget):
    """customtkinter 每次点击以后都把键盘给被点的控件，点一下才打开的输入框会马上丢掉键盘。这个控件自己管键盘，不要它管。"""
    widget.bind_class("OwnClicks", "<Button-1>", lambda e: "break")
    widget.bindtags(widget.bindtags()[:-1] + ("OwnClicks", "all"))


def keep_input_method_out(root):
    """Windows：开着中文输入法时，在谱子上按 C D E 会弹出选字的小窗，写不了音。
    键盘在写字的框里才让输入法用，在别的地方就关掉它。"""
    if sys.platform != "win32":
        return
    user, method = ctypes.WinDLL("user32"), ctypes.WinDLL("imm32")
    user.GetFocus.restype = method.ImmAssociateContext.restype = ctypes.c_void_p
    method.ImmAssociateContext.argtypes = ctypes.c_void_p, ctypes.c_void_p
    method.ImmAssociateContextEx.argtypes = ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32
    known = {}                               # 窗口 -> 现在让不让输入法用

    def look():
        window, widget = user.GetFocus(), root.tk.call("focus")
        typing = bool(widget) and root.tk.call("winfo", "class", widget) in ("Entry", "Text", "TEntry", "TCombobox", "Spinbox")
        if window and known.get(window, True) != typing:
            known[window] = typing
            if typing:
                method.ImmAssociateContextEx(window, None, 0x10)         # IACE_DEFAULT：还给它
            else:
                method.ImmAssociateContext(window, None)
    root.bind_all("<FocusIn>", lambda e: root.after_idle(look), add="+")


def certificates():
    """下载声音时用的证书。苹果电脑上，打包好的 Python 找不到系统的证书，所以自己带一份。"""
    if not MAC:
        return None
    import ssl
    import certifi
    return ssl.create_default_context(cafile=certifi.where())


def tell_failure(words):
    """窗口还没打开就出错了，弹出来说一声。"""
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, words, "合唱谱演唱 / Choir Singer", 0x10)
    elif MAC:
        import subprocess
        subprocess.run(["osascript", "-e", "on run words", "-e", 'display alert "合唱谱演唱 / Choir Singer" message (item 1 of words)', "-e", "end run", words])


for kind in tkinter.font.Font, tk.Variable, tk.Image, ImageTk.PhotoImage, Picture:
    _delete_on_main(kind)


def put(half, path):
    """写好的临时文件换成正式的名字。OneDrive 或杀毒软件会把刚写的文件占住一会儿，等一等再试。"""
    for wait in .05, .1, .2, .4, .8, None:
        try:
            return half.replace(path)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def app_folder():
    """存放声音和设置的地方。"""
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ChoirSinger"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ChoirSinger"
    return Path.home() / ".local" / "share" / "choir-singer"


def only_close(window):
    """小窗口的标题栏只留一个关闭按钮（Windows 上 transient 的窗口本来就是这样）。单独最小化以后，它会自己跳回来，而且是黑的；等着回答的窗口最小化了，主窗口就点不动了。要在露出来以前叫。"""
    try:
        if sys.platform == "darwin":
            window.tk.call("::tk::unsupported::MacWindowStyle", "style", window, "document", "closeBox")
    except tk.TclError:
        pass                                 # 别的系统没有这个
    fill_back(window)


def no_black(window, color):
    """Windows 上，窗口变大（最大化、贴边）时新露出来的地方，还有从最小化恢复时的整个窗口，先是黑的，部件再一个一个画上去。

    外面的窗口一直带着底色 color()（像 "#EEF1F7"）：系统一露出新的地方就先涂它，部件盖着的地方不涂，所以不会闪。
    部件只在最小化期间带着底色，恢复以后马上一次画完就去掉。
    """
    if sys.platform != "win32":
        return
    window.update_idletasks()
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    user.GetParent.restype = gdi.CreateSolidBrush.restype = user.SetClassLongPtrW.restype = ctypes.c_void_p
    user.SetClassLongPtrW.argtypes = ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p
    brush, away = [None], []

    def paint(handle, brush):
        user.SetClassLongPtrW(handle, -10, brush)

    def outside():
        """外面的窗口是单独的一类。换了深色、浅色就换一支笔。"""
        old, (red, green, blue) = brush[0], (value >> 8 for value in window.winfo_rgb(color()))
        brush[0] = gdi.CreateSolidBrush(red | green << 8 | blue << 16)
        paint(user.GetParent(ctypes.c_void_p(window.winfo_id())), brush[0])
        if away:
            paint(window.winfo_id(), brush[0])
        if old:
            gdi.DeleteObject(ctypes.c_void_p(old))

    def hidden(event):
        if event.widget is window and not away:
            away.append(True)
            paint(window.winfo_id(), brush[0])

    def shown(event):
        if event.widget is window and away:
            window.update_idletasks()
            user.RedrawWindow(ctypes.c_void_p(user.GetParent(ctypes.c_void_p(window.winfo_id()))), None, None, 0x181)     # 全部重画，马上就画
            window.after(300, done)

    def done():
        if away and window.state() != "iconic":
            paint(window.winfo_id(), None)
            away.clear()
    outside()
    window.bind("<Unmap>", hidden, add="+")
    window.bind("<Map>", shown, add="+")
    return outside


def keep_still(window):
    """Windows 上，外框的大小一变，里面的部件会全部重画一遍，哪怕它们动也没动。让它只画变了的地方；部件自己变了大小会自己重画。"""
    if sys.platform != "win32":
        return
    window.update_idletasks()
    user = ctypes.WinDLL("user32")
    user.GetClassLongPtrW.restype = user.SetClassLongPtrW.restype = ctypes.c_void_p
    user.GetClassLongPtrW.argtypes = ctypes.c_void_p, ctypes.c_int
    user.SetClassLongPtrW.argtypes = ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p
    child = window.winfo_id()                # 所有部件是同一类，改一个就都改了
    user.SetClassLongPtrW(child, -26, (user.GetClassLongPtrW(child, -26) or 0) & ~3)


def in_front():
    """用户正在用的是不是这个软件：切换到别的软件以后就不是了。"""
    if sys.platform == "win32":
        user, owner = ctypes.WinDLL("user32"), ctypes.c_uint32()
        user.GetForegroundWindow.restype = ctypes.c_void_p
        window = user.GetForegroundWindow()
        user.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(owner))
        return window is None or owner.value == os.getpid()                  # 正在切换的一瞬间没有窗口在前面
    if MAC:
        try:
            ask, program = cocoa()
            return ask(ctypes.c_bool, program, b"isActive")
        except (OSError, AttributeError):
            return True
    return True


@lru_cache(1)
def cocoa():
    """苹果电脑：返回 (向系统里的一样东西问一句话的函数, 这个软件)。ask(回答的种类, 问谁, 问什么, 参数的种类, 参数)。"""
    objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
    objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
    send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value

    def ask(kind, thing, name, *given):
        kinds, values = given[::2], given[1::2]
        return ctypes.CFUNCTYPE(kind, ctypes.c_void_p, ctypes.c_void_p, *kinds)(send)(thing, objc.sel_registerName(name), *values)
    return ask, ask(ctypes.c_void_p, objc.objc_getClass(b"NSApplication"), b"sharedApplication")


def paint_all():
    """苹果电脑：把这个软件的每个窗口都重新画一遍。"""
    try:
        ask, program = cocoa()
        windows = ask(ctypes.c_void_p, program, b"windows")
        for i in range(ask(ctypes.c_long, windows, b"count")):
            view = ask(ctypes.c_void_p, ask(ctypes.c_void_p, windows, b"objectAtIndex:", ctypes.c_long, i), b"contentView")
            ask(None, view, b"setNeedsDisplay:", ctypes.c_bool, True)
    except (OSError, AttributeError):
        pass


def fill_back(window):
    """苹果电脑上，主窗口最小化以后再打开，小窗口有时只剩一个空框，里面没有画回来。窗口露出来以后再画几遍。"""
    if MAC:
        window.bind("<Map>", lambda e: e.widget is window and [window._root().after(wait, paint_all) for wait in (80, 400, 1200)], add="+")


def fade_in(window, then=lambda: None, seen=(.3, .6, .85, 1)):
    """很快地淡入，十分之一秒不到。"""
    if window.winfo_exists():
        window.attributes("-alpha", seen[0])
        if seen[1:]:
            window.after(20, fade_in, window, then, seen[1:])
        else:
            then()


def veil(window, then=lambda: None, fade=False):
    """新窗口刚出来时是空的，里面的东西 Windows 一个一个画，看着像一层一层叠上去。先让它透明，里面都画完了再一起露出来。

    在窗口显示以前叫。露出来以后叫 then。fade 是淡入。
    """
    if sys.platform != "win32":
        window.after_idle(*((fade_in, window, then) if fade else (then,)))
        return
    window.attributes("-alpha", 0.0)

    def paint():
        if window.winfo_exists():            # 光等不行：Windows 有空了才来叫画，那时早就露出来了。所以叫它现在就画
            user = ctypes.WinDLL("user32")
            user.GetParent.restype = ctypes.c_void_p
            window.update_idletasks()
            user.RedrawWindow(ctypes.c_void_p(user.GetParent(ctypes.c_void_p(window.winfo_id()))), None, None, 0x181)
            window.after(1, lambda: window.after_idle(lambda: window.after_idle(reveal)))        # 部件都是空闲时画的，排在它们后面

    def reveal():
        if window.winfo_exists():
            fade_in(window, then, *(() if fade else ((1.0,),)))
    window.after(1, paint)


class Curtain:
    """要一下挪动很多部件的时候（藏起底栏、打开音量控制），Windows 一个一个地画，眼睛看得见中间的样子。

    先用一张现在的画面盖住整个窗口，下面都挪好、画完了，再一下拿掉。鼠标和键盘照样能用。
    """
    now = None                               # 正盖着的那一张
    kept = None                              # 窗口大小就要变了，变以前的画面：(图, 宽, 高, 什么时候)

    @classmethod
    def watch(cls, window):
        """窗口要一下子变大变小以前，先把画面留下来：大小一变，系统自己挪旧画面，会挪出两份叠在一起，那时再拍就晚了。"""
        user, gdi, shell, pointer, number = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("comctl32"), ctypes.c_void_p, ctypes.c_int
        user.GetParent.restype = user.GetDC.restype = gdi.CreateCompatibleDC.restype = gdi.CreateCompatibleBitmap.restype = gdi.SelectObject.restype = pointer
        gdi.BitBlt.argtypes = [pointer, number, number, number, number, pointer, number, number, ctypes.c_uint32]
        kind = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, pointer, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t, ctypes.c_size_t, ctypes.c_size_t)
        shell.DefSubclassProc.restype, shell.DefSubclassProc.argtypes = ctypes.c_ssize_t, [pointer, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        shell.SetWindowSubclass.argtypes, shell.RemoveWindowSubclass.argtypes = [pointer, kind, ctypes.c_size_t, ctypes.c_size_t], [pointer, kind, ctypes.c_size_t]
        top = pointer(user.GetParent(pointer(window.winfo_id())))

        def keep(wide, high):
            box, now = (ctypes.c_long * 4)(), (ctypes.c_long * 4)()
            user.GetWindowRect(top, now)
            if user.IsIconic(top) or not user.IsWindowVisible(top) or max(abs(wide - now[2] + now[0]), abs(high - now[3] + now[1])) < 40 or not user.GetClientRect(top, box):
                return
            cls.forget()
            given = pointer(user.GetDC(top))
            copy, picture = pointer(gdi.CreateCompatibleDC(given)), pointer(gdi.CreateCompatibleBitmap(given, box[2], box[3]))
            before = pointer(gdi.SelectObject(copy, picture))
            gdi.BitBlt(copy, 0, 0, box[2], box[3], given, 0, 0, 0x00CC0020)
            gdi.SelectObject(copy, before)
            gdi.DeleteDC(copy)
            user.ReleaseDC(top, given)
            cls.kept = picture, box[2], box[3], time.monotonic()

        def heard(handle, message, wide, long, number, extra):
            """这里不能碰 Tk：它正在等系统回话。"""
            try:
                if message == 0x46 and not cls.now:          # WM_WINDOWPOSCHANGING
                    x, _, across, down, flags = (ctypes.c_int * 5).from_address(long + 2 * ctypes.sizeof(pointer))
                    if not flags & 1 and x > -30000:
                        keep(across, down)
                elif message == 0x82:        # 窗口没有了
                    shell.RemoveWindowSubclass(handle, cls.ear, 1)
            except Exception:                # 拍不到就不盖，不能让窗口动不了
                pass
            return shell.DefSubclassProc(handle, message, wide, long)
        cls.ear = kind(heard)                # 要一直留着，系统随时会来叫
        shell.SetWindowSubclass(top, cls.ear, 1, 0)

    @classmethod
    def forget(cls):
        if cls.kept:
            ctypes.WinDLL("gdi32").DeleteObject(cls.kept[0])
            cls.kept = None

    @classmethod
    def over(cls, window, action):
        """盖着做 action。别的系统本来就是画完一起露出来的，直接做。"""
        if sys.platform == "win32" and cls.now is None and window.winfo_viewable():
            try:
                cls.now = cls(window)
            except (OSError, AttributeError):
                cls.now = None
        try:
            action()
        finally:
            if cls.now and cls.now.window is window:
                cls.now.lift_soon()

    @classmethod
    def resized(cls, window, color, ready=lambda: True):
        """窗口刚刚一下子变大变小（最大化、还原、贴边）：眼前先留着原来的画面，所有部件都摆好、画完，再一次换上。

        盖着的时候主窗口自己什么也不画，每个部件只画最后的样子。color 是露出来的空地方的颜色。ready() 是真的才算摆好了；最多等一秒。
        """
        if cls.now:
            cls.now.close()                  # 盖着的那张是原来大小的
        try:
            cls.now = cover = cls(window, color)
        except (OSError, AttributeError):
            cover = None
        cls.forget()
        user = ctypes.WinDLL("user32")
        user.GetParent.restype = ctypes.c_void_p
        inside, until = ctypes.c_void_p(window.winfo_id()), time.monotonic() + 1
        top = ctypes.c_void_p(user.GetParent(inside))

        def show():
            user.SendMessageW(inside, 0x0B, 1, 0)
            user.RedrawWindow(top, None, None, 0x181)        # 里面的部件全部重画，马上就画
            if cover and cls.now is cover:
                cover.lift_soon()

        def settle(rounds):
            """一层一层地摆：外面的大小定了，里面的才知道自己多大。"""
            done = True
            try:
                window.update_idletasks()
                done = rounds >= 3 and ready() or time.monotonic() > until
            finally:
                if done:
                    show()
                else:
                    window.after(1, settle, rounds + 1)
        user.SendMessageW(inside, 0x0B, 0, 0)            # WM_SETREDRAW：先不画。只管里面，外面的窗口一停，任务栏上的图标就会闪一下
        settle(0)

    def __init__(self, window, color=None):
        """color 是窗口刚变了大小：盖上变以前的画面，多出来的地方涂 color，下面还不能点。"""
        self.window, self.handle, self.waiting = window, None, None
        self.user, self.gdi, self.dwm = (ctypes.WinDLL(name) for name in ("user32", "gdi32", "dwmapi"))
        user, gdi, pointer, number = self.user, self.gdi, ctypes.c_void_p, ctypes.c_int
        for library, names in ((user, ("GetParent", "GetDC", "GetWindow", "CreateWindowExW")), (gdi, ("CreateCompatibleDC", "CreateCompatibleBitmap", "SelectObject", "CreateSolidBrush"))):
            for name in names:
                getattr(library, name).restype = pointer
        user.CreateWindowExW.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32, number, number, number, number, *[pointer] * 4]
        user.UpdateLayeredWindow.argtypes = [*[pointer] * 6, ctypes.c_uint32, pointer, ctypes.c_uint32]
        user.SetWindowPos.argtypes = [pointer, pointer, number, number, number, number, ctypes.c_uint32]
        user.GetWindow.argtypes = [pointer, ctypes.c_uint32]
        gdi.BitBlt.argtypes = [pointer, number, number, number, number, pointer, number, number, ctypes.c_uint32]
        self.top = top = user.GetParent(pointer(window.winfo_id()))
        box, corner = (ctypes.c_long * 4)(), (ctypes.c_long * 2)()
        if not user.GetClientRect(pointer(top), box) or not user.ClientToScreen(pointer(top), corner) or min(box[2:]) < 1:
            raise OSError
        size = (ctypes.c_long * 2)(*box[2:])
        given = user.GetDC(pointer(top))
        copy, picture = gdi.CreateCompatibleDC(pointer(given)), gdi.CreateCompatibleBitmap(pointer(given), *size)
        before = gdi.SelectObject(pointer(copy), pointer(picture))
        try:
            if color and self.kept and time.monotonic() - self.kept[3] < 2:
                red, green, blue = (value >> 8 for value in window.winfo_rgb(color))
                brush, old = pointer(gdi.CreateSolidBrush(red | green << 8 | blue << 16)), pointer(gdi.CreateCompatibleDC(pointer(given)))
                user.FillRect(pointer(copy), (ctypes.c_long * 4)(0, 0, *size), brush)
                held = pointer(gdi.SelectObject(old, self.kept[0]))
                fine = gdi.BitBlt(copy, 0, 0, *self.kept[1:3], old, 0, 0, 0x00CC0020)
                gdi.SelectObject(old, held)
                gdi.DeleteDC(old)
                gdi.DeleteObject(brush)
            else:
                fine = gdi.BitBlt(copy, 0, 0, *size, given, 0, 0, 0x00CC0020)
            # 看得见，但是不接鼠标，不抢键盘，任务栏上也没有
            self.handle = user.CreateWindowExW(0x08080000 | (0 if color else 0x20) | 0x80, "STATIC", None, 0x80000000, *corner, *size, top, None, None, None) if fine else None
            if not self.handle or not user.UpdateLayeredWindow(self.handle, None, corner, size, copy, (ctypes.c_long * 2)(), 0, None, 4):
                raise OSError
            above = user.GetWindow(top, 3)   # 紧挨着主窗口放，不挡住别的小窗口
            user.SetWindowPos(self.handle, above if above != self.handle else None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040 | (0x0004 if above == self.handle else 0))
            self.dwm.DwmFlush()              # 等它真的出现在屏幕上
        except OSError:
            self.close()
            raise
        finally:
            gdi.SelectObject(pointer(copy), pointer(before))
            gdi.DeleteObject(pointer(picture))
            gdi.DeleteDC(pointer(copy))
            user.ReleaseDC(pointer(top), pointer(given))

    def lift_soon(self):
        """下面都画完了再拿掉：Tk 的部件是闲下来时才画的，排在它们后面。"""
        window, soon = self.window, self.window.after_idle
        if self.waiting:
            window.after_cancel(self.waiting)

        def paint():
            self.waiting = None
            window.update_idletasks()
            self.user.RedrawWindow(ctypes.c_void_p(self.top), None, None, 0x180)         # 该画的现在就画
            window.after(1, lambda: soon(lambda: soon(lambda: soon(self.close))))
        self.waiting = window.after(1, paint)
        window.after(1500, self.close)       # 不管怎样都不能一直盖着

    def close(self):
        if self.handle:
            self.dwm.DwmFlush()
            self.user.DestroyWindow(ctypes.c_void_p(self.handle))
            self.handle = None
        if type(self).now is self:
            type(self).now = None


def _threads():
    """这个程序现在有哪些线程（系统里的编号）。不知道就是空的。"""
    if sys.platform == "win32":
        from ctypes import wintypes

        class Entry(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("thread", wintypes.DWORD), ("process", wintypes.DWORD),
                        ("base", wintypes.LONG), ("delta", wintypes.LONG), ("flags", wintypes.DWORD)]
        kernel = ctypes.WinDLL("kernel32")
        kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        found, entry = set(), Entry(size=ctypes.sizeof(Entry))
        shot = wintypes.HANDLE(kernel.CreateToolhelp32Snapshot(4, 0))        # TH32CS_SNAPTHREAD
        more = kernel.Thread32First(shot, ctypes.byref(entry))
        while more:
            if entry.process == os.getpid():
                found.add(entry.thread)
            more = kernel.Thread32Next(shot, ctypes.byref(entry))
        kernel.CloseHandle(shot)
        return found
    return {int(name) for name in os.listdir("/proc/self/task")} if sys.platform.startswith("linux") else set()


@contextmanager
def giving_way():
    """这里面新开的线程都排在后面。Python 自己的线程除外，它们可能在放声音。"""
    before = _threads()
    yield
    give_way(_threads() - before - {thread.native_id for thread in threading.enumerate()})


def open_path(path):
    """用系统默认程序打开文件或文件夹。"""
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if MAC else "xdg-open", str(path)])


def reveal(path):
    """打开文件所在的文件夹，并且选中它。"""
    path = Path(path)
    if not path.exists():
        open_path(path.parent)
    elif sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{path}"')       # 逗号后面的引号要这样写，资源管理器才认得
    elif MAC:
        subprocess.Popen(["open", "-R", str(path)])
    else:
        open_path(path.parent)


def sharp_icon(window, path):
    """Windows：按屏幕放大了多少，给标题栏和任务栏正好那么大的图标。Tk 只给 16 和 32 的，系统再缩放就糊了。"""
    try:
        user = ctypes.WinDLL("user32")
        user.LoadImageW.restype = ctypes.c_void_p
        user.LoadImageW.argtypes = ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint
        user.SendMessageW.argtypes = ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p
        user.GetParent.restype, user.GetParent.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
        user.GetDpiForWindow.argtypes = (ctypes.c_void_p,)
        handle = user.GetParent(window.winfo_id())
        scale = user.GetDpiForWindow(handle) / 96 or 1
        for which, size in ((0, 16), (1, 24)):               # 标题栏的，任务栏的
            icon = user.LoadImageW(None, str(path), 1, round(size * scale), round(size * scale), 0x10)
            if icon:
                user.SendMessageW(handle, 0x80, which, icon)
    except (OSError, AttributeError, tk.TclError):           # 老的 Windows 没有这些：还是原来的图标
        pass


def dress(window):
    """Windows：窗口左上角用软件自己的图标，不是界面库的。"""
    icon = Path(__file__).parent / "data" / "icon.ico"
    window.iconbitmap(str(icon))
    window.after(300, lambda: window.winfo_exists() and sharp_icon(window, icon))
