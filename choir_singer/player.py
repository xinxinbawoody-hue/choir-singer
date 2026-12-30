"""播放混音，随时可以暂停和跳转。

声卡每隔二十几毫秒就要一小段声音，晚一点就会发出电音一样的杂音。
所以由一个单独的线程提前混好一小段存着，声卡来要的时候直接拿走，界面再忙也来得及。
"""
import ctypes
import queue
import sys
import threading
import time
from collections import deque

import numpy as np

from .i18n import Text
from .mixer import SR
from .slow import Slow, step

BLOCK = 1024                                 # 声卡一次要多少个采样
AHEAD = 10                                   # 提前混好几段，约 0.23 秒


class PlayerError(Exception):
    """没法播放，消息可以直接给用户看。"""


def _device():
    """现在默认用哪个设备出声。插拔耳机后会变。别的系统不管，返回 None。"""
    if sys.platform != "win32":
        return _mac_device() if sys.platform == "darwin" else None

    class Caps(ctypes.Structure):            # WAVEOUTCAPSW
        _fields_ = [("maker", ctypes.c_ushort), ("product", ctypes.c_ushort), ("version", ctypes.c_uint), ("name", ctypes.c_wchar * 32),
                    ("formats", ctypes.c_uint), ("channels", ctypes.c_ushort), ("reserved", ctypes.c_ushort), ("support", ctypes.c_uint)]
    winmm, number, flags, caps = ctypes.WinDLL("winmm"), ctypes.c_uint(0), ctypes.c_uint(0), Caps()
    every = ctypes.c_void_p(-1)              # WAVE_MAPPER；0x2015 是 DRVM_MAPPER_PREFERRED_GET
    if winmm.waveOutMessage(every, 0x2015, ctypes.byref(number), ctypes.byref(flags)):
        return winmm.waveOutGetNumDevs()
    winmm.waveOutGetDevCapsW(ctypes.c_size_t(number.value), ctypes.byref(caps), ctypes.sizeof(caps))
    return winmm.waveOutGetNumDevs(), caps.name


def _mac_device():
    """苹果电脑上默认出声设备的号码。"""
    try:
        audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    except OSError:
        return None
    code = lambda word: int.from_bytes(word, "big")
    where = (ctypes.c_uint32 * 3)(code(b"dOut"), code(b"glob"), 0)       # kAudioHardwarePropertyDefaultOutputDevice
    device, size = ctypes.c_uint32(0), ctypes.c_uint32(4)
    failed = audio.AudioObjectGetPropertyData(ctypes.c_uint32(1), where, ctypes.c_uint32(0), None, ctypes.byref(size), ctypes.byref(device))
    return None if failed else device.value


class MacAudio:
    """和 PyAudio 用法一样的播放。PyAudio 没有给苹果电脑做好的安装包，所以那边用 sounddevice。"""

    def __init__(self):
        import sounddevice
        self.sound = sounddevice
        sounddevice._terminate()             # 重新找一遍设备：耳机可能换过了
        sounddevice._initialize()

    def open(self, fill):
        def callback(out, count, when, status):
            out[:] = fill(None, count, None, None)[0]
        stream = self.sound.RawOutputStream(samplerate=SR, channels=2, dtype="float32", blocksize=BLOCK, callback=callback)
        stream.start()
        return stream

    def terminate(self):
        pass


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
        self.speed, self.slow = 1, Slow(self._sound)         # 放多快；放慢时用的
        self.clicks = None                   # 节拍器，None 是关着
        self.lead = self.pings               # 开始以前数的拍子，数完才往前走
        self.loop = None                     # 循环的 (开始, 结束)，单位是采样
        self.asked = self.device = None      # 声卡上次来要声音的时间、打开的是哪个设备
        self.starting, self.trouble = False, None            # 正在打开声卡准备播放；没打开成的原因，由界面来说
        self.jobs, self.worker = queue.SimpleQueue(), None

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
        self.pause() if self.playing or self.starting else self.play()

    @property
    def stalled(self):
        """正在播放，声卡却不来要声音了：多半是拔了耳机或关了音箱。"""
        return self.playing and self.asked is not None and time.monotonic() - self.asked > 1.5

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
        if self.loop and not self.loop[0] <= self.position < self.loop[1]:
            self._jump(self.loop[0])
        if self.position >= self.mixer.length:
            self._jump(0)
        self.lead = self.lead[:0] if lead is None else lead.copy()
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
        with self.lock:
            new = (np.repeat(wave[:, None], 2, 1) if wave.ndim == 1 else wave).astype(np.float32)
            old = self.pings[:min(len(new), 400)]
            new[:len(old)] += old * np.linspace(1, 0, len(old), dtype=np.float32)[:, None]      # 上一个音还没响完：很快地收掉，不要“啪”一声
            self.pings = new
        self._do(self._ping)

    def _ping(self):
        began = time.monotonic()
        try:
            self._open()
        except PlayerError:
            pass
        if time.monotonic() - began > .3:    # 声卡打开得太慢，这时再响就和动作对不上了
            with self.lock:
                self.pings = self.pings[:0]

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
        """打开声卡。换了耳机或音箱、或者声卡没反应了，就重新打开。"""
        device = _device()
        if self.stream and self.asked is not None and (device != self.device or time.monotonic() - self.asked > 1.5):
            self._let_go()
        if self.stream is None:
            try:
                if sys.platform == "darwin":
                    self.audio = MacAudio()
                    self.stream = self.audio.open(self._fill)
                else:
                    import pyaudio
                    self.audio = self.audio or pyaudio.PyAudio()
                    self.stream = self.audio.open(rate=SR, channels=2, format=pyaudio.paFloat32, output=True,
                                                  frames_per_buffer=BLOCK, stream_callback=self._fill)
            except Exception as e:
                self._let_go()
                raise PlayerError(Text("找不到音频设备，没法播放。导出的文件不受影响。")) from e
            self.asked, self.device = time.monotonic(), device
            if self.feeder is None:
                self.feeder = threading.Thread(target=self._feed, daemon=True)
                self.feeder.start()

    def pause(self):
        self.playing = self.starting = False
        self.lead = self.lead[:0]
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
                    self.mixed = at + step(BLOCK, self.speed)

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
            if len(self.lead):               # 还在数拍子
                out, self.lead = self.lead[:count], self.lead[count:]
                return np.concatenate([out, np.zeros((count - len(out), 2), np.float32)])
            if self.feeder is None:
                out = self._mix(self.position, count)
            elif self.ready:
                self.position, out = self.ready.popleft()
            else:                            # 还没混好：先给静音，等一等
                return np.zeros((count, 2), np.float32)
            self.position += step(count, self.speed)
            if self.position >= self.mixer.length and not self.loop:
                self.position, self.playing = self.mixer.length, False
            return out

    def _mix(self, at, count):
        out = self._sound(at, count) if self.speed == 1 else self.slow.next(at, count, self.speed)
        if self.clicks:
            self.clicks.add(out, at, self.speed)
            np.clip(out, -1, 1, out)
        return out

    def _sound(self, at, count):
        out = self.mixer.block(at, count, True)
        peak = float(np.abs(out).max())
        if peak > .98:                       # 播放时把音量或力度调大了：总音量跟着降，不破音
            self.mixer.master *= .98 / peak
            out *= .98 / peak
        return out

    def close(self):
        self.closed.set()
        done = threading.Event()
        self._do(lambda: (self._let_go(), done.set()))
        done.wait(.5)

    def _let_go(self):
        """放开声卡。设备已经不在了的话会报错，不用管。"""
        for thing, stop in ((self.stream, "close"), (self.audio, "terminate")):
            try:
                if thing:
                    getattr(thing, stop)()
            except Exception:
                pass
        self.stream = self.audio = None
