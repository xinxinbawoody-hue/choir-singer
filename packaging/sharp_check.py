"""只在苹果电脑上：叫窗口按两倍的清晰度画一遍，看谱子和按钮上的图案是不是真的清楚。

python packaging/sharp_check.py 谱子 文件夹
"""
import ctypes
import multiprocessing
import os
import sys
import time
from pathlib import Path

os.environ["CHOIR_SINGER_DENSITY"] = "2"                 # 换不成高清屏的时候也照样画两倍
sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]


def second_screen():
    """接上一块虚拟的高清屏（一个点四个像素），返回它的左上角和编号。只在检查时用，软件自己不用。"""
    from choir_singer import sharp
    mac = sharp.Mac()
    cg, objc = mac.cg, mac.objc
    P, U, D = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_double

    class Size(ctypes.Structure):
        _fields_ = [("wide", D), ("high", D)]

    def send(back, thing, name, *pairs):
        return ctypes.CFUNCTYPE(back, P, P, *[k for k, _ in pairs])(mac.send)(thing, objc.sel_registerName(name), *[v for _, v in pairs])
    new = lambda name: send(P, objc.objc_getClass(name), b"alloc")
    about = send(P, new(b"CGVirtualDisplayDescriptor"), b"init")
    queue = ctypes.addressof(ctypes.c_char.in_dll(ctypes.CDLL(None), "_dispatch_main_q"))
    send(None, about, b"setQueue:", (P, queue))
    send(None, about, b"setName:", (P, send(P, objc.objc_getClass(b"NSString"), b"stringWithUTF8String:", (ctypes.c_char_p, b"Fine"))))
    for name, value in (b"setMaxPixelsWide:", 2560), (b"setMaxPixelsHigh:", 1600), (b"setProductID:", 1), (b"setVendorID:", 1), (b"setSerialNum:", 1):
        send(None, about, name, (U, value))
    send(None, about, b"setSizeInMillimeters:", (Size, Size(300, 190)))
    screen = send(P, new(b"CGVirtualDisplay"), b"initWithDescriptor:", (P, about))
    mode = send(P, new(b"CGVirtualDisplayMode"), b"initWithWidth:height:refreshRate:", (U, 1280), (U, 800), (D, 60))
    settings = send(P, new(b"CGVirtualDisplaySettings"), b"init")
    send(None, settings, b"setHiDPI:", (U, 1))
    send(None, settings, b"setModes:", (P, send(P, objc.objc_getClass(b"NSArray"), b"arrayWithObject:", (P, mode))))
    print("virtual screen", bool(screen), send(ctypes.c_bool, screen, b"applySettings:", (P, settings)), flush=True)
    number = send(U, screen, b"displayID")
    time.sleep(3)
    cg.CGDisplayBounds.restype, cg.CGDisplayBounds.argtypes = sharp.Rect, [U]
    box = cg.CGDisplayBounds(number)
    print("bounds", box.x, box.y, box.wide, box.high, flush=True)
    return round(box.x), round(box.y)


def main(score, folder):
    left, top = second_screen()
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
    a.geometry(f"1100x700+{left + 20}+{top + 30}")
    until(lambda: False, 2)
    a.load_score(Path(score))
    until(lambda: getattr(a, "score", None) and hasattr(a, "staff") and a.staff.pages and all(a.staff.pages))
    until(lambda: False, 2)
    a.lift()
    print("tk", a.tk.call("info", "patchlevel"), "sharp", bool(a.staff.photo.native), len(sharp.pictures), flush=True)
    a.geometry(f"+{left + 20}+{top + 30}")
    until(lambda: False, 1)
    from choir_singer.system import density
    os.environ.pop("CHOIR_SINGER_DENSITY")
    density.cache_clear()
    print("density here", density(), "window at", a.winfo_rootx(), a.winfo_rooty(), flush=True)
    os.environ["CHOIR_SINGER_DENSITY"] = "2"
    density.cache_clear()

    def shoot(name):
        for screen in 1, 2:
            os.system(f"screencapture -x -D{screen} '{folder}/{name}-{screen}.png'")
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
        a.staff._show(fresh=True)
        until(lambda: False, .3)
        print(look, "redrawn", told, flush=True)
        sharp.mac.CGContextDrawImage = drawing
        shoot(look)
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
    shoot("zoomed")
    os._exit(0)


if __name__ == "__main__":
    multiprocessing.freeze_support()         # 打包以后，帮忙的进程也从这里开始
    main(*sys.argv[1:])
