import ctypes, sys
sys.path.insert(0, ".")
import tkinter as tk
kind = sys.argv[1]
from choir_singer.app import App, smooth
from choir_singer.theme import PAGE, shade
def main():
    smooth()
    a = App(); a.geometry("1000x700+60+60")
    a.load_score("examples/evening-wind.musicxml") if False else None
    from pathlib import Path
    a.after(500, lambda: a.load_score(Path("examples/evening-wind.musicxml")))
    a.size = None
    U, G = ctypes.windll.user32, ctypes.windll.gdi32
    U.GetDCEx.restype = G.CreateSolidBrush.restype = ctypes.c_void_p
    top = lambda: U.GetParent(a.winfo_id())
    def fill():
        r = (ctypes.c_long * 4)(0, 0, a.winfo_width(), a.winfo_height())
        c = a.winfo_rgb(shade(PAGE)); brush = G.CreateSolidBrush((c[0] >> 8) | (c[1] & 0xff00) | (c[2] >> 8 << 16))
        dc = U.GetDCEx(a.winfo_id(), None, 2)
        U.FillRect(ctypes.c_void_p(dc), r, ctypes.c_void_p(brush)); U.ReleaseDC(a.winfo_id(), ctypes.c_void_p(dc))
    cover = tk.Frame(a, background=shade(PAGE))
    def resized(e):
        if e.widget is not a or (e.width, e.height) == a.size: return
        a.size = e.width, e.height
        if kind == "idle":
            a.update_idletasks()
        elif kind == "fill":
            fill(); a.update_idletasks()
        elif kind == "cover":
            cover.place(x=0, y=0, width=e.width, height=e.height); tk.Misc.lift(cover); a.update_idletasks()
            a.after(1, lambda: a.after_idle(cover.place_forget))
        elif kind == "redraw":
            U.SendMessageW(top(), 11, 0, 0); a.update_idletasks(); U.SendMessageW(top(), 11, 1, 0)
            U.RedrawWindow(top(), None, None, 0x1 | 0x80 | 0x100)
        elif kind == "redrawfill":
            U.SendMessageW(top(), 11, 0, 0); a.update_idletasks(); U.SendMessageW(top(), 11, 1, 0)
            fill(); U.RedrawWindow(top(), None, None, 0x1 | 0x80 | 0x100)
    a.bind("<Configure>", resized, add="+")
    if kind == "composited":
        a.after(3000, lambda: U.SetWindowLongW(top(), -20, U.GetWindowLongW(top(), -20) | 0x02000000))
    a.mainloop()
if __name__ == "__main__":
    main()
