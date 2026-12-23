"""合成：人声逐句唱，钢琴照谱子弹，每个声部得到一条音轨。"""
import copy
from collections import Counter
from dataclasses import dataclass

import numpy as np

from . import piano
from .i18n import t
from .lyrics import to_sounds
from .mixer import Track
from .singer import SR, Bank, split_phrases


@dataclass
class Job:
    line: object
    voice: str           # 声库 id；钢琴则是 SF2 文件的位置
    pan: float = 0.0     # 站位：-1 最左，1 最右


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


def render(jobs, seconds, singers=2, steps=20, latin="english", progress=lambda fraction, text: None,
           singing=lambda part, fraction: None, cancelled=lambda: False, load_bank=Bank,
           finished=lambda part, track: None):
    """返回 (音轨列表, 不认识的词)。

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
    total = max(sum(k[-1] for k in left) * singers, 1e-9)
    done, tracks, sung = 0, [None] * len(jobs), {}
    # 钢琴很快，放在最前面：音源有问题马上就能发现
    for index in sorted(range(len(jobs)), key=lambda i: not jobs[i].line.piano):
        job, plan = jobs[index], plans[index]
        if job.line.piano:
            progress(done / total, t("正在弹：{part}", part=job.line.name))
            tracks[index] = Track(job.line, piano.play(job.line, job.voice, length, cancelled))
            singing(index, 1)
            finished(index, tracks[index])
            continue
        dry = np.zeros(length, np.float32)
        # 女声声库唱男低音：先高八度唱再降下来，并把音色调厚
        tone = dict(shift=12, gender=-.5) if job.voice == "qixuan" and job.line.middle < 58 else {}
        for person in range(singers):
            # 每个人起音略有先后，音色和音高细节也不同，听起来才像一群人
            late = np.random.default_rng(person).normal(0, .012) if person else 0
            for key, (notes, sounds) in zip(keys[index], plan):
                if cancelled():
                    raise Cancelled
                progress(done / total, t("正在唱：{part}（第 {person}/{singers} 人）",
                                         part=job.line.name, person=person + 1, singers=singers))
                if (key, person) not in sung:
                    begin, wave = banks[job.voice].sing(notes, sounds, style=person, steps=steps, **tone)
                    sung[key, person] = begin - notes[0].start, wave
                    done += key[-1]
                ahead, wave = sung[key, person]
                _add(dry, wave, int((notes[0].start + ahead + late) * SR))
                if person == singers - 1:
                    left[key] -= 1
                    if not left[key]:        # 后面不会再用到，腾出内存
                        for k in range(singers):
                            sung.pop((key, k), None)
                singing(index, (person + notes[-1].end / job.line.end) / singers)
        tracks[index] = Track(job.line, dry, job.pan)
        finished(index, tracks[index])
    progress(1, t("正在混音……"))
    return tracks, unknown


def _same(job, notes, sounds):
    """两句的这个值相等，唱出来就一样。最后一项是这一句的长度（秒）。"""
    start, low = notes[0].start, job.line.middle < 58
    return (job.voice, low, tuple((round(n.start - start, 3), round(n.end - start, 3), n.midi) for n in notes),
            tuple(s and (tuple(s.before), tuple(s.body)) for s in sounds), round(notes[-1].end - start, 3))


def _add(track, wave, at):
    wave, at = wave[max(0, -at):], max(0, at)
    wave = wave[:max(0, len(track) - at)]
    track[at:at + len(wave)] += wave
