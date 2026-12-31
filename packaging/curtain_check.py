"""最大化、还原的时候连续截屏：中间有几张半成品。"""
import ctypes, multiprocessing as mp, os, sys, threading, time
from pathlib import Path
sys.path[:0] = [os.getcwd(), str(Path(__file__).parent)]
os.environ["LOCALAPPDATA"] = str(Path("perf_home").resolve())
V = os.environ.get("VAR", "new")
SLOW = V.endswith("slow")

def spin():
    k = ctypes.WinDLL("kernel32"); k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetProcessAffinityMask(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.c_size_t(1))
    while True: sum(range(3000))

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
        while time.perf_counter() - begun < 3.4:
            gdi.BitBlt(mem, 0, 0, w, h, dc, 0, 0, 0x00CC0020)
            a = np.empty((h, w, 4), np.uint8); gdi.GetDIBits(mem, bmp, 0, h, a.ctypes.data_as(P), head, 0)
            if not shots or (a != shots[-1][1]).any(): shots.append((time.perf_counter() - begun, a))
        end = shots[-1][1][:, :, :3].astype(np.int16)
        off = [float((abs(a[:, :, :3].astype(np.int16) - end).max(2) > 8).mean()) for _, a in shots]
        print(f"{name:12} " + " ".join(f"{t*1000:.0f}:{o:.3f}" for (t, _), o in zip(shots, off)), flush=True)
        if name.endswith("1"):
            keep = [k for k in range(len(shots)) if k in (0, len(shots) - 1) or off[k] > .003][:9]
            sheet = Image.new("RGB", (w // 2 * 3, h // 2 * ((len(keep) + 2) // 3)))
            for j, k in enumerate(keep): sheet.paste(Image.fromarray(shots[k][1][:, :, 2::-1]).resize((w // 2, h // 2)), (w // 2 * (j % 3), h // 2 * (j // 3)))
            sheet.save(f"{folder}/{V}-{name.replace(' ', '_')}.png")
        pipe.send("done")

if __name__ == "__main__":
    mp.freeze_support(); os.makedirs("shots", exist_ok=True)
    here, there = mp.Pipe(); p = mp.Process(target=grabber, args=(there, "shots"), daemon=True); p.start(); here.recv()
    from choir_singer import app as A
    if V.startswith("old"):
        import old_grown
        A.App._grown = old_grown._grown
    from perf_check import write
    write("perf.musicxml", 40)
    A.smooth(); app = A.App(); app.geometry("760x520+40+40")
    def wait(s):
        until = time.time() + s
        while time.time() < until: app.update(); time.sleep(.001)
    app.load_score(Path("perf.musicxml")); wait(12); app.lift(); app.attributes("-topmost", True); wait(.5); app.attributes("-topmost", False); app.focus_force(); wait(.5)
    print("open", bool(app.score), "variant", V, flush=True)
    user = ctypes.windll.user32; user.GetParent.restype = ctypes.c_void_p
    top = ctypes.c_void_p(user.GetParent(ctypes.c_void_p(app.winfo_id())))
    if SLOW:                                 # 每个部件要画好几毫秒的电脑
        app.bind_all("<Expose>", lambda e: time.sleep(.001), add="+")
        def hog():
            while True: sum(range(3000))
        for _ in range(1): threading.Thread(target=hog, daemon=True).start()
        wait(2)
    from choir_singer.system import Curtain
    born, gone, grown = Curtain.__init__, Curtain.close, A.App._grown
    clock = lambda: f"{(time.perf_counter() - T[0]) * 1000:.0f}"
    T, notes = [0], []
    def init(self, *a):
        b, c = (ctypes.c_long * 4)(), (ctypes.c_long * 4)()
        user.GetClientRect(top, b); user.GetWindowRect(top, c); i = (ctypes.c_long * 4)(); user.GetWindowRect(ctypes.c_void_p(app.winfo_id()), i)
        notes.append(f"cover {clock()} client {list(b)[2:]} window {list(c)} inside {list(i)} was {app.was} zoomed {user.IsZoomed(top)} seen {user.IsWindowVisible(top)}")
        try: born(self, *a); notes.append(f"up {clock()}")
        except Exception as e: notes.append(f"{e!r} {ctypes.get_last_error()}"); raise
    def close(self): notes.append("off " + clock()); gone(self)
    Curtain.__init__, Curtain.close = init, close
    shut = Curtain.close
    app.bind("<Configure>", lambda e: e.widget is app and notes.append(f"configure {e.width}x{e.height} " + clock()), add="+")
    go = lambda code: lambda: user.PostMessageW(top, 0x112, code, 0)
    for k in range(2):
        for name, act in (("maximize", go(0xF030)), ("restore", go(0xF120))):
            here.send(f"{name} {k}"); wait(.12); T[0] = time.perf_counter(); notes.clear(); act(); wait(3.5); here.recv(); wait(.3)
            print("  visible", bool(user.IsWindowVisible(top)), "after act:", *notes, flush=True)
    # 盖着的时候又变大小、最小化再恢复、关掉
    for act in (go(0xF030), go(0xF120), go(0xF030), go(0xF020), go(0xF120), go(0xF120)): act(); wait(.25)
    wait(3); inside = ctypes.c_void_p(app.winfo_id()); print("  visible after all", bool(user.IsWindowVisible(inside)), app.state(), Curtain.now, Curtain.kept, flush=True)
    here.send(None); app.destroy(); print("  visible: closed", flush=True); os._exit(0)
