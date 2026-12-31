import os, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
def main():
    folder = tempfile.mkdtemp()
    for key in ("LOCALAPPDATA", "HOME", "XDG_DATA_HOME", "CHOIR_SINGER_VOICES"):
        os.environ[key] = folder
    os.environ["CHOIR_SINGER_NO_CARD"] = "1"
    sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]
    from PIL import ImageGrab
    from choir_singer import app as program, i18n, menus, paper, heading, advanced
    from choir_singer.engraving import hurry
    i18n.current = "zh"
    hurry()
    program.smooth()
    app = program.App()
    app.geometry("1500x930+100+20")
    app.load_score(ROOT / "examples" / "evening-wind.musicxml")
    def wait(seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            app.update(); time.sleep(.002)
    wait(60, lambda: app.score and app.staff.pages and app.staff.pages[0].words)
    wait(3)
    shots = ROOT / "shots"; shots.mkdir(exist_ok=True)
    import tkinter as tk
    print("windows", sys.getwindowsversion(), flush=True)
    for name, go in (("export", app.show_exports), ("transpose", app.staff.change_transpose if hasattr(app.staff, "change_transpose") else app.show_exports), ("find", app.find_command if hasattr(app, "find_command") else app.show_exports)):
        before = set(app.winfo_children())
        start = time.monotonic()
        try:
            go()
        except Exception as error:
            print("zoomed", name, repr(error)); continue
        new = [w for w in app.winfo_children() if w not in before and isinstance(w, tk.Toplevel)]
        if not new:
            print("zoomed none", name); continue
        box = new[-1]
        wait(3, lambda: box.winfo_viewable() and float(box.attributes("-alpha")) > .98)
        print("zoomed", name, round((time.monotonic() - start) * 1000), "ms", flush=True)
        wait(.6)
        ImageGrab.grab().save(shots / f"{name}.png")
        box.destroy()
        wait(.3)
    app.destroy()
if __name__ == "__main__":
    main()
