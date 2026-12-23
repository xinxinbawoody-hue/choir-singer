import multiprocessing
import sys


def show_problem():
    """没有黑色窗口，出错了要弹出来说，不然像是什么都没发生。"""
    import traceback
    words = traceback.format_exc()
    if sys.stderr:                           # 用 pythonw 打开时没有它
        sys.stderr.write(words)
    if sys.platform == "win32" and "--render" not in sys.argv:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "软件没有打开，请把下面的内容发给开发者。\nChoir Singer could not start.\n\n" + words[-1500:],
                                         "合唱谱演唱 / Choir Singer", 0x10)
    raise SystemExit(1)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        from choir_singer.app import main
        main()
    except Exception:
        show_problem()
