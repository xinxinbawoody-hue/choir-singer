"""把声音送到声卡，在单独的进程里做。

声卡每隔二十几毫秒就要一小段声音，晚一点就断。软件的界面、演唱、排版都在另外的进程里，再忙也耽误不到这里。
两边靠一条传送带（Belt）：那边提前混好一秒半放上来，这边一段一段拿走。
"""
import ctypes
import multiprocessing
import os
import sys
import threading
import time

import numpy as np

SR = 44100
BLOCK = 1024                                 # 声卡一次要多少个采样
SLOTS = 64                                   # 传送带上最多放几段，约 1.5 秒
PING = 4 * SR                                # 点音符响的那一下最长多少
EPOCH, WRITTEN, TAKEN, PLAYING, LAST, POSITION, LEADING, ENDED, STARVED, PINGS = range(10)


class Belt:
    """两个进程共用的一块内存。

    每一段声音放在一个格子里，格子比段数多，table 说第几段在哪个格子：要换掉已经放上去的一段，先在空格子里写好，
    再改 table，所以另一边不会拿到写了一半的。EPOCH 是跳转过几次，跳转以前的那些段都不算数。
    """

    def __init__(self, memory=None):
        cells = SLOTS + 1
        sizes = [("head", np.int64, (16,)), ("clock", np.float64, (2,)), ("table", np.int64, (SLOTS,)), ("notes", np.int64, (cells, 5)),
                 ("lengths", np.int64, (2,)), ("sounds", np.float32, (cells, BLOCK, 2)), ("waves", np.float32, (2, PING, 2))]
        total = sum(np.dtype(kind).itemsize * int(np.prod(shape)) for _, kind, shape in sizes)
        self.memory = memory if memory is not None else multiprocessing.get_context("spawn").RawArray(ctypes.c_byte, total + 16)
        at = 0
        for name, kind, shape in sizes:
            count = int(np.prod(shape))
            setattr(self, name, np.frombuffer(self.memory, kind, count, at).reshape(shape))
            at += np.dtype(kind).itemsize * count
        self.spare = SLOTS                   # 现在空着的格子
        if memory is None:
            self.table[:] = range(SLOTS)
            self.head[LAST] = self.head[ENDED] = -1
        self.pinged, self.ping = 0, np.zeros((0, 2), np.float32)             # 拿走声音的那一边：响到第几下了，还剩多少

    # ---------- 放上来的那一边 ----------
    @property
    def waiting(self):
        """放上来还没拿走的有几段。跳转以前的也占着地方，声卡下次来的时候就清掉。"""
        return int(self.head[WRITTEN] - self.head[TAKEN])

    def put(self, sound, start, after, leading=0, last=False):
        """放上一段：从第 start 个采样起，放完以后到了 after。leading 是后面还有几段预备拍。"""
        n = int(self.head[WRITTEN])
        self._write(n, sound, (self.head[EPOCH], start, after, leading, last))
        self.head[WRITTEN] = n + 1

    def note(self, n):
        """第 n 段的 (第几次跳转, 开始, 结束, 预备拍, 是不是最后一段) 和声音。"""
        cell = self.table[n % SLOTS]
        return self.notes[cell].tolist(), self.sounds[cell]

    def change(self, n, sound, note):
        """换掉已经放上来的第 n 段。快要拿走的不能换，返回 False。"""
        if n <= self.head[TAKEN] + 1:
            return False
        self._write(n, sound, note)
        return True

    def _write(self, n, sound, note):
        cell = self.spare
        self.sounds[cell], self.notes[cell] = sound, note
        self.spare, self.table[n % SLOTS] = int(self.table[n % SLOTS]), cell

    def ring(self, wave):
        """单独响一下，马上就要听到，不排队。"""
        number = int(self.head[PINGS]) + 1
        wave = wave[:PING]
        self.waves[number % 2, :len(wave)], self.lengths[number % 2] = wave, len(wave)
        self.head[PINGS] = number

    # ---------- 拿走的那一边 ----------
    def take(self):
        """声卡要的一段。没在放就是静音，设备一直开着，所以再按播放没有延迟。"""
        self.clock[0] = time.monotonic()
        out = self._next()
        number = int(self.head[PINGS])
        if number != self.pinged:
            new, old = self.waves[number % 2, :self.lengths[number % 2]].copy(), self.ping
            keep = old[:400]                 # 上一个音还没响完：很快地收掉，不要“啪”一声
            if len(new) < len(keep):
                new = np.concatenate([new, np.zeros((len(keep) - len(new), 2), np.float32)])
            new[:len(keep)] += keep * np.linspace(1, 0, len(keep), dtype=np.float32)[:, None]
            self.pinged, self.ping = number, new
        if len(self.ping):
            now, self.ping = self.ping[:BLOCK], self.ping[BLOCK:]
            out[:len(now)] += now
        return out

    def drop(self):
        """跳转以前放上来的都不要了。返回接下来是第几段。"""
        n, written = int(self.head[TAKEN]), int(self.head[WRITTEN])
        while n < written and self.note(n)[0][0] != self.head[EPOCH]:
            n += 1
        self.head[TAKEN] = n
        return n

    def _next(self):
        head, epoch, n = self.head, int(self.head[EPOCH]), self.drop()
        if head[PLAYING] and head[ENDED] != epoch:
            if n < head[WRITTEN]:
                (_, _, after, leading, last), sound = self.note(n)
                out = sound.copy()
                head[POSITION], head[LEADING] = after, leading
                head[LAST] = epoch
                if last:
                    head[ENDED] = epoch
                head[TAKEN] = n + 1
                return out
            head[STARVED] += 1               # 没来得及混好：先给静音，等一等
        return np.zeros((BLOCK, 2), np.float32)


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


class Pretend(threading.Thread):
    """假的声卡：声音拿来就扔掉。"""

    def __init__(self, belt):
        super().__init__(daemon=True)
        self.belt, self.going = belt, True
        self.start()

    def run(self):
        at = time.perf_counter()
        while self.going:
            self.belt.take()
            at += BLOCK / SR
            time.sleep(max(at - time.perf_counter(), 0))

    def close(self):
        self.going = False


class Card:
    """声卡。换了耳机或音箱、或者声卡没反应了，就重新打开。"""

    def __init__(self, belt):
        self.belt, self.audio, self.stream, self.device = belt, None, None, None

    def open(self):
        device = _device()
        if self.stream and (device != self.device or time.monotonic() - self.belt.clock[0] > 1.5):
            self.close()
        if self.stream is None:
            fill = lambda data, count, info, status: (self.belt.take().tobytes(), 0)         # 0 就是 pyaudio.paContinue
            try:
                if "CHOIR_SINGER_NO_CARD" in os.environ:     # 自动检查用：没有声卡的机器上，按声卡的节奏来拿
                    self.stream = Pretend(self.belt)
                elif sys.platform == "darwin":
                    self.audio = MacAudio()
                    self.stream = self.audio.open(fill)
                else:
                    import pyaudio
                    self.audio = self.audio or pyaudio.PyAudio()
                    self.stream = self.audio.open(rate=SR, channels=2, format=pyaudio.paFloat32, output=True,
                                                  frames_per_buffer=BLOCK, stream_callback=fill)
            except Exception:
                self.close()
                raise
            self.belt.clock[0], self.device = time.monotonic(), device

    def close(self):
        """放开声卡。设备已经不在了的话会报错，不用管。"""
        for thing, stop in ((self.stream, "close"), (self.audio, "terminate")):
            try:
                if thing:
                    getattr(thing, stop)()
            except Exception:
                pass
        self.stream = self.audio = None


class Speaker:
    """放声音的那个进程，从软件这边看。"""

    def __init__(self, belt):
        self.belt, self.process, self.line, self.closed = belt, None, None, False

    def open(self):
        """声卡打开着，就什么也不做。打不开就报 OSError。"""
        if self.closed:
            raise OSError("closed")
        if self.process is None or not self.process.is_alive():
            self.close()
            context = multiprocessing.get_context("spawn")
            self.line, far = context.Pipe()
            self.process = context.Process(target=_work, args=(self.belt.memory, far), daemon=True)
            self.process.start()
            far.close()
        try:
            self.line.send("open")
            until = time.monotonic() + 20
            while not self.line.poll(.1):
                if not self.process.is_alive() or time.monotonic() > until:
                    raise EOFError
            trouble = self.line.recv()
        except (EOFError, OSError) as e:
            self.close()
            raise OSError("speaker") from e
        if trouble:
            raise OSError(trouble)

    def close(self):
        if self.line is not None:
            self.line.close()                # 那边看到这头关了，就放开声卡结束
        if self.process is not None:
            self.process.join(.5)
            if self.process.is_alive():
                self.process.terminate()
        self.process = self.line = None


def _work(memory, line):
    from .turns import hurry
    hurry(process=True)
    card = Card(Belt(memory))
    while True:
        try:
            line.recv()
        except (EOFError, OSError):          # 软件关了
            card.close()
            return
        try:
            card.open()
            answer = None
        except Exception as e:
            answer = repr(e)
        try:
            line.send(answer)
        except OSError:
            card.close()
            return
