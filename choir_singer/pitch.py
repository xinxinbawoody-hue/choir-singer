"""听出麦克风里唱的是多高，再和谱子比：哪里准，哪里偏高偏低，哪里没唱到。

听音高用自相关：声音往后挪一个周期，和自己最像。每 23 毫秒听一次，一次听 93 毫秒。
唱高或唱低整个八度都算对：女生可以跟着男高音练。声音只留在内存里，算完就没有了。
"""
import queue
import sys
import threading
import time
from bisect import bisect_right
from dataclasses import dataclass

import numpy as np

from .mixer import SR

RATE = SR // 2                               # 听音高用一半的采样率，够了
WINDOW, HOP = 2048, 512
LOW, HIGH = 65, 1200                         # 人声的范围（赫兹）
CLEAR, LOUD = .7, .0015                      # 多像自己才算有音高；多响才算在唱
FINE, RIGHT, WRONG = .2, .4, 1.5             # 差多少个半音：这以内满分、算准、再多就是唱成别的音了
LATE = .18                                   # 没有别的办法知道时，声音从出音箱到录进来大约晚多少秒
KINDS = "right", "high", "low", "wrong", "missed"


def pitch_of(wave):
    """一段声音有多高：(MIDI 音高, 多响)；没有在唱是 (None, 多响)。"""
    wave = wave - wave.mean()
    level = float(np.sqrt((wave ** 2).mean()))
    if level < LOUD:
        return None, level
    n = len(wave)
    spectrum = np.fft.rfft(wave, 2 * n)
    alike = np.fft.irfft(spectrum * spectrum.conj())[:n // 2]
    power = np.concatenate([[0], np.cumsum(wave ** 2)])
    lags = np.arange(n // 2)
    alike = 2 * alike / np.maximum(power[n - lags] + power[n] - power[lags], 1e-9)
    first, last = int(RATE / HIGH), min(int(RATE / LOW), n // 2 - 2)
    under = np.flatnonzero(alike[:last] < 0)                # 从第一次变成负数以后开始找，不然找到的是 0
    begin = max(first, under[0] if len(under) else last)
    inside = alike[begin:last + 1]
    tops = np.flatnonzero((inside[1:-1] >= inside[:-2]) & (inside[1:-1] > inside[2:])) + 1 if len(inside) > 2 else []
    if not len(tops) or inside[tops].max() < CLEAR:
        return None, level
    k = begin + next(i for i in tops if inside[i] >= .92 * inside[tops].max())       # 最前面的一个高峰；后面的是两倍、三倍的周期
    a, b, c = alike[k - 1:k + 2]
    lag = k + (a - c) / (2 * (a - 2 * b + c)) if a - 2 * b + c else k
    return 69 + 12 * float(np.log2(RATE / lag / 440)), level


class Ear:
    """一直听着麦克风，每一小段记一次 (谱子上第几秒, 音高或 None, 第几遍)。"""

    def __init__(self, now):
        """now() 是现在播放到第几秒、放多快；没有在播放是 None。"""
        self.now, self.frames, self.turn = now, [], 0
        self.rest, self.heard = np.zeros(0, np.float32), queue.SimpleQueue()
        self.latest = None, 0.0              # 刚听到的，给界面看
        self.asked, self.trouble, self.stream, self.audio = None, None, None, None
        self.loud = 0.0                      # 自己唱得最响的时候有多响
        self.closed = threading.Event()

    # ---------- 声音进来 ----------
    def put(self, wave, at):
        """收到一段 SR 采样率的单声道声音；at 是收到时 now() 的回答。"""
        wave = wave[:len(wave) // 2 * 2].reshape(-1, 2).mean(1)
        self.rest = np.concatenate([self.rest, wave])
        while len(self.rest) >= WINDOW:
            found = pitch_of(self.rest[:WINDOW])
            self.loud = max(self.loud * .9995, found[1])
            if found[1] < .06 * self.loud:   # 比自己唱的轻得多：是耳机里漏出来的伴奏
                found = None, found[1]
            self.latest = found
            if at:
                seconds, speed = at
                when = seconds - (len(self.rest) - WINDOW / 2) / RATE * speed
                if self.frames and when < self.frames[-1][0] - .1:
                    self.turn += 1           # 跳回前面了：再唱一遍
                self.frames.append((when, found[0], self.turn))
            self.rest = self.rest[HOP:]

    def _work(self):
        while not self.closed.is_set():
            try:
                wave, at = self.heard.get(timeout=.2)
            except queue.Empty:
                continue
            self.put(wave, at)

    def _fill(self, data, *_):
        self.asked = time.monotonic()
        self.heard.put((np.frombuffer(data, np.float32).copy(), self.now()))
        return None, 0

    # ---------- 麦克风 ----------
    def open(self, name=None):
        """打开麦克风，name 是哪一个，没有就用电脑默认的。打不开就记在 trouble 里。"""
        if self.closed.is_set():             # 还没轮到打开就停了
            return
        try:
            if sys.platform == "darwin":
                import sounddevice
                which = next((i for i, n in microphones() if n == name), None)
                self.stream = sounddevice.RawInputStream(samplerate=SR, channels=1, dtype="float32", blocksize=1024, device=which,
                                                         callback=lambda data, count, when, status: self._fill(bytes(data)))
                self.stream.start()
            else:
                import pyaudio
                which = next((i for i, n in microphones() if n == name), None)
                self.audio = pyaudio.PyAudio()
                self.stream = self.audio.open(rate=SR, channels=1, format=pyaudio.paFloat32, input=True, input_device_index=which,
                                              frames_per_buffer=1024, stream_callback=self._fill)
            self.asked = time.monotonic()
            threading.Thread(target=self._work, daemon=True).start()
        except Exception as e:
            self.trouble = e or OSError()
            self.close()

    @property
    def stalled(self):
        return self.asked is not None and time.monotonic() - self.asked > 2

    def close(self):
        self.closed.set()
        for thing, stop in ((self.stream, "close"), (self.audio, "terminate")):
            try:
                if thing:
                    getattr(thing, stop)()
            except Exception:
                pass
        self.stream = self.audio = None


def microphones():
    """电脑上的麦克风：[(号码, 名字)]。"""
    try:
        if sys.platform == "darwin":
            import sounddevice
            return [(i, d["name"]) for i, d in enumerate(sounddevice.query_devices()) if d["max_input_channels"] > 0]
        import pyaudio
        audio = pyaudio.PyAudio()
        try:                                 # 同一个麦克风会按几种接口各列一遍，只要默认的那一种
            api = audio.get_default_host_api_info()["index"]
            found = [audio.get_device_info_by_index(i) for i in range(audio.get_device_count())]
            return [(d["index"], str(d["name"])) for d in found if d["maxInputChannels"] > 0 and d["hostApi"] == api]
        finally:
            audio.terminate()
    except Exception:
        return []


# ---------- 比一比 ----------
@dataclass
class Result:
    note: object
    kind: str                                # KINDS 里的
    off: float = 0                           # 平均差几个半音，正的是偏高
    sung: float = 0                          # 唱出来的时间占几成
    points: float = 0


def folded(off):
    """差的半音数，不管高低几个八度。"""
    return (off + 6) % 12 - 6


def lateness(notes, frames):
    """声音录进来晚了多少秒：试着挪一挪，看哪里和谱子最合。太少了听不出来就是 None。"""
    sung = [(at, midi) for at, midi, _ in frames if midi is not None]
    if len(sung) < 60 or len({n.midi % 12 for n in notes}) < 3:
        return None
    at, midi = np.array(sung).T
    starts, ends, high = (np.array([getattr(n, k) for n in notes], float) for k in ("start", "end", "midi"))
    best = []
    for late in np.arange(-.05, .71, .02):
        k = np.searchsorted(starts, at - late, "right") - 1
        inside = (k >= 0) & (at - late < ends[k])
        off = folded(midi - high[k])
        if inside.any():                     # 整个人唱高或唱低了，也要对得上
            off = off - np.clip(np.median(off[inside]), -1.3, 1.3)
        best.append((float((inside * np.exp(-(off / .6) ** 2)).sum()), late))
    top = max(score for score, _ in best)
    if top < .25 * len(sung):                # 唱得和谱子差太远，猜出来的不可靠
        return None
    near = [late for score, late in best if score > .985 * top]
    return float(np.mean([near[0], near[-1]])) if near[-1] - near[0] < .15 else float(near[0])


def judge(notes, frames, late=LATE):
    """每个音唱得怎么样：[Result]。没有放到的音不算。同一个音唱了几遍，算最后一遍。"""
    turns = {}
    for at, midi, turn in frames:
        turns.setdefault(turn, []).append((at - late, midi))
    turns = [([at for at, _ in found], found) for _, found in sorted(turns.items())]
    step, found = HOP / RATE, []
    for note in notes:
        if note.spoken:                      # 念的没有音高
            continue
        long = note.end - note.start
        begin, end = note.start + min(.08, .25 * long), note.end - min(.04, .15 * long)          # 刚开口和收尾不算
        for ats, heard in reversed(turns):
            inside = heard[bisect_right(ats, begin):bisect_right(ats, end)]
            if len(inside) >= max(1, .5 * (end - begin) / step):
                break
        else:
            continue
        offs = [folded(midi - note.midi) for _, midi in inside if midi is not None]
        sung = len(offs) / len(inside)
        if sung < .3:
            found.append(Result(note, "missed", sung=sung))
            continue
        off = float(np.median(offs))
        far = abs(off)
        kind = "right" if far <= RIGHT else "wrong" if far > WRONG else "high" if off > 0 else "low"
        points = max(0, 1 - max(0, far - FINE) / 1) * min(1, sung / .6)
        found.append(Result(note, kind, off, sung, points))
    return found


def total(results):
    """总分，满分 100：长的音算得多一些。"""
    weight = [min(r.note.end - r.note.start, 2) for r in results]
    return round(100 * sum(w * r.points for w, r in zip(weight, results)) / sum(weight)) if results else 0


def lean(results):
    """整体偏高还是偏低，几个音分。"""
    offs = [r.off for r in results if r.kind in ("right", "high", "low")]
    return round(100 * float(np.median(offs))) if offs else 0
