"""苹果电脑的高清屏上，Tk 8.6 的图片会被放大一倍、变模糊。这里给 Tk 加一种图片，直接用系统画，一个点有几个像素就画几个。

只用系统和 Tk 自带的功能，不用另外编译。结构的样子见 Tk 8.6 的 tkMacOSXInt.h 和 tk.h。
"""
import _tkinter
import ctypes
import ctypes.util
from ctypes import CFUNCTYPE, POINTER, Structure, c_char_p, c_double, c_int, c_long, c_size_t, c_uint32, c_void_p

PIXMAP = 0x10
NAME = b"choirsharp"


class Rect(Structure):
    _fields_ = [(k, c_double) for k in ("x", "y", "wide", "high")]


class Turn(Structure):
    _fields_ = [(k, c_double) for k in ("a", "b", "c", "d", "x", "y")]


class Drawable(Structure):                   # TkWindowPrivate
    pass


Drawable._fields_ = [("window", c_void_p), ("view", c_void_p), ("context", c_void_p), ("left", c_int), ("top", c_int), ("wide", c_double),
                     ("high", c_double), ("seen", c_void_p), ("above", c_void_p), ("part", c_void_p), ("count", c_int),
                     ("toplevel", POINTER(Drawable)), ("fill", c_double * 4), ("flags", c_int)]

CREATE = CFUNCTYPE(c_int, c_void_p, c_char_p, c_int, c_void_p, c_void_p, c_void_p, POINTER(c_void_p))
GET = CFUNCTYPE(c_void_p, c_void_p, c_void_p)
DISPLAY = CFUNCTYPE(None, c_void_p, c_void_p, POINTER(Drawable), c_int, c_int, c_int, c_int, c_int, c_int)
FREE = CFUNCTYPE(None, c_void_p, c_void_p)
DELETE = CFUNCTYPE(None, c_void_p)


class Kind(Structure):                       # Tk_ImageType
    _fields_ = [("name", c_char_p), ("create", CREATE), ("get", GET), ("display", DISPLAY), ("free", FREE), ("delete", DELETE),
                ("postscript", c_void_p), ("next", c_void_p), ("reserved", c_void_p)]


class Mac:
    """要用到的系统功能，只准备一次。"""

    def __init__(self):
        load = lambda name: ctypes.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")
        self.tk, self.cg, self.cf, self.carbon = ctypes.CDLL(_tkinter.__file__), load("CoreGraphics"), load("CoreFoundation"), load("Carbon")
        self.objc = ctypes.CDLL("/usr/lib/libobjc.dylib")
        self.objc.objc_getClass.restype = self.objc.sel_registerName.restype = c_void_p
        self.objc.objc_getClass.argtypes = self.objc.sel_registerName.argtypes = [c_char_p]
        self.send = ctypes.cast(self.objc.objc_msgSend, c_void_p).value
        self.names = {}
        for lib, name, back, *kinds in (
                (self.tk, "Tk_CreateImageType", None, c_void_p), (self.tk, "Tk_ImageChanged", None, c_void_p, *[c_int] * 6),
                (self.cf, "CFDataCreate", c_void_p, c_void_p, c_char_p, c_long), (self.cf, "CFRelease", None, c_void_p),
                (self.cg, "CGDataProviderCreateWithCFData", c_void_p, c_void_p), (self.cg, "CGColorSpaceCreateDeviceRGB", c_void_p),
                (self.cg, "CGImageCreate", c_void_p, *[c_size_t] * 5, c_void_p, c_uint32, c_void_p, c_void_p, c_int, c_int),
                (self.cg, "CGContextSaveGState", None, c_void_p), (self.cg, "CGContextRestoreGState", None, c_void_p),
                (self.cg, "CGContextConcatCTM", None, c_void_p, Turn), (self.cg, "CGContextClipToRect", None, c_void_p, Rect),
                (self.cg, "CGContextEOClip", None, c_void_p), (self.cg, "CGContextDrawImage", None, c_void_p, Rect, c_void_p),
                (self.carbon, "HIShapeReplacePathInCGContext", c_int, c_void_p, c_void_p)):
            function = getattr(lib, name)
            function.restype, function.argtypes = back, kinds
            setattr(self, name, function)

    def ask(self, kind, thing, name):
        if name not in self.names:
            self.names[name] = self.objc.sel_registerName(name)
        return CFUNCTYPE(kind, c_void_p, c_void_p)(self.send)(thing, self.names[name])


mac = kind = None
pictures = {}                                # Tk 给的编号 -> Sharp；0 是正在新建的


def _create(interp, name, count, words, kind, master, data):
    picture = pictures.pop(0)
    picture.master = master
    pictures[master] = picture
    data[0] = master
    return 0


def _display(master, screen, drawable, from_x, from_y, wide, high, x, y):
    picture, window = pictures.get(master), drawable.contents
    if not picture or not picture.image:
        return
    if window.flags & PIXMAP:
        context, height, left, top, shape = window.context, window.high, 0, 0, None
    else:
        # 只有系统叫窗口画的时候才能画。别的时候 Tk 已经记下这里要重画，过一会儿会再来
        view = mac.ask(c_void_p, mac.objc.objc_getClass(b"NSView"), b"focusView")
        top_level = window.toplevel.contents.view if window.toplevel else window.view
        current = mac.ask(c_void_p, mac.objc.objc_getClass(b"NSGraphicsContext"), b"currentContext")
        if not view or not current or top_level and view != top_level:
            return
        context, height = mac.ask(c_void_p, current, b"CGContext"), mac.ask(Rect, view, b"bounds").high
        left, top, shape = window.left, window.top, window.part or window.seen
    if not context:
        return
    mac.CGContextSaveGState(context)
    mac.CGContextConcatCTM(context, Turn(1, 0, 0, -1, 0, height))
    if shape:                                # 别的部件盖着的地方不画
        mac.HIShapeReplacePathInCGContext(shape, context)
        mac.CGContextEOClip(context)
    mac.CGContextClipToRect(context, Rect(left + x, top + y, wide, high))
    mac.CGContextConcatCTM(context, Turn(1, 0, 0, -1, left + x - from_x, top + y - from_y + picture.high))
    mac.CGContextDrawImage(context, Rect(0, 0, picture.wide, picture.high), picture.image)
    mac.CGContextRestoreGState(context)


def _delete(master):
    picture = pictures.pop(master, None)
    if picture:
        picture.forget()


def ready(tk):
    """能不能用这种图片。第一次叫时准备好。"""
    global mac, kind
    if kind is None:
        kind = False
        version = tk.call("info", "patchlevel")
        if str(version).startswith("8.6."):
            try:
                mac = Mac()
            except (OSError, AttributeError):
                return False
            made = Kind(NAME, CREATE(_create), GET(lambda window, master: master), DISPLAY(_display), FREE(lambda *a: None), DELETE(_delete))
            mac.Tk_CreateImageType(ctypes.byref(made))
            kind = made                      # Tk 一直用着它，不能收回去
    return bool(kind)


class Sharp:
    """一张图片。wide 和 high 是占屏幕上多少个点。"""

    def __init__(self, tk, picture, dense):
        self.tk, self.image, self.master = tk, None, None
        self._take(picture, dense)
        pictures[0] = self
        self.name = str(tk.call("image", "create", NAME.decode()))
        self._changed()

    def paste(self, picture, dense):
        self._take(picture, dense)
        self._changed()

    def _take(self, picture, dense):
        self.forget()
        clear = picture.mode == "RGBA"
        size, picture = picture.size, picture if clear else picture.convert("RGBX")
        self.wide, self.high = size[0] // dense, size[1] // dense
        dots = picture.tobytes()
        data = mac.CFDataCreate(None, dots, len(dots))
        source, colors = mac.CGDataProviderCreateWithCFData(data), mac.CGColorSpaceCreateDeviceRGB()
        self.image = mac.CGImageCreate(*size, 8, 32, size[0] * 4, colors, 3 if clear else 5, source, None, 0, 0)
        for thing in data, source, colors:
            mac.CFRelease(thing)

    def _changed(self):
        mac.Tk_ImageChanged(self.master, 0, 0, self.wide, self.high, self.wide, self.high)

    def forget(self):
        if self.image:
            mac.CFRelease(self.image)
            self.image = None
