"""检查卡不卡：一边放一边做常做的事，量界面停了多久、声音断了几次。

    python packaging/stutter_check.py [slow]

没有声卡也能跑（假的声卡按时来拿声音），声库是假的，但是照样费处理器；钢琴音源是现做的，和好的音源差不多大。
加上 slow 就另外有几个线程、几个进程一直抢处理器，像一台慢的电脑。界面停得太久或者声音断了，就算不通过。
"""
import copy
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
MOST = 1.2 if "slow" in sys.argv else .4     # 做一件事界面最多停多少秒
SIZE = int(os.environ.get("CHOIR_SINGER_CHECK_MB", 600))


def big_soundfont(path):
    """只有一个采样的 SF2，采样很长。"""
    import numpy as np
    chunk = lambda name, size: name + struct.pack("<I", size)
    name = lambda text: text.encode().ljust(20, b"\0")
    count = SIZE * 524288
    pdta = [(b"phdr", name("Piano") + struct.pack("<HHHIII", 0, 0, 0, 0, 0, 0) + name("EOP") + struct.pack("<HHHIII", 0, 0, 1, 0, 0, 0)),
            (b"pbag", struct.pack("<4H", 0, 0, 1, 0)), (b"pmod", bytes(10)), (b"pgen", struct.pack("<4H", 41, 0, 0, 0)),
            (b"inst", name("Piano") + struct.pack("<H", 0) + name("EOI") + struct.pack("<H", 1)),
            (b"ibag", struct.pack("<4H", 0, 0, 1, 0)), (b"imod", bytes(10)), (b"igen", struct.pack("<4H", 53, 0, 0, 0)),
            (b"shdr", name("Sine") + struct.pack("<5IBbHH", 0, count, 0, count, 44100, 60, 0, 0, 1) + name("EOS") + bytes(26))]
    pdta = b"pdta" + b"".join(chunk(key, len(data)) + data for key, data in pdta)
    info = b"INFO" + chunk(b"ifil", 4) + struct.pack("<HH", 2, 1)
    size = count * 2
    with open(path, "wb") as f:
        f.write(chunk(b"RIFF", 4 + 8 + len(info) + 8 + 12 + size + 8 + len(pdta)) + b"sfbk" + chunk(b"LIST", len(info)) + info)
        f.write(chunk(b"LIST", 12 + size) + b"sdta" + chunk(b"smpl", size))
        piece = (np.sin(np.arange(524288) * 2 * np.pi * 262 / 44100) * 20000).astype("<i2").tobytes()
        for _ in range(SIZE):
            f.write(piece)
        f.write(chunk(b"LIST", len(pdta)) + pdta)


def long_score(path):
    """例子重复几遍，和真的曲子差不多长。"""
    tree = ET.parse(ROOT / "examples" / "wanfeng-zh.musicxml")
    for part in tree.getroot().iter("part"):
        bars = part.findall("measure")
        for k in range(1, 5):
            for bar in bars:
                new = copy.deepcopy(bar)
                new.set("number", str(int(bar.get("number")) + k * len(bars)))
                part.append(new)
    tree.write(path, encoding="utf-8", xml_declaration=True)


def main():
    folder = tempfile.mkdtemp()
    for key in ("LOCALAPPDATA", "HOME", "XDG_DATA_HOME", "CHOIR_SINGER_VOICES"):
        os.environ[key] = folder
    os.environ["CHOIR_SINGER_NO_CARD"] = "1"
    sys.path.insert(0, str(ROOT))
    import numpy as np

    from choir_singer import app as program, i18n, settings, voices
    from choir_singer.engraving import hurry
    from choir_singer.lyrics import Sound
    i18n.current = "zh"
    font, score = Path(folder) / "钢琴.sf2", Path(folder) / "长.musicxml"
    big_soundfont(font)
    long_score(score)
    settings.put("piano", str(font))
    hurry()
    program.smooth()
    app = program.App()
    app.geometry("1400x900+0+0")
    app.report_callback_exception = lambda *e: (_ for _ in ()).throw(e[1])

    class Fake:
        """假的声库：唱的是正弦波，处理器照样忙。"""
        def __init__(self, voice):
            self.id = voice

        def sing(self, notes, sounds, **more):
            count = int((notes[-1].end - notes[0].start + .8) * 44100)
            until = time.monotonic() + .5
            while time.monotonic() < until:
                np.fft.rfft(np.random.default_rng(0).normal(size=1 << 18))
                [x * x for x in range(20000)]
            return notes[0].start - .5, np.sin(np.arange(count) * .05).astype(np.float32) * .1

    sys.modules["choir_singer.render"].to_sounds = lambda notes, bank, latin: ([Sound([], ["a"]) for _ in notes], [])
    app._bank = lambda voice: Fake(voice)
    app._vowel = lambda row: None
    voices.is_installed = lambda voice: True

    program.messagebox.showerror = lambda title, words: print("XX", words, flush=True) or results.append(True)
    ticks, results = [time.perf_counter()], []

    def tick():
        ticks.append(time.perf_counter())
        app.after(10, tick)
    tick()

    def wait(until, seconds=60):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.update()
            if until():
                return True
            time.sleep(.004)
        return False

    def step(name, action, seconds=1.5, until=None):
        """做一件事，再等一会儿，看这中间界面最长停了多久、声音断了几次。"""
        del ticks[:-1]
        starved, began = app.player.starved, time.perf_counter()
        ticks.append(began)
        action()
        done = wait(until, 90) if until else wait(lambda: False, seconds) or True
        ticks.append(time.perf_counter())
        pause = max(b - a for a, b in zip(ticks, ticks[1:]))
        dry = app.player.starved - starved
        bad = not done or pause > MOST or dry > (3 if action == app.toggle else 0) or not app.player.playing
        results.append(bad)
        print(f"{'XX' if bad else 'ok'} {name:30} 界面最长停 {pause * 1000:5.0f} 毫秒，声音断了 {dry} 次{'' if done else '，没有等到'}", flush=True)

    app.load_score(score)
    assert wait(lambda: app.score and app.staff.pages and app.staff.pages[0].words)
    others = []
    if "slow" in sys.argv:
        burn = "while True: sum(range(9999))"
        others = [subprocess.Popen([sys.executable, "-c", burn]) for _ in range(max((os.cpu_count() or 2) - 1, 1))]

        def hog():
            while True:                      # 一半的时间占着 Python，一半的时间让开
                until = time.perf_counter() + .02
                while time.perf_counter() < until:
                    sum(range(3000))
                time.sleep(.02)
        threading.Thread(target=hog, daemon=True).start()
    try:
        wait(lambda: app.mixer.tracks, 60)
        app.player.set_loop(0, app.score.end)                # 慢的电脑上做完这些，曲子早就放完了
        grand = lambda: next(row for row in app.rows if row.line.piano)
        step("播放", app.toggle)
        step("唱起来", app.start, 4)
        step("边唱边放大", lambda: app.zoom(1.2))
        step("边唱边打开导出", app.show_exports)
        step("关掉导出", lambda: [w.destroy() for w in app.winfo_children() if w.winfo_class() == "Toplevel" and w.winfo_viewable()])
        step("唱到唱好", lambda: None, until=lambda: not app.working)
        step("刚唱好，备用的钢琴在弹", lambda: None, 8)
        step("钢琴像真人", lambda: app._lively(grand()), until=lambda: grand().recipe)
        step("打开钢琴高级选项", app.piano_options)
        from dataclasses import replace
        for much in .3, .5, .8:
            step(f"调真人感 {much}", lambda: app.set_style(grand(), replace(grand().line.style, wave=much)), until=lambda: grand().recipe)
        step("踏板", lambda: app._pedal(grand()), until=lambda: grand().recipe)
        step("拖音量", lambda: [(app.rows[0].set_volume(v / 10), app.update()) for v in range(5, 15)])
        step("静音", lambda: (setattr(app.rows[0], "muted", True), app.rows[0].apply(), app._refresh_mixer()))
        step("缩小", lambda: app.zoom(1 / 1.2))
        step("声部名称", lambda: (app.after(1200, lambda: [w.destroy() for w in app.winfo_children() if w.winfo_class() == "Toplevel" and w.winfo_viewable()]),
                              app.rename_part()))
        step("换到音轨", lambda: app.show_view("tracks"))
        step("换回谱子", lambda: app.show_view("staff"))
    finally:
        for other in others:
            other.kill()
    app.speed.save()
    log = Path(folder) / "ChoirSinger" / "speed.txt"
    print((log if log.exists() else next(Path(folder).rglob("speed.txt"))).read_text("utf-8")[-6000:])
    app.destroy()
    raise SystemExit(any(results))


if __name__ == "__main__":
    main()
