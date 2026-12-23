"""合成：人声逐句唱，钢琴照谱子弹，每个声部得到一条音轨。"""
import copy
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from dataclasses import dataclass

import numpy as np

from . import piano
from .cache import Cache
from .i18n import t
from .lyrics import to_sounds
from .mixer import Track
from .singer import SR, Bank, split_phrases
from .voices import VOICES


@dataclass
class Job:
    line: object
    voice: str           # 声库 id；钢琴则是 SF2 文件的位置
    pan: float = 0.0     # 站位：-1 最左，1 最右
    seat: int = 0        # 同一个声部拆成几条线时，这是第几条


class Cancelled(Exception):
    pass


def default_voice(line):
    """中间音高低于中央 C 上方的 E，就默认用男声。"""
    return "piano" if line.piano else "tiger" if line.middle < 63 else "qixuan"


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
           finished=lambda part, track: None, cache=Cache(None)):
    """返回 (音轨列表, 不认识的词)。

    每个声部听起来有 singers 个人，其中 real 个是真的分别唱的，其余由他们的声音变化出来。
    progress 收到总进度（0 到 1）和说明文字；singing 收到第几个声部、这个声部唱完了多少；
    finished 收到做好的音轨，后面的声部就算出错，它也已经保住了。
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
    pool = ThreadPoolExecutor(min(3, (os.cpu_count() or 2) // 2 + 1))    # 再多就太占内存
    work = {}
    for index, (job, plan) in enumerate(zip(jobs, plans)):
        for person in range(real):
            for key, phrase in zip(keys[index], plan):
                if (key, person) not in work:
                    work[key, person] = pool.submit(_sing, banks[job.voice], job, phrase, person, steps, key, cache, cancelled)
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

    tracks = [None] * len(jobs)
    try:
        # 钢琴很快，放在最前面：音源有问题马上就能发现
        for index in sorted(range(len(jobs)), key=lambda i: not jobs[i].line.piano):
            job, plan = jobs[index], plans[index]
            if job.line.piano:
                progress(0, t("正在弹：{part}", part=job.line.name))
                tracks[index] = Track(job.line, piano.play(job.line, job.voice, length, cancelled))
                singing(index, 1)
                finished(index, tracks[index])
                continue
            dry = np.zeros(length, np.float32)
            for key, (notes, _) in zip(keys[index], plan):
                for person in range(singers):
                    ahead, wave = wait(work[key, person % real], t("正在唱：{part}", part=job.line.name))
                    at = notes[0].start + ahead
                    # 两条线唱同一句时是同一段声音，不变化一下就会叠成很响的一个人
                    who = job.seat * singers + person
                    if who >= real:
                        wave = _double(wave, who, at)
                    elif person:
                        at += np.random.default_rng(person).normal(0, .012)
                    _add(dry, wave, int(at * SR))
                left[key] -= 1
                if not left[key]:            # 后面不会再用到，腾出内存
                    for person in range(real):
                        del work[key, person]
                singing(index, notes[-1].end / job.line.end)
            tracks[index] = Track(job.line, dry, job.pan)
            finished(index, tracks[index])
    finally:
        pool.shutdown(cancel_futures=True)
        cache.trim()
    progress(1, t("正在混音……"))
    return tracks, unknown


def _sing(bank, job, phrase, person, steps, key, cache, cancelled):
    """唱一句，返回 (比第一个音提前多少秒, 声音)。"""
    if cancelled():
        raise Cancelled
    recipe = (VOICES.get(job.voice), key, person, steps)
    found = cache.get(recipe)
    if found:
        return found
    # 女声声库唱男低音：先高八度唱再降下来，并把音色调厚
    tone = dict(shift=12, gender=-.5) if job.voice == "qixuan" and job.line.middle < 58 else {}
    begin, wave = bank.sing(*phrase, style=person, steps=steps, **tone)
    ahead = begin - phrase[0][0].start
    cache.put(recipe, ahead, wave)
    return ahead, wave


def _double(wave, person, seed):
    """从一个人的声音变出另一个人：起音晚一点，快慢和音高再有些细小的漂移。比重新唱一遍快得多。"""
    random = np.random.default_rng([person, int(max(seed, 0) * 1000)])
    knots = int(len(wave) / SR / .5) + 2
    late = .02 + .012 * ((person - 1) % 3) + random.normal(0, .004, knots)
    times = np.arange(len(wave) + int(.1 * SR)) / SR
    return np.interp(times - np.interp(times, np.arange(knots) * .5, late), np.arange(len(wave)) / SR, wave,
                     left=0, right=0).astype(np.float32)


def _same(job, notes, sounds):
    """两句的这个值相等，唱出来就一样。最后一项是这一句的长度（秒）。"""
    start, low = notes[0].start, job.line.middle < 58
    return (job.voice, low, tuple((round(n.start - start, 3), round(n.end - start, 3), n.midi) for n in notes),
            tuple(s and (tuple(s.before), tuple(s.body)) for s in sounds), round(notes[-1].end - start, 3))


def _add(track, wave, at):
    wave, at = wave[max(0, -at):], max(0, at)
    wave = wave[:max(0, len(track) - at)]
    track[at:at + len(wave)] += wave
