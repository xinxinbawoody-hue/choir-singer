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
    def zooms(k=0):
        import time
        if not a.score or not a.staff.pages or a.staff.busy: a.after(300, zooms); return
        q = []
        for i in range(12):
            t = time.time(); a.staff.set_zoom(1.15 if i < 6 else 1 / 1.15, (300, 200)); a.staff.canvas.after_cancel(a.staff.zooming); a.staff._rescale((300, 200)); a.update_idletasks(); q.append(round((time.time() - t) * 1000))
        r = []
        for i in range(12):
            t = time.time(); a.staff._scroll("scroll", 60, "units"); a.update_idletasks(); r.append(round((time.time() - t) * 1000))
        a.speed.note(f"zoom {q} scroll {r} {a.staff.canvas.winfo_width()}x{a.staff.canvas.winfo_height()}"); a.speed.save()
    a.after(9000, zooms)
    a.mainloop()
if __name__ == "__main__":
    main()
