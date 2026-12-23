"""播放混音，随时可以暂停和跳转。

声卡每隔二十几毫秒就要一小段声音，晚一点就会发出电音一样的杂音。
所以由一个单独的线程提前混好一小段存着，声卡来要的时候直接拿走，界面再忙也来得及。
"""
import threading
import time
from collections import deque

import numpy as np

from .i18n import Text
from .mixer import SR

BLOCK = 1024                                 # 声卡一次要多少个采样
AHEAD = 10                                   # 提前混好几段，约 0.23 秒


class PlayerError(Exception):
    """没法播放，消息可以直接给用户看。"""


class Player:
    def __init__(self, mixer):
        self.mixer = mixer
        self.position = 0                    # 已经放到哪里，单位是采样
        self.playing = False
        self.audio = self.stream = self.feeder = None
        self.ready, self.mixed = deque(), 0  # 提前混好的声音，和混到了哪里
        self.jumps = 0                       # 跳转过几次，用来丢掉跳转之前混的声音
        self.lock, self.closed = threading.Lock(), threading.Event()
        self.pings = np.zeros((0, 2), np.float32)            # 点选音符时响一下的声音
        self.loop = None                     # 循环的 (开始, 结束)，单位是采样
        self.asked = self.paused = None      # 声卡上次来要声音、上次按暂停的时间

    @property
    def seconds(self):
        return self.position / SR

    def seek(self, seconds):
        self._jump(max(0, min(int(seconds * SR), self.mixer.length)))

    def _jump(self, position):
        with self.lock:
            self.position = self.mixed = position
            self.jumps += 1
            self.ready.clear()

    def toggle(self):
        self.pause() if self.playing else self.play()

    @property
    def stalled(self):
        """正在播放，声卡却不来要声音了：多半是拔了耳机或关了音箱。"""
        return self.playing and self.asked is not None and time.monotonic() - self.asked > 1.5

    def set_loop(self, begin=None, end=None):
        """循环播放 begin 到 end 秒；不给就取消。"""
        self.loop = None if begin is None else (int(begin * SR), max(int(end * SR), int(begin * SR) + BLOCK))
        self._jump(self.position)            # 提前混好的可能已经过了头

    def play(self):
        if self.loop and not self.loop[0] <= self.position < self.loop[1]:
            self._jump(self.loop[0])
        if self.position >= self.mixer.length:
            self._jump(0)
        self._open()
        self.playing = True

    def ping(self, wave):
        """不用播放整首，单独响一下。"""
        self._open()
        self.paused = time.monotonic()
        with self.lock:
            self.pings = np.repeat(wave[:, None], 2, 1).astype(np.float32)

    def _open(self):
        # 停了一会儿再播放时重新打开声卡，这样会用现在接着的耳机或音箱
        if self.stream and self.asked is not None and (
                self.paused and time.monotonic() - self.paused > 3 or time.monotonic() - self.asked > 1.5):
            self._let_go()
        if self.stream is None:
            try:
                import pyaudio
                self.audio = self.audio or pyaudio.PyAudio()
                self.stream = self.audio.open(rate=SR, channels=2, format=pyaudio.paFloat32, output=True,
                                              frames_per_buffer=BLOCK, stream_callback=self._fill)
            except Exception as e:
                raise PlayerError(Text("找不到音频设备，没法播放。导出的文件不受影响。")) from e
            self.asked = time.monotonic()
            if self.feeder is None:
                self.feeder = threading.Thread(target=self._feed, daemon=True)
                self.feeder.start()

    def pause(self):
        self.playing, self.paused = False, time.monotonic()
        self._jump(self.position)            # 暂停时可能会改音量，重新混

    def _feed(self):
        """一直保持有几段混好的声音。"""
        while not self.closed.is_set():
            if not self.playing or len(self.ready) >= AHEAD or self.mixed >= self.mixer.length and not self.loop:
                self.closed.wait(.005)
                continue
            jumps, at = self.jumps, self.mixed
            loop = self.loop
            if loop and at >= loop[1]:       # 到头了，接着混开头
                at = loop[0]
            sound = self._mix(at, BLOCK)
            with self.lock:
                if jumps == self.jumps:
                    self.ready.append((at, sound))
                    self.mixed = at + BLOCK

    def _fill(self, data, count, info, status):
        """声卡要声音时调用。暂停时给静音，设备一直开着，所以再按播放没有延迟。"""
        self.asked = time.monotonic()
        out = self.next_block(count)
        with self.lock:
            now, self.pings = self.pings[:count], self.pings[count:]
        out[:len(now)] += now
        return out.tobytes(), 0   # 0 就是 pyaudio.paContinue

    def next_block(self, count):
        with self.lock:
            if not self.playing:
                return np.zeros((count, 2), np.float32)
            if self.feeder is None:
                out = self._mix(self.position, count)
            elif self.ready:
                self.position, out = self.ready.popleft()
            else:                            # 还没混好：先给静音，等一等
                return np.zeros((count, 2), np.float32)
            self.position += count
            if self.position >= self.mixer.length and not self.loop:
                self.position, self.playing = self.mixer.length, False
            return out

    def _mix(self, at, count):
        out = self.mixer.block(at, count)
        peak = float(np.abs(out).max())
        if peak > .98:                       # 播放时把音量或力度调大了：总音量跟着降，不破音
            self.mixer.master *= .98 / peak
            out *= .98 / peak
        return out

    def close(self):
        self.closed.set()
        self._let_go()

    def _let_go(self):
        """放开声卡。设备已经不在了的话会报错，不用管。"""
        for thing, stop in ((self.stream, "close"), (self.audio, "terminate")):
            try:
                if thing:
                    getattr(thing, stop)()
            except Exception:
                pass
        self.stream = self.audio = None
