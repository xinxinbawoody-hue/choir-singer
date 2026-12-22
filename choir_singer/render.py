"""把整份谱子唱出来：每个声部逐句合成，再混成一个文件。"""
import copy
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import fftconvolve

from .i18n import t
from .lyrics import to_sounds
from .singer import SR, Bank, split_phrases


@dataclass
class Job:
    line: object
    voice: str           # 声库 id
    volume: float = 1.0


class Cancelled(Exception):
    pass


def default_voice(line):
    """中间音高低于中央 C 上方的 E，就默认用男声。"""
    return "tiger" if line.middle < 63 else "qixuan"


def render(jobs, out, singers=2, steps=20, latin="english", progress=lambda fraction, text: None,
           singing=lambda part, fraction: None, cancelled=lambda: False, load_bank=Bank):
    """返回 (合唱文件, 不认识的词)。

    progress 收到总进度（0 到 1）和说明文字；singing 收到第几个声部、这个声部唱完了多少。
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    progress(0, t("正在准备声音……"))
    banks = {v: load_bank(v) for v in {j.voice for j in jobs}}
    unknown, plans = [], []
    for job in jobs:
        notes = copy.deepcopy(job.line.notes)
        sounds, bad = to_sounds(notes, banks[job.voice], latin)
        unknown += [w for w in bad if w not in unknown]
        plans.append(split_phrases(notes, sounds))
    total = sum(p[0][-1].end - p[0][0].start for plan in plans for p in plan) * singers
    length = int((max(j.line.notes[-1].end for j in jobs) + 2) * SR)
    done, tracks = 0, []
    for index, (job, plan) in enumerate(zip(jobs, plans)):
        track = np.zeros(length, np.float32)
        # 女声声库唱男低音：先高八度唱再降下来，并把音色调厚
        tone = dict(shift=12, gender=-.5) if job.voice == "qixuan" and job.line.middle < 58 else {}
        for person in range(singers):
            # 每个人起音略有先后，音色和音高细节也不同，听起来才像一群人
            late = np.random.default_rng(person).normal(0, .012) if person else 0
            for notes, sounds in plan:
                if cancelled():
                    raise Cancelled
                progress(done / total, t("正在唱：{part}（第 {person}/{singers} 人）",
                                           part=job.line.name, person=person + 1, singers=singers))
                begin, wave = banks[job.voice].sing(notes, sounds, style=person, steps=steps, **tone)
                _add(track, wave, int((begin + late) * SR))
                done += notes[-1].end - notes[0].start
                singing(index, (person + notes[-1].end / job.line.notes[-1].end) / singers)
        times, levels = zip(*job.line.loudness)
        track *= np.interp(np.arange(length) / SR, times, levels).astype(np.float32) / np.sqrt(singers)
        tracks.append(track * _balance(track) * job.volume)

    progress(.99, t("正在混音……"))
    loudest = max(max(np.abs(track).max() for track in tracks), 1e-9)
    for k, (job, track) in enumerate(zip(jobs, tracks)):
        name = re.sub(r'[\\/:*?"<>|\s]+', "_", job.line.name)
        sf.write(out / f"{k + 1}_{name}.wav", track * .89 / loudest, SR)
    mix = mix_down(tracks)
    target = out / (t("合唱") + ".wav")
    sf.write(target, mix, SR)
    progress(1, t("完成"))
    return target, unknown


def _balance(track):
    """不同声库天生响度不同，先拉到差不多，再由音量滑块调整。"""
    loud = np.abs(track) > .02 * max(np.abs(track).max(), 1e-9)
    rms = np.sqrt(np.mean(track[loud] ** 2)) if loud.any() else 1
    return .1 / max(rms, 1e-6)


def _add(track, wave, at):
    wave, at = wave[max(0, -at):], max(0, at)
    wave = wave[:max(0, len(track) - at)]
    track[at:at + len(wave)] += wave


def mix_down(tracks, seconds=1.8, wet=.22):
    """各声部从左到右站开，再加一点厅堂混响。"""
    mix = np.zeros((len(tracks[0]) + int(seconds * SR), 2), np.float32)
    for k, track in enumerate(tracks):
        pan = 0 if len(tracks) == 1 else -.6 + 1.2 * k / (len(tracks) - 1)
        angle = (pan + 1) * np.pi / 4
        mix[:len(track)] += track[:, None] * np.array([np.cos(angle), np.sin(angle)], np.float32)
    t = np.arange(int(seconds * SR)) / SR
    room = np.random.default_rng(1).normal(size=(len(t), 2)) * np.exp(-6.9 * t / seconds)[:, None]
    for c in (0, 1):
        r = np.convolve(room[:, c], np.ones(6) / 6, "same").astype(np.float32)
        mix[:, c] += wet * fftconvolve(mix[:, c], r / np.sqrt((r ** 2).sum()))[:len(mix)]
    return mix * (.89 / max(np.abs(mix).max(), 1e-9))
