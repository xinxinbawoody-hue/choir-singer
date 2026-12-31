"""用 DiffSinger 声库唱歌。

DiffSinger 是一套开源的歌声合成方法。唱一句分五步，前四步都由声库自带的模型预测：
每个音素多长 -> 音高怎么走 -> 气声多少（有的声库没有这一步）-> 声音的频谱 -> 最后变成波形。
"""
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort

from .lyrics import Sound
from .system import giving_way
from .voices import completed, parse_dictionary, read_phonemes, voices_folder

SR, HOP = 44100, 512
FRAME = HOP / SR
HEAD, TAIL = 0.5, 0.3                       # 每个乐句前后留的空白（秒）
KINDS = {"tensor(int64)": np.int64, "tensor(float)": np.float32, "tensor(bool)": bool}


# 各声库的文件放在哪里。depth 是最后一步细化从多深开始，由声库作者规定上限；
# var_steps 和 min_steps 是预测气声等细节、生成声音的步数，CHiAKi 步数少了咬字会变糊，按作者建议的来
LAYOUTS = {
    "qixuan": dict(
        models={"dur_ling": "dsdur/**/*linguistic.onnx", "dur": "dsdur/**/*dur.onnx", "pitch_ling": "dspitch/**/*linguistic.onnx",
                "pitch": "dspitch/**/*pitch.onnx", "var_ling": "dsvariance/*linguistic.onnx", "var": "dsvariance/*variance.onnx",
                "acoustic": "**/*acoustic*.onnx"},
        phonemes={"dur": "dsdur/**/*phonemes.*", "pitch": "dspitch/**/*phonemes.*", "var": "dsvariance/*phonemes.json",
                  "acoustic": "*acoustic.phonemes.json"},
        languages="*acoustic.languages.json", english="dsvariance/dsdict.yaml", depth=.6, var_steps=10, min_steps=1, styles=(), embeds={}),
    "tiger": dict(
        models={"dur_ling": "dsdur/**/*linguistic.onnx", "dur": "dsdur/**/*dur.onnx", "pitch_ling": "dspitch/**/*linguistic.onnx",
                "pitch": "dspitch/**/*pitch.onnx", "acoustic": "**/*acoustic*.onnx"},
        phonemes={"dur": "dsdur/**/*phonemes.*", "pitch": "dspitch/**/*phonemes.*", "acoustic": "dsacoustic/phonemes.txt"},
        english="dsdur/dsdict-en.yaml", depth=.6, var_steps=10, min_steps=1, styles=("fresh", "vinyl", "royal"),
        embeds={"dur": "dsdur/files/tiger_{}.emb", "pitch": "dspitch/files/tiger_{}.emb", "acoustic": "dsacoustic/tiger_{}.emb"}),
    "chiaki": dict(
        models={"dur_ling": "files/linguistic-dur.onnx", "dur": "files/dur.onnx", "pitch_ling": "files/linguistic-pitch.onnx",
                "pitch": "files/pitch.onnx", "var_ling": "files/linguistic-variance.onnx", "var": "files/variance.onnx",
                "acoustic": "files/acoustic.onnx"},
        phonemes={"dur": "files/phonemes-variance.json", "pitch": "files/phonemes-variance.json",
                  "var": "files/phonemes-variance.json", "acoustic": "files/phonemes.json"},
        languages="files/languages.json", english="dsdur/dsdict-en.yaml", depth=.3, var_steps=40, min_steps=20, styles=("chiaki",),
        embeds={"dur": "dsdur/embeds/{}.emb", "pitch": "dspitch/embeds/{}.emb", "var": "dsvariance/embeds/{}.emb",
                "acoustic": "embeds/{}.emb"}),
}
OPEN = "en/ae"
GLIDE = 10                                   # 后面跟着 OPEN 时，前面的 iE 只是带过，最多多少帧
CONSONANT = 50                               # 一个辅音最多多少帧，大约 0.6 秒
LONG = 480                                   # 一个音素最多连着唱多少帧，大约 5.5 秒


class Bank:
    """一个声库：模型 + 字典。"""

    def __init__(self, voice_id, folder=None):
        self.id = voice_id
        folder = Path(folder or voices_folder() / voice_id)
        root = next((folder / "bank").rglob("character.yaml")).parent
        find = lambda pattern: next(root.glob(pattern))
        layout = LAYOUTS[voice_id]
        # 几句同时唱，每句用两个线程，比一句占满所有线程更快
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        options.enable_cpu_mem_arena = False     # 稍慢一点，但省很多内存
        load = lambda p: ort.InferenceSession(str(p), options, providers=["CPUExecutionProvider"])
        with giving_way():                   # 边唱边改谱子的时候，界面不能卡
            self.models = {k: load(find(p)) for k, p in layout["models"].items()}
            # 绮萱没有自带声码器（把频谱变成波形的模型），用单独下载的
            self.models["vocoder"] = load(next(root.glob("dsvocoder/*.onnx"), None) or next((folder / "vocoder").rglob("*.onnx")))
        self.tokens = {k: read_phonemes(find(p)) for k, p in layout["phonemes"].items()}
        self.languages = json.loads(find(layout["languages"]).read_text("utf-8")) if "languages" in layout else {}
        self.depth, self.var_steps, self.min_steps = (layout[k] for k in ("depth", "var_steps", "min_steps"))

        self.chinese, types = parse_dictionary((root / "dsdur/dsdict-zh.yaml").read_text("utf-8"))
        completed(self.chinese)
        if voice_id == "chiaki":             # 她唱 ian 嘴张得太小，“天”像“tie”加个 n。中间加一个更开的元音
            self.chinese = {k: [*ps[:-1], OPEN, ps[-1]] if ps[-2:] == ["zh/iE", "zh/N"] else ps for k, ps in self.chinese.items()}
        self.english, more = parse_dictionary(find(layout["english"]).read_text("utf-8"))
        types |= more
        # TIGER 的英文字典按这位歌手的口音调过，优先使用；其他声库用通用词典就够了。
        # 有些词条用了模型里没有的音素，这些词也改用通用词典
        self.english = {w: ps for w, ps in self.english.items()
                        if voice_id == "tiger" and all(p in self.tokens["dur"] for p in ps)}
        self.hum = "ja/N" if voice_id != "tiger" else None               # 闭着嘴哼：m 拖长了会没声，日文的ん不会
        self.vowels = {p for p, kind in types.items() if kind == "vowel"}
        self.glides = {p for p, kind in types.items() if kind in ("semivowel", "liquid")}
        # 声线。TIGER 有几种唱法，轮流用在同一声部的不同歌手身上
        self.styles = [{k: np.fromfile(find(p.format(s)), np.float32) for k, p in layout["embeds"].items()}
                       for s in layout["styles"]]

    def english_symbol(self, phoneme):
        name = "en/" + phoneme.removeprefix("en/")
        if name == "en/uw" and self.id == "qixuan":      # 绮萱的英文 oo 拖长了会没声，中文“呜”的音很稳
            return "zh/u"
        return name if name in self.tokens["dur"] else name[3:]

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

    def sing(self, notes, sounds, style=0, shift=0, gender=0.0, steps=20, check=lambda: None, steady=0.0):
        """唱一个乐句，返回 (开始时间, 声音)。

        shift：先按高 shift 个半音预测，再在最后一步降回来，用来扩展低音。steady：音准往谱上的音靠多少，0 是完全照模型的，1 是全靠过去。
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
        vowel = np.array([p in self.vowels for p in seq])
        gliding = [i for i, p in enumerate(seq[1:]) if p == OPEN and seq[i] == "zh/iE"]
        predicted[gliding], vowel[gliding] = np.minimum(predicted[gliding], GLIDE), False
        durations = fit_durations(np.maximum(predicted, .1), [len(g[1]) for g in groups], np.diff(starts), vowel)

        enc, _ = self._run("pitch_ling", tokens=tokens("pitch"), languages=lang, ph_dur=durations)
        pitch = self._run(
            "pitch", encoder_out=enc, ph_dur=durations, spk_embed=spk("pitch", total),
            note_midi=np.array([notes[0].midi] + [n.midi for n in notes] + [notes[-1].midi]) + shift,
            note_rest=[True] + [False] * len(notes) + [True],
            note_dur=np.diff([0] + [frame(n.start) for n in notes] + [frame(end), total]),
            pitch=np.full(total, 60.), expr=np.ones(total), retake=np.ones(total, bool), steps=10)[0][0]

        if steady:
            first = np.zeros(len(seq), bool)             # 每组第一个是元音
            first[np.cumsum([0] + [len(g[1]) for g in groups[:-1]])[1:-1]] = True
            first[np.array(gliding, int) + 1] = True
            pitch = tune(pitch, [(frame(n.start), frame(n.end), n.midi + shift) for n in notes], np.repeat(first, durations), steady)
        pitch = glide(pitch, [(frame(n.start), frame(n.end), n.midi + shift, n.glide) for n in notes])

        if any(n.spoken for n in notes):
            pitch = speak(pitch, [(frame(n.start), frame(n.end), n.midi, n.spoken, bool(s), s.tone if s else 0) for n, s in zip(notes, sounds)], shift)

        check()                              # 唱到一半不要了，就在这里停下
        extra = {}                           # 气声、浊音或张力，看声库有哪几种
        if "var" in self.models:
            enc, _ = self._run("var_ling", tokens=tokens("var"), languages=lang, ph_dur=durations)
            kinds = [o.name.removesuffix("_pred") for o in self.models["var"].get_outputs()]
            extra = dict(zip(kinds, self._run(
                "var", encoder_out=enc, ph_dur=durations, pitch=pitch, spk_embed=spk("var", total), steps=self.var_steps,
                retake=np.ones((1, total, len(kinds)), bool), **{k: np.zeros(total) for k in kinds})))

        check()
        hz = lambda p: 440 * 2 ** ((p - 69) / 12)
        parts, pieces = split_long(durations)
        again = lambda values: np.repeat(np.asarray(values), parts)
        mel = self._run("acoustic", tokens=again(tokens("acoustic")), languages=again(lang), durations=pieces,
                        f0=hz(pitch), **extra, spk_embed=spk("acoustic", total),
                        gender=np.full(total, gender), velocity=np.ones(total), depth=self.depth, steps=max(steps, self.min_steps))[0]
        check()
        return t0, self._run("vocoder", mel=mel, f0=hz(pitch - shift))[0].reshape(-1)


def tune(pitch, notes, vowel, amount):
    """把元音里慢慢偏掉的部分拉回谱上的音。颤音比这快，留着不动；换音时的滑音也留着，只是短一些。

    notes 是 [(从第几帧, 到第几帧, 音高)]，vowel 是每一帧是不是元音。
    """
    pitch, ms = np.array(pitch, float), .001 / FRAME
    wide = int(180 * ms) // 2 * 2 + 1        # 颤音一个来回大约 0.18 秒
    for i, (a, b, midi) in enumerate(notes):
        beside = notes[i + 1][2] if i + 1 < len(notes) else None
        here = np.flatnonzero(vowel[a:b]) + a
        if len(here) >= 100 * ms:
            x = slice(here[0], here[-1] + 1)
            off, t = np.clip(pitch[x] - midi, -3, 3), np.arange(here[-1] + 1 - here[0])
            near = np.convolve(np.pad(off, wide // 2, mode="edge"), np.ones(wide) / wide, "valid")
            weight = np.clip((t - 20 * ms) / (70 * ms), 0, 1)             # 刚开口时的滑音留一点
            if beside != midi:               # 要滑到下一个音了
                weight = np.minimum(weight, np.clip((len(t) - t - 15 * ms) / (70 * ms), 0, 1))
            pitch[x] -= amount * weight * weight * (3 - 2 * weight) * near
        # 辅音那里音高会往下掉，掉得太多，快的音听起来就是飘的：比前后的音都低半个多音，就收回来
        around = [m for m in (midi, beside, notes[i - 1][2] if i else None) if m is not None]
        pitch[a:b] += amount * (np.clip(pitch[a:b], min(around) - .6, max(around) + .6) - pitch[a:b])
    return pitch


def glide(pitch, notes):
    """谱上画了滑音的地方：在音的后半段慢慢滑到下一个音。notes 是 [(从第几帧, 到第几帧, 音高, 滑不滑)]。"""
    pitch, ms = np.array(pitch, float), .001 / FRAME
    smooth = lambda x: x * x * (3 - 2 * x)
    for (a, b, midi, slides), (_, _, target, _) in zip(notes, notes[1:]):
        if not slides or b - a < 60 * ms:
            continue
        size = int(min((b - a) * .7, 900 * ms))
        x = np.arange(size) / size
        blend = np.clip(x * size / (60 * ms), 0, 1)
        pitch[b - size:b] = (1 - blend) * pitch[b - size:b] + blend * (midi + (target - midi) * smooth(x))
        after = int(80 * ms)                 # 模型自己以为还没到，会从低的地方再滑一次
        here = slice(b, min(b + after, len(pitch)))
        blend = np.arange(here.stop - here.start) / after
        pitch[here] = (1 - blend) * target + blend * pitch[here]
    return pitch


# 四个声调和轻声：一个字从头到尾（0 到 1）比平常高低几个半音
TONES = {1: ((0, 1), (3.5, 3.5)), 2: ((0, .3, 1), (-1, -1, 4)), 3: ((0, .5, .8, 1), (-1.5, -4, -4, -2.5)), 4: ((0, .15, 1), (4.5, 4.5, -4)), 5: ((0, 1), (0, -2))}


def speak(pitch, notes, shift=0):
    """念白：音高不照着谱子，像说话那样每个字往下落，一句话慢慢低下去。写得高的字还是念得高一点。

    汉字照着声调念，不然听着像外国人说话。notes 是 [(从第几帧, 到第几帧, 音高, 念不念, 是不是新的字, 第几声)]。
    """
    pitch, ms = np.array(pitch, float), .001 / FRAME
    said = [n for n in notes if n[3]]
    middle, first, last = np.mean([n[2] for n in said]), said[0][0], said[-1][1]
    base = (48 if middle < 58 else 57) + shift           # 平常说话的高低：男声大约 130 赫兹，女声大约 220 赫兹
    line, since, tone = pitch.copy(), 0, 0
    for a, b, midi, spoken, new, kind in notes:
        if not spoken:
            continue
        if new:
            since, tone = a, kind
        x = np.arange(a, b)
        fall = 1.5 - 3 * (x - first) / max(last - first, 1)
        if tone:
            line[a:b] = base + fall + np.interp((x - since) / min(max(b - since, 1), 420 * ms), *TONES[tone])
        else:
            line[a:b] = base + fall + np.clip(.4 * (midi - middle), -3, 3) + 3.5 * np.exp(-(x - since) / (180 * ms)) - 1.5
    lead = int(100 * ms)                     # 字头的辅音在拍子前面
    line[max(first - lead, 0):first] = line[first]
    line[last:] = line[last - 1] if notes[-1][3] else line[last:]
    wide = int(50 * ms)
    smooth = np.convolve(np.pad(line, wide, mode="edge"), np.ones(2 * wide + 1) / (2 * wide + 1), "valid")
    mine = np.zeros(len(pitch))
    for a, b, _, spoken, _, _ in notes:
        mine[max(a - lead, 0):b] = spoken
    mine[last:] = notes[-1][3]
    mine[:max(first - lead, 0)] = notes[0][3]
    return np.where(mine > 0, smooth, pitch)


def fit_durations(predicted, sizes, rooms, vowel):
    """把预测的音素长度缩放到每组的实际时间里，返回整数帧数。

    vowel 是每个音素是不是元音。很长的音常常估得太短：多出来的时间都给元音，后面的辅音不能跟着拉长，不然最后一两秒听起来像没声了。
    """
    result, i = [], 0
    for k, (size, room) in enumerate(zip(sizes, rooms)):
        d = predicted[i:i + size].astype(float)
        i += size
        if k == 0:                           # 开头的空白吃掉多余时间，辅音保持自然长度
            d[1:] *= min(1, room * .8 / max(d[1:].sum(), .1))
            d[0] = room - d[1:].sum()
        elif size > 1:
            held = np.array(vowel[i - size:i], bool)
            held[0] |= not held.any()
            short = np.minimum(np.minimum(d * room / d.sum(), d * 1.3), CONSONANT)[~held]
            d[held] *= (room - short.sum()) / d[held].sum()
            d[~held] = short
        edges = np.round(np.cumsum(np.r_[0, d]) / d.sum() * room).astype(int)
        result += list(np.diff(edges))
    return np.array(result)


def split_long(durations):
    """一个音素拖得比录音里的都长时，声音会慢慢消失，所以拆成几个一样的接着唱。返回 (每个拆成几段, 每段的帧数)。"""
    parts = np.maximum(np.ceil(np.asarray(durations) / LONG), 1).astype(int)
    return parts, np.concatenate([np.diff(np.round(np.linspace(0, d, k + 1))) for d, k in zip(durations, parts)]).astype(int)


def split_phrases(notes, sounds, shortest_rest=0.12, breath=0.25):
    """遇到休止符或换气记号就断成新的乐句；很短的空隙直接连起来。返回 [(音符, 发音)]。"""
    phrases, vowel = [([], [])], None
    for i, note in enumerate(notes):
        sound, following = sounds[i], notes[i + 1] if i + 1 < len(notes) else None
        if sound is None and not phrases[-1][0]:
            sound = Sound([], [vowel])       # 新乐句开头没有新字：接着唱上一个元音
        if sound:
            vowel = OPEN if OPEN in sound.body[1:] else sound.body[0]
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
