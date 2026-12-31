"""在真的 Windows 上：最大化、还原、贴边的时候连续截屏，看有没有黑的地方。"""
import ctypes, multiprocessing as mp, os, sys, threading, time
from pathlib import Path
sys.path[:0] = [os.getcwd(), str(Path(__file__).parent)]
os.environ["LOCALAPPDATA"] = str(Path("perf_home").resolve())
V = os.environ.get("VAR", "new")

def grabber(pipe, folder):
    import numpy as np
    from PIL import Image
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    user, gdi, P = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.c_void_p
    user.GetDC.restype = gdi.CreateCompatibleDC.restype = gdi.CreateCompatibleBitmap.restype = gdi.SelectObject.restype = P
    w, h = user.GetSystemMetrics(0), user.GetSystemMetrics(1)
    dc = P(user.GetDC(None)); mem = P(gdi.CreateCompatibleDC(dc)); bmp = P(gdi.CreateCompatibleBitmap(dc, w, h)); gdi.SelectObject(mem, bmp)
    head = (ctypes.c_uint32 * 10)(40, w, ctypes.c_uint32(-h).value, 1 | 32 << 16, 0, 0, 0, 0, 0, 0)
    print("screen", w, h, flush=True); pipe.send("ready")
    while True:
        name = pipe.recv()
        if name is None: return
        begun, shots = time.perf_counter(), []
        while time.perf_counter() - begun < 1.1:
            gdi.BitBlt(mem, 0, 0, w, h, dc, 0, 0, 0x00CC0020)
            a = np.empty((h, w, 4), np.uint8); gdi.GetDIBits(mem, bmp, 0, h, a.ctypes.data_as(P), head, 0)
            shots.append((time.perf_counter() - begun, a))
        black = [float((a[:, :, :3].max(2) <= 3).mean()) for _, a in shots]
        still = black[-1]; worst = max(range(len(black)), key=black.__getitem__)
        print(f"{name:26} frames {len(shots):3} still {still:.3f} worst {black[worst]:.3f} at {shots[worst][0]*1000:.0f} ms, frames with black {sum(b > still + .015 for b in black)}", flush=True)
        keep = sorted({worst} | {k for k, b in enumerate(black) if b > still + .015})[:6]
        for k in keep: Image.fromarray(shots[k][1][:, :, 2::-1]).save(f"{folder}/{V}-{name.replace(' ', '_')}-{shots[k][0]*1000:04.0f}.png")
        pipe.send("done")

if __name__ == "__main__":
    mp.freeze_support(); os.makedirs("shots", exist_ok=True)
    here, there = mp.Pipe(); p = mp.Process(target=grabber, args=(there, "shots"), daemon=True); p.start(); here.recv()
    from choir_singer import app as A
    if V.startswith("old"):
        import old_system
        A.no_black = lambda w, c: (old_system.no_black(w, c), lambda: None)[1]
    from perf_check import write
    write("perf.musicxml", 40)
    A.smooth(); app = A.App(); app.geometry("760x520+60+60")
    def wait(s):
        until = time.time() + s
        while time.time() < until: app.update(); time.sleep(.003)
    app.load_score(Path("perf.musicxml")); wait(15); app.lift(); app.attributes("-topmost", True); wait(1)
    print("open", bool(app.score), "variant", V, flush=True)
    user = ctypes.windll.user32; user.GetParent.restype = ctypes.c_void_p
    top = ctypes.c_void_p(user.GetParent(ctypes.c_void_p(app.winfo_id())))
    if V.endswith("busy"):
        def spin():
            while True: sum(range(3000))
        for _ in range(2): threading.Thread(target=spin, daemon=True).start()
    W, H = user.GetSystemMetrics(0), user.GetSystemMetrics(1)
    go = lambda code: lambda: user.PostMessageW(top, 0x112, code, 0)
    place = lambda x, y, w, h: lambda: user.SetWindowPos(top, None, x, y, w, h, 0x14 | 0x4000)
    for k in range(3):
        for name, act in (("maximize", go(0xF030)), ("restore", go(0xF120)), ("snap left", place(0, 0, W // 2, H - 40)), ("snap wide", place(0, 0, W, H - 40)), ("small", place(60, 60, 760, 520))):
            here.send(f"{name} {k}"); wait(.12); act(); wait(1.3); here.recv(); wait(.3)
    here.send(None); os._exit(0)
