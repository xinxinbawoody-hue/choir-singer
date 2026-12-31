"""打开真的窗口，用鼠标和键盘的事件点一遍：点一下才打开的输入框，打得进字。要有屏幕才能测。"""
import os
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
from PIL import ImageGrab

from choir_singer import ghost, harmonize, heading, i18n, menus, pastsings, piano, pitch, popup, rehearse, settings, singalong, staffview
from choir_singer.app import App
from choir_singer.document import midi_of, word_down
from choir_singer.headers import COUNT, LEVEL, NAME
from choir_singer import pedal
from choir_singer.marks import add_line, marks, moment
from choir_singer import pack
from choir_singer.i18n import t
from choir_singer.mixer import SR, Track
from choir_singer.timeline import ROW

EXAMPLE = Path(__file__).parent.parent / "examples" / "evening-wind.musicxml"


class WindowTest(unittest.TestCase):
    clock = 0                                # 鼠标事件的时间，毫秒

    @classmethod
    def setUpClass(cls):
        try:
            tk.Tk().destroy()
        except tk.TclError:
            raise unittest.SkipTest("no screen")
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(folder.cleanup)
        for variable in ("LOCALAPPDATA", "HOME", "XDG_DATA_HOME", "CHOIR_SINGER_VOICES"):         # 没有声库，后台就不会真的唱起来
            patch = mock.patch.dict("os.environ", {variable: folder.name})
            patch.start()
            cls.addClassCleanup(patch.stop)
        cls.app = App()
        cls.addClassCleanup(cls.app.destroy)
        cls.app.load_score(EXAMPLE)
        cls.wait(lambda: cls.app.score and cls.app.staff.pages and cls.app.staff.pages[0].words, 60)
        cls.wait(lambda: not cls.app.staff.zooming, 10)
        cls.notes = list(cls.app.document.notes)

    @classmethod
    def wait(cls, ready, seconds=5):
        until = time.time() + seconds
        while time.time() < until:
            cls.app.update()
            if ready():
                return True
            time.sleep(.01)
        return False

    def picture(self, window, name):
        """设了 CHECK_PICTURES 就把这个窗口截下来，好看看 Windows 上的样子。"""
        if folder := os.environ.get("CHECK_PICTURES"):
            window.attributes("-topmost", True)
            self.wait(lambda: False, .5)
            x, y = window.winfo_rootx(), window.winfo_rooty()
            Path(folder).mkdir(exist_ok=True)
            ImageGrab.grab((x, y, x + window.winfo_width(), y + window.winfo_height())).save(Path(folder) / f"{name}.png")
            window.attributes("-topmost", False)

    def inside(self, window):
        """窗口里所有的控件。"""
        for w in window.winfo_children():
            yield w
            yield from self.inside(w)

    def click(self, canvas, x, y, twice=False):
        """canvas 画面上的一点。"""
        canvas.focus_force()
        self.wait(lambda: False, .1)
        type(self).clock += 5000             # 离上一次够久，不算双击
        for again in range(1 + twice):
            for kind in "<Button-1>", "<ButtonRelease-1>":
                canvas.event_generate(kind, x=round(x), y=round(y), time=self.clock + 100 * again)
        self.wait(lambda: False, .1)

    def typed(self, words):
        """在得到键盘的输入框里打字，按回车。"""
        field = self.app.focus_get()
        self.assertIsInstance(field, tk.Entry)
        field.delete(0, "end")
        field.insert(0, words)
        field.event_generate("<Return>")
        self.wait(lambda: False, .1)

    def test_a_click_on_a_lyric_edits_it(self):
        staff, name = self.app.staff, self.notes[1]
        self.wait(lambda: not staff.busy and not staff.zooming)
        i = staff._page_of(name)
        x, y = staff.pages[i].words[name]
        at = x + 2 - staff.canvas.canvasx(0), y - 3 + staff.pages[i].top - staff.canvas.canvasy(0)
        self.click(staff.canvas, *at)
        self.assertEqual((staff.entry, staff.texts.chosen.key), (None, (name, 1)))       # 点一下只是选中
        self.wait(lambda: False, .6)
        self.click(staff.canvas, *at, twice=True)
        self.assertTrue(staff.entry)
        self.typed("zoo")
        self.assertEqual(self.app.document.lyric(name)[0], "zoo")
        staff.close_entry(save=False)

    def test_a_new_voice_does_not_stop_the_typing(self):
        """写了一个新声部的音，马上写歌词：右边的音量控制多出一行时，输入框还开着。"""
        staff = self.app.staff
        self.wait(lambda: not staff.busy and not staff.zooming)
        staff.select([self.notes[1]])
        staff.write_words()
        self.wait(lambda: False, .2)
        entry = staff.entry[0]
        self.app.show_view("staff")
        self.wait(lambda: False, .4)
        self.assertTrue(staff.entry)
        self.assertIs(self.app.focus_get(), entry)
        staff.close_entry(save=False)

    def put_back(self):
        """测试完把谱子撤回到现在的样子：别的测试用的是同一份谱子。"""
        app, version = self.app, self.app.document.version

        def back():
            app.staff.close_entry(save=False)
            app.staff.typing = False
            while app.document.version != version and app.history.can_undo:
                app.undo(-1)
            self.assertEqual(app.document.version, version)
            self.wait(lambda: not app.settle_wait and not app.staff.busy, 5)
        self.addCleanup(back)

    def test_words_start_at_the_first_selected_note(self):
        staff, document = self.app.staff, self.app.document
        self.put_back()
        self.wait(lambda: not staff.busy and not staff.zooming)
        staff.select(self.notes[3::-1])
        staff.write_words()
        self.assertEqual(staff.entry[1], self.notes[0])
        before = document.lyric(self.notes[0])[0]
        for start, then in ((before, before), ("", "new")):      # Esc：改原来的字不算，新写的字留下
            self.app.edit(lambda d: d.set_lyric(self.notes[0], start))
            staff.write_words()
            staff.entry[0].delete(0, "end")
            staff.entry[0].insert(0, "new")
            staff.entry[0].focus_force()
            self.wait(lambda: False, .1)
            staff.entry[0].event_generate("<Escape>")
            self.wait(lambda: not staff.entry)
            self.assertEqual(document.lyric(self.notes[0])[0], then)
        staff.close_entry(save=False)
        self.app.edit(lambda d: d.repeat(self.notes[:1]))
        self.app.edit(lambda d: d.tie(self.notes[:1]))
        tail = document.around(self.notes[0], 1)
        staff.select([tail, document.around(tail, 1)])      # 延音线后面的音不写字，从再后面一个写起
        self.assertEqual(staff._first(), document.around(tail, 1))

    def test_keys_write_notes_and_rests(self):
        staff, document = self.app.staff, self.app.document
        self.put_back()
        self.wait(lambda: not staff.busy and not staff.zooming)
        staff.select(self.notes[:1])
        staff.write_rest()                   # 选中的音换成一样长的休止符，后面接着写
        self.assertIsNotNone(document.notes[staff.selected[0]].find("rest"))
        staff.set_length("half")
        staff.toggle_dot()
        for _ in range(3):
            staff.write("C")
            self.assertEqual((staff.value, staff.dots, staff.typing), ("half", 1, True))
        staff.set_length("quarter")
        self.assertEqual(staff.dots, 0)      # 换了长短，附点就去掉

    def test_pasted_english_is_split(self):
        for on, wanted in ((True, ["Eve", "ning", "wind"]), (False, ["Evening", "wind", "blows"])):
            if not on:
                self.app.staff.toggle_syllables()
            self.app.staff.select([self.notes[0]])
            self.app.clipboard_clear()
            self.app.clipboard_append("Evening wind blows")
            self.app.staff.paste_words()
            self.assertEqual([self.app.document.lyric(n)[0] for n in self.notes[:3]], wanted)
        self.app.staff.toggle_syllables()

    def test_words_copied_elsewhere_are_lyrics(self):
        """在别处复制了文字，点一个音按 Ctrl+V：写成歌词。后来又复制了音，贴的就是音。"""
        staff, lyrics = self.app.staff, lambda: [self.app.document.lyric(n)[0] for n in self.notes[:3]]
        self.put_back()
        self.app.clip = []
        self.app.clipboard_clear()
        self.app.clipboard_append("春 风 吹")
        staff.select([self.notes[0]])
        staff.paste()
        self.assertEqual(lyrics(), list("春风吹"))
        staff.select([self.notes[1]])
        staff.copy()
        staff.select([self.notes[0]])
        staff.paste()
        self.assertEqual(self.app.document.lyric(staff.selected[0])[0], "风")
        self.app.clipboard_clear()
        self.app.clipboard_append("夏 天")
        staff.select([self.notes[2]])
        staff.paste()
        self.assertEqual(self.app.document.lyric(self.notes[2])[0], "夏")

    def word_at(self, name):
        """这个音的歌词在画面上的哪里。"""
        staff = self.app.staff
        i = staff._page_of(name)
        x, y = staff.pages[i].words[name]
        return round(x + 2 - staff.canvas.canvasx(0)), round(y - 3 + staff.pages[i].top - staff.canvas.canvasy(0))

    def test_punctuation_goes_after_the_word(self):
        staff, name = self.app.staff, self.notes[1]
        self.wait(lambda: not staff.busy and not staff.zooming)
        for signs, then in ((("comma",), "zoo,"), (("comma", "exclam"), "zoo,!"), (("a",), "a")):
            self.app.edit(lambda d: d.set_lyric(name, "zoo"))
            self.click(staff.canvas, *self.word_at(name), twice=True)
            for sign in signs:               # 点开就打，字还全选着
                self.app.focus_get().event_generate(f"<Key-{sign}>")
            self.app.focus_get().event_generate("<Return>")
            staff.close_entry()
            self.assertEqual(self.app.document.lyric(name)[0], then)

    def test_lyrics_can_be_dragged(self):
        app, staff, name = self.app, self.app.staff, self.notes[1]
        self.wait(lambda: not staff.busy, 5)
        self.addCleanup(lambda: (staff.fit_width(), self.wait(lambda: not staff.busy, 5), self.wait(lambda: False, .5)))
        staff.set_zoom(8 * staff.s / staff.gap)              # 屏幕小的电脑上谱子画得小，拖一格还不到几个像素，不算拖
        self.wait(lambda: not staff.busy and staff.gap >= 7 * staff.s, 5)
        self.wait(lambda: False, .5)
        line = staff._words_beside(name)
        self.assertGreater(len(line), 3)

        def drag(by):
            x, y = self.word_at(name)
            before = staff.pages[staff._page_of(name)].words[name][1]
            self.wait(lambda: False, .1)
            type(self).clock += 5000
            staff.canvas.event_generate("<Button-1>", x=x, y=y, time=self.clock)
            for k in range(1, 5):
                staff.canvas.event_generate("<B1-Motion>", x=x, y=y + round(by * staff.gap * k / 4), state=0x100)
            staff.canvas.event_generate("<ButtonRelease-1>", x=x, y=y + round(by * staff.gap))
            self.assertFalse(staff.entry)
            self.wait(lambda: abs(staff.pages[staff._page_of(name)].words[name][1] - before - by * staff.gap) < .3 * staff.gap, 10)
            return staff.pages[staff._page_of(name)].words[name][1] - before
        self.assertAlmostEqual(drag(2), 2 * staff.gap, delta=.3 * staff.gap)
        down = lambda n: word_down(app.document.notes[n].find("lyric"))
        whole, = {down(n) for n in line}
        self.assertAlmostEqual(whole, 2, delta=.25)          # 谱子小的时候，一个像素就差四分之一格
        staff.select(line[1:3])
        name = line[1]
        self.assertAlmostEqual(drag(-1), -staff.gap, delta=.3 * staff.gap)
        some = down(name)
        self.assertAlmostEqual(whole - some, 1, delta=.25)
        self.assertEqual([down(n) for n in line[:4]], [whole, some, some, whole])
        app.undo(-1), app.undo(-1)
        self.assertEqual({down(n) for n in line}, {0})

    def test_the_score_can_be_changed_while_it_is_sung(self):
        app, staff, name = self.app, self.app.staff, self.notes[1]
        self.wait(lambda: not app.settle_wait, 5)
        go_on, given = threading.Event(), []

        def render(jobs, *rest, finished=None, **more):
            given.extend(jobs)
            go_on.wait(20)
            for k, job in enumerate(jobs):
                finished(k, Track(job.line, np.full(round(app.score.end * SR), .01, np.float32)))
            return None, []
        with mock.patch.multiple("choir_singer.app", render=render, sound_file=lambda *a: "x"), mock.patch.object(app, "_agree", lambda missing: True), \
                mock.patch("choir_singer.voices.is_installed", lambda k: True):
            app.start()
            self.wait(lambda: given)
            self.assertTrue(app.working and app.undo_button.cget("state") == "normal")
            self.click(staff.canvas, *self.word_at(name), twice=True)
            self.typed("sun")
            staff.close_entry()
            self.assertEqual(app.document.lyric(name)[0], "sun")
            self.wait(lambda: not app.settle_wait)
            app._stop_live()
            go_on.set()
            self.assertTrue(self.wait(lambda: not app.working, 20))
            app._stop_live()
        rows = [row for row in app.rows if row.voice]
        self.assertEqual([bool(row.recipe) for row in rows], [app._part_of(row) != app.document.place[name][0] for row in rows])       # 只有改过的那一行要补唱
        self.assertTrue(all(row.track for row in rows))
        # 一个声部改成一个人：后台换成一个人的声音，别的声部不动
        only = next(row for row in rows if row.recipe and not row.line.piano)
        seen, only.people = [], 1
        with mock.patch.multiple("choir_singer.app", render=lambda jobs, *rest, **more: (seen.extend(jobs), render(jobs, *rest, **more)), sound_file=lambda *a: "x"):
            app._keep_settings()
            self.assertIsNone(only.recipe)
            self.assertTrue(self.wait(lambda: only.recipe, 10))
            self.assertEqual({job.alone for job in seen if job.line is only.line}, {True})
            self.assertEqual({job.alone for job in seen if job.line is not only.line} - {False}, set())
            app._stop_live()

    def test_staccato_button(self):
        staff, name = self.app.staff, self.notes[1]
        self.wait(lambda: not staff.busy and not staff.zooming)
        staff.select([name])
        dots = lambda: self.app.document.notes[name].find("notations/articulations/staccato") is not None
        staff.keys["staccato"].event_generate("<Button-1>")
        self.assertTrue(dots() and staff.keys["staccato"].pressed)
        staff.canvas.focus_force()
        self.wait(lambda: False, .1)
        staff.canvas.event_generate("<Shift-Key-S>")
        self.assertFalse(dots() or staff.keys["staccato"].pressed)

    def test_numbers_and_names_in_the_mixer(self):
        headers, row = self.app.headers, self.app.rows[1]

        def at(box):
            return [(box[0] + box[2]) / 2 * headers.s, (ROW + (box[1] + box[3]) / 2) * headers.s - headers.canvas.canvasy(0)]
        self.click(headers.canvas, *at(COUNT))
        self.typed("7")
        self.assertEqual(row.people, 7)
        self.click(headers.canvas, *at(LEVEL))
        self.typed("-6")
        self.assertAlmostEqual(row.volume, .501, 3)
        self.click(headers.canvas, *at(NAME), twice=True)
        self.typed("Low")
        self.assertEqual(self.app.rows[1].line.name, "Low")

    def test_light_and_dark(self):
        """换了颜色，谱子和开着的面板都要跟着换，下次打开还是这个。"""
        app = self.app
        self.addCleanup(app.choose_look, "system")
        app.staff.open_marks()
        for look in "dark", "light":
            app.choose_look(look)
            self.wait(lambda: False, .5)
            self.assertEqual(settings.get("look"), look)
            for paper in app.staff.canvas, app.staff.panel:
                bright = sum(app.winfo_rgb(paper.cget("background"))) / 3 / 65535
                self.assertEqual(bright > .5, look == "light", paper)
            for key in app.transport.values():
                self.assertEqual(min(app.tk.call(str(key.image), "get", key.image.size[0] // 2, 3)) > 128, look == "light", key.kind)
        app.staff.close_marks()

    def test_automatic_pedal_on_the_score(self):
        app = self.app
        piano = lambda: next(r for r in app.rows if r.line.piano)
        drawn = lambda: len(app.staff.canvas.find_withtag("auto"))
        line = piano().line                  # 谱子上写了踏板：照写的踩，不另外画
        self.assertTrue(line.own and line.pedalled and line.pedal == line.own)
        self.assertEqual(drawn(), 0)
        app._own_pedal(piano(), True)
        self.assertEqual(piano().line.pedal, piano().line.auto)
        self.assertGreater(drawn(), 0)
        app.undo(-1)
        self.assertEqual(piano().line.pedal, piano().line.own)
        self.assertEqual(drawn(), 0)
        app.clear_pedal()                    # 没写踏板：打开自动的才踩，才画
        self.assertTrue(self.wait(lambda: piano().line.guessed))
        self.assertFalse(piano().line.pedalled)
        app._pedal(piano())
        self.assertGreater(drawn(), 0)
        app._pedal(piano())
        self.assertEqual(drawn(), 0)
        while app.history.can_undo:
            app.undo(-1)
        self.assertTrue(self.wait(lambda: piano().line.own))

    def test_one_pedal_over_the_selection(self):
        """自动踏板开着时，选中一段按 P：别的地方照样踩；再按 Shift+右 长一个音，挨着的跟着走。"""
        app, staff = self.app, self.app.staff
        piano = next(r for r in app.rows if r.line.piano)
        self.wait(lambda: not staff.busy)
        app._own_pedal(piano, True)
        p = app._part_of(piano)
        many = len(pedal.spans(app.document, p))
        lines = lambda: [m for m in marks(app.document, p) if m.kind == "pedal"]
        names = [n.get("id") for n in app.document.measure(p, 1).findall("note") if n.find("pitch") is not None and n.findtext("staff") == "1"]
        staff.select(names)
        staff.canvas.event_generate("<Key-p>")
        self.assertTrue(self.wait(lambda: not staff.busy))
        one = next(m for m in lines() if m.start == (1, 0))
        self.assertEqual(moment(app.document, p, one.end), (2, 0))
        self.assertGreater(len(lines()), many / 2)
        self.assertTrue(self.wait(lambda: any(m[0] == "pedal" for m in staff.pages[0].marks)))
        i, drawn = next((i, m) for i, page in enumerate(staff.pages) for m in page.marks if m[0] == "pedal" and staff._written(i, m) == one)
        staff._pick(one, i, drawn)
        staff._shift(1)
        now = lines()
        longer = next(m for m in now if m.start == (1, 0))
        self.assertGreater(moment(app.document, p, longer.end), (2, 0))
        self.assertEqual(staff.picked[0], longer)
        self.assertTrue(all(moment(app.document, p, a.end) <= moment(app.document, p, b.start) for a, b in zip(now, now[1:])))
        while app.history.can_undo:
            app.undo(-1)
        self.assertTrue(self.wait(lambda: not staff.busy))

    def test_automatic_pedal_written_down(self):
        """整条自动踏板写进谱子：声音不变，虚线换成真的踏板线，撤回又是自动的。右键点虚线或者下面的字都找得到。"""
        from choir_singer import menus
        app, staff = self.app, self.app.staff
        piano = lambda: next(r for r in app.rows if r.line.piano)
        self.wait(lambda: not staff.busy)
        app._own_pedal(piano(), True)
        (i, row), (p, y) = min(staff.unders.items())
        x = min(s[1] for s in staff._auto_spans(i, row, p))
        for down in 0, 1.6 * staff.gap:
            mark = staff._auto_at(x + 2 * staff.gap, y + down, i)
            staff._pick(*mark)
            self.assertEqual(menus.beside(app)[0][0], t("把自动踏板写进谱子"))
        pressed, before = list(piano().line.pedal), [m for m in marks(app.document, p) if m.kind == "pedal"]
        app.keep_pedal()
        self.assertEqual(piano().line.pedal, piano().line.own)
        self.assertEqual([[round(v, 2) for v in x] for x in piano().line.pedal], [[round(v, 2) for v in x] for x in pressed])
        self.assertFalse(staff.canvas.find_withtag("auto") or app.auto_drawn())
        self.assertEqual(app.document.xml.tree().findall(".//pedal") != [], True)
        app.undo(-1)
        self.assertEqual([m for m in marks(app.document, p) if m.kind == "pedal"], before)
        self.assertTrue(app.auto_drawn())
        app.undo(-1)

    def test_automatic_pedal_changed_by_hand(self):
        app, staff = self.app, self.app.staff
        piano = lambda: next(r for r in app.rows if r.line.piano)
        self.wait(lambda: not staff.busy)
        app._own_pedal(piano(), True)
        (i, row), (p, y) = min(staff.unders.items())
        spans = staff._auto_spans(i, row, p)
        whole = len(staff.found_autos[1][p])
        mark, x0, x1 = spans[1]
        top, aside = staff.pages[i].top - staff.canvas.canvasy(0), staff.canvas.canvasx(0)
        x0, x1 = x0 - aside, x1 - aside
        self.click(staff.canvas, (x0 + x1) / 2, y + top)
        self.assertEqual(staff.picked[0], mark)
        written = lambda: [m for m in marks(app.document, p) if m.kind == "pedal"]
        before = written()
        type(self).clock += 5000             # 把结尾往左拖一拍
        staff.canvas.event_generate("<Button-1>", x=round(x1), y=round(y + top), time=self.clock)
        for x in (x1 - 5, x0 + (x1 - x0) * .6):
            staff.canvas.event_generate("<B1-Motion>", x=round(x), y=round(y + top), state=0x100)
        staff.canvas.event_generate("<ButtonRelease-1>", x=round(x), y=round(y + top))
        now = written()
        self.assertEqual(len(now), whole)
        self.assertEqual(now[1].start, mark.start)
        self.assertLess(now[1].end, mark.end)
        self.assertEqual((piano().line.over, piano().line.pedalled, piano().line.drawn), (False, True, False))
        app.undo(-1)
        self.assertEqual(written(), before)
        self.assertTrue(piano().line.drawn)
        self.assertTrue(self.wait(lambda: not staff.busy and staff.unders))
        self.click(staff.canvas, (x0 + x1) / 2, y + top)
        staff.canvas.event_generate("<Delete>")
        self.assertEqual(len(written()), whole - 1)
        while app.history.can_undo:
            app.undo(-1)
        self.assertTrue(self.wait(lambda: not staff.busy))

    def test_the_sound_goes_on_in_another_tab(self):
        app = self.app
        one = app.work

        def play(lead=None):
            app.player.playing = True

        def pause():
            app.player.playing = False
        with mock.patch.object(app.player, "play", play), mock.patch.object(app.player, "pause", pause):
            self.wait(lambda: all(r.track for r in app.rows if r.voice), 20)
            app.toggle()
            self.assertTrue(app.sounding)
            app.load_score(EXAMPLE.with_name("wanfeng-zh.musicxml"))
            self.wait(lambda: app.work is not one and app.score and app.staff.pages, 30)
            self.assertTrue(app.player.playing)
            self.assertFalse(app.sounding)
            app.toggle()                     # 先停下正在放的那一份
            self.assertFalse(app.player.playing)
            two = app.work
            app.switch_to(one)
            app.toggle()
            app.switch_to(two)
            self.assertTrue(app.player.playing)
            app.switch_to(one)
            self.assertTrue(app.sounding)
            app.toggle()
            app.close_work(two)
            self.wait(lambda: app.work is one and app.staff.pages)

    def test_a_new_bar_shows_before_the_whole_score_is_laid_out(self):
        """加、删小节：先画那一行，后面每一行的小节也往后数好了；撤回也一样。"""
        app, staff = self.app, self.app.staff
        self.assertTrue(self.wait(lambda: staff.pages and not staff.busy, 30))
        bars = lambda: [m for page in staff.pages for here in page.bars for m in here]
        count, name = len(bars()), next(iter(app.document.notes))
        for step, more in ((lambda: app.edit(lambda d: d.add_measure(name)), 1), (lambda: app.undo(-1), 0), (lambda: app.edit(lambda d: d.delete_measure(name)), -1), (lambda: app.undo(-1), 0)):
            asked, before = [], app.document.xml
            with mock.patch.object(staff.engraver, "ask_system", side_effect=lambda *a: asked.append(a[3:]) or 10 ** 9):
                step()
            self.assertEqual(app.document.xml.grown(before)[2], len(app.document.xml.parts[0][1]) - len(before.parts[0][1]))
            self.assertEqual((bars(), asked[-1][0]), (list(range(count + more)), (0, 0)))
            staff.heights.clear()
            self.assertTrue(self.wait(lambda: not staff.busy, 30))
            self.assertEqual(bars(), list(range(count + more)))

    def test_the_chosen_size_is_remembered(self):
        """自动挑好的大小，打开一次就记住：再打开这份谱子不用重新试几种。"""
        staff = self.app.staff
        self.assertTrue(self.wait(lambda: staff.pages and not staff.busy, 30))
        settings.put("fits", {})
        staff.pages, staff.unfit = [], True          # 和刚打开的时候一样
        staff.engrave()
        self.assertTrue(self.wait(lambda: staff.pages and not staff.busy, 30))
        self.assertEqual(settings.get("fits"), {staff._print_of(staff.look): list(staff.fit)})

    def test_a_sound_that_failed_is_made_again(self):
        """单独一个音的声音做坏了一次（例如内存不够），过一会儿再点会重新做；还没到时候不会一直重做。"""
        from choir_singer.app import Errands
        app, table, errands, tries = self.app, {}, Errands(), []

        def make():
            tries.append(1)
            if len(tries) == 1:
                raise MemoryError
            return "sound"
        ask = lambda: app._ready_later(table, errands, "x", make)
        with mock.patch("choir_singer.about.remember"):
            self.assertIsNone(ask())
            self.assertTrue(self.wait(lambda: "x" in app.again, 5))
        self.assertIsNone(ask())
        self.assertFalse(errands.running)
        app.again["x"] = 0
        self.assertTrue(self.wait(ask, 5))
        self.assertEqual((ask(), len(tries)), ("sound", 2))

    def test_turning_the_page_after_a_bar(self):
        """选中的小节后面换页：后面的真的到下一页去，每一行还是那么多小节，改音符也不变，再点一次就回来。"""
        app, staff = self.app, self.app.staff
        self.assertTrue(self.wait(lambda: staff.pages and not staff.busy, 30))
        look = lambda: [[len(s.measures) for s in page.systems] for page in staff.pages]
        name = next(n for n, x in app.document.notes.items() if x.find("pitch") is not None and app.document.place[n][1] == 1)
        before = look()
        staff.select([name])
        staff.toggle_page()
        self.assertTrue(self.wait(lambda: not staff.busy and look() != before, 30))
        now = look()
        self.assertEqual((sum(now[0]), sum(map(sum, now))), (2, sum(map(sum, before))))
        app.edit(lambda d: d.move([name], 1))
        self.assertTrue(self.wait(lambda: not staff.busy, 30))
        self.assertEqual(look(), now)
        app.undo(-1)
        staff.select([name])
        staff.toggle_page()
        self.assertTrue(self.wait(lambda: not staff.busy and look() == before, 30))
        while app.history.can_undo:
            app.undo(-1)

    def test_marks_of_the_sung_notes_sit_above_them(self):
        """跟唱的记号对准自己的音符：横着一页一页摆、放大以后也一样。"""
        app, staff = self.app, self.app.staff
        self.assertTrue(self.wait(lambda: staff.pages and not staff.busy, 30))
        names = sorted((n for n, x in app.document.notes.items() if x.find("pitch") is not None), key=lambda n: app.document.place[n][1])
        self.addCleanup(staff.show_sung, [])
        self.addCleanup(app.set_sideways, staff.sideways)
        self.addCleanup(app.undo, -1)
        app.edit(lambda d: d.toggle_break(names[0]))     # 多一行，后面的就到第二页去
        self.assertTrue(self.wait(lambda: len(staff.pages) > 1, 30))
        for sideways in False, True:
            app.set_sideways(sideways)
            self.assertTrue(self.wait(lambda: not staff.zooming and not staff.busy, 30))
            for name in names[0], names[-1]:
                staff.show_sung([SimpleNamespace(note=SimpleNamespace(ref=name), kind="right")])
                page = staff.pages[staff._page_of(name)]
                (x0, _, x1, y), (at, high, _) = staff.canvas.coords("sung"), page.spots[name]
                self.assertLess(abs((x0 + x1) / 2 - at), 2 * staff.gap)
                self.assertTrue(0 < page.top + high - y < 14 * staff.gap, (high, y))

    def test_keys_work_after_a_menu_closes(self):
        app = self.app
        app.staff.canvas.focus_force()
        self.wait(lambda: False, .1)
        box = popup.Popup(app)
        box.rows([("x", "", lambda: None)])
        box.show(app.winfo_rootx() + 50, app.winfo_rooty() + 50)
        box.focus_force()
        self.wait(lambda: False, .1)
        popup.close(app)
        self.wait(lambda: False, .2)
        self.assertTrue(app.focus_widget())

    def test_dynamics_window(self):
        """点力度记号：记号变蓝，换的小窗口一直开着，换完还选中着；取消选择就收起来。"""
        staff = self.app.staff
        self.wait(lambda: staff.pages and not staff.busy)
        i, drawn = next((i, m) for i, page in enumerate(staff.pages) for m in page.marks if m[0] == "dynamics")
        mark = staff._written(i, drawn)
        staff._pick(mark, i, drawn)
        self.assertEqual(staff.picked[0].text, drawn[2])
        window, other = staff.choice, "ff" if mark.text != "ff" else "p"
        staff._change_picked(other)
        self.wait(lambda: not staff.busy)
        self.assertEqual(staff.picked[0].text, other)
        self.assertIs(staff.choice, window)
        staff._escape()
        self.assertIsNone(staff.choice)
        self.assertFalse(window.winfo_exists())

    def test_a_window_closed_before_it_is_seen(self):
        """小窗口还没露出来就被关掉：当作取消。"""
        for whole in (False, True):
            box = popup.Dialog(self.app)
            field = tk.Entry(box)
            field.pack()
            self.app.after(0, box.destroy)
            box.ask(field, whole)
            self.assertFalse(box.winfo_exists())

    def test_a_click_beside_no_parts(self):
        """声部都删光了，点音轨那里不出错。"""
        tracks = self.app.timeline
        event = mock.Mock(x=300, y=40)
        with mock.patch.object(tracks, "rows", []):
            for act in (tracks._hover, tracks._press, tracks._move, tracks._release, tracks._remove):
                act(event)

    def test_a_menu_closes_from_the_piano_options(self):
        app = self.app
        app.piano_options()
        panel = app.piano_box
        self.wait(panel.winfo_viewable)

        def menu():
            box = popup.Popup(app)
            box.rows([("x", "", lambda: None)])
            box.show(app.winfo_rootx() + 5, app.winfo_rooty() + 5)
        menu()
        panel.page.event_generate("<Button-1>", x=5, y=5)
        self.assertIsNone(app.popup)
        menu()
        panel.focus_force()
        self.wait(lambda: False, .2)
        panel.event_generate("<Escape>")     # 先收菜单，再按才关窗口
        self.assertIsNone(app.popup)
        self.assertTrue(panel.winfo_exists())
        self.wait(lambda: False, .2)
        panel.focus_force()
        self.wait(lambda: False, .2)
        panel.event_generate("<Escape>")
        self.assertFalse(panel.winfo_exists())

    def test_a_click_on_an_empty_spot_selects_the_bar(self):
        """点五线谱空白处选中整个小节；按住 Shift 选一块；复制、粘贴、删除都按小节来。"""
        app, staff = self.app, self.app.staff
        self.wait(lambda: not staff.busy, 10)
        document, before = app.document, app.document.version

        def spot(k, m):
            i, r = next((i, r) for i, page in enumerate(staff.pages) for r, bars in enumerate(page.bars) if m in bars)
            page = staff.pages[i]
            system = page.systems[r]
            right, top = system.measures[page.bars[r].index(m)][1], system.staves[k][0]
            staff._look_at(y=page.top + system.top - 100)
            staff._show()
            return round(right - 2 - staff.canvas.canvasx(0)), round(page.top + top + .5 * staff.gap - staff.canvas.canvasy(0))
        _, y = spot(1, 0)
        self.click(staff.canvas, *spot(0, 1))
        self.assertEqual(staff.block, (0, 0, 1, 1))
        self.assertEqual({document.place[n] for n in staff.selected}, {(0, 1)})
        x, y = spot(1, 2)
        staff.canvas.event_generate("<Button-1>", x=x, y=y, state=1)
        staff.canvas.event_generate("<ButtonRelease-1>", x=x, y=y, state=1)
        self.assertEqual(staff.block, (0, 1, 1, 2))
        self.assertTrue(staff._tints(0, 0))
        tunes = lambda k, m: [n.findtext("pitch/step") for n in document.measure(document.table()[k][0], m).findall("note")]
        given = [tunes(k, m) for k in (0, 1) for m in (1, 2)]
        staff.copy()
        self.click(staff.canvas, *spot(0, 0))
        staff.paste()
        self.assertEqual(staff.block, (0, 1, 0, 1))
        self.assertEqual([tunes(k, m) for k in (0, 1) for m in (0, 1)], given)
        staff.delete()
        self.assertEqual(staff.block, (0, 1, 0, 1))
        self.assertFalse(any(document.notes[n].find("pitch") is not None for n in staff.selected))
        staff.select([])
        self.assertFalse(staff._tints(0, 0))
        while app.document.version != before:
            app.undo(-1)
        self.wait(lambda: not staff.busy, 10)

    def test_marks_and_repeats_panels(self):
        """面板里的按钮点了有用；设了 CHECK_PICTURES 就截图，好看看 Windows 上的字。"""
        staff, name = self.app.staff, self.notes[6]
        staff.select([name])
        for open_panel in staff.open_marks, staff.open_repeats:
            open_panel()
            self.assertTrue(self.wait(lambda: staff.panel and staff.panel.ready))
            self.picture(staff.panel, open_panel.__name__)
            if open_panel == staff.open_marks:
                self.press(staff.panel, "fermata")
                self.assertTrue(self.wait(lambda: self.app.document.notes[name].find("notations/fermata") is not None))
        staff.close_marks()
        self.app.undo(-1)

    def test_marks_panel_is_small_and_finds_a_button(self):
        """面板很窄，收着的类点一下才展开；从“找功能”来的会展开那一类。"""
        staff = self.app.staff
        self.addCleanup(staff.close_marks)
        staff.show_marks()
        inside, name = staff.panel.inside, i18n.t("下波音")
        inside.board.update()
        self.assertLess(inside.board.winfo_reqwidth(), 250 * inside.s)
        self.assertNotIn(name, [spot[4] for spot in inside.spots])
        staff.show_marks(name)
        self.assertIn(name, [spot[4] for spot in inside.spots])
        inside._explain(0)
        self.assertTrue(inside.hint.winfo_exists())
        inside._point(None)
        inside._quiet()
        self.assertIsNone(inside.hint)

    def test_switch(self):
        """几个选项的横条：点了就换，关着时点了没用，一样的不再做一遍。"""
        from choir_singer.choice import Choice
        done = []
        bar = Choice(self.app, ["a", "b", "c"], done.append)
        self.addCleanup(bar.destroy)
        bar.set("a")
        bar._press(2)
        bar._press(2)
        bar.enable(False)
        bar._press(0)
        self.wait(lambda: done, 2)
        self.assertEqual((bar.get(), done), ("c", ["c"]))

    def press(self, panel, words):
        words = {words, *[zh for zh, en in i18n.ENGLISH.items() if en.lower() == words]}
        board = panel.inside.board
        box = next(spot[0] for spot in panel.inside.spots if spot[4].lower() in words)
        board.event_generate("<ButtonRelease-1>", x=(box[0] + box[2]) // 2, y=(box[1] + box[3]) // 2)

    def test_a_piano_note_sounds_like_a_piano(self):
        app, heard = self.app, []
        name = next(n for n in self.notes if app.document.notes[n].find("pitch") is not None)
        midi = midi_of(app.document.notes[name])
        layers = np.zeros((len(piano.LAYERS), 88, 300, 2), np.float16)
        layers[:, midi - piano.LOWEST] = .5
        keys = piano.Keys(layers)
        row = next(row for row in app.rows if app._part_of(row) == app.document.place[name][0])
        with mock.patch.object(app.player, "ping", heard.append), mock.patch.object(app, "_keys", lambda row: keys):
            app.sound([name])
            with mock.patch.object(row.line, "piano", True):
                app.sound([name])
            app.sound([])
        voice, struck = heard
        self.assertEqual((voice.shape[1], struck.shape), (2, (300, 2)))
        self.assertGreater(len(voice), 10000)
        self.assertGreater(struck.min(), 0)
        with mock.patch.object(app.player, "ping", heard.append), mock.patch.object(app, "_keys", lambda row: keys), \
                mock.patch.object(row.line, "piano", True):
            for hard in 40, 70, 110:         # 写了多大的力度就多响
                with mock.patch("choir_singer.app.piano.touch", lambda line, note: hard):
                    app.sound([name])
        soft, usual, loud = (wave.max() for wave in heard[2:])
        self.assertTrue(soft < .9 * usual < usual < .6 * loud, (soft, usual, loud))

    def test_zoom_glides_and_lands(self):
        staff = self.app.staff
        self.wait(lambda: not staff.zooming, 5)
        before, zoom = staff.scale, staff.zoom
        self.addCleanup(setattr, self.app, "staff_zoom", zoom)
        for factor in 1.3, 1 / 1.3:
            wanted = staff.scale * factor
            staff.set_zoom(factor)
            self.assertIsNotNone(staff.glide)
            self.assertTrue(self.wait(lambda: staff.glide is None, 5))
            self.assertAlmostEqual(staff.scale, wanted, places=3)
            self.assertFalse(staff.canvas.find_withtag("glide"))
        self.assertAlmostEqual(staff.scale, before, places=3)
        staff.zoom = zoom

    def test_the_playhead_keeps_moving_while_zooming(self):
        staff, app, spots, real = self.app.staff, self.app, [], staffview.Glide._playhead
        self.wait(lambda: not staff.zooming, 5)
        zoom, begun = staff.zoom, time.monotonic()
        self.addCleanup(setattr, app, "staff_zoom", zoom)

        def spy(glide, left, top, tops, k):
            before = glide.room.copy()
            real(glide, left, top, tops, k)
            spots.append((app.live_time(), int((glide.room != before).any((0, 2)).sum())))
        with mock.patch.object(type(app), "sounding", True), mock.patch.object(app, "live_time", lambda: time.monotonic() - begun), \
                mock.patch.object(staffview.Glide, "_playhead", spy):
            staff.set_zoom(1.3)
            self.assertTrue(self.wait(lambda: staff.glide is None, 5))
        staff.canvas.delete("playhead")
        self.assertGreater(len({at for at, _ in spots}), 2)
        self.assertTrue(all(wide for _, wide in spots))
        staff.set_zoom(1 / 1.3)
        self.wait(lambda: staff.glide is None, 5)
        staff.zoom = zoom

    def test_the_note_under_the_mouse_is_the_chosen_one(self):
        staff = self.app.staff
        name = next(n for n in self.notes if n in staff.pages[0].spots and self.app.document.notes[n].find("pitch") is not None)
        x, y, _ = staff.pages[0].spots[name]
        canvas, drawn, real = staff.canvas, [], ghost.note
        event = SimpleNamespace(x=round(x + .6 * staff.gap - canvas.canvasx(0)), y=round(y + staff.pages[0].top - canvas.canvasy(0)))
        staff.toggle_writing()
        try:
            with mock.patch("choir_singer.staffview.ghost.note", lambda *a: drawn.append(a[3:5]) or real(*a)):
                for staff.value, staff.dots in ("eighth", 0), ("half", 1):
                    staff._hover(event)
                    self.assertTrue(canvas.find_withtag("ghost"))
        finally:
            staff.toggle_writing()
            staff.value, staff.dots = "quarter", 0
        self.assertEqual(drawn, [("eighth", 0), ("half", 1)])
        self.assertFalse(canvas.find_withtag("ghost"))

    def test_pages_side_by_side(self):
        """横着一页一页翻：点得准，播放到下一页会翻过去，换回来和原来一样。"""
        app, staff = self.app, self.app.staff
        self.wait(lambda: not staff.zooming, 5)
        before = {n: spot for page in staff.pages for n, spot in page.spots.items()}
        staff.set_sideways(True)
        try:
            self.wait(lambda: not staff.zooming, 5)
            self.assertEqual([page.left > 0 for page in staff.pages], [k > 0 for k in range(len(staff.pages))])
            page = staff.pages[0]
            self.assertLessEqual(page.height, staff.canvas.winfo_height())
            for name, (x, y, _) in list(page.spots.items())[:20]:
                event = SimpleNamespace(x=round(x + 3 - staff.canvas.canvasx(0)), y=round(y + page.top - staff.canvas.canvasy(0)))
                self.assertIn(name, app.document.notes)
                self.assertEqual(staff._spot_at(event)[1], 0)
            if len(staff.pages) > 1:
                staff._look_at(x=staff.pages[1].left)
                staff.following = True
                staff._look_at(x=staff.pages[1].left + staff.pages[1].width / 2)
                with mock.patch.object(type(app), "sounding", True):
                    staff.move_to(0, follow=True)
                    self.assertTrue(self.wait(lambda: staff.turning is None and staff._beside(0), 5))
        finally:
            staff.set_sideways(False)
            self.wait(lambda: not staff.zooming, 5)
            staff.canvas.delete("playhead")
        for page in staff.pages:
            for name, spot in page.spots.items():
                self.assertAlmostEqual(spot[0], before[name][0], delta=.5)

    def test_zooming_never_stops_halfway(self):
        """横着摆的时候一直放大缩小，滚动条一出来一收起，动画以前会断在半路，画面卡住。"""
        app, staff = self.app, self.app.staff
        self.addCleanup(lambda: (staff._land(), staff.set_sideways(False), self.wait(lambda: not staff.zooming, 5)))
        staff.set_sideways(True)
        self.wait(lambda: not staff.zooming, 5)
        for factor in (1.6, 1 / 1.6, 1.6, 1.6, 1 / 2.6):
            staff.set_zoom(factor, (300, 200))
            self.wait(lambda: staff.glide and staff.glide.photo, 2)
            staff._resized(SimpleNamespace(width=staff.canvas.winfo_width(), height=staff.canvas.winfo_height() - 14))           # 滚动条出来了
            self.assertTrue(self.wait(lambda: not staff.glide and not staff.zooming, 3))
            self.assertFalse(staff.canvas.find_withtag("glide"))
            self.assertAlmostEqual(staff.drawn, staff.scale)
        staff.set_zoom(1.5)
        with mock.patch.object(staff.glide, "draw", side_effect=ValueError), mock.patch.object(app, "report_callback_exception"):         # 画的时候出错也会停好
            self.assertTrue(self.wait(lambda: not staff.glide and not staff.zooming, 3))
        self.assertFalse(staff.canvas.find_withtag("glide"))

    def test_text_is_edited_in_place(self):
        """标题、声部名字这些字：点一下只选中，双击在原地改，不弹窗口；回车确定，Esc 不改。"""
        app, staff = self.app, self.app.staff
        texts, document = staff.texts, app.document
        staff._look_at(y=0)
        app.update()

        def change(spot, new, key="<Return>"):
            x, y = (spot.box[0] + spot.box[2]) / 2 - staff.canvas.canvasx(0), (spot.box[1] + spot.box[3]) / 2 - staff.canvas.canvasy(0)
            staff.canvas.event_generate("<Motion>", x=x, y=y)
            self.assertEqual(texts.over or texts.chosen, spot)      # 选中的已经是蓝的，不再垫浅蓝色
            self.click(staff.canvas, x, y)
            self.assertEqual((texts.chosen, texts.entry), (spot, None))
            self.click(staff.canvas, x, y, twice=True)
            entry, _ = texts.entry
            self.assertEqual(entry.get(), spot.text)
            entry.typed.set(new)
            entry.event_generate(key)
            app.update()
            self.assertIsNone(texts.entry)
        windows = [w for w in app.winfo_children() if w.winfo_class() == "Toplevel" and w.winfo_viewable()]
        title, name = document.title(1), heading.read(document.root)["title"]
        change(next(spot for spot in texts.headings() if spot.kind == "heading" and spot.key[0] == "title"), "New title", "<Escape>")
        self.assertEqual(heading.read(document.root)["title"], name)
        change(next(spot for spot in texts.headings() if spot.key[0] == "title"), "New title")
        self.assertEqual(heading.read(document.root)["title"], "New title")
        change(next(spot for spot in texts.labels(0) if spot.key == (1, 0, 0)), "Second")
        self.assertEqual(document.title(1), "Second")
        app.undo(-1)
        app.undo(-1)
        self.assertEqual((document.title(1), heading.read(document.root)["title"]), (title, name))
        self.assertEqual([w for w in app.winfo_children() if w.winfo_class() == "Toplevel" and w.winfo_viewable()], windows)
        staff._escape()
        self.assertIsNone(texts.chosen)

    def test_playhead_of_the_numbers_view_before_it_is_shown(self):
        """刚换到简谱、画面还没有摆好的时候，播放线不能出错，出了错也要接着走。"""
        app, numbers = self.app, self.app.numbers
        with mock.patch.object(numbers.canvas, "winfo_width", lambda: 1):
            numbers.move_to(3, follow=True)
        with mock.patch.object(app, "_keep_up", side_effect=IndexError), mock.patch.object(app, "after") as later:
            self.assertRaises(IndexError, app._follow)
        later.assert_called_once()

    def test_rehearsal(self):
        """选了自己的声部：别的变轻、变淡，自己的不变；结束以后都恢复。"""
        app, staff = self.app, self.app.staff
        name, keys = rehearse.choices(app)[-1]
        app.rehearse(keys)
        self.assertEqual({row.back for row in app.rows if row.line.key in keys}, {1})
        self.assertEqual({row.back for row in app.rows if row.line.key not in keys}, {rehearse.SOFTER})
        self.assertTrue(staff._veils(0, 0) and staff._bright(0, 0))
        self.assertEqual(len(rehearse.first_notes(app, 0)), 1)
        app.rehearse(())
        self.assertEqual({row.back for row in app.rows}, {1})
        self.assertFalse(staff._veils(0, 0))
        self.assertEqual(len(rehearse.first_notes(app, 0)), len({n.line.notes[0].midi for n in app.rows if not n.line.piano}))

    def test_numbered_notation(self):
        app, view = self.app, self.app.numbers
        app.show_view("numbers")
        self.addCleanup(app.show_view, "staff")
        self.assertTrue(self.wait(lambda: view.photo and view.canvas.winfo_width() > 100))
        self.wait(lambda: False, .2)
        at, *place = view.path[len(view.path) // 2]
        x, top, _ = view._box(place)
        view.scroll(top - 40)
        x, top, low = view._box(place)
        self.click(view.canvas, x + 1, (top + low) / 2)
        self.assertAlmostEqual(app.timeline.position, at, 2)
        self.assertTrue(view.canvas.find_withtag("playhead"))
        self.picture(app, "numbers")
        app.set_sideways(True)               # 横着一页一页翻
        self.addCleanup(app.set_sideways, False)
        app.update()
        self.assertGreaterEqual(view._corner(0)[1], 0)
        self.assertLessEqual(view._corner(0)[1] + view.pages[0].height * view.k, view.canvas.winfo_height())
        rights = [view._corner(i) for i in range(len(view.pages))]
        self.assertEqual(rights, sorted(rights))
        view.turn(1e6)
        self.assertTrue(self.wait(lambda: not view.turning))
        self.assertAlmostEqual(view.left, view._ends()[1])
        x, top, low = view._box(place)
        self.click(view.canvas, x + 1, (top + low) / 2)
        self.assertAlmostEqual(app.timeline.position, at, 2)
        app.set_sideways(False)
        self.assertEqual(view._corner(0)[0], view._corner(len(view.pages) - 1)[0])
        old = view.pages
        app.staff.selected = [next(n for n in self.notes if app.document.notes[n].find("pitch") is not None)]
        app.staff.move(semitones=1)
        self.assertTrue(self.wait(lambda: view.pages is not old))
        app.undo(-1)
        self.wait(lambda: False, .2)
        with tempfile.TemporaryDirectory() as folder, mock.patch("choir_singer.app.filedialog.asksaveasfilename", return_value=f"{folder}/a.pdf"):
            shown = lambda: getattr(app, "sent", None) and app.sent.winfo_exists()
            app.export_numbers()
            self.assertTrue(self.wait(shown, 20))
            app.sent.destroy()
            self.assertTrue((Path(folder) / "a.pdf").stat().st_size > 1000)
            app.export_numbers(True)         # 要的是图片：名字后面是 .pdf 也存成图片
            self.assertTrue(self.wait(shown, 20))
            self.assertTrue(list(Path(folder).glob("a.pdf*.png")))
            app.sent.destroy()

    def test_export_window(self):
        """分好类；点一样就关掉窗口再去做；看简谱时简谱在最前面。"""
        app, asked = self.app, []
        app.show_exports()
        box = app.sending
        self.wait(lambda: False, .4)
        self.picture(box, "export")
        rows = box.board.rows
        self.assertEqual(len(rows), 12)
        self.assertEqual([name for _, name, action in rows if not action], [t("音频")])          # 还没唱
        x, y = next(spot[:2] for spot, name, _ in rows if name == t("五线谱图片"))
        with mock.patch("choir_singer.app.filedialog.asksaveasfilename", side_effect=lambda **kw: asked.append(kw["defaultextension"]) or ""):
            box.board.event_generate("<ButtonRelease-1>", x=x + 5, y=y + 5)
            self.assertTrue(self.wait(lambda: asked))
        self.assertEqual((asked, box.winfo_exists()), ([".png"], 0))

    def test_guide(self):
        """新手引导：一步一步走，照着做了自己到下一步，卡片不挡住说的那个按钮；换语言、关掉都不出错。"""
        from choir_singer import guide
        app = self.app
        self.addCleanup(app.rehearse, ())
        guide.start(app)
        seen = []
        while app.guide:
            now, k = app.guide, app.guide.k
            self.assertTrue(self.wait(lambda: now.box.winfo_viewable()))
            app.update()
            box, target = now.box, guide.steps(app)[k][2]()
            seen.append(k)
            if k != 3:
                apart = box.winfo_rooty() + box.winfo_height() <= target.winfo_rooty() or box.winfo_rooty() >= target.winfo_rooty() + target.winfo_height()
                self.assertTrue(apart, k)
                self.assertEqual(len(now.ring), 4)
            if k == 2:
                app.rehearse(rehearse.choices(app)[1][1])
                self.assertTrue(self.wait(lambda: now.k == 3))
            else:
                now.go(1)
        self.assertEqual(seen, [0, 1, 2, 3, 4])
        guide.start(app)
        guide.stop(app)
        self.assertIsNone(app.guide)

    def test_only_my_part_is_silent(self):
        """排练时：突出我的，只听我的，不放我的；没选声部时都照常。"""
        app = self.app
        keys = rehearse.choices(app)[1][1]
        self.addCleanup(lambda: (settings.put("own", "mine"), app.rehearse(())))
        heard = lambda: ({row.back for row in app.rows if row.line.key in keys}, {row.back for row in app.rows if row.line.key not in keys})
        app.rehearse(keys)
        for own, wanted in (("only", ({1}, {0})), ("without", ({0}, {1})), ("mine", ({1}, {rehearse.SOFTER}))):
            settings.put("own", own)
            rehearse.refresh(app)
            self.assertEqual(heard(), wanted)
        settings.put("own", "without")
        app.rehearse(())
        self.assertEqual({row.back for row in app.rows}, {1})

    def test_sing_along(self):
        """假装麦克风里唱得低了 0.6 个半音：谱子上看得见，分数算得出来。"""
        app = self.app
        self.addCleanup(app.rehearse, ())
        with mock.patch("choir_singer.pitch.microphones", return_value=[(3, "Mic")]), mock.patch("choir_singer.pitch.Ear.open"), \
                mock.patch.object(app.player, "_do", lambda job: job()), mock.patch.object(app.player, "play", lambda lead=None: setattr(app.player, "playing", True)):
            app.rehearse(())
            app.open_rehearsal()
            panel, scorer = app.rehearsal, app.rehearsal.scorer
            self.addCleanup(lambda: panel.winfo_exists() and panel.destroy())
            self.assertTrue(self.wait(lambda: "Mic" in scorer.names))
            with mock.patch.object(panel.who, "_open_dropdown_menu") as opened:
                scorer.start()               # 还没选声部：醒目地提醒，打开单子
                self.assertIsNone(scorer.ear)
                self.assertTrue(self.wait(lambda: opened.called))
            self.assertEqual(panel.me.cget("text_color"), singalong.COLORS["wrong"])
            panel._pick(1)                   # 选好就开始
            self.assertIsNotNone(scorer.ear)
            self.assertNotEqual(panel.me.cget("text_color"), singalong.COLORS["wrong"])
            own = scorer.row
            self.assertEqual((own.back, {row.back for row in app.rows if row is not own}), (0, {1}))
            for note in own.line.notes[:12]:
                scorer.ear.frames += [(at + scorer.late, note.midi - .6, 0) for at in np.arange(note.start, note.end, .023)]
            self.assertTrue(self.wait(lambda: app.staff.canvas.find_withtag("sung")))
            self.picture(panel, "singing")
            scorer.stop()
        self.wait(lambda: False, .2)
        self.picture(panel, "sing_along")
        self.assertEqual({r.kind for r in scorer.results}, {"low"})
        self.assertGreaterEqual(len(scorer.results), 11)
        self.assertTrue(scorer.places.winfo_children())
        self.assertFalse(app.player.playing)
        past = pastsings.of(app.path.stem)[0]                # 自己存好了
        self.assertEqual((past["part"], past["total"], len(past["notes"])), (own.line.name, pitch.total(scorer.results), len(scorer.results)))
        marked = dict(app.staff.sung)
        panel.destroy()                      # 叉掉窗口：记号还在，按 Esc 收起
        self.wait(lambda: False, .1)
        self.assertTrue(app.staff.canvas.find_withtag("sung"))
        app.staff.select([])
        for _ in range(3):                   # 先关掉开着的面板这些
            app.staff._escape()
        self.assertFalse(app.staff.sung or app.staff.canvas.find_withtag("sung"))
        app.rehearse(())
        app.open_rehearsal()
        panel, scorer = app.rehearsal, app.rehearsal.scorer
        self.addCleanup(lambda: panel.winfo_exists() and panel.destroy())
        scorer.look_back(past)               # 再看一次
        self.assertEqual((app.staff.sung, scorer.row), (marked, own))
        self.assertTrue(scorer.places.winfo_children())
        changed = next(iter(marked))
        app.edit(lambda d: d.move([changed], 2), quick=False)
        self.assertTrue(self.wait(lambda: not app.staff.busy and not app.settle_wait))
        scorer.look_back(past)               # 改过的音对不上了，不画
        self.assertEqual(set(app.staff.sung), set(marked) - {changed})
        app.undo(-1)
        self.assertTrue(app.staff.legend)
        one = dict(past, at="2026-01-01T08:00:00", total=1)
        pastsings.bring_back(one)            # 只删一次，别的都在；还能放回原来的位置
        kept = pastsings.of(app.path.stem)
        pastsings.drop(past)
        self.assertEqual(pastsings.of(app.path.stem), [x for x in kept if x != past])
        pastsings.bring_back(past)
        self.assertEqual(pastsings.of(app.path.stem), kept)
        pastsings.forget(app.path.stem)
        self.assertEqual(pastsings.of(app.path.stem), [])
        own = scorer.row
        self.assertEqual((own.back, {row.back for row in app.rows if row is not own}), (1, {rehearse.SOFTER}))
        panel._leave()
        self.assertEqual({row.back for row in app.rows}, {1})
        self.wait(lambda: False, .1)
        self.assertFalse(app.staff.canvas.find_withtag("sung"))

    def test_new_parts_and_undo(self):
        """加了声部、撤回、再重做：左边一栏的行一直就是现在的这些行；没有选中的音，再写一遍只是提醒。"""
        app = self.app
        singer = harmonize.singers(app.document)[0][1]
        self.assertIsNotNone(app.edit(lambda d: harmonize.write(d, singer, False), quick=False))
        for way in (-1, 1, -1):
            app.undo(way)
            self.assertEqual([id(row) for row in app.headers.rows], [id(row) for row in app.rows])
            self.wait(lambda: False, .1)
        app.staff.selected = ["gone"]
        app.staff.repeat()
        self.assertIn(t("请先点选一个音符或休止符"), app.status.cget("text"))

    def test_a_menu_inside_a_menu(self):
        """指着带箭头的一项，旁边打开下一层；移过去还开着，移到别的一项就收起，点了里面的就都收起。"""
        from choir_singer import menus, popup
        app, done = self.app, []
        menu = popup.Popup(app)
        self.addCleanup(lambda: popup.close(app))
        menu.rows([("甲", "", lambda: done.append("甲")), ("乙", "", [("丙", "", lambda: done.append("丙")), ("丁", "", None)]), ("戊", "", [("己", "", None)])])
        menu.show(app.winfo_rootx() + 50, app.winfo_rooty() + 60)
        self.assertIsNone(menu.spots[2:] or None)            # 里面都点不了的，打不开
        middle = lambda window, k: ((window.spots[k][0][0] + window.spots[k][0][2]) // 2, (window.spots[k][0][1] + window.spots[k][0][3]) // 2)
        menu._point(1)
        self.assertTrue(self.wait(lambda: menu.child))
        inner = menu.child[1]
        self.assertTrue(menu.inside(inner.board))
        menu._point(None)
        inner._arrived(menu, 1)
        self.assertEqual((menu.lit, menu.child[1]), (1, inner))
        menu._point(0)
        self.assertTrue(self.wait(lambda: not menu.child))
        self.assertFalse(inner.winfo_exists())
        x, y = middle(menu, 1)
        menu._release(SimpleNamespace(x=x, y=y))             # 不等，直接点开
        inner = menu.child[1]
        x, y = middle(inner, 0)
        inner._release(SimpleNamespace(x=x, y=y))
        self.assertEqual((done, app.popup), (["丙"], None))
        for title, items in menus._contents(app):            # 真的菜单里，每个子菜单都画得出来
            menu = popup.Popup(app)
            menu.rows(items)
            for k, spot in enumerate(menu.spots):
                if isinstance(spot[1], list):
                    menu._unfold(k)
                    self.assertTrue(menu.child[1].spots, title)
            popup.close(app)

    def test_tall_menus_are_folded(self):
        """窗口矮的时候，长菜单分成几栏，一项也不少，点的地方也对。"""
        from choir_singer import menus
        items = dict(menus._contents(self.app))[t("谱子")]
        menu = popup.Popup(self.app)
        self.addCleanup(lambda: menu.winfo_exists() and menu.destroy())
        menu.rows(items)
        before = [spot[1:] for spot in menu.spots]
        menu.fold(400)
        self.assertLessEqual(int(menu.board.cget("height")), 400)
        self.assertEqual([spot[1:] for spot in menu.spots], before)
        for k, (box, *_) in enumerate(menu.spots):
            self.assertEqual([round(x) for x in menu.board.coords(f"box{k}")], [round(x) for x in box])
            self.assertEqual(menu._spot((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), k)
        popup.close(self.app)

    def test_midi_keyboard(self):
        """弹 MIDI 键盘：选中休止符，一个键写一个音，一起按的是和弦；选中的是音符，就改它的高低。"""
        app, staff, document = self.app, self.app.staff, self.app.document
        rest = next(n for n, note in document.notes.items() if note.find("rest") is not None and document.place[n][0] == 0)
        p, m, voice, event = document.event(rest)
        fake = SimpleNamespace(busy=[], count=lambda: 1, connect=lambda: ["Keys"], close=lambda: None)
        with mock.patch.object(app.midi_keys, "system", fake), mock.patch("choir_singer.app.in_front", lambda: True):
            play = lambda *data: (app.midi_keys.heard(bytes(data)), app._hear_keys())
            staff.select([rest])
            staff.set_length("eighth")
            version = document.version
            play(0x90, 66, 80), play(0x80, 66, 0)            # G 大调的升 fa
            play(0x90, 62, 80), play(0x90, 71, 80), play(0x80, 62, 0), play(0x80, 71, 0)
            written = [sorted(map(midi_of, e.notes)) for e in document.events(document.measure(p, m), voice) if e.start >= event.start and not e.rest]
            self.assertEqual(written, [[66], [62, 71]])
            first = next(n for n in document.notes if document.place[n] == (p, m) and document.notes[n].find("pitch") is not None and midi_of(document.notes[n]) == 66)
            staff.select([first])
            staff.typing = False
            play(0x90, 67, 80), play(0x80, 67, 0)
            self.assertEqual(midi_of(document.notes[first]), 67)
        while document.version != version:
            app.undo(-1)
        app.midi_keys.names = []

    def test_octave_line(self):
        """8va：声音不变，画低一个八度；在线下面点着写，写出来的音也算上这个八度。"""
        app, staff = self.app, self.app.staff
        document, p = app.document, len(app.document.parts) - 1
        names = [n.get("id") for n in document.measure(p, 1).findall("note") if n.findtext("staff") == "1"]
        staff.select(names)
        app.edit(lambda d: d.move(names, octaves=1), quick=False)            # 本来就高，才用得着 8va
        self.wait(lambda: not staff.busy)
        sounds = [midi_of(document.notes[n]) for n in names]

        def place(name):
            i = staff._page_of(name)
            x, y, _ = staff.pages[i].spots[name]
            canvas = staff.canvas
            found = staff._target(SimpleNamespace(x=x + .6 * staff.gap - canvas.canvasx(0), y=y + staff.pages[i].top - canvas.canvasy(0)))
            return found and found[3:5]
        height = lambda name: staff.pages[staff._page_of(name)].spots[name][1] - staff.pages[staff._page_of(name)].top
        before, high = [place(n) for n in names], height(names[0])
        self.assertTrue(all(before))
        staff.select(names)
        app.edit(lambda d: add_line(d, names, "8va"))
        self.assertTrue(self.wait(lambda: not staff.busy and any(m[0] == "octave" for m in staff.pages[0].marks)))
        self.assertGreater(height(names[0]) - high, 3 * staff.gap)
        self.assertEqual([place(n) for n in names], before)
        self.assertEqual([midi_of(document.notes[n]) for n in names], sounds)
        drawn = next(m for m in staff.pages[0].marks if m[0] == "octave")
        mark = staff._written(0, drawn)
        self.assertEqual((mark.kind, mark.text, mark.start), ("octave", "8va", (1, 0)))
        app.undo(-1)
        app.undo(-1)
        self.assertTrue(self.wait(lambda: not staff.busy and not any(m[0] == "octave" for m in staff.pages[0].marks)))

    def test_practice_pack(self):
        """还没有演唱：每个声部一份五线谱 PDF，勾了简谱就再加一份；还有一份完整的总谱。"""
        app = self.app
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / "pack"
            picked = pack.voices(app)[:2]
            with mock.patch("choir_singer.pack.ask", return_value=(home, True, picked, True, True)):
                app.export_pack()
                self.assertTrue(self.wait(lambda: not app.working and home.exists() and len(list(home.iterdir())) == 5, 30))
            self.wait(lambda: False, .3)
            self.assertTrue(all(x.read_bytes().startswith(b"%PDF") for x in home.iterdir()))
            app.sent.destroy()

    def test_wheel_turned_while_the_window_was_stuck(self):
        """卡住的时候转了很多下，接着只先算两格；画面跟上以后照样能放大。"""
        app, staff = self.app, self.app.staff
        self.wait(lambda: not staff.busy and not staff.glide)
        before = staff.scale
        for _ in range(12):
            staff._turn(1, (200, 200))
        self.assertAlmostEqual(staff.scale / before, 1.15 ** 2, 3)
        self.assertTrue(self.wait(lambda: not staff.glide))
        staff._turn(-1, (200, 200))
        self.assertAlmostEqual(staff.scale / before, 1.15, 3)
        self.assertTrue(self.wait(lambda: not staff.glide))
        self.assertIn("%", app.status.cget("text"))
        staff.fit_width()
        self.wait(lambda: False, .2)

    def test_automatic_pedal_only_where_it_is_seen(self):
        app, staff = self.app, self.app.staff
        self.wait(lambda: not staff.busy and not staff.glide)
        lines = [row.line for row in app.rows if row.line.piano]
        with mock.patch.object(type(lines[0]), "drawn", property(lambda line: line.piano and bool(line.pedal))):
            staff.draw_pedal()
            self.assertTrue(staff.autos)
            seen = {place for place in staff.autos if staff._in_sight(place[0])}
            self.assertEqual(staff.autoed, seen)
            self.assertEqual(len(staff.canvas.find_withtag("auto")), sum(len(staff.autos[place]) for place in seen))
            self.assertEqual(sum(item in staff._items() for items in staff.autos.values() for item in items), sum(map(len, staff.autos.values())))
            staff._to_end(1)
            self.assertLessEqual({place for place in staff.autos if staff._in_sight(place[0])}, staff.autoed)
            staff._to_end(0)
        staff.draw_pedal()

    def test_empty_staves_left_out(self):
        """女高音整行休止：勾了以后 PDF 里那一行不印，窗口里和不勾的时候照旧。"""
        app, staff = self.app, self.app.staff
        self.wait(lambda: not staff.busy)
        names = [n.get("id") for n in app.document.parts[0].iter("note") if n.find("rest") is None]
        staff.select(names)
        app.edit(lambda d: d.delete(names))
        self.wait(lambda: not staff.busy)
        counted = {}
        for hidden in (False, True):
            staff.print_out(lambda pages, hidden=hidden: counted.update({hidden: [len(s.staves) for page, _ in pages for s in page.systems]}), hidden=hidden)
            self.assertTrue(self.wait(lambda: hidden in counted, 20))
        self.assertEqual(set(counted[False]), {6})
        self.assertEqual((counted[True][0], set(counted[True][1:])), (6, {5}))      # 第一行还是列出所有声部
        # 屏幕上收起来以前，在空着的那一行上点右键，可以只收起空着的；有音的行没有这一项
        labels = lambda name: (staff.select([name]), [y[0] for x in menus.beside(app) if x for y in (x[2] if isinstance(x[2], list) else [x])])[1]
        rest, sung = (next(n.get("id") for n in part.iter("note")) for part in app.document.parts[:2])
        self.assertIn("只收起空着的谱表", labels(rest))
        self.assertNotIn("只收起空着的谱表", labels(sung))
        self.assertEqual({len(s.staves) for page in staff.pages for s in page.systems}, {6})
        app.undo(-1)
        self.assertTrue(self.wait(lambda: not staff.busy))

    def test_print(self):
        """打印：做好 PDF，交给看 PDF 的软件。上次的清掉，正开着的不动。"""
        app, opened = self.app, []
        with mock.patch("choir_singer.app.open_path", opened.append):
            for k in range(2):
                app.print_score()
                self.assertTrue(self.wait(lambda: len(opened) > k, 30))
        self.assertTrue(opened[-1].read_bytes().startswith(b"%PDF"))
        self.assertEqual(len(list(opened[-1].parent.glob("*.pdf"))), 1)

    def test_copy_as_a_picture(self):
        app, staff, got = self.app, self.app.staff, []
        self.wait(lambda: not staff.busy)
        with mock.patch("choir_singer.snippet.put", got.append):
            for k, block in enumerate((((0, 1), (0, 1)), ((0, 1), (1, 2)))):
                staff.select_bars(*block)
                staff.copy_picture()
                self.assertTrue(self.wait(lambda: len(got) > k, 30))
        one, four = (image.size for image in got)
        self.assertTrue(300 < one[0] < four[0] and 100 < one[1] < four[1])
        with mock.patch("choir_singer.snippet.put", side_effect=OSError("busy")):
            staff.copy_picture()
            self.assertTrue(self.wait(lambda: "busy" in app.status.cget("text"), 30))

    def test_practice_web_page(self):
        app = self.app
        self.assertTrue(self.wait(lambda: all(row.track or not row.voice for row in app.rows) and not app.working and not app.staff.busy, 30))
        with tempfile.TemporaryDirectory() as folder, mock.patch("choir_singer.webpage.ask", return_value=""), \
                mock.patch("choir_singer.app.filedialog.asksaveasfilename", return_value=str(Path(folder) / "a")):
            row = next(row for row in app.rows if row.voice)
            track, row.track = row.track, None               # 声音还没好：等一下，好了自己接着导出
            app.export_web()
            app.export_web()
            self.assertFalse(app.working)
            row.track = track
            self.assertTrue(self.wait(lambda: app.working, 10))
            self.assertTrue(self.wait(lambda: not app.working, 40))
            page = (Path(folder) / "a.html").read_text("utf-8")
            app.sent.destroy()
        self.assertEqual(page.count('"image":'), page.count('"staff":'))
        self.assertEqual(page.count('"sound":'), sum(row.track is not None for row in app.rows))

    def test_playing_while_exporting(self):
        """导出的时候可以播放、跳小节，不能改谱子；导出的是开始那一刻的音量。中途可以不要了。"""
        app = self.app
        self.assertTrue(self.wait(lambda: all(row.track or not row.voice for row in app.rows) and not app.working and not app.staff.busy, 30))
        track, version = app.mixer.tracks[0], app.document.version
        self.addCleanup(setattr, track, "volume", track.volume)
        heard = float(np.abs(track.block(0, 44100)).max())
        still = app._exporting("")
        try:
            track.volume = 0
            self.assertAlmostEqual(float(np.abs(still.twin(track).block(0, 44100)).max()), heard, 5)
            with mock.patch.object(app.player, "play") as play:
                app.toggle()
                self.assertTrue(play.called)
            app._seek(0)
            app.skip_bar(1)
            self.assertGreater(app.timeline.position, 0)
            self.assertIsNone(app.edit(lambda d: d.delete([self.notes[6]])))
            self.assertEqual(app.document.version, version)
            app.stop_export()
            with tempfile.TemporaryDirectory() as folder, self.assertRaises(InterruptedError):
                still.export({Path(folder) / "a.wav": None}, cancelled=app.stop.is_set)
        finally:
            app._busy(False)
            app._seek(0)
        self.assertFalse(app.work.exporting or app.blocked)

    def test_only_some_parts(self):
        """收起几个声部：谱子上没有它们，选不到也改不到；要去看的时候自己打开。"""
        app, staff, document = self.app, self.app.staff, self.app.document
        self.wait(lambda: not staff.busy)
        self.addCleanup(lambda: (staff.show_parts(set()), self.wait(lambda: not staff.waiting and not staff.busy, 30)))
        rows, whole = len(staff.pages[0].systems[0].staves), document.table()
        text = document.xml.text()
        staff.show_parts({1, 2})
        self.assertTrue(self.wait(lambda: not staff.busy and len(staff.pages[0].systems[0].staves) == rows - 2, 30))
        page = staff.pages[0]
        self.assertFalse({document.place[n][0] for n in page.spots} & {1, 2})
        third = [sum(s) / 2 for s in page.systems[0].staves][1]
        self.assertEqual(staff._staff_at(0, 0, third)[:2], whole[3])
        staff.select_all()
        self.assertEqual(staff.block[:2], (0, 0))            # 到收起来的地方为止
        staff.select_bars((4, 0), (0, 0))
        self.assertEqual(staff.block[:2], (3, 4))
        self.assertTrue(staff._tints(0, 0))
        staff.copy()
        staff.select_bars((0, 0), (0, 0))
        staff.paste()                                        # 会盖住看不见的声部
        self.assertEqual(document.xml.text(), text)
        hidden = next(n for n in document.notes if document.place[n][0] == 1)
        shown = next(n for n in document.notes if document.place[n][0] == 0)
        staff.select([shown, hidden])
        self.assertEqual(staff.selected, [shown])
        staff.move(steps=1) if "steps" in staff.app.document.move.__code__.co_varnames else staff.articulate("staccato")
        self.assertTrue(self.wait(lambda: not staff.busy, 30))
        self.assertEqual(len(staff.pages[0].systems[0].staves), rows - 2)      # 只重排一行的时候也不出来
        app.undo(-1)
        staff.select([hidden], show=True)
        self.assertFalse(app.work.unseen)
        self.assertTrue(self.wait(lambda: not staff.busy and len(staff.pages[0].systems[0].staves) == rows, 30))

    def test_right_click(self):
        """右键：先选中点的音、小节或记号，再弹出能做什么；点在选中的一段里面，选择不变。"""
        from choir_singer import menus
        app, staff = self.app, self.app.staff
        self.wait(lambda: not staff.busy)
        page, canvas = staff.pages[0], staff.canvas

        def right(x, y):
            staff._right(SimpleNamespace(x=x - canvas.canvasx(0), y=y + page.top - canvas.canvasy(0), x_root=10, y_root=10))
            self.assertTrue(app.popup and app.popup.winfo_exists())
            return [item[0] for item in menus.beside(app) if item]
        names = list(page.words)[:3]
        words = right(*page.spots[names[0]][:2])
        self.assertEqual(staff.selected, [names[0]])
        self.assertIn(t("写歌词"), words)
        staff.select(names)
        right(*page.spots[names[1]][:2])
        self.assertEqual(staff.selected, names)
        system = page.systems[0]
        inside = lambda m, k: (sum(system.measures[m]) / 2, sum(system.staves[k]) / 2)
        empty = next((m, k) for k in range(len(system.staves)) for m in range(len(system.measures))
                     if all(abs(x - inside(m, k)[0]) > 2 * staff.gap or abs(y - inside(m, k)[1]) > 2 * staff.gap for x, y, _ in page.spots.values()))
        self.assertIn(t("删掉这个小节"), right(*inside(*empty)))
        self.assertEqual(staff.block, (empty[1], empty[1], empty[0], empty[0]))
        mark = next(m for m in page.marks if m[0] == "dynamics")
        self.assertEqual(right((mark[3] + mark[5]) / 2, (mark[4] + mark[6]) / 2), [t("删除这个记号")])
        popup.close(app)
        staff.select([])

    def test_find_a_command(self):
        """找功能：中英文都找得到，名字最像的在前面，现在不能用的不会真的去做。"""
        from choir_singer import finder
        app = self.app
        items = finder.everything(app)
        first = lambda words: finder.search(items, words)[0]
        self.assertIn(first("移调")[1], [x[1] for x in finder.search(items, "transpose")])
        self.assertIn("8va", first("8VA")[1])
        self.assertEqual(finder.search(items, "  ") + finder.search(items, "qqqq"), [])
        self.assertTrue(all(callable(x[3]) or x[3] is None for x in items))
        with mock.patch("choir_singer.finder.settings.get", return_value=[first("移调")[1], "没有这个"]):
            offered = [x[1] for x in finder.offered(items)]
        self.assertEqual(offered[0], first("移调")[1])                      # 最近找过的在最前面，不重复
        self.assertEqual(len(offered), len(set(offered)))
        self.assertGreater(len(offered), 5)
        done = []
        with mock.patch("choir_singer.finder.everything", return_value=[("a", "bee", "", None, "bee"), ("a", "beetle", "", lambda: done.append(1), "beetle")]):
            app.find_feature()
            box = app.seeking
            field = next(w for w in box.winfo_children()[0].winfo_children() if hasattr(w, "insert"))
            field.insert(0, "bee")
            self.wait(lambda: False, .2)
            rows = box.winfo_children()[0].winfo_children()[2:]
            click = lambda row: row.winfo_children()[-1]._label.event_generate("<Button-1>")
            click(rows[0])                   # beetle 能用，排在前面
            self.assertTrue(self.wait(lambda: done))
        self.assertFalse(box.winfo_exists())


if __name__ == "__main__":
    unittest.main()