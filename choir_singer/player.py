"""播放混音，随时可以暂停和跳转。

一个单独的线程提前混好约一秒半的声音放到传送带上，另一个进程（speaker）从那里拿给声卡，所以界面卡住一会儿，声音也不断。
混好以后又调了音量、换了钢琴，已经放上去的那些重新混，从旧的淡到新的。
"""
import queue
import threading
import time

import numpy as np

from .i18n import Text
from .slow import Slow, step
from .speaker import BLOCK, ENDED, EPOCH, LAST, LEADING, PLAYING, POSITION, SLOTS, SR, STARVED, TAKEN, WRITTEN, Belt, Speaker

SOON = 5                                     # 马上要放的这几段不重新混，约 0.12 秒：来不及
LOOK = .03                                   # 多久看一次有没有调过音量


class PlayerError(Exception):
    """没法播放，消息可以直接给用户看。"""


class Player:
    def __init__(self, mixer):
        self.mixer = mixer
        self.belt = Belt()
        self.speaker, self.feeder = Speaker(self.belt), None
        self.begin = self.mixed = 0          # 上一次跳转到了哪里；混到了哪里。单位是采样
        self.lock, self.closed = threading.Lock(), threading.Event()
        self.speed, self.slow = 1, Slow(self._sound)         # 放多快；放慢时用的
        self.clicks = None                   # 节拍器，None 是关着
        self.lead = np.zeros((0, 2), np.float32)             # 开始以前数的拍子，还没放到传送带上的
        self.loop = None                     # 循环的 (开始, 结束)，单位是采样
        self.heard = self.held = None        # 混的时候各条音轨是什么样子；looked 是什么时候看的
        self.over = None                     # 哪一次跳转以后，已经混到头了
        self.looked, self.again = 0, None    # again：从第几段起要重新混
        self.fading = False                  # 重新混的第一段，要从旧的淡过来
        self.starting, self.trouble = False, None            # 正在打开声卡准备播放；没打开成的原因，由界面来说
        self.jobs, self.worker = queue.SimpleQueue(), None

    @property
    def position(self):
        """已经放到哪里，单位是采样。"""
        head = self.belt.head
        return int(head[POSITION]) if head[LAST] == head[EPOCH] else self.begin

    @property
    def seconds(self):
        return self.position / SR

    @property
    def playing(self):
        head = self.belt.head
        return bool(head[PLAYING] and head[ENDED] != head[EPOCH])

    @playing.setter
    def playing(self, playing):
        self.belt.head[PLAYING] = int(playing)

    @property
    def counting(self):
        """还在数预备拍。"""
        head = self.belt.head
        return bool(len(self.lead) or head[LEADING] and head[LAST] == head[EPOCH])

    @property
    def starved(self):
        """有多少次声卡来要声音，却还没混好。"""
        return int(self.belt.head[STARVED])

    def seek(self, seconds):
        self._jump(max(0, min(int(seconds * SR), self.mixer.length)))

    def _jump(self, position, lead=None):
        with self.lock:
            head = self.belt.head
            if head[ENDED] == head[EPOCH]:   # 已经放完了，跳回去不要自己又放起来
                head[PLAYING] = 0
            self.begin = self.mixed = position
            self.lead = self.lead[:0] if lead is None else lead
            self.again = None
            head[EPOCH] += 1

    def toggle(self):
        self.pause() if self.playing or self.starting else self.play()

    @property
    def stalled(self):
        """正在播放，声卡却不来要声音了：多半是拔了耳机或关了音箱。"""
        return self.playing and self.belt.clock[0] > 0 and time.monotonic() - self.belt.clock[0] > 1.5

    def set_loop(self, begin=None, end=None):
        """循环播放 begin 到 end 秒；不给就取消。"""
        self.loop = None if begin is None else (int(begin * SR), max(int(end * SR), int(begin * SR) + BLOCK))
        self._jump(self.position)            # 提前混好的可能已经过了头

    def set_speed(self, speed):
        self.speed = speed
        self._jump(self.position)

    def set_clicks(self, clicks):
        self.clicks = clicks
        self._jump(self.position)

    def play(self, lead=None):
        """lead 是开始以前先放的声音。"""
        position = self.position
        if self.loop and not self.loop[0] <= position < self.loop[1]:
            position = self.loop[0]
        if position >= self.mixer.length:
            position = 0
        self._jump(position, None if lead is None else lead.copy())
        self.starting = True
        self._do(self._start)

    def _start(self):
        try:
            self._open()
            self.playing = self.starting     # 打开声卡的时候又按了暂停，就不放了
        except PlayerError as e:
            self.trouble = e
        self.starting = False

    def ping(self, wave):
        """不用播放整首，单独响一下。没有声音设备也可以改谱子，所以不报错。"""
        self.belt.ring((np.repeat(wave[:, None], 2, 1) if wave.ndim == 1 else wave).astype(np.float32))
        self._do(self._ping)

    def _ping(self):
        began = time.monotonic()
        try:
            self._open()
        except PlayerError:
            pass
        if time.monotonic() - began > .3:    # 声卡打开得太慢，这时再响就和动作对不上了
            self.belt.ring(np.zeros((0, 2), np.float32))

    def warm_up(self):
        """先把声卡打开，第一次点音符就能马上响。"""
        self._do(self._ping)

    def _do(self, job):
        """和声卡打交道有时要一两秒，都放在同一个后台线程里按顺序做，界面不用等。"""
        if self.worker is None:
            self.worker = threading.Thread(target=self._work, daemon=True)
            self.worker.start()
        self.jobs.put(job)

    def _work(self):
        while True:
            self.jobs.get()()

    def _open(self):
        try:
            self.speaker.open()
        except OSError as e:
            raise PlayerError(Text("找不到音频设备，没法播放。导出的文件不受影响。")) from e
        if self.feeder is None:
            self.feeder = threading.Thread(target=self._feed, daemon=True)
            self.feeder.start()

    def pause(self):
        self.playing = self.starting = False
        self._jump(self.position)

    # ---------- 混音 ----------
    def _feed(self):
        """一直保持传送带上有混好的声音。"""
        while not self.closed.is_set():
            if not (self.playing or self.starting) or not self._step():
                self.closed.wait(.01)

    def _step(self):
        """做一小段。没有要做的就返回 False。"""
        if time.monotonic() - self.looked > LOOK:
            self._look()
        if self.belt.waiting < SOON * 2:     # 快放完了，先接上，再管调过的
            return self._more() or self._renew()
        return self._renew() or self._more()

    def _more(self):
        """接着往后混一段。"""
        with self.lock:
            epoch, at, lead, loop, length = self.belt.head[EPOCH], self.mixed, self.lead, self.loop, self.mixer.length
        if self.belt.waiting >= SLOTS or self.over == epoch:
            return False
        if len(lead):
            sound = np.concatenate([lead[:BLOCK], np.zeros((max(BLOCK - len(lead), 0), 2), np.float32)])
            note = at, at, -(-max(len(lead) - BLOCK, 0) // BLOCK), False
        else:
            if loop and at >= loop[1]:       # 到头了，接着混开头
                at = loop[0]
            sound, after = self._mix(at, BLOCK), at + step(BLOCK, self.speed)
            last = after >= length and not loop
            note = at, min(after, length) if last else after, 0, last
        with self.lock:
            if epoch == self.belt.head[EPOCH]:               # 不然就是刚跳到别处去了
                self.lead, self.mixed = lead[BLOCK:], note[1]
                self.belt.put(sound, *note)
                if note[3]:
                    self.over = epoch        # 最后一段放上去了
        return True

    def _look(self):
        """调过音量、换过声音没有。放上去以后又变了，就从马上要放的那几段后面开始重新混。"""
        self.looked, tracks = time.monotonic(), list(getattr(self.mixer, "tracks", ()))
        now = [id(self.mixer), self.mixer.master, self.mixer.length, self.clicks and id(self.clicks)] + [
            (id(x.sound), id(x.echo), x.volume, x.people, x.muted, x.solo, x.back, x.reverb, id(x.line),
             tuple(x.share), tuple(x.line.loudness)) for x in tracks]
        if self.heard is not None and now != self.heard:
            self.again, self.fading = int(self.belt.head[TAKEN]) + SOON, True
        self.heard, self.held = now, [(x.sound, x.echo, x.line) for x in tracks]           # 留着它们，编号就不会被别的用掉

    def _renew(self):
        """重新混一段已经放上去的。"""
        if self.again is None:
            return False
        n = max(self.again, int(self.belt.head[TAKEN]) + 2)
        self.fading = self.fading or n != self.again         # 中间有几段来不及换
        if n >= self.belt.head[WRITTEN]:
            self.again = None
            return False
        (epoch, start, _, leading, last), old = self.belt.note(n)
        if epoch == self.belt.head[EPOCH] and not leading and (start < self.mixer.length or last):
            after = start + step(BLOCK, self.speed)
            new = self._mix(start, BLOCK)
            if self.fading:
                new = old + (new - old) * np.linspace(0, 1, BLOCK, dtype=np.float32)[:, None]
            last = after >= self.mixer.length and not self.loop
            with self.lock:
                if epoch == self.belt.head[EPOCH]:
                    self.fading = not self.belt.change(n, new, (epoch, start, min(after, self.mixer.length) if last else after, 0, last))
                    if n + 1 == self.belt.head[WRITTEN]:
                        self.mixed, self.over = after, epoch if last else None
        with self.lock:
            if self.again is not None:
                self.again = n + 1
        return True

    def next_block(self, count=BLOCK):
        """声卡下一段会拿到什么。没有在后台混的线程，就现在混。"""
        self.belt.drop()
        if self.feeder is None and self.playing:
            while not self.belt.waiting and self._more():
                pass
        return self.belt.take()

    def _mix(self, at, count):
        out = self._sound(at, count) if self.speed == 1 else self.slow.next(at, count, self.speed)
        if self.clicks:
            self.clicks.add(out, at, self.speed)
            np.clip(out, -1, 1, out)
        return out

    def _sound(self, at, count):
        out = self.mixer.block(at, count, True)
        if len(out) < count:
            out = np.concatenate([out, np.zeros((count - len(out), 2), np.float32)])
        peak = float(np.abs(out).max())
        if peak > .98:                       # 播放时把音量或力度调大了：总音量跟着降，不破音
            self.mixer.master *= .98 / peak
            out *= .98 / peak
            if self.heard:                   # 这是自己降的，已经混好的不用再混
                self.heard[1] = self.mixer.master
        return out

    def close(self):
        self.closed.set()
        self.playing, done = False, threading.Event()
        self._do(lambda: (self.speaker.close(), done.set()))
        self.speaker.closed = True
        done.wait(1)
