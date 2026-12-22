"""歌词变发音：汉字先转拼音，英文查单词表，再拆成音素（最小的发音单位）。"""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pypinyin import lazy_pinyin

from .score import HANZI


@dataclass
class Sound:
    """一个音符要发的音。before 是拍点之前的辅音，body 从元音开始，对准拍点。"""
    before: list
    body: list


@lru_cache(maxsize=1)
def english_words():
    """CMU 发音词典：约 13 万个英文单词的读音。"""
    words = {}
    for line in (Path(__file__).parent / "data" / "cmudict.dict").read_text("utf-8").splitlines():
        word, *phonemes = line.split(" #")[0].split()
        if "(" not in word:                  # 一个词有几种读音时用第一种
            words[word] = ["ax" if p == "AH0" else p.rstrip("012").lower() for p in phonemes]
    return words


def has_latin(lines):
    return any(re.search(r"[A-Za-z]", n.lyric or "") for line in lines for n in line.notes)


def to_sounds(notes, bank, latin="english"):
    """给每个音符配上 Sound；None 表示延续上一个音。返回 (列表, 不认识的词)。

    latin：拉丁字母按 "english"（英文单词）还是 "pinyin"（拼音）来读。
    """
    sounds, unknown = [None] * len(notes), []
    pinyin = iter(lazy_pinyin("".join(HANZI.findall("".join(n.lyric or "" for n in notes))), v_to_u=False))
    i = 0
    while i < len(notes):
        text = notes[i].lyric
        if not text:
            i += 1
            continue
        if HANZI.search(text):
            key = next(pinyin)
            for _ in HANZI.findall(text)[1:]:
                next(pinyin)
            sounds[i] = _syllable(key, text, bank, unknown)
            i += 1
        elif latin == "pinyin":
            sounds[i] = _syllable(_letters(text).replace("ü", "v"), text, bank, unknown)
            i += 1
        else:
            where, word = [i], text          # 收集同一个单词的所有音节
            j = i + 1
            while j < len(notes) and (not notes[j].lyric or notes[j].joined):
                if notes[j].lyric:
                    where.append(j)
                    word += notes[j].lyric
                j += 1
            for k, sound in zip(where, _word(word, len(where), bank, unknown)):
                sounds[k] = sound
            i = j
    return sounds, unknown


def _letters(text):
    return re.sub(r"[^a-zü']", "", text.lower().replace("’", "'"))


def _syllable(key, text, bank, unknown):
    phonemes = bank.chinese.get(key)
    if not phonemes:
        unknown.append(text)
        phonemes = bank.chinese["a"]
    return _cut(phonemes, bank)


def _cut(phonemes, bank):
    first = next((i for i, p in enumerate(phonemes) if p in bank.vowels), 0)
    if first >= 2 and phonemes[first - 1] in bank.glides:
        first -= 1
    return Sound(phonemes[:first], phonemes[first:])


def _word(word, count, bank, unknown):
    """把一个英文单词分给 count 个音符。"""
    key = _letters(word)
    words, bare = english_words(), key.strip("'")
    phonemes = bank.english.get(key) or words.get(key) or words.get(bare)
    if not phonemes:
        if bare:
            unknown.append(word)
        phonemes = guess(key)
    phonemes = [bank.english_symbol(p) for p in phonemes]
    vowels = [i for i, p in enumerate(phonemes) if p in bank.vowels]
    if not vowels:
        phonemes, vowels = phonemes + [bank.english_symbol("ax")], [len(phonemes)]
    vowels = vowels[:count]
    result, begin = [], 0
    for n, v in enumerate(vowels):
        # 两个元音之间的辅音都放在后一个元音之前，由时长模型决定各占多久
        end = len(phonemes) if n == len(vowels) - 1 else v + 1
        result.append(Sound(phonemes[begin:v], phonemes[v:end]))
        begin = end
    return result + [None] * (count - len(result))


RULES = [("tion", "sh ax n"), ("igh", "ay"), ("sch", "sh"), ("ch", "ch"), ("sh", "sh"), ("th", "th"), ("ph", "f"),
         ("ng", "ng"), ("ck", "k"), ("qu", "k w"), ("ee", "iy"), ("ea", "iy"), ("oo", "uw"), ("ou", "aw"),
         ("ow", "ow"), ("ai", "ey"), ("ay", "ey"), ("oy", "oy"), ("oi", "oy"), ("ae", "ey"), ("er", "er"),
         ("ar", "aa r"), ("or", "ao r"), ("a", "aa"), ("b", "b"), ("c", "k"), ("d", "d"), ("e", "eh"), ("f", "f"),
         ("g", "g"), ("h", "hh"), ("i", "iy"), ("j", "jh"), ("k", "k"), ("l", "l"), ("m", "m"), ("n", "n"),
         ("o", "ow"), ("p", "p"), ("q", "k"), ("r", "r"), ("s", "s"), ("t", "t"), ("u", "uw"), ("v", "v"),
         ("w", "w"), ("x", "k s"), ("y", "iy"), ("z", "z")]


def guess(word):
    """单词表里没有的词（人名、拉丁文等），按字母大致猜读音。"""
    word = re.sub(r"([^aeiou])\1", r"\1", re.sub(r"[^a-z]", "", word))
    if len(word) > 3 and re.search(r"[^aeiou]e$", word):
        word = word[:-1]
    out = []
    while word:
        for letters, sounds in RULES:
            if word.startswith(letters):
                out += sounds.split()
                word = word[len(letters):]
                break
        else:
            word = word[1:]
    return out or ["aa"]
