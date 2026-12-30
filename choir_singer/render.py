"""合成：人声逐句唱，钢琴照谱子弹，每个声部得到一条音轨。"""
import copy
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter1d, map_coordinates
from scipy.signal import istft, stft

from . import piano
from .cache import Cache
from .i18n import t
from .lyrics import to_sounds
from .mixer import Track, alone_at
from .score import _runs
from .singer import SR, Bank, split_phrases
from .system import give_way
from .voices import VOICES


@dataclass
class Job:
    line: object
    voice: str           # 声库 id；钢琴则是 SF2 文件的位置
    pan: float = 0.0     # 站位：-1 最左，1 最右
    seat: int = 0        # 同一个声部拆成几条线时，这是第几条
    alone: bool = False  # 这个声部只有一个人


class Cancelled(Exception):
    pass


class Countdown:
    """估计还要唱多久。开头几秒是读以前记住的句子，特别快，不能算进去。"""

    def __init__(self, clock=time.monotonic):
        self.clock, self.begin, self.base = clock, clock(), None

    def left(self, fraction):
        now = self.clock()
        if self.base is None:
            if now - self.begin < 5:
                return ""
            self.base = now, fraction
        done = fraction - self.base[1]
        if now - self.base[0] < 10 or done < .02:
            return ""
        minutes = (1 - fraction) * (now - self.base[0]) / done / 60
        return t("，大约还要 {minutes} 分钟", minutes=round(minutes + .5)) if minutes >= 1 else t("，不到 1 分钟就好")


def default_voice(line):
    """名字里写了是男声还是女声就照着来；看不出来的，中间音高低于中央 C 上方的 E 就默认用男声。"""
    if line.piano:
        return "piano"
    men, women = (re.search(words, line.whole, re.I) for words in (r"tenor|baritone|\bbass\b|男|^(t|b|ten|bar)\.? ?\d?$",
                                                                  r"soprano|alto|女|^(s|a|sop|alt|mez)\.? ?\d?$"))
    return "tiger" if men and not women or bool(men) == bool(women) and line.middle < 63 else "qixuan"


def positions(lines):
    """各声部从左到右站开，钢琴在中间。"""
    singers = [i for i, line in enumerate(lines) if not line.piano]
    pans = [0.0] * len(lines)
    for k, i in enumerate(singers):
        if len(singers) > 1:
            pans[i] = -.6 + 1.2 * k / (len(singers) - 1)
    return pans


def render(jobs, seconds, singers=2, steps=10, real=1, latin="english", progress=lambda fraction, text: None,
           singing=lambda part, fraction: None, cancelled=lambda: False, load_bank=Bank,
           finished=lambda part, track: None, cache=Cache(None), most=4, steady=0, piece=None, near=None, wanted=lambda part, begin, end: True):
    """返回 (音轨列表, 不认识的词)。

    每个声部听起来有 singers 个人，其中 real 个是真的分别唱的，其余由他们的声音变化出来。
    progress 收到总进度（0 到 1）和说明文字；singing 收到第几个声部、这个声部唱完了多少；
    most 是最多同时唱几句，steady 是音准往谱上的音靠多少（0 到 1）。finished 收到做好的音轨，后面的声部就算出错，它也已经保住了。
    piece 每唱好一句就收到 (第几个声部, 这一句从几秒, 到几秒, 声音从几秒开始, 只有这一句的音轨)，不用等整个声部；wanted 说哪些句子不要。
    给了 near（第几秒），就先唱那附近的、wanted 要的句子，再从头把每个声部做完整。
    """
    progress(0, t("正在准备声音……"))
    length = int((seconds + 3) * SR)
    banks = {v: load_bank(v) for v in {j.voice for j in jobs if not j.line.piano}}
    unknown, plans = [], []
    for job in jobs:
        if job.line.piano:
            plans.append([])
            continue
        notes = copy.deepcopy(job.line.notes)
        sounds, bad = to_sounds(notes, banks[job.voice], latin)
        unknown += [w for w in bad if w not in unknown]
        plans.append(split_phrases(notes, sounds))
    # 分声部常常有整句相同的地方，重复的段落也是：一样的句子只唱一次
    keys = [[_same(job, *p) for p in plan] for job, plan in zip(jobs, plans)]
    left = Counter(k for ks in keys for k in ks)
    # 每一句是一件独立的活，按顺序排队，几句同时唱
    pool = ThreadPoolExecutor(min(_together(os.cpu_count() or 2, _free_memory()), most), initializer=give_way)
    work = {}
    order = [(index, k) for index, plan in enumerate(plans) for k in range(len(plan))]
    first, span = [], lambda index, k: (plans[index][k][0][0].start, plans[index][k][0][-1].end)
    if near is not None and piece:           # 从正在写的地方往后，再回头唱前面的
        first = sorted((x for x in order if wanted(x[0], *span(*x))), key=lambda x: (span(*x)[1] < near, abs(span(*x)[0] - near)))
    for index, k in first + order:
        for person in range(real):
            key = keys[index][k], person
            if key not in work:
                work[key] = pool.submit(_sing, banks[jobs[index].voice], jobs[index], plans[index][k], person, steps, key[0], cache, cancelled, steady)
    total = max(sum(key[-1] for key, _ in work), 1e-9)
    size = {future: key[-1] for (key, _), future in work.items()}

    def wait(future, text):
        while True:
            if cancelled():
                raise Cancelled
            progress(min(sum(size[f] for f in size if f.done()) / total, 1), text)
            try:
                return future.result(timeout=.2)
            except TimeoutError:
                if future.done():
                    raise

    def phrase(index, k):
        """一句的声音，几个人叠好了：(从第几个采样开始, 声音)。"""
        job, notes, text, waves = jobs[index], plans[index][k][0], t("正在唱：{part}", part=jobs[index].line.name), []
        solos = _runs(notes)
        for person in range(1 if job.alone else singers):
            ahead, wave = wait(work[keys[index][k], person % real], text)
            at = notes[0].start + ahead
            # 两条线唱同一句时是同一段声音，不变化一下就会叠成很响的一个人
            who = job.seat * singers + person
            # AI 唱第二遍也几乎一模一样，所以只要不是第一个人就都变一下。CHiAKi 的条款不许改音色
            if who:
                known = VOICES.get(job.voice), keys[index][k], person % real, steps, steady, who, int(max(at, 0) * 1000), DOUBLE
                found = cache.get(known)
                wave = found[1] if found else _double(wave, who, notes, at, new_timbre=job.voice != "chiaki")
                if not found:
                    cache.put(known, 0, wave)
            if solos and singers > 1 and not job.alone:        # 写着 Solo：只留第一个人，和几个人叠起来差不多响
                only = alone_at(solos, at + np.arange(len(wave)) / SR)
                wave = wave * (1 + (SOLO * singers ** .5 - 1) * only if not person else 1 - only)
            waves.append((int(at * SR), wave))
        begin = min(at for at, _ in waves)
        dry = np.zeros(max(at + len(wave) for at, wave in waves) - begin, np.float32)
        for at, wave in waves:
            _add(dry, wave, at - begin)
        return begin, dry

    def show(index, k, begin, dry):
        if piece and wanted(index, *span(index, k)):
            piece(index, *span(index, k), begin / SR, Track(jobs[index].line, np.pad(dry, (0, SR // 2)), jobs[index].pan))

    tracks = [None] * len(jobs)
    try:
        for index, k in first:
            show(index, k, *phrase(index, k))
        # 钢琴很快，放在最前面：音源有问题马上就能发现
        for index in sorted(range(len(jobs)), key=lambda i: not jobs[i].line.piano):
            job = jobs[index]
            if job.line.piano:
                progress(0, t("正在弹：{part}", part=job.line.name))
                tracks[index] = Track(job.line, piano.play(job.line, job.voice, length, cancelled))
                singing(index, 1)
                finished(index, tracks[index])
                continue
            dry = np.zeros(length, np.float32)
            for k, key in enumerate(keys[index]):
                begin, sound = phrase(index, k)
                _add(dry, sound, begin)
                if not first:
                    show(index, k, begin, sound)
                left[key] -= 1
                if not left[key]:            # 后面不会再用到，腾出内存
                    for person in range(real):
                        del work[key, person]
                singing(index, span(index, k)[1] / job.line.end)
            tracks[index] = Track(job.line, dry, job.pan)
            finished(index, tracks[index])
    finally:
        pool.shutdown(cancel_futures=True)
        cache.trim()
    progress(1, t("正在混音……"))
    return tracks, unknown


def _together(threads, memory):
    """同时唱几句。每句用两个核；处理器通常一个核算两个线程。memory 是空闲内存（GB），不知道就是 None。"""
    cores = threads if sys.platform == "darwin" else threads // 2             # 苹果的处理器，一个核只算一个线程
    return 4 if cores >= 8 and memory and memory >= 4 else min(3, cores + 1)


def _free_memory():
    if sys.platform == "darwin":             # 没有现成的办法问空闲多少，按装了多少的一半算
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 31
    if sys.platform != "win32":
        return None
    import ctypes
    status = (ctypes.c_uint64 * 8)(64)       # MEMORYSTATUSEX：前 4 个字节是大小，第三个数是空闲内存
    return status[2] / 2 ** 30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None


def _sing(bank, job, phrase, person, steps, key, cache, cancelled, steady=0):
    """唱一句，返回 (比第一个音提前多少秒, 声音)。"""
    if cancelled():
        raise Cancelled
    recipe = (VOICES.get(job.voice), key, person, steps) + ((steady,) if steady else ())
    found = cache.get(recipe)
    if not found and job.voice != "qixuan" and job.line.middle < 58:          # 以前的版本记住的
        found = cache.get((recipe[0], (key[0], True, *key[2:]), *recipe[2:]))
    if found:
        return found
    # 女声声库唱男低音：先高八度唱再降下来，并把音色调厚
    tone = dict(shift=12, gender=-.5) if job.voice == "qixuan" and job.line.middle < 58 else {}
    def check():
        if cancelled():
            raise Cancelled

    begin, wave = bank.sing(*phrase, style=person, steps=steps, check=check, steady=steady, **tone)
    ahead = begin - phrase[0][0].start
    cache.put(recipe, ahead, wave)
    return ahead, wave


SOLO = .85                                   # 一个人领唱时比大家一起唱轻多少（倍）
DOUBLE = 1                                   # _double 的算法改了就加一，以前记住的不再用
HOP = 441                                    # 每 10 毫秒量一次音高


def _pitch(wave, notes, at):
    """每 10 毫秒实际唱的音高（MIDI 音高，带小数）和谱子上的音高。没有音高的地方（辅音、换气）是 NaN。

    已经知道唱的是哪个音，只在它上下找，所以又快又不会认错八度。at 是这段声音从第几秒开始。
    """
    size, count = 2048, len(wave) // HOP + 1
    padded = np.pad(wave, (size // 2, size))
    times = at + np.arange(count) * HOP / SR
    found, written = np.full(count, np.nan), np.full(count, float(notes[0].midi))
    for i, note in enumerate(notes):
        until = notes[i + 1].start if i + 1 < len(notes) else np.inf
        here = np.flatnonzero((times >= (note.start if i else -np.inf)) & (times < until))
        written[here] = note.midi
        beside = [n.midi for n in notes[max(i - 1, 0):i + 1 + (note.glide and i + 1 < len(notes))]]            # 刚换音时可能还在从前一个音滑过来
        low, high = (440 * 2 ** ((m - 69) / 12) for m in (min(beside) - 1.5, max(beside) + 1.5))
        lags = np.arange(int(SR / high) - 1, int(SR / low) + 3)
        for block in np.array_split(here, len(here) // 512 + 1):
            if not len(block):
                continue
            frames = np.stack([padded[k * HOP:k * HOP + size] for k in block])
            spectrum = np.fft.rfft(frames * np.hanning(size), 2 * size)
            match = np.fft.irfft(np.abs(spectrum) ** 2)[:, :lags[-1] + 1]
            window = np.fft.irfft(np.abs(np.fft.rfft(np.hanning(size), 2 * size)) ** 2)[lags]
            near = match[:, lags] / (match[:, :1] + 1e-9) * window.max() / window
            best = near[:, 1:-1].argmax(1) + 1
            a, b, c = (near[np.arange(len(block)), best + d] for d in (-1, 0, 1))
            period = lags[best] + .5 * (a - c) / np.where(a - 2 * b + c < -1e-9, a - 2 * b + c, -1e-9)
            clear = (b > .5 * window.max() / window[0]) & (b > a) & (b > c) & (match[:, 0] > 1e-3)
            found[block[clear]] = 69 + 12 * np.log2(SR / period[clear] / 440)
    return found, written


def _own_pitch(sung, written, notes, at, person, random):
    """另一个人的音高和这个人差多少个半音，每 10 毫秒一个数。sung 和 written 是 _pitch 量出来的。

    同样的颤音、同样的偏音晚一点再出现一次，一听就是同一个人。所以把原来的颤音和偏音去掉，换上自己的。
    """
    known = np.flatnonzero(~np.isnan(sung))
    if len(known) < 20:
        return np.zeros(len(sung))
    index = np.arange(len(sung))
    off = np.interp(index, known, (sung - written)[known])
    held = np.ones(len(sung))                # 刚换音的时候在滑音，不要动它
    for note in notes:
        held[np.abs(at + index * HOP / SR - note.start) < .02] = 0
    held *= np.clip(2 - 2 * np.abs(off), 0, 1) * ~np.isnan(sung)
    held = gaussian_filter1d(held, 3)
    off = np.clip(off, -.8, .8)
    slow = gaussian_filter1d(off, 9)         # 去掉颤音，剩下的是慢慢的偏高偏低。颤音量出来比实际的浅一点，所以下面多减三成
    body = np.random.default_rng(person)
    rate = body.uniform(4.9, 6.1) + gaussian_filter1d(random.normal(0, 1, len(sung)), 40) * 4
    swing = np.sin(2 * np.pi * (np.cumsum(rate) * HOP / SR + random.uniform()))
    since = np.zeros(len(sung))
    for note in notes:
        here = (at + index * HOP / SR >= note.start) & (at + index * HOP / SR < note.end)
        since[here] = np.clip((at + index[here] * HOP / SR - note.start - .25) / .4, 0, 1) * (note.end - note.start > .45)
    depth = body.uniform(.12, .2)
    wander = gaussian_filter1d(random.normal(0, 1, len(sung)), 45) * 12.6 * .05      # 上下大约 5 音分
    return held * (-1.3 * (off - slow) - .7 * slow + swing * since * depth + wander)


def _bend(wave, sung, change, late, count):
    """每个时刻升高 change 个半音，同时晚 late 个采样，返回 count 个采样。change 和 late 每 10 毫秒一个数。

    升高的办法是放快一点。放快以后会越来越早，就在浊音里重复或跳过整整几个周期补回来，接缝听不出来，音高也一点不变。
    （用忽快忽慢来补的话，音高会跟着偏，最多能偏 40 音分。）
    """
    slide = np.r_[0, -np.cumsum(2 ** (change / 12) - 1)[:-1]] * HOP       # 只管音高的话，会晚多少
    slide = np.interp(np.arange(count), np.arange(len(slide)) * HOP, slide)
    longer = np.pad(wave, (0, max(count - len(wave), 0) + SR // 10))
    loud = np.convolve(np.abs(longer), np.ones(HOP) / HOP, "same")
    quiet = .02 * loud.max()
    joins, jump = [(0, late[0])], late[0]
    for i in range(3, len(sung) - 3, 3):
        n = i * HOP
        want, here = late[i] - slide[min(n, count - 1)] - jump, int(n - slide[min(n, count - 1)] - jump)
        if n >= count - HOP or not SR // 20 < here < len(longer) - SR // 20 or n - joins[-1][0] < 3 * HOP:
            continue
        if np.isnan(sung[i - 2:i + 3]).any():
            if abs(want) > 20 and loud[here] < quiet:        # 没有声音的地方怎么接都行
                jump += want
                joins.append((n, jump))
            continue
        period = SR / (440 * 2 ** ((sung[i] - 69) / 12))
        if abs(want) < .7 * period or np.ptp(sung[i - 2:i + 3]) > .5:     # 正在滑音，等一等
            continue
        near = want + np.arange(-int(.6 * period), int(.6 * period) + 1)
        near = near[np.abs(near) > .4 * period]
        half = int(1.2 * period)
        this = longer[here - half:here + half]
        spots = here - np.round(near).astype(int)
        if spots.min() < half or spots.max() > len(longer) - half:
            continue
        others = np.stack([longer[s - half:s + half] for s in spots])
        like = others @ this / (np.linalg.norm(others, axis=1) * np.linalg.norm(this) + 1e-9)
        best = like.argmax()
        if like[best] > .8:
            jump += np.round(near[best])
            joins.append((n, jump))
    joins.append((count, jump))
    made, fade = np.zeros(count, np.float32), int(.012 * SR)
    for k, ((a, shift), (b, _)) in enumerate(zip(joins, joins[1:])):
        end = min(b + fade, count)
        piece = map_coordinates(longer, [np.arange(a, end) - slide[a:end] - shift], order=3, output=np.float32)
        ramp = np.linspace(0, 1, fade, dtype=np.float32)
        if k:
            piece[:fade] *= ramp[:len(piece)]
        if end > b:
            piece[b - a:] *= 1 - ramp[:end - b]
        made[a:end] += piece
    return made


def _double(wave, person, notes, at, new_timbre=True):
    """从一个人的声音变出另一个人，比重新唱一遍快得多。at 是这段声音从第几秒开始。

    只是晚一点再放一遍的话，两份声音太像，叠起来像在空管子里说话。所以要有自己的颤音和音准，快慢时早时晚，
    再打乱各个频率之间的相位，把口腔的共鸣稍微移高或移低，像换了一个人的嗓子。
    """
    random = np.random.default_rng([person, int(max(at, 0) * 1000)])
    body = np.random.default_rng(person)     # 同一个人从头到尾嗓子不变
    count = len(wave) + int(.05 * SR)
    sung, written = _pitch(wave, notes, at)
    change = _own_pitch(sung, written, notes, at, person, random)
    if any(n.spoken for n in notes):         # 念的地方没有谱上的音高可以比：每个人整体高一点或低一点
        times = at + np.arange(len(sung)) * HOP / SR
        said = np.any([(times >= n.start - .1) & (times < n.end) for n in notes if n.spoken], 0)
        sung[said], change[said] = np.nan, body.uniform(-.5, .5)
    step = 130                               # 每个字有时早一点有时晚一点，平均不拖后
    sway = random.normal(.001, .007, int(len(sung) / step) + 5)
    late = map_coordinates(sway, [np.arange(len(sung)) / step], order=3, mode="nearest") * SR
    moved = _bend(wave, sung, change, late, count)

    bins = stft(moved, SR, nperseg=2048, noverlap=1536)[2]
    high, long = bins.shape
    knots = random.uniform(-np.pi, np.pi, (high // 6 + 4, 1)) + random.normal(0, .9, (high // 6 + 4, long // 40 + 4)).cumsum(1)
    grid = np.meshgrid(np.arange(high) / 6, np.arange(long) / 40, indexing="ij")
    bins = bins * np.exp(.8j * map_coordinates(knots, grid, order=3, mode="nearest"))
    if new_timbre:
        ripple = np.fft.irfft(np.log(np.abs(bins) + 1e-7), axis=0)
        ripple[50:-49] = 0                   # 只留下共鸣的形状，去掉一条条泛音
        shape = np.fft.rfft(ripple, axis=0).real
        source = np.clip(np.arange(high) / (1 + body.uniform(.015, .035) * (1 if person % 2 else -1)), 0, high - 1)
        shifted = map_coordinates(shape, np.meshgrid(source, np.arange(long), indexing="ij"), order=1)
        bins = bins * np.exp(np.clip(shifted - shape, -1.4, 1.4))
    return istft(bins, SR, nperseg=2048, noverlap=1536)[1][:count].astype(np.float32)


def _same(job, notes, sounds):
    """两句的这个值相等，唱出来就一样。最后一项是这一句的长度（秒）。"""
    start, low = notes[0].start, job.voice == "qixuan" and job.line.middle < 58         # 只有绮萱唱低音时换唱法，见 _sing
    exact = lambda seconds: round(seconds - start + 1e-6, 3)             # 加一点点：同一句在别的小节里，算出来的秒数末尾会差一丝，不能一个进一个舍
    begins = [n.start for n, s in zip(notes, sounds) if s] + [notes[-1].end]
    held = max(b - a for a, b in zip(begins, begins[1:])) > 2.5         # 以前长音的末尾会没有声音，记住的不能再用
    return (job.voice, low, tuple((exact(n.start), exact(n.end), n.midi) for n in notes),
            tuple(s and (tuple(s.before), tuple(s.body)) for s in sounds), *(["held"] if held else []),
            *([("spoken", tuple((i, s.tone if s else 0) for i, (n, s) in enumerate(zip(notes, sounds)) if n.spoken))] if any(n.spoken for n in notes) else []),
            *([("glide", tuple(i for i, n in enumerate(notes) if n.glide))] if any(n.glide for n in notes[:-1]) else []), exact(notes[-1].end))


def _add(track, wave, at):
    wave, at = wave[max(0, -at):], max(0, at)
    wave = wave[:max(0, len(track) - at)]
    track[at:at + len(wave)] += wave
