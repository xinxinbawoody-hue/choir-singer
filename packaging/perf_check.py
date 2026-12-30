"""在真的 Windows 上量：打开各个窗口、播放和渲染的时候，界面停多久。"""
import os, random, sys, threading, time
from pathlib import Path
sys.path.insert(0, os.getcwd())
os.environ["LOCALAPPDATA"] = str(Path("perf_home").resolve())
import numpy as np
from scipy.signal import stft
R = random.Random(1)
def note(p, d, w="", chord=False):
    return f"<note>{'<chord/>' if chord else ''}<pitch><step>{p[0]}</step><octave>{p[1]}</octave></pitch><duration>{d}</duration><voice>1</voice><type>{'quarter' if d == 2 else 'eighth'}</type>" + (f"<lyric><syllabic>single</syllabic><text>{w}</text></lyric>" if w else "") + "</note>"
def bar(low, words, chords=1):
    out = ""
    for _ in range(4 if words else 8):
        d = 2 if words else 1
        ps = R.sample("CDEFGAB", chords)
        out += "".join(note(p + str(low), d, R.choice(("la", "home", "way", "blue")) if words and not i else "", i > 0) for i, p in enumerate(ps))
    return out
def write(path, bars=126):
    parts = ["Soprano", "Alto", "Tenor", "Bass", "SA", "TB", "Piano"]
    x = "<score-partwise version='4.0'><part-list>" + "".join(f"<score-part id='P{i}'><part-name>{n}</part-name></score-part>" for i, n in enumerate(parts)) + "</part-list>"
    for i, n in enumerate(parts):
        x += f"<part id='P{i}'>"
        for m in range(bars):
            four = m // 8 % 2 == 0
            a = "<attributes><divisions>2</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>" if not m else ""
            on = n == "Piano" or four == (i < 4)
            x += f"<measure number='{m + 1}'>{a}" + (bar(4 if i in (0, 1, 4) else 3, n != "Piano", 3 if n == "Piano" else 2 if i > 3 else 1) if on else "<note print-object='no'><rest measure='yes'/><duration>8</duration><voice>1</voice></note>") + "</measure>"
        x += "</part>"
    Path(path).write_text(x + "</score-partwise>", "utf-8")
if __name__ == "__main__":
    import multiprocessing; multiprocessing.freeze_support()
    write("perf.musicxml")
    V = os.environ.get("VAR", "now"); print("variant", V)
    import ctypes
    from choir_singer import system
    if V.startswith("nogive"): system.give_way = lambda *a: None
    if V in ("ms1period", "nogive1p"): ctypes.windll.winmm.timeBeginPeriod(1)
    if V.endswith("main"):
        k = ctypes.windll.kernel32; k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]; k.SetThreadPriority(k.GetCurrentThread(), 2)
    from choir_singer.app import App
    from choir_singer import rehearse, menus
    from choir_singer.player import Player
    from choir_singer.app import smooth; smooth(); sys.setswitchinterval(.0001) if V == 'now' else None; app = App(); app.geometry("1500x900+0+0")
    def wait(s):
        until = time.time() + s
        while time.time() < until:
            app.update(); time.sleep(.005)
    app.load_score(Path("perf.musicxml")); wait(35)
    print("open", bool(app.score), len(app.staff.pages or ()))
    def timed(name, f):
        t = time.perf_counter(); f(); app.update(); a = time.perf_counter() - t; wait(1.2)
        print(f"{name:32} {a * 1000:6.0f} ms", flush=True)
    def shut():
        for name in ("sending", "rehearsal", "sent"):
            w = getattr(app, name, None)
            if w and w.winfo_exists(): w.destroy()
        app.close_marks() if hasattr(app, "close_marks") else None
    def round_(what):
        app.speed.note("== " + what); print("==", what)
        timed("exports", app.show_exports); shut()
        timed("exports again", app.show_exports); shut()
        timed("rehearse", app.open_rehearsal); shut()
        from choir_singer import staffview
        draw = staffview.Glide.draw
        for name, by in (("zoom in", 1.5), ("zoom out", 1 / 1.5)):
            seen = []
            staffview.Glide.draw = lambda self: (draw(self), seen.append(time.perf_counter()))
            t = time.perf_counter(); app.zoom(by); wait(1.2)
            gaps = [(b - a) * 1000 for a, b in zip([t] + seen, seen)] or [0]
            print(f"{name}: first {gaps[0]:.0f} frames {len(gaps)} worst {max(gaps):.0f} total {sum(gaps):.0f} ms", flush=True)
        staffview.Glide.draw = draw
        took = []
        for _ in range(20):
            t = time.perf_counter(); app.staff._scroll("scroll", 60, "units"); app.update(); took.append((time.perf_counter() - t) * 1000); time.sleep(.01)
        print(f"scroll: mean {sum(took) / 20:.0f} worst {max(took):.0f} ms", flush=True)
        timed("nothing", lambda: app.staff.zoom_by(1) if hasattr(app.staff, "zoom_by") else None)
        for view in ("tracks", "numbers", "staff"): timed("view " + view, lambda: app.show_view(view))
        timed("marks", app.staff.open_marks); app.staff.close_marks()
    round_("idle")
    STOP = [False]; DONE = [0]; t0 = time.time()
    def burn():
        from choir_singer.system import give_way
        give_way(); x = np.random.rand(400_000).astype(np.float32)
        while not STOP[0]:
            stft(x, nperseg=2048); s = 0
            for k in range(20000): s += k * k
            DONE[0] += 1
    for _ in range(4): threading.Thread(target=burn, daemon=True).start()
    d0 = DONE[0]; t0 = time.time(); wait(4); print("background rounds/s idle ui", round((DONE[0] - d0) / (time.time() - t0), 1))
    round_("singing")
    began = time.time()
    Player.seconds = property(lambda self: (time.time() - began) % 200)
    app.player.playing = True
    def mix():
        at = 0
        while not STOP[0]:
            app.mixer.block(at % 5_000_000, 1024); at += 1024; time.sleep(.01)
    threading.Thread(target=mix, daemon=True).start()
    round_("singing and playing")
    wait(1); STOP[0] = True; app.speed.note("== only playing"); wait(1)
    print("\n".join(app.speed.lines)); sys.stdout.flush(); os._exit(0)
