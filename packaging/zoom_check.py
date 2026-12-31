"""检查放大缩小跟不跟手：转滚轮多久看见第一帧，每一帧多久。shots 里存动画中间和停下来以后的画面，应该一样。

    python packaging/zoom_check.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    folder = tempfile.mkdtemp()
    for key in ("LOCALAPPDATA", "HOME", "XDG_DATA_HOME", "CHOIR_SINGER_VOICES"):
        os.environ[key] = folder
    os.environ["CHOIR_SINGER_NO_CARD"] = "1"
    sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]
    from PIL import ImageChops, ImageGrab

    from choir_singer import app as program, i18n, staffview
    from choir_singer.engraving import hurry
    from stutter_check import long_score
    i18n.current = "zh"
    hurry()
    program.smooth()
    app = program.App()
    app.geometry(f"{app.winfo_screenwidth() - 20}x{app.winfo_screenheight() - 90}+0+0")
    score = Path(folder) / "长.musicxml"
    long_score(score)
    app.load_score(score)

    def wait(seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            app.update()
            time.sleep(.002)
    wait(60, lambda: app.score and app.staff.pages and app.staff.pages[0].words)
    wait(4)
    view, shots, direct = app.staff, ROOT / "shots", staffview.put_pixels
    shots.mkdir(exist_ok=True)
    for name, put in (("through Tk", lambda *_: False), ("as shipped", direct)):          # 前一种只有第一帧颜色不对，不影响计时
        staffview.put_pixels, app.speed.lines = put, []
        for turns, gap in ((1, 1), (6, .06)):
            for way in (1, -1):
                for _ in range(turns):
                    view._turn(way, (400, 300))
                    wait(gap)
                wait(1.2)
        lines = [line for line in app.speed.lines if "zoomed" in line]
        print(name, *lines, sep="\n", flush=True)
    app.focus_force()
    view._turn(1, (400, 300))
    wait(3, lambda: view.glide and view.glide.rested)
    c = view.canvas
    box = c.winfo_rootx(), c.winfo_rooty(), c.winfo_rootx() + c.winfo_width(), c.winfo_rooty() + c.winfo_height()
    grab = lambda: ImageGrab.grab(box, xdisplay=os.environ.get("DISPLAY")) if sys.platform.startswith("linux") else ImageGrab.grab(box)
    moving = grab()
    wait(1.5)
    still = grab()
    moving.save(shots / "moving.png")
    still.save(shots / "still.png")
    apart = sum(ImageChops.difference(moving, still).convert("L").histogram()[120:])          # 停下来时会对齐到整点，边上深浅差一点；颜色或位置错了才会差这么多
    print("points that differ between the last frame and the page at rest:", apart, "of", moving.width * moving.height)
    app.destroy()
    raise SystemExit(apart > moving.width * moving.height * .02)


if __name__ == "__main__":
    main()
