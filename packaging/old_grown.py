from choir_singer.app import *
from choir_singer.app import shade
def _grown(self, event):
    """窗口一下子变大很多（最大化）时，Windows 会先把新露出来的地方涂黑，再等各个部件一个一个画上去。

    所以先把整块涂成底色，部件都摆好以后一次画完。慢慢拖着边改大小的时候不用。
    """
    if event.widget is not self or self.was == (event.width, event.height):
        return
    before, self.was = self.was, (event.width, event.height)
    if before is None or event.width - before[0] < 200 and event.height - before[1] < 200:
        return
    import ctypes
    from ctypes import wintypes
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    user.GetParent.restype = user.GetDCEx.restype = gdi.CreateSolidBrush.restype = ctypes.c_void_p
    inside = ctypes.c_void_p(self.winfo_id())
    window = ctypes.c_void_p(user.GetParent(inside))
    user.SendMessageW(window, 0x0B, 0, 0)            # WM_SETREDRAW：先不画
    try:
        self.update_idletasks()
    finally:
        user.SendMessageW(window, 0x0B, 1, 0)
    red, green, blue = (value >> 8 for value in self.winfo_rgb(shade(PAGE)))
    brush, canvas = ctypes.c_void_p(gdi.CreateSolidBrush(red | green << 8 | blue << 16)), ctypes.c_void_p(user.GetDCEx(inside, None, 2))
    user.FillRect(canvas, ctypes.byref(wintypes.RECT(0, 0, event.width, event.height)), brush)
    user.ReleaseDC(inside, canvas)
    gdi.DeleteObject(brush)
    user.RedrawWindow(window, None, None, 0x181)     # 里面的部件全部重画，马上就画

