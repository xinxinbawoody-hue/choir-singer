"""只在苹果电脑上：叫窗口按两倍的清晰度画一遍，看谱子和按钮上的图案是不是真的清楚。

python packaging/sharp_check.py 谱子 文件夹
"""
import ctypes
import os
import sys
import time
from pathlib import Path

os.environ["CHOIR_SINGER_DENSITY"] = "2"                 # 换不成高清屏的时候也照样画两倍
sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]


def fine_screen():
    """把屏幕换成高清的模式（一个点四个像素），有就换。"""
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    P, L = ctypes.c_void_p, ctypes.c_long
    for lib, name, back, *kinds in ((cg, "CGMainDisplayID", ctypes.c_uint32), (cg, "CGDisplayCopyAllDisplayModes", P, ctypes.c_uint32, P),
                                    (cg, "CGDisplayModeGetWidth", ctypes.c_size_t, P), (cg, "CGDisplayModeGetPixelWidth", ctypes.c_size_t, P),
                                    (cg, "CGDisplayModeGetHeight", ctypes.c_size_t, P), (cg, "CGDisplaySetDisplayMode", ctypes.c_int, ctypes.c_uint32, P, P),
                                    (cf, "CFArrayGetCount", L, P), (cf, "CFArrayGetValueAtIndex", P, P, L),
                                    (cf, "CFDictionaryCreate", P, P, P, P, L, P, P)):
        getattr(lib, name).restype, getattr(lib, name).argtypes = back, kinds
    names = (P * 1)(P.in_dll(cg, "kCGDisplayShowDuplicateLowResolutionModes"))
    values = (P * 1)(P.in_dll(cf, "kCFBooleanTrue"))
    wish = cf.CFDictionaryCreate(None, names, values, 1, None, None)
    screen = cg.CGMainDisplayID()
    modes = cg.CGDisplayCopyAllDisplayModes(screen, wish)
    modes = [cf.CFArrayGetValueAtIndex(modes, i) for i in range(cf.CFArrayGetCount(modes))]
    look = lambda m: (cg.CGDisplayModeGetWidth(m), cg.CGDisplayModeGetHeight(m), cg.CGDisplayModeGetPixelWidth(m))
    print("modes", sorted({look(m) for m in modes}), flush=True)
    fine = [m for m in modes if look(m)[2] == 2 * look(m)[0]]
    if fine:
        best = max(fine, key=look)
        print("fine screen", look(best), cg.CGDisplaySetDisplayMode(screen, best, None), flush=True)
        time.sleep(3)


def main(score, folder):
    fine_screen()
    from choir_singer import app as A, sharp
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    A.i18n.load()
    a = A.App()

    def until(done, seconds=30):
        end = time.time() + seconds
        while not done() and time.time() < end:
            a.update()
            time.sleep(.004)
    a.geometry(f"{min(1000, a.winfo_screenwidth() - 20)}x{min(640, a.winfo_screenheight() - 60)}+10+30")
    until(lambda: False, 2)
    a.load_score(Path(score))
    until(lambda: getattr(a, "score", None) and hasattr(a, "staff") and a.staff.pages and all(a.staff.pages))
    until(lambda: False, 2)
    a.lift()
    print("tk", a.tk.call("info", "patchlevel"), "sharp", bool(a.staff.photo.native), len(sharp.pictures), flush=True)
    mac = sharp.mac
    objc, ask = mac.objc, mac.ask
    send = lambda back, thing, name, *pairs: ctypes.CFUNCTYPE(back, ctypes.c_void_p, ctypes.c_void_p, *[k for k, _ in pairs])(mac.send)(
        thing, objc.sel_registerName(name), *[v for _, v in pairs])
    P, L, B, D = ctypes.c_void_p, ctypes.c_long, ctypes.c_bool, ctypes.c_double
    string = lambda words: send(P, objc.objc_getClass(b"NSString"), b"stringWithUTF8String:", (ctypes.c_char_p, words))

    def big():
        application = ask(P, objc.objc_getClass(b"NSApplication"), b"sharedApplication")
        windows = ask(P, application, b"windows")
        for i in range(ask(L, windows, b"count")):
            window = send(P, windows, b"objectAtIndex:", (L, i))
            view = ask(P, window, b"contentView")
            box = ask(sharp.Rect, view, b"bounds")
            if box.wide > 700:
                break
        wide, high = int(box.wide), int(box.high)
        rep = send(P, ask(P, objc.objc_getClass(b"NSBitmapImageRep"), b"alloc"),
                   b"initWithBitmapDataPlanes:pixelsWide:pixelsHigh:bitsPerSample:samplesPerPixel:hasAlpha:isPlanar:colorSpaceName:bytesPerRow:bitsPerPixel:",
                   (P, None), (L, wide * 2), (L, high * 2), (L, 8), (L, 4), (B, True), (B, False), (P, string(b"NSDeviceRGBColorSpace")), (L, 0), (L, 0))

        class Size(ctypes.Structure):
            _fields_ = [("wide", D), ("high", D)]
        send(None, rep, b"setSize:", (Size, Size(box.wide, box.high)))
        send(None, view, b"cacheDisplayInRect:toBitmapImageRep:", (sharp.Rect, box), (P, rep))
        data = send(P, rep, b"representationUsingType:properties:", (L, 4), (P, ask(P, objc.objc_getClass(b"NSDictionary"), b"dictionary")))
        return ctypes.string_at(ask(P, data, b"bytes"), ask(L, data, b"length"))
    for look in "light", "dark":
        a.choose_look(look)
        until(lambda: False, 2)
        told = []
        drawing = sharp.mac.CGContextDrawImage
        get = sharp.mac.cg.CGContextGetCTM
        get.restype, get.argtypes = sharp.Turn, [ctypes.c_void_p]

        def draw(context, box, image):
            told.append((get(context).a, box.wide, box.high))
            drawing(context, box, image)
        sharp.mac.CGContextDrawImage = draw
        (folder / f"{look}.png").write_bytes(big())
        print(look, "drawn", told, flush=True)
        told.clear()
        a.staff._show(fresh=True)
        until(lambda: False, .3)
        print(look, "redrawn", told, flush=True)
        sharp.mac.CGContextDrawImage = drawing
        os.system(f"screencapture -x '{folder}/{look}-screen.png'")
    began = time.time()
    for _ in range(20):
        a.staff._show(fresh=True)
        a.update()
    print("20 redraws", round(time.time() - began, 2), "s", flush=True)
    a.staff.set_zoom(1.5)
    until(lambda: False, 1.5)
    a.staff.canvas.create_window(300, 200, window=A.tk.Entry(a.staff.canvas), anchor="nw", tags="try")     # 盖在上面的部件不能被图片盖掉
    until(lambda: False, .5)
    a.staff._show(fresh=True)
    until(lambda: False, .5)
    (folder / "zoomed.png").write_bytes(big())
    os.system(f"screencapture -x '{folder}/zoomed-screen.png'")
    os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
