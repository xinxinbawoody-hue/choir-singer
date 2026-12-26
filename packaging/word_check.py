"""只在 Windows 上：像输入法那样把字一个一个送进歌词框，看写进谱子的对不对。"""
import ctypes
import os
import sys
import time
from pathlib import Path

sys.path[:0] = [os.environ.get("APP", str(Path(__file__).resolve().parent.parent))]


def main(score):
    from choir_singer import app as A
    user = ctypes.windll.user32
    user.GetFocus.restype = ctypes.c_void_p
    A.i18n.load()
    a = A.App()

    def until(done, seconds=30):
        end = time.time() + seconds
        while not done() and time.time() < end:
            a.update()
            time.sleep(.004)
    wait = lambda seconds: until(lambda: False, seconds)
    a.geometry("1000x700+5+5")
    wait(1)
    a.load_score(Path(score))
    until(lambda: a.score and a.staff.pages and a.staff.pages[0].words)
    wait(1)
    s = a.staff
    name = [n for n in s.pages[0].words if n in a.document.notes and a.document.lyric(n)[0]][1]
    for old, typed, right in (("la", "鼠", "鼠"), ("la", "老鼠"[1] + "，", "鼠，"), ("豆", "，", "豆，"), ("豆", "“", "“豆"), ("豆", "。", "豆。"),
                              ("la", "不", "不"), ("la", "唠", "唠"), ("la", "中", "中"), ("la", "你", "你"), ("豆", ",", "豆,"), ("la", "ba", "ba"),
                              ("la", "\u4ebd", "\u4ebd"), ("la", "\u4f20", "\u4f20"), ("la", "\u4e0d", "\u4e0d"), ("la", "\u5509", "\u5509")):
        a.edit(lambda d: d.set_lyric(name, old))
        s.select([name])
        s.write_words()
        wait(.2)
        s.entry[0].focus_force()
        wait(.1)
        for c in typed:
            user.PostMessageW(ctypes.c_void_p(user.GetFocus()), 0x109, ord(c), 0)
            wait(.05)
        s.close_entry()
        now = a.document.lyric(name)[0]
        print("ok " if now == right else "BAD", hex(ord(typed[-1])), typed, "after", old, "->", now, flush=True)
    os._exit(0)


if __name__ == "__main__":
    main(*sys.argv[1:])
