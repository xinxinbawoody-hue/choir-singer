"""英文单词分音节：evening 写成 eve-ning，粘贴歌词时一个音唱一节。

有几个音节照发音词典里的元音算，从哪里断开照英文歌词的习惯：短元音后面的辅音留在前面（riv-er），长元音后面的归后面（o-pen），
后缀和合成词按原来的词断开（sing-ing、moon-light）。查不到的词、对不上的词不分。
"""
import re
from functools import cache
from pathlib import Path

VOWEL = re.compile(r"\d$")
SHORT = {"AE", "EH", "IH", "UH", "AH", "AA"}
UNITS = re.compile(r"tch|sch|ch|sh|th|ph|gh|wh|ck|qu|dg|[a-z]")         # 分不开的几个辅音字母算一个
STARTS = set("""bl br cl cr dr dw fl fr gl gr pl pr sc sk sl sm sn sp st sw tr tw wr thr shr chr phr scr spl spr squ str""".split())
ENDINGS = ("ing", "ings", "es", "ed", "er", "ers", "est", "ly", "ness", "ful", "less", "ment")


KNOWN = {"every": "ev-ery", "morning": "morn-ing", "being": "be-ing", "water": "wa-ter", "father": "fa-ther", "upon": "up-on", "choir": "choir", "golden": "gold-en",
         "hosanna": "ho-san-na", "lullay": "lul-lay", "nightingale": "night-in-gale", "lully": "lul-ly", "roundelay": "roun-de-lay", "whippoorwill": "whip-poor-will", "wassail": "was-sail", "wassailing": "was-sail-ing",
         "seraphim": "ser-a-phim", "cherubim": "cher-u-bim", "gethsemane": "geth-sem-a-ne", "verily": "ver-i-ly", "excelsis": "ex-cel-sis"}
WHOLE = set("any for out sun sea day man way one our her him how who now not god all may can sky air ice moon rain snow star fire".split())        # 合成词里常见的短词

COLORS = set("dew red joy new old low war sad gay wet dry hot ivy oak hay bed eve".split())             # 老歌里爱拼在前面的短词


@cache
def _lines():
    """{单词: [词典里它的那几行]}。"""
    found = {}
    for line in (Path(__file__).parent / "data" / "cmudict.dict").read_text("utf-8").splitlines():
        word, _, sound = line.partition(" ")
        found.setdefault(word.partition("(")[0], []).append(sound)
    return found


@cache
def sounds(word):
    """词典里的所有读音，元音后面的数字是轻重。"""
    return [line.split(" #")[0].split() for line in _lines().get(word, ())]


def _plain(sound):
    return [p.rstrip("012") for p in sound]


def _many(sound):
    return sum(bool(VOWEL.search(p)) for p in sound)


@cache
def split(word):
    """小写的单词 -> 几节。不用分、不会分，就是它自己一节。"""
    if word in KNOWN or word[-1:] == "s" and word[:-1] in KNOWN:
        return tuple((KNOWN.get(word) or KNOWN[word[:-1]] + "s").split("-"))
    if re.search("[^aeiou]ire[ds]?$|[^aeiou]ire(?=ly$|ment$)", word) and len(sounds(word) or ()) and _many(sounds(word)[0]) > 1:
        *begin, last, _ = _split(word) if len(_split(word)) > 1 else (word, "")
        return (*begin, word[len("".join(begin)):])          # fire、de-sire：-ire 唱一个音
    return _split(word)


def _split(word):
    known = sounds(word)
    if not known and word.isalpha() and word.isascii() and len(word) > 4:
        return _guessed(word)
    if not known or not word.isalpha() or not word.isascii() or len(word) < 3 or _many(known[0]) < 2:
        return word,
    sound = known[0]
    return _joined(word, sound) or _ending(word, sound) or _spelled(word, sound) or (word,)


def _guessed(word):
    """词典里没有的词：老式的 fadeth、singest，加后缀的 maying，两个词拼成的 dewdrops。别的不分。"""
    for end in ("eth", "est", "ings", "ing", "ers", "er", "ness", "less", "ful", "ment", "ly"):
        base = word.removesuffix(end)
        if base == word or len(base) < 2:
            continue
        if end[0] in "ie" and base[-1] == base[-2] and base[-1] not in "lsfz" and sounds(base[:-1]):         # run-neth
            return split(base[:-1]) + (base[-1] + end,)
        for stem in (base, base + "e") if end[0] in "ie" else (base,):
            if sounds(stem) and (len(stem) > 2 or stem in ("go", "do", "be")):
                *begin, last = split(stem)
                if stem == base:
                    return (*begin, last, end)
                if len(last) > 1:
                    return (*begin, last[:-1], end)
    if word[-1] == "s" and word[-2] not in "sxz" and sounds(word[:-1]) and sounds(word[:-1])[0][-1] not in ("S", "Z", "SH", "CH", "JH"):
        *begin, last = split(word[:-1])
        return (*begin, last + "s")
    for k in sorted(range(3, len(word) - 2), key=lambda k: abs(2 * k - len(word))):
        a, b = word[:k], word[k:]
        if sounds(a) and sounds(b) and (min(len(a), len(b)) > 3 or max(len(a), len(b)) > 3 and (a in WHOLE or b in WHOLE or a in COLORS)):
            return split(a) + split(b)
    return word,


def _joined(word, sound):
    """两个词拼成的：读音正好也是两个词接起来。"""
    for k in range(3, len(word) - 2):
        a, b = word[:k], word[k:]
        if min(len(a), len(b)) < 4 and not (len(a) > 3 or a in WHOLE) & (len(b) > 3 or b in WHOLE):
            continue                         # kee-per 不是 kee 和 per
        for first in sounds(a):
            for second in sounds(b):
                if _plain(first + second) == _plain(sound) and _many(first) and _many(second):
                    return split(a) + split(b)


def _ending(word, sound):
    """后缀：前面是一个完整的词。"""
    for end in ENDINGS:
        if not word.endswith(end) or len(word) - len(end) < 3:
            continue
        base = word[:-len(end)]
        if base[-1] == base[-2] and base[-1] not in "lsfz":
            continue                         # win-ning 的 winn 不是词
        if end in ("er", "ers") and not sounds(base + "e") and not re.search(r"[aeiou][aeiouwy][^aeiou]*$", base):         # dream-er；un-der 的 und 不算一个词
            continue
        for first in sounds(base + "e") if end[0] in "ie" else ():          # ris-ing、danc-er：接后缀的时候去掉了 e
            if _many(sound) - _many(first) == 1 and _plain(sound)[:len(first)] == _plain(first) and base[-1] not in "aeiou":
                *begin, last = split(base + "e")
                return (*begin, last[:-1], end) if len(last) > 1 else None
        for first in sounds(base):
            more = _many(sound) - _many(first)
            if more == 1 and _plain(sound)[:len(first)] == _plain(first) and base[-1] not in "aeiou":
                return split(base) + (end,)


def _groups(word):
    """[(从第几个字母, 到第几个)]：连在一起的元音字母。"""
    found = []
    for m in re.finditer(r"[aeiouy]+", word):
        a, b = m.span()
        if word[a] == "y" and b - a > 1:     # y 在元音前面是辅音
            a += 1
        elif word[a] == "u" and a and word[a - 1] == "q" and b - a > 1:
            a += 1
        # beyond、layer：夹在中间的 y 是后面一节的开头
        inner = word.find("y", a + 1, b - 1)
        if inner > a:
            found += [(a, inner), (inner + 1, b)]
        else:
            found.append((a, b))
    return found


def _spelled(word, sound):
    vowels = [p for p in sound if VOWEL.search(p)]
    count, groups = len(vowels), _groups(word)
    last = len(word)
    if groups and groups[-1] == (last - 1, last) and word[-1] == "e" and not VOWEL.search(sound[-1]) and (word[-2] != "l" or word[-3] in "aeiouy"):
        groups.pop()                         # 结尾的 e 不发音
    if re.search("[aiou]r$", word[:-1]) and word[-1] == "e" and count == 2 and len(groups) == 1 and len(word) < 6:
        return None                          # fire、hour 唱一个音
    while len(groups) > count:               # 有不发音的 e
        silent = [g for g in groups[1:] if word[g[0]:g[1]] == "e" and (g[1] == last or word[g[1]:] in ("d", "s", "ly", "less", "ness", "ful", "ment") or g is not groups[-1])]
        silent.sort(key=lambda g: (g[1] != last, word[g[1]:] not in ("d", "s")))
        if not silent or word.endswith("le") and silent[0][1] == last and word[-3] not in "aeiou" and len(silent) < 2:
            return None
        groups.remove(silent[0])
    if len(groups) < count:                  # 两个元音字母各唱各的：cre-ate、vi-o-lin
        for k, (a, b) in enumerate(groups):
            pair = re.search(r"i(?=[aeou])|u(?=[aei])|e(?=[aoui])|o(?=[ei])|y(?=[aeiou])", word[a:b])
            if pair and len(groups) < count:
                return _cut(word, groups[:k] + [(a, a + pair.end()), (a + pair.end(), b)] + groups[k + 1:], vowels, sound) if len(groups) + 1 == count else None
        return None
    return _cut(word, groups, vowels, sound)


def _cut(word, groups, vowels, sound):
    cuts = []
    for k, ((_, a), (b, end)) in enumerate(zip(groups, groups[1:])):
        between, vowel = word[a:b], vowels[k]
        if between.startswith("e") and len(between) > 1 and b - a > 1:       # some-thing 中间不发音的 e
            cuts.append(a + 1)
            continue
        silent = re.match(r"([^aeiou]+)e(?=[^aeiou])", between)
        if silent:
            cuts.append(a + silent.end())
            continue
        units = UNITS.findall(between)
        closed = vowel[-1] != "0" and vowel[:-1] in SHORT or vowel.startswith("ER") and between.startswith("r") and word[b:] != "y"
        table = word[b:end] == "e" and end == len(word) and between.endswith("l") and len(units) > 1
        if not units:
            keep = 0
        elif table:                          # ta-ble、lit-tle；两个字母发一个音的留在前面
            keep = len(units) - 2 if units[-2] not in ("ck",) else len(units) - 1
        elif units == ["y"] and vowel[:-1] in ("OY", "AY", "EY"):
            keep = 1                         # loy-al
        elif len(units) == 1:
            soft = units[0] in ("c", "t", "s") and re.match("i[aou]", word[b:])          # spe-cial
            keep = int(units[0] in ("x", "ck") or closed and units[0] not in ("qu", "wh") and not soft or units[0] == "w" and vowel[-1] != "0")
        elif units[0] == units[1]:
            keep = 1
        else:
            keep = next(i for i in range(len(units)) if len(units) - i == 1 or "".join(units[i:]) in STARTS)
            if units[:2] == ["n", "g"] and not _hard(sound, k):
                keep = max(keep, 2)
            if keep == 0 and (closed or units[0] == "s"):
                keep = 1
        cuts.append(a + sum(map(len, units[:keep])))
    if len(cuts) != len(set(cuts)) or 0 in cuts:
        return None
    return tuple(word[x:y] for x, y in zip([0] + cuts, cuts + [len(word)]))


def _hard(sound, k):
    """第 k 个元音后面的 ng 里有没有 g 的音：finger 有，singer 没有。"""
    at = [i for i, p in enumerate(sound) if VOWEL.search(p)][k]
    return sound[at + 1:at + 3] == ["NG", "G"] or sound[at + 1:at + 2] == ["N"]


def hyphened(text):
    """一段歌词里的英文单词按音节写上减号。已经写了减号的词不动，标点和大小写照旧。"""
    def write(m):
        word = m[0]
        pieces, at, made = split(word.lower()), 0, []
        for piece in pieces:
            made.append(word[at:at + len(piece)])
            at += len(piece)
        return "-".join(made)
    return re.sub(r"(?<![^\W_])(?<!['’=-])[A-Za-z]+(?![^\W_]|['’=-])", write, text)
