"""用 DiffSinger 声库唱歌。

DiffSinger 是一套开源的歌声合成方法。唱一句分五步，前四步都由声库自带的模型预测：
每个音素多长 -> 音高怎么走 -> 气声多少（有的声库没有这一步）-> 声音的频谱 -> 最后变成波形。
"""
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort

from .lyrics import Sound
from .voices import parse_dictionary, read_phonemes, voices_folder

SR, HOP = 44100, 512
FRAME = HOP / SR
HEAD, TAIL = 0.5, 0.3                       # 每个乐句前后留的空白（秒）
KINDS = {"tensor(int64)": np.int64, "tensor(float)": np.float32, "tensor(bool)": bool}


class Bank:
    """一个声库：模型 + 字典。"""

    def __init__(self, voice_id, folder=None):
        self.id = voice_id
        folder = Path(folder or voices_folder() / voice_id)
        root = next((folder / "bank").rglob("character.yaml")).parent
        tiger = voice_id == "tiger"
        find = lambda pattern: next(root.glob(pattern))
        paths = {
            "dur_ling": "dsdur/**/*linguistic.onnx", "dur": "dsdur/**/*dur.onnx",
            "pitch_ling": "dspitch/**/*linguistic.onnx", "pitch": "dspitch/**/*pitch.onnx",
            "acoustic": "**/*acoustic*.onnx"}
        if not tiger:
            paths |= {"var_ling": "dsvariance/*linguistic.onnx", "var": "dsvariance/*variance.onnx"}
        # 几句同时唱，每句用两个线程，比一句占满所有线程更快
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.enable_cpu_mem_arena = False     # 稍慢一点，但省很多内存
        load = lambda p: ort.InferenceSession(str(p), options, providers=["CPUExecutionProvider"])
        self.models = {k: load(find(p)) for k, p in paths.items()}
        self.models["vocoder"] = load(find("dsvocoder/*.onnx") if tiger
                                      else next((folder / "vocoder").rglob("*.onnx")))
        lists = {"dur": "dsdur/**/*phonemes.*", "pitch": "dspitch/**/*phonemes.*",
                 "acoustic": "dsacoustic/phonemes.txt" if tiger else "*acoustic.phonemes.json"}
        if not tiger:
            lists["var"] = "dsvariance/*phonemes.json"
        self.tokens = {k: read_phonemes(find(p)) for k, p in lists.items()}
        self.languages = {} if tiger else json.loads(find("*acoustic.languages.json").read_text("utf-8"))

        self.chinese, types = parse_dictionary((root / "dsdur/dsdict-zh.yaml").read_text("utf-8"))
        # TIGER 自带的英文字典按这位歌手的口音调过，优先使用；绮萱用通用词典就够了
        self.english = {}
        if tiger:
            self.english, more = parse_dictionary((root / "dsdur/dsdict-en.yaml").read_text("utf-8"))
            # 有些词条用了模型里没有的音素，这些词改用通用词典
            self.english = {w: ps for w, ps in self.english.items() if all(p in self.tokens["dur"] for p in ps)}
        else:
            _, more = parse_dictionary((root / "dsvariance/dsdict.yaml").read_text("utf-8"))
        types |= more
        self.vowels = {p for p, kind in types.items() if kind == "vowel"}
        self.glides = {p for p, kind in types.items() if kind in ("semivowel", "liquid")}
        self.prefix = "" if tiger else "en/"
        # TIGER 有几种唱法，轮流用在同一声部的不同歌手身上
        styles = ("fresh", "vinyl", "royal") if tiger else ()
        self.styles = [{k: np.fromfile(find(f"{d}/tiger_{s}.emb"), np.float32) for k, d in (
            ("dur", "dsdur/files"), ("pitch", "dspitch/files"), ("acoustic", "dsacoustic"))} for s in styles]

    def english_symbol(self, phoneme):
        name = phoneme.removeprefix("en/")
        return self.prefix + name

    def _run(self, name, **inputs):
        feed = {}
        for i in self.models[name].get_inputs():
            a = np.asarray(inputs[i.name], dtype=KINDS[i.type])
            feed[i.name] = a[None] if i.shape and a.ndim < len(i.shape) else a
        return self.models[name].run(None, feed)

    def _token(self, model, phoneme):
        table = self.tokens[model]
        # TIGER 的音高模型比其他模型少几个音素，用最接近的代替（只影响音高预测）
        return table[phoneme] if phoneme in table else table[{"io": "yu", "iz": "ir", "rs": "r"}[phoneme]]

    def sing(self, notes, sounds, style=0, shift=0, gender=0.0, steps=20):
        """唱一个乐句，返回 (开始时间, 声音)。

        shift：先按高 shift 个半音预测，再在最后一步降回来，用来扩展低音。
        """
        t0, end = notes[0].start - HEAD, notes[-1].end
        frame = lambda t: int(round((t - t0) / FRAME))
        # 分组：每组从一个元音开始，到下一个元音之前结束，所以元音总能对准拍点
        groups = [[t0, ["SP"], notes[0].midi]]
        for note, sound in zip(notes, sounds):
            if sound:
                groups[-1][1].extend(sound.before)
                groups.append([note.start, list(sound.body), note.midi])
        groups.append([end, ["SP"], notes[-1].midi])
        seq = [p for g in groups for p in g[1]]
        lang = [self.languages.get(p.split("/")[0], 0) for p in seq]
        starts = [frame(g[0]) for g in groups] + [frame(end + TAIL)]
        total = starts[-1]
        tokens = lambda model: [self._token(model, p) for p in seq]
        look = self.styles[style % len(self.styles)] if self.styles else None
        spk = lambda model, n: np.tile(look[model], (1, n, 1)) if look else None

        enc, mask = self._run("dur_ling", tokens=tokens("dur"), languages=lang,
                              word_div=[len(g[1]) for g in groups], word_dur=np.diff(starts))
        predicted = self._run("dur", encoder_out=enc, x_masks=mask, spk_embed=spk("dur", len(seq)),
                              ph_midi=[g[2] + shift for g in groups for _ in g[1]])[0][0]
        durations = fit_durations(np.maximum(predicted, .1), [len(g[1]) for g in groups], np.diff(starts))

        enc, _ = self._run("pitch_ling", tokens=tokens("pitch"), languages=lang, ph_dur=durations)
        pitch = self._run(
            "pitch", encoder_out=enc, ph_dur=durations, spk_embed=spk("pitch", total),
            note_midi=np.array([notes[0].midi] + [n.midi for n in notes] + [notes[-1].midi]) + shift,
            note_rest=[True] + [False] * len(notes) + [True],
            note_dur=np.diff([0] + [frame(n.start) for n in notes] + [frame(end), total]),
            pitch=np.full(total, 60.), expr=np.ones(total), retake=np.ones(total, bool), steps=10)[0][0]

        breath = voicing = None
        if "var" in self.models:
            enc, _ = self._run("var_ling", tokens=tokens("var"), languages=lang, ph_dur=durations)
            breath, voicing = self._run(
                "var", encoder_out=enc, ph_dur=durations, pitch=pitch, breathiness=np.zeros(total),
                voicing=np.zeros(total), retake=np.ones((1, total, 2), bool), steps=10)

        hz = lambda p: 440 * 2 ** ((p - 69) / 12)
        mel = self._run("acoustic", tokens=tokens("acoustic"), languages=lang, durations=durations,
                        f0=hz(pitch), breathiness=breath, voicing=voicing, spk_embed=spk("acoustic", total),
                        gender=np.full(total, gender), velocity=np.ones(total), depth=.6, steps=steps)[0]
        return t0, self._run("vocoder", mel=mel, f0=hz(pitch - shift))[0].reshape(-1)


def fit_durations(predicted, sizes, rooms):
    """把预测的音素长度缩放到每组的实际时间里，返回整数帧数。"""
    result, i = [], 0
    for k, (size, room) in enumerate(zip(sizes, rooms)):
        d = predicted[i:i + size].astype(float)
        i += size
        if k == 0:                           # 开头的空白吃掉多余时间，辅音保持自然长度
            d[1:] *= min(1, room * .8 / max(d[1:].sum(), .1))
            d[0] = room - d[1:].sum()
        edges = np.round(np.cumsum(np.r_[0, d]) / d.sum() * room).astype(int)
        result += list(np.diff(edges))
    return np.array(result)


def split_phrases(notes, sounds, shortest_rest=0.12, breath=0.25):
    """遇到休止符或换气记号就断成新的乐句；很短的空隙直接连起来。返回 [(音符, 发音)]。"""
    phrases, vowel = [([], [])], None
    for i, note in enumerate(notes):
        sound, following = sounds[i], notes[i + 1] if i + 1 < len(notes) else None
        if sound is None and not phrases[-1][0]:
            sound = Sound([], [vowel])       # 新乐句开头没有新字：接着唱上一个元音
        if sound:
            vowel = sound.body[0]
        phrases[-1][0].append(note)
        phrases[-1][1].append(sound)
        if following is None:
            break
        if note.breath:
            note.end = max(note.start + (note.end - note.start) * .6, min(note.end, following.start - breath))
        if note.breath or following.start - note.end >= shortest_rest:
            phrases.append(([], []))
        else:
            note.end = following.start
    return phrases
