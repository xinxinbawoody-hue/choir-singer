"""歌词变发音：汉字先转拼音，英文查单词表，再拆成音素（最小的发音单位）。"""
import re
import unicodedata
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from .reading import read
from .score import HANZI


@dataclass
class Sound:
    """一个音符要发的音。before 是拍点之前的辅音，body 从元音开始，对准拍点。"""
    before: list
    body: list


PAUSE = .4                                   # 歇了这么多秒，前后的字就不算一个词
SLANG = {"tryna": "t r ay n ax".split()}      # 歌词里常见、词典里没有的写法


@lru_cache(maxsize=1)
def english_words():
    """CMU 发音词典：约 13 万个英文单词的读音。"""
    words = dict(SLANG)
    for line in (Path(__file__).parent / "data" / "cmudict.dict").read_text("utf-8").splitlines():
        word, *phonemes = line.split(" #")[0].split()
        if "(" not in word:                  # 一个词有几种读音时用第一种
            words[word] = ["ax" if p == "AH0" else p.rstrip("012").lower() for p in phonemes]
    return words


def has_latin(lines):
    return any(re.search(r"[A-Za-z]", (n.lyric or "").partition("=")[0]) for line in lines for n in line.notes)


MASS = set("""agnus alleluia amen angelicus aeternam ave benedicta benedictus caeli christe christum coeli corpus cum dei deo deum deus domine domini
    dominum dominus dona ecce eis eius eleison est et excelsis filius gloria gratia hosanna iesu jesu kyrie laudamus laudate lux maria mater
    miserere mortis mundi nobis noster nostra omnes ora pacem panis pater patris peccata perpetua plena pro quam qui quia regina requiem
    salve sancta sancti sancto sanctus sicut spiritu spiritus sunt te tecum terra tibi tollis tu tua tuum verum virgo vobis""".split())
PINYIN = re.compile(r"([bpmfdtnlgkhjqxryw]|[zcs]h?)?([aeo]|ai|an|ang|ao|ei|eng?|er|ia?|iang?|iao|ie|ing?|iong|iu|ong|ou|u[aeio]?|uai|uang?|un|[vü]e?)")


def guess_reading(lines):
    """第一次打开时，猜字母歌词该怎么读："english"、"pinyin" 还是 "latin"。没有把握就是英文。"""
    words, pieces = set(), set()
    for line in lines:
        if not line.piano:
            words |= {_letters("".join(parts)) for parts in _english_parts(line.notes)} - {""}
            pieces |= {_letters(n.lyric) for n in line.notes if n.lyric} - {""}
    church_words = len(words & MASS)
    if len(words) >= 2 and church_words == len(words) or church_words >= 4 and (
            sum(word in MASS or word not in english_words() for word in words) > .6 * len(words)):
        return "latin"
    if len(pieces) >= 8 and sum(bool(PINYIN.fullmatch(piece)) for piece in pieces) > .95 * len(pieces):
        return "pinyin"
    return "english"


def _sentences(notes):
    """所有的汉字，停顿和标点的地方空一格。"""
    text, last = "", 0
    for n in notes:
        if n.start - last > PAUSE:
            text += " "
        last = n.end
        text += "".join(c if HANZI.match(c) else " " for c in n.lyric or "")
    return text


def _given(notes):
    """用户自己定的读音：地=de，read=red。返回 (去掉等号的音符, {第几个音: 汉字的拼音})。"""
    plain, given = [], {}
    for i, n in enumerate(notes):
        written, _, sound = (n.lyric or "").partition("=")
        if sound and HANZI.search(written):
            given[i] = _letters(sound).replace("ü", "v")
        plain.append(replace(n, lyric=(written if i in given else sound)) if sound else n)
    return plain, given


def to_sounds(notes, bank, latin="english"):
    """给每个音符配上 Sound；None 表示延续上一个音。返回 (列表, 不认识的词)。

    latin：拉丁字母按 "english"（英文单词）、"pinyin"（拼音）还是 "latin"（教会拉丁文）来读。
    """
    sounds, unknown = [None] * len(notes), []
    notes, given = _given(notes)
    pinyin = iter(read(_sentences(notes)))
    stutters = {}                            # 重复的音节属于哪个单词，比如 ri 属于 rise
    if latin == "english":
        for parts in _english_parts(notes):
            count = _stutter(parts, bank)
            if count:
                stutters[_letters(parts[0])] = "".join(parts[count:])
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
            sounds[i] = _syllable(given.get(i, key), text, bank, unknown)
            i += 1
        elif latin == "pinyin":
            sounds[i] = _syllable(_letters(text).replace("ü", "v"), text, bank, unknown)
            i += 1
        else:
            where, j = [i], i + 1            # 收集同一个单词的所有音节
            while j < len(notes) and (not notes[j].lyric or notes[j].joined
                                      or _letters(notes[j - 1].lyric or "").endswith("'") and _letters(notes[j].lyric) == "t"):
                if notes[j].lyric:
                    where.append(j)
                j += 1
            parts = [notes[k].lyric for k in where]
            for k, sound in zip(where, _spread(church("".join(parts)), len(parts), bank) if latin == "latin" else
                                _syllables(parts, stutters, bank, unknown)):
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


def _english_parts(notes):
    """每个英文单词的音节：[["ri", "ri", "rise"], ["till"], ……]"""
    words = []
    for n in notes:
        if n.lyric and not HANZI.search(n.lyric):
            if n.joined and words:
                words[-1].append(n.lyric)
            else:
                words.append([n.lyric])
    return words


def _known(word, bank):
    key = _letters(word)
    return bank.english.get(key) or english_words().get(key) or english_words().get(key.strip("'"))


def _stutter(parts, bank):
    """ri-ri-rise 这种写法里，开头有几个音节是在重复后面单词的开头；不是就返回 0。"""
    keys = [_letters(p) for p in parts]
    if len(parts) < 2 or not keys[0] or _known("".join(parts), bank):
        return 0
    count = next((i for i, k in enumerate(keys) if k != keys[0]), len(keys))
    # 最后一个重复的音节可能就是单词的第一个音节，比如 no-no-nowhere 写成 no-no-where
    for start in (count, count - 1):
        rest = "".join(keys[start:])
        if start and rest != keys[0] and rest.startswith(keys[0]) and _known(rest, bank):
            return start
    return 0


def _syllables(parts, stutters, bank, unknown):
    """一个单词的每个音节怎么发音。"""
    count = _stutter(parts, bank)
    target = "".join(parts[count:])
    if not count and all(_letters(p) == _letters(parts[0]) for p in parts) and not _known("".join(parts), bank):
        # 只有重复、没有写出完整的单词：在这个声部别的地方找
        target = stutters.get(_letters(parts[0]))
        count = len(parts) if target else 0
    if not count:
        return _word("".join(parts), len(parts), bank, unknown)
    first = _word(target, 1, bank, unknown)[0]
    opening = Sound(first.before, first.body[:1])        # 只要开头的辅音和第一个元音
    return [opening] * count + (_word(target, len(parts) - count, bank, unknown) if count < len(parts) else [])


def _word(word, count, bank, unknown):
    """把一个英文单词分给 count 个音符。"""
    key = _letters(word)
    words, bare = english_words(), key.strip("'")
    phonemes = bank.english.get(key) or words.get(key) or words.get(bare)
    if not phonemes:
        if bare:
            unknown.append(word)
        phonemes = guess(key)
    return _spread(phonemes, count, bank)


def _spread(phonemes, count, bank):
    """把一个词的音素分给 count 个音符，每个音符一个元音。"""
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


# 教会拉丁文的读法很规则：从左往右，用第一条对得上的。前面加 ^ 的只在词头，(?=…) 是看后面，(?<=…) 是看前面
SOFT = "(?=[eiy]|ae|oe)"                     # 这些元音前面的 c、g、sc 要变软
CHURCH = [(re.compile(rule), sounds.split()) for rule, sounds in (
    (r"(?<=^mi)h(?=i)|(?<=^ni)h(?=il)", "k"), (r"(?<=[^stx])ti(?=[aeiouy])", "t s iy"), ("ae(?=l$)", "aa eh"), ("(?<=^n)oe(?=l$)", "ao eh"), ("ae|oe", "eh"), ("au", "aw"),
    ("xc" + SOFT, "k sh"), ("sc" + SOFT, "sh"), ("cc" + SOFT, "t ch"), ("c" + SOFT, "ch"), ("g+" + SOFT, "jh"), ("gn", "n y"),
    ("ch", "k"), ("ph", "f"), ("th", "t"), ("(?<=n)gu(?=[aeiou])", "g w"), ("qu", "k w"), ("ck|c+|q|k+", "k"),
    ("j|(?:^|(?<=[aeo])|(?<=[^q]u))[iy](?=[aeou])", "y"), ("a", "aa"), ("e", "eh"), ("i|y", "iy"), ("o", "ao"), ("u", "uw"),
    ("xs?", "k s"), ("z+", "d z"), ("h|'", ""), ("w", "v"), *((f"{x}+", x) for x in "bdfglmnprstv"))]


def church(word):
    """教会拉丁文的一个词怎么读。"""
    word = unicodedata.normalize("NFD", word.lower().replace("ë", "'e").replace("æ", "ae").replace("œ", "oe"))
    word, found, i = re.sub("[^a-z']", "", word), [], 0
    while i < len(word):
        rule, sounds = next((r, s) for r, s in CHURCH if r.match(word, i))
        found += sounds
        i = rule.match(word, i).end()
    return found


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
