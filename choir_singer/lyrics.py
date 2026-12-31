"""歌词变发音：汉字先转拼音，英文查单词表，再拆成音素（最小的发音单位）。"""
import re
import unicodedata
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from . import languages
from .reading import read, tones
from .score import HANZI
from .turns import keeping


@dataclass
class Sound:
    """一个音符要发的音。before 是拍点之前的辅音，body 从元音开始，对准拍点。"""
    before: list
    body: list
    tone: int = 0                            # 念白里的汉字是第几声，5 是轻声；唱的和别的文字是 0


PAUSE = .4                                   # 歇了这么多秒，前后的字就不算一个词
# 歌词里常见、词典里没有的写法
SLANG = {"tryna": "t r ay n ax", "coulda": "k uh d ax", "shoulda": "sh uh d ax", "woulda": "w uh d ax", "musta": "m ah s t ax", "sorta": "s ao r t ax",
         "imma": "ay m ax", "vibe": "v ay b", "vibes": "v ay b z", "vibin'": "v ay b ih n", "haha": "hh aa hh aa", "bap": "b aa p", "tiktok": "t ih k t aa k", "psst": "p s t", "shh": "sh", "ima": "ay m ax", "finna": "f ih n ax", "cuz": "k ax z", "coz": "k ax z", "woah": "w ow", "whoah": "w ow", "ayy": "ey", "doot": "d uw t", "ooo": "uw", "im": "ay m",
         "o'er": "ao r", "e'er": "eh r", "ne'er": "n eh r", "where'er": "w eh r eh r", "whene'er": "w eh n eh r", "howe'er": "hh aw eh r",
         "canst": "k ae n s t", "hadst": "hh ae d s t", "didst": "d ih d s t", "wouldst": "w uh d s t", "couldst": "k uh d s t", "shouldst": "sh uh d s t",
         "'neath": "n iy th", "thro'": "th r uw", "hosanna": "hh ow z ae n ax", "lullay": "l ah l ey", "halleluah": "hh ae l ax l uw ax"}
# 写法一样、读音不一样的词，歌词里通常是这样读的（词典里排第一的常常是另一个）
SUNG = {"live": "l ih v", "lives": "l ih v z", "wind": "w ih n d", "tear": "t ih r", "tears": "t ih r z", "read": "r iy d", "lead": "l iy d",
        "wound": "w uw n d", "wounds": "w uw n d z", "use": "y uw z", "close": "k l ow s", "bow": "b ow", "bass": "b ey s",
        "bae": "b ey", "swaddled": "s w aa d ax l d", "swaddle": "s w aa d ax l", "hearken": "hh aa r k ax n", "amor": "aa m ao r", "baba": "b aa b ax", "livestream": "l ay v s t r iy m",
        "beauteous": "b y uw t iy ax s", "golgotha": "g aa l g ax th ax", "supplication": "s ah p l ax k ey sh ax n", "effulgence": "ih f uw l jh ax n s", "effulgent": "ih f uw l jh ax n t", "lovelorn": "l ah v l ao r n",
        "whippoorwill": "w ih p er w ih l", "mahalo": "m ax hh aa l ow", "emoji": "ih m ow jh iy", "d'you": "d y uw", "senorita": "s eh n y ao r iy t ax", "pinata": "p iy n y aa t ax", "wooh": "w uw", "dost": "d ah s t", "doth": "d ah th", "content": "k ax n t eh n t", "cause": "k ao z", "excuse": "ih k s k y uw z",
        "oo": "uw", "ba": "b aa", "fa": "f aa", "pah": "p aa", "dah": "d aa", "lah": "l aa", "moh": "m ow", "noo": "n uw", "tum": "t ah m", "pum": "p ah m",
        "zum": "z ah m", "dn": "d ax n", "dm": "d ax m", "doowop": "d uw w aa p", "shooby": "sh uw b iy", "uhhuh": "ah hh ah",
        "lovin'": "l ah v ih n", "lovin": "l ah v ih n", "outta": "aw t ax", "'gainst": "g eh n s t", "gainst": "g eh n s t", "jesu": "y ey z uw", "excelsis": "eh k sh eh l s ih s", "deo": "d ey ow",
        "seraphim": "s eh r ax f ih m", "cherubim": "ch eh r ax b ih m", "immanuel": "ih m ae n y uw ax l", "alleluya": "ae l ax l uw y ax", "hallelu": "hh ae l ax l uw", "hosannas": "hh ow z ae n ax z",
        "caroling": "k eh r ax l ih ng", "carolling": "k eh r ax l ih ng", "wassail": "w aa s ax l", "wassailing": "w aa s ax l ih ng", "sion": "z ay ax n", "gethsemane": "g eh th s eh m ax n iy",
        "verily": "v eh r ax l iy", "erelong": "eh r l ao ng", "swaddling": "s w aa d l ih ng", "syne": "z ay n", "kith": "k ih th", "laddie": "l ae d iy", "laddies": "l ae d iy z", "figgy": "f ih g iy",
        "lullabye": "l ah l ax b ay", "balulalow": "b ax l uw l ax l ow", "lully": "l ah l iy", "lomond": "l ow m ax n d", "kum": "k uw m", "kumbaya": "k uw m b ay aa", "dontcha": "d ow n ch ax",
        "siyahamba": "s iy aa hh aa m b aa", "e'en": "iy n", "ta'en": "t ey n", "o'": "ax", "ye'll": "y iy l", "ye're": "y iy r", "ye've": "y iy v", "thou'rt": "dh aw r t", "thou'lt": "dh aw l t",
        "'twere": "t w er", "'twould": "t w uh d", "'twas": "t w ah z", "oohwee": "uw w iy"}
# 词典里这些词开头的 e 写成了 iy，平常说话、唱歌都轻轻带过：pretend 是 prih-tend，不是 pree-tend
LIGHT = tuple("""pretend pretens prepar preventi predictio release remind remission remit remov resolv restrain restrict retreat reveng revolv revil repos relation repress reproach
    repuls reprieve rebuk relaps replenish resound begot beheld benight beseech betak betwixt""".split())
# 没有意思、只是跟着哼的音节。连着写的时候（ooh-ooh、la-la-la）一个一个地读，不能拼成一个词
VOCAL = {piece: sound.split() for pieces, sound in (
    ("ooh oo oooh ooo", "uw"), ("oh ohh o", "ow"), ("ah ahh aah a", "aa"), ("uh", "ah"), ("eh", "eh"), ("ey ay ayy", "ey"), ("ee", "iy"), ("eah", "ae"),
    ("la lah", "l aa"), ("na nah", "n aa"), ("da dah", "d aa"), ("ba bah", "b aa"), ("pa pah", "p aa"), ("ma mah", "m aa"), ("ta tah", "t aa"),
    ("ya yah", "y aa"), ("wa wah", "w aa"), ("ha hah", "hh aa"), ("sha", "sh aa"), ("tra", "t r aa"), ("fa", "f aa"), ("ja jah", "jh aa"), ("ra", "r aa"),
    ("doo du", "d uw"), ("boo", "b uw"), ("loo lu", "l uw"), ("noo nu", "n uw"), ("moo", "m uw"), ("woo", "w uw"), ("hoo", "hh uw"), ("shoo", "sh uw"),
    ("too tu", "t uw"), ("yoo", "y uw"), ("dee di", "d iy"), ("bee bi", "b iy"), ("lee li", "l iy"), ("nee", "n iy"), ("mee", "m iy"), ("wee", "w iy"), ("tee ti", "t iy"),
    ("lo loh", "l ow"), ("no noh", "n ow"), ("doh", "d ow"), ("bo boh", "b ow"), ("moh", "m ow"), ("wo woh whoa woah", "w ow"), ("yo yoh", "y ow"), ("ho hoh", "hh ow"),
    ("hey", "hh ey"), ("yeah", "y ae"), ("lay", "l ey"), ("day", "d ey"), ("huh", "hh ah"), ("by", "b iy"), ("ri ree", "r iy"),
    ("dum", "d ah m"), ("bum", "b ah m"), ("tum", "t ah m"), ("pum", "p ah m"), ("bom", "b aa m"), ("dom", "d aa m"), ("pom", "p aa m"), ("bam", "b ae m"), ("dun", "d ah n"),
    ("ding", "d ih ng"), ("dong", "d ao ng"), ("bop", "b aa p"), ("wop", "w aa p"), ("doot", "d uw t"), ("dn", "d ax n"), ("dm", "d ax m"), ("mm mmm", "m ax m")) for piece in pieces.split()}
SURE = set("ooh oo oooh ooo oh ohh ah ahh aah uh la lah na nah sha doo hey yeah eah".split())            # 全是这些的，词典里碰巧有也不管
# 字母的名字：L.A. 要一个字母一个字母地读
NAMES = dict(zip("abcdefghijklmnopqrstuvwxyz", (x.split() for x in (
    "ey,b iy,s iy,d iy,iy,eh f,jh iy,ey ch,ay,jh ey,k ey,eh l,eh m,eh n,ow,p iy,k y uw,aa r,eh s,t iy,y uw,v iy,d ah b ax l y uw,eh k s,w ay,z iy").split(","))))
THINGS = "me us it them you him my your our his her their the this that these those every"
# 看前后的词换一种读法：(词, 前面是这些词, 后面是这些词, 读音)，空着就是不看
SENSES = [(word, set(before.split()), set(after.split()), sound.split()) for word, before, after, sound in (
    ("close", "", "my your our his her their the these those this that every it them", "k l ow z"),
    ("read", "have had has was been were be i've you've we've they've i'd", "", "r eh d"),
    ("lives", "our your their my two many these those all of whose both past other new", "", "l ay v z"),
    ("use", "no the any what's a", "", "y uw s"), ("excuse", "no an any the my your another", "", "ih k s k y uw s"),
    ("tear", "", THINGS + " up down apart away out", "t eh r"), ("tears", "", THINGS + " up down apart away out", "t eh r z"),
    ("wind", "", "up", "w ay n d"))]


class _Words(dict):
    """词典里的一行一行先原样放着，用到哪个词再读那个词：全部读好要半秒，打开谱子时窗口会停住。"""

    def ways(self, word):
        found = dict.__getitem__(self, word)
        if isinstance(found[0], str):
            found = [["ax" if p == "AH0" else p.rstrip("012").lower() for p in line.split(" #")[0].split()] for line in found]
            self[word] = found
        return found

    __getitem__ = ways

    def get(self, word, other=None):
        return self.ways(word) if word in self else other

    def values(self):
        return [self.ways(word) for word in self]


@lru_cache(maxsize=1)
def english_words():
    """CMU 发音词典：约 13 万个英文单词，每个词有一种或者几种读音，常用的在前面。"""
    words = _Words((word, [sound]) for word, sound in (SLANG | SUNG).items())
    with open(Path(__file__).parent / "data" / "cmudict.dict", encoding="utf-8") as file, keeping():
        for line in file:                    # 一行一行地读，别的线程随时能插进来
            word, _, sound = line.rstrip("\n").partition(" ")
            if word[-1] == ")":              # 第二种读法：a(2)
                word = word.partition("(")[0]
            if word in words:
                dict.__getitem__(words, word).append(sound)
            else:
                words[word] = [sound]
    return words


def has_latin(lines):
    return any(re.search(r"[A-Za-z]", (n.lyric or "").partition("=")[0]) for line in lines for n in line.notes)


MASS = set("""agnus alleluia amen angelicus aeternam ave benedicta benedictus caeli christe christum coeli corpus cum dei deo deum deus domine domini
    dominum dominus dona ecce eis eius eleison est et excelsis filius gloria gratia hosanna iesu jesu kyrie laudamus laudate lux maria mater
    miserere mortis mundi nobis noster nostra omnes ora pacem panis pater patris peccata perpetua plena pro quam qui quia regina requiem
    salve sancta sancti sancto sanctus sicut spiritu spiritus sunt te tecum kyrieleis terra tibi tollis tu tua tuum verum virgo vobis""".split())
PINYIN = re.compile(r"([bpmfdtnlgkhjqxryw]|[zcs]h?)?([aeo]|ai|an|ang|ao|ei|eng?|er|ia?|iang?|iao|ie|ing?|iong|iu|ong|ou|u[aeio]?|uai|uang?|un|[vü]e?)")


def guess_reading(lines):
    """第一次打开时，猜字母歌词该怎么读："english"、"pinyin"、"latin"、"german" 还是 "italian"。没有把握就是英文。"""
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
    return languages.guess(words, english_words()) or "english"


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
    """用户自己定的读音：地=de，read=red，月=つき。返回 (去掉等号的音符, {第几个音: 汉字的拼音})。"""
    plain, given = [], {}
    for i, n in enumerate(notes):
        written, _, sound = (n.lyric or "").partition("=")
        if sound and HANZI.search(written) and not languages.KANA.search(sound):
            given[i] = _letters(sound).replace("ü", "v")
        plain.append(replace(n, lyric=(written if i in given else sound)) if sound else n)
    return plain, given


def _around(notes, i, j):
    """第 i 到 j 个音是一个词；它前面和后面的词。前面的词分在几个音上时，只要最后一段。"""
    before = next((n.lyric for n in reversed(notes[:i]) if n.lyric), "")
    after = [n.lyric for n in notes[j:j + 1]]
    for n in notes[j + 1:]:
        if n.lyric and not n.joined:
            break
        after.append(n.lyric or "")
    return _letters(before), _letters("".join(after))


def to_sounds(notes, bank, latin="english"):
    """给每个音符配上 Sound；None 表示延续上一个音。返回 (列表, 不认识的词)。

    latin：拉丁字母按 "english"（英文单词）、"pinyin"（拼音）、"latin"（教会拉丁文）、"german" 还是 "italian" 来读。
    """
    sounds, unknown = [None] * len(notes), []
    notes, given = _given(notes)
    notes = _worded(notes, latin)
    if latin == "english":
        notes = _mended(_lettered(notes))
    pinyin = iter(read(_sentences(notes)))
    said = iter(tones(_sentences(notes))) if any(n.spoken for n in notes) else None
    stutters = {}                            # 重复的音节属于哪个单词，比如 ri 属于 rise
    if latin == "english":
        for parts in _english_parts(notes):
            count = _stutter(parts, bank)
            if count:
                stutters[_letters(parts[0])] = "".join(parts[count:])
    written = "".join(n.lyric or "" for n in notes)
    foreign = len(languages.KANA.findall(written)) > len(HANZI.findall(written))           # 日文歌里的汉字不能照中文念，要用户写上假名
    i = 0
    while i < len(notes):
        text = notes[i].lyric
        if not text:
            i += 1
            continue
        if HANZI.search(text):
            keys = [next(pinyin) for _ in HANZI.findall(text)]
            sounds[i] = _syllable(given[i], text, bank, unknown) if i in given else _crowded(text, keys, notes[i], latin, bank, unknown)
            if foreign and i not in given:
                unknown.append(text)
            if said:
                heard = [next(said, 0) for _ in HANZI.findall(text)]
                if notes[i].spoken and sounds[i]:
                    sounds[i].tone = heard[0]
            i += 1
        elif languages.KANA.search(text):    # 小小的っ和长音：接着唱前一个音
            kana = languages.japanese(text, bank)
            sounds[i] = _spread(kana, 1, bank)[0] if any(p.rpartition("/")[2] not in ("cl", "n", "N") for p in kana) else (
                Sound([], [getattr(bank, "hum", None) or bank.english_symbol("n")]) if kana and not kana[0].endswith("cl") else None)
            i += 1
        elif latin == "pinyin":
            sounds[i] = _syllable(_letters(text).replace("ü", "v"), text, bank, unknown)
            i += 1
        else:
            where, j = [i], i + 1            # 收集同一个单词的所有音节
            while j < len(notes) and (not notes[j].lyric or not HANZI.search(notes[j].lyric) and not languages.KANA.search(notes[j].lyric) and (
                    notes[j].joined or _letters(notes[j - 1].lyric or "").endswith("'") and _letters(notes[j].lyric) == "t")):
                if notes[j].lyric:
                    where.append(j)
                j += 1
            parts = [notes[k].lyric for k in where]
            for k, sound in zip(where, _spread(_foreign("".join(parts), len(parts), latin, bank), len(parts), bank) if latin != "english" else
                                _syllables(parts, stutters, bank, unknown, _around(notes, i, j))):
                sounds[k] = sound
            i = j
    listed = {}                              # 同一个词只说一次，不带标点
    for word in unknown:
        listed.setdefault(_letters(word) or word, word if HANZI.search(word) else word.strip(" ,.;:!?…\"“”()-_"))
    return sounds, list(listed.values())


def _foreign(word, count, latin, bank):
    """拉丁文、德文、意大利文的一个词怎么读，分给 count 个音。"""
    if latin == "latin":
        flap = "dx" in getattr(bank, "tokens", {}).get("dur", ())        # TIGER 弹一下舌头的 r 更像拉丁文；绮萱用平常的更清楚
        return languages.fitted(["~r" if flap and p == "r" else p for p in church(word)], bank)
    sounds = []
    for piece in re.split(r"[\s,;:.!?]+", word):
        if _letters(piece) in MASS:          # 德文的歌里也有 Kyrie eleison
            sounds += church(piece)
        elif piece.strip("-–—_"):
            sounds += (languages.german if latin == "german" else languages.italian)(piece)
    beats = sum(p in OPEN or p in languages.VOWELS for p in sounds)
    for i in range(len(sounds) - 2, -1, -1):             # 一个音上的 mai、cielo：两个元音连着滑过去
        both = {("aa", "iy"): "ay", ("aa", "uw"): "aw", ("eh", "iy"): "ey", ("ao", "iy"): "oy"}.get(tuple(sounds[i:i + 2]))
        if beats > count and both:
            sounds[i:i + 2], beats = [both], beats - 1
    return languages.fitted(sounds, bank)


def _mended(notes):
    """漏了连字符的词接起来：Con sumed 是 consumed。后一半单独不是词、接上前面才是的，才这样做。"""
    notes, last = list(notes), None
    for i, n in enumerate(notes):
        if not n.lyric or not _letters(n.lyric):             # 汉字不是哪个英文词的后一半
            last = i if n.lyric else last
            continue
        before = notes[last] if last is not None else None
        words, after = english_words(), next((x for x in notes[i + 1:] if x.lyric), None)
        if (before and before.lyric and not n.joined and not before.joined and not (after and after.joined) and re.fullmatch("[A-Za-z]+", before.lyric) and n.start - notes[i - 1].end < PAUSE
                and not (key := _letters(n.lyric)) in words and not _derived(key) and _letters(before.lyric) + key in words):
            notes[i] = replace(n, joined=True)
        last = i
    return notes


def _lettered(notes):
    """L 和 A 分在两个音上，是一个字母一个字母地读。单独的 A 和 I 平常是词，挨着别的大写字母、或者前面是 an 才是字母。"""
    notes = list(notes)
    sung = [i for i, n in enumerate(notes) if n.lyric]
    bare = {i: re.sub(r"[^A-Za-z']", "", notes[i].lyric) for i in sung}
    lower = any(re.search("[a-z]{2}", notes[i].lyric) for i in sung)

    def spell(run):
        for i in run:
            letters = bare[i]
            notes[i] = replace(notes[i], lyric="ay" if letters == "A" else letters if len(letters) == 1 else ".".join(letters) + ".", joined=False)
    run = []
    for i in sung + [None]:
        word = i is not None and re.fullmatch(r"[^A-Za-z]*[A-Z]\.?[^A-Za-z]*", notes[i].lyric)
        apart = run and i is not None and (notes[i].start - notes[i - 1].end > PAUSE or re.search("[,;:!?]", notes[run[-1]].lyric))
        if run and (not word or apart):
            if len(run) > 1 and any(bare[k] not in "AIO" for k in run):
                spell(run)
            run = []
        if word:
            run.append(i)
    for before, i, after in zip([None] + sung, sung, sung[1:] + [None]):
        near = [bare[k].lower() for k in (before, after) if k is not None]
        if bare[i] == "A" and before is not None and bare[before].lower() == "an":
            spell([i])                       # He got an A
        elif bare[i] == "LA" and lower and "la" not in near and not notes[i].joined and not (after is not None and notes[after].joined):
            spell([i])
    return notes


def _letters(text):
    """只留字母和撇号；é、ñ 当成 e、n，拼音里的 ü 留着。"""
    text = text.lower().replace("’", "'")
    if not text.isascii():
        text = unicodedata.normalize("NFC", re.sub("(?<!u)[\u0300-\u036f]|[\u0300-\u0307\u0309-\u036f]", "", unicodedata.normalize("NFKD", text)))
    return re.sub(r"[^a-zü']", "", text)


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
ORDER = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
SIGNS = {"&": "and", "+": "and", "@": "at", "%": "percent"}


def _count(n):
    """一个数用英文怎么说；四位数当成年份。"""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10 - 2] + (" " + ONES[n % 10] if n % 10 else "")
    if n < 1000 or n % 1000 < 100 and n < 10000:
        big, unit = (1000, " thousand") if n >= 1000 else (100, " hundred")
        return ONES[n // big] + unit + (" " + _count(n % big) if n % big else "")
    if n < 10000:
        return _count(n // 100) + (" hundred" if not n % 100 else (" o " if n % 100 < 10 else " ") + _count(n % 100))
    return " ".join(ONES[int(c)] for c in str(n))


def _chinese_count(digits):
    """中文怎么念：十、二十一、一百；再大的（年份）一个一个地念。"""
    n, said = int(digits), "零一二三四五六七八九"
    if n == 100:
        return "一百"
    if len(digits) != 2 or n < 10:
        return "".join(said[int(c)] for c in digits)
    return (said[n // 10] if n > 19 else "") + "十" + (said[n % 10] if n % 10 else "")


def _spoken(text):
    """数字和 & 这样的符号写成英文：1st 是 first，24/7 是 twenty four seven。"""
    words = []
    for number, end, sign in re.findall(r"(\d+)(st|nd|rd|th)?|([&+@%])", text.lower()):
        said = SIGNS.get(sign) or _count(int(number[:9]))
        if end:
            start, _, last = said.rpartition(" ")
            said = f"{start} {ORDER.get(last) or (last[:-1] + 'ie' if last[-1] == 'y' else last) + 'th'}".strip()
        words.append(said)
    return " ".join(words)


def _worded(notes, latin):
    """歌词里的数字换成字：旁边是汉字就按中文念，不然按英文。只有标点、没有字的，接着唱前一个字。"""
    notes = list(notes)
    sung = [i for i, n in enumerate(notes) if n.lyric]
    words = {i: notes[i].lyric for i in sung}
    for k, i in enumerate(sung):
        text = words[i]
        if any(c.isalpha() for c in re.sub(r"\d(st|nd|rd|th)\b", "", text.lower())):
            continue
        number = re.search(r"\d", text)
        if number and any(HANZI.search(words[j]) for j in sung[max(0, k - 1):k + 2] if j != i):
            notes[i] = replace(notes[i], lyric="".join(map(_chinese_count, re.findall("[0-9]+", text))) or None)
        elif latin == "english" and _spoken(text):
            notes[i] = replace(notes[i], lyric=_spoken(text))
        elif not number:
            notes[i] = replace(notes[i], lyric=None)
    return notes


def _syllable(key, text, bank, unknown):
    phonemes = bank.chinese.get(key)
    if not phonemes:
        unknown.append(text)
        phonemes = bank.chinese["a"]
    return _cut(phonemes, bank)


def _crowded(text, keys, note, latin, bank, unknown):
    """一个音上写了几个字，或者夹着英文（卡拉OK）：连着唱。音太短、放不下的就不唱了。"""
    said, keys = [], iter(keys)
    pieces = list(re.finditer(HANZI.pattern + "|[A-Za-z][A-Za-z'’]*", text))
    inside = [m.span() for m in re.finditer(r"[(（\[].*?([)）\]]|$)", text)]
    out = [m for m in pieces if not any(a <= m.start() < b for a, b in inside)]           # 括号里的是说明：（女）啊
    for m in pieces:
        piece = m[0]
        if out and m not in out:
            if HANZI.match(piece):
                next(keys)
            continue
        if HANZI.match(piece):
            sound = bank.chinese.get(next(keys))
            if not sound:
                unknown.append(piece)
            said.append(sound or bank.chinese["a"])
        elif latin == "english":
            said.append([bank.english_symbol(p) for p in _phonemes(piece, 1, bank, unknown, ("", ""))])
    room = max(1, int((note.end - note.start) / .15))
    first = _cut(said[0], bank)
    return Sound(first.before, first.body + [p for more in said[1:room] for p in more])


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
    return key in bank.english or key in english_words() or key.strip("'") in english_words()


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


def _syllables(parts, stutters, bank, unknown, around=("", "")):
    """一个单词的每个音节怎么发音。around 是前一个和后一个词。"""
    again = _letters(parts[0]) in stutters and all(_letters(p) == _letters(parts[0]) for p in parts)         # 别处写着 ri-ri-rise，这里的 ri-ri 照它读
    hummed = None if again else _hummed(parts, bank, unknown, around)
    if hummed:
        return hummed
    count = _stutter(parts, bank)
    target = "".join(parts[count:])
    if not count and all(_letters(p) == _letters(parts[0]) for p in parts) and not _known("".join(parts), bank):
        # 只有重复、没有写出完整的单词：在这个声部别的地方找
        target = stutters.get(_letters(parts[0]))
        count = len(parts) if target else 0
    if not count:
        return _word("".join(parts), len(parts), bank, unknown, around)
    first = _word(target, 1, bank, unknown, around)[0]
    opening = Sound(first.before, first.body[:1])        # 只要开头的辅音和第一个元音
    return [opening] * count + (_word(target, len(parts) - count, bank, unknown, around) if count < len(parts) else [])


def _hummed(parts, bank, unknown, around):
    """la-la-la、oh-oh、hey-ey、stay-ay-ay、you-ooh 这些：不是一个词，各读各的；重复前面元音的就接着唱。不是这样写的就返回 None。"""
    keys = [_letters(p) for p in parts]
    if len(keys) < 2 or not all(keys):
        return None
    listed = _known("".join(parts), bank)
    echo = lambda i: keys[i] in ("a", "o", "i", "e", "ay", "ey", "ow", "ee", "eah", "igh", "y") and keys[i - 1].endswith(keys[i])
    if all(k in VOCAL for k in keys) and (keys[0] not in ("a", "o") or all(k[0] == keys[0] for k in keys)):
        if listed and len(keys[0]) > 1 and not all(k in SURE for k in keys):
            return None
        start, sounds = 0, []
    else:                                    # 前面是一个真的词，后面是跟着它唱的
        start = next((i for i in range(1, len(keys)) if all(echo(k) or keys[k] in VOCAL and keys[k][0] in "aeou" and keys[k] != "a" for k in range(i, len(keys)))), None)
        if start is None or not _known("".join(parts[:start]), bank) or listed and not (start == 1 and all(map(echo, range(1, len(keys))))):
            return None
        sounds = _word("".join(parts[:start]), start, bank, unknown, around)
    for i in range(start, len(keys)):
        sounds.append(None if i and echo(i) else _word(keys[i], 1, bank, unknown, around)[0] if keys[i].startswith("mm") else _spread(VOCAL[keys[i]], 1, bank)[0])
    return sounds


def _word(word, count, bank, unknown, around=("", "")):
    """把一个英文单词分给 count 个音符。around 是前一个和后一个词，有些词要看它们才知道怎么读。"""
    if re.fullmatch("h?m{2,}|h?m", _letters(word)):         # 闭着嘴哼：没有元音，一直唱 m
        return [Sound([], [getattr(bank, "hum", None) or bank.english_symbol("m")])] + [None] * (count - 1)
    bare = re.sub(r"[^A-Za-z.'’]", "", word)
    if re.fullmatch(r"([A-Za-z]\.){2,}(['’]?s)?|([A-Za-z]\.)+[A-Za-z]", bare) or bare == "A." and len(around[0]) == 1:
        return _spread([p for c in re.sub(r"['’]?s$", "", bare) if c != "." for p in NAMES[c.lower()]] + (["z"] if bare[-1] == "s" else []), count, bank)
    if re.fullmatch("[B-DF-HJ-NP-TV-Z]{2,5}", bare) and not re.fullmatch("[SHPTKCR]+", bare) and not _known(bare, bank):
        return _spread([p for c in bare for p in NAMES[c.lower()]], count, bank)            # NYC：没有元音，只能一个一个地读
    pieces = [x for x in re.split(r"[\s,;:.!?]+", word) if _letters(x)]
    if len(pieces) > 1 and count == 1:       # 一个音上写了两个词，例如 take,Death’s：连着唱
        return _spread([p for piece in pieces for p in _phonemes(piece, 1, bank, unknown, ("", ""))], 1, bank)
    return _spread(_phonemes(word, count, bank, unknown, around), count, bank)


def _phonemes(word, count, bank, unknown, around):
    """一个英文单词的音素。"""
    key = _letters(word)
    words, bare = english_words(), key.strip("'")
    if key not in bank.english:
        key = next((x for x in _spellings(key) if x in words), key)
    ways = ([SUNG[key].split()] if key in SUNG else [bank.english[key]] if key in bank.english else []) + words.get(key, [])
    if not ways:
        ways = _derived(re.sub("in'$", "ing", key).strip("'")) or _derived(bare)
        if count == 1:                       # 只有一个音：seest 唱成 see'st
            ways.sort(key=lambda way: sum(p in OPEN for p in way))
    if not ways and bare in MASS:            # 英文的歌里也有 Kyrie eleison
        ways = [church(bare)]
    if not ways:
        if bare:
            unknown.append(word)
        ways = [guess(key)]
    near = [sound for name, before, after, sound in SENSES if name == key and (around[0] in before or around[1] in after)]
    beats = lambda way: sum(bank.english_symbol(p) in bank.vowels for p in way)
    phonemes = near[0] if near else next((way for way in ways if beats(way) == count), ways[0]) if count > 1 else ways[0]
    if beats(phonemes) == count - 1 and key.endswith("ed") and phonemes[-1] in ("t", "d", "dx"):
        phonemes = phonemes[:-1] + ["ih", "d"]                   # bless-ed 这样分成两个音的，最后的 ed 要唱出来
    if _letters(word).startswith(LIGHT) and (first := next((i for i, p in enumerate(phonemes) if p in OPEN), None)) is not None and phonemes[first] == "iy":
        phonemes = [*phonemes[:first], "ih", *phonemes[first + 1:]]
    if _letters(word).endswith("in'") and phonemes[-2:] == ["ih", "ng"]:
        phonemes = [*phonemes[:-1], "n"]                         # whisperin'
    if word.rstrip(" ,.;:!?…”\"").endswith("é") and phonemes[-1] not in ("ey", "iy"):
        phonemes = [*phonemes, "ey"]                             # rosé 不是 rose
    if key == "the" and _opening(around[1]) in OPEN:
        phonemes = ["dh", "iy"]                                  # the end：元音前面的 the
    return phonemes


AFTER = "in on of to by with at from unto upon for fore after soever".split()


@lru_cache(maxsize=4096)
def _derived(key):
    """老式英文和合起来的词，词典里没有，但是照着词典里的词就能读：fadeth 是 fade + eth，perceiv'st 是 perceive + st，whereon 是 where + on。"""
    words, found = english_words(), []
    if key.startswith("th'") and key[3:] in words:       # th'eternal：the 和后面的元音连成一个音
        return [["dh"] + words[key[3:]][0]]
    for tail in ("est", "st", "eth"):
        cut = key.removesuffix(tail)
        stem = cut.rstrip("'")
        if cut == key or len(stem) < 2:
            continue
        bases = [stem, stem + "e", re.sub(r"(.)\1$", r"\1", stem), re.sub("i$", "y", stem)]
        if tail != "st" or cut != stem:      # see 加 st 是 seest；fad 也是词，可是 fadeth 是 fade 来的
            if stem.endswith("e") or re.search("(^|[^aeiou])[aeiou][^aeiouwxy]$", stem):
                bases[:2] = bases[1::-1]
        base = next((words[b][0] for b in bases if b in words), None)
        if base:
            found += [base + ["ih", "th"]] if tail == "eth" else [base + ["ih", "s", "t"], base + ["s", "t"]] if tail == "est" else [base + ["s", "t"], base + ["ih", "s", "t"]]
            break
    if not found:
        found = _ended(key, words)
    if not found:
        for front, sound in STARTS.items():
            stem = key.removeprefix(front)
            if stem != key and len(stem) > 3 and stem in words:
                return [sound.split() + words[stem][0]]
    if not found:
        for i in range(len(key) - 2, 2, -1):
            first, second = key[:i], key[i:]
            if first in words and second in words and (first in ("where", "there", "here") and second in AFTER or min(len(first), len(second)) >= (3 if len(key) > 6 else 4)):
                return [words[first][0] + words[second][0]]
    return found


STARTS = {"re": "r iy", "un": "ah n", "over": "ow v er", "under": "ah n d er", "out": "aw t", "mis": "m ih s", "non": "n aa n"}
ENDS = {"ing": "ih ng", "ings": "ih ng z", "er": "er", "ers": "er z", "ly": "l iy", "ness": "n ax s", "less": "l ax s", "ful": "f ax l", "ment": "m ax n t"}


def _ended(key, words):
    """词典里有原来的词，没有加了后缀的：nightingales 是 nightingale + s，maying 是 may + ing。"""
    known = lambda *stems: next((words[x][0] for x in stems if len(x) > 2 and x in words), None)
    if key[-1:] == "s" and key[-2:] != "ss":
        base = known(key[:-1], key[:-2] if key.endswith("'s") else "", key[:-2] if re.search("([sxzo]|ch|sh)es$", key) else "", key[:-3] + "y" if key.endswith("ies") else "")
        if base:
            return [base + (["ih", "z"] if base[-1] in ("s", "z", "sh", "ch", "jh", "zh") else ["s"] if base[-1] in ("p", "t", "k", "f", "th") else ["z"])]
    if key.endswith("ed"):
        base = known(key[:-1], key[:-2], re.sub(r"(.)\1ed$", r"\1", key), key[:-3] + "y" if key.endswith("ied") else "")
        if base:
            return [base + (["ih", "d"] if base[-1] in ("t", "d") else ["t"] if base[-1] in ("p", "k", "f", "th", "s", "sh", "ch") else ["d"])]
    for end, sound in ENDS.items():
        stem = key.removesuffix(end)
        base = stem != key and known(stem, *((stem + "e", re.sub(r"(.)\1$", r"\1", stem), stem[:-1] + "y" if stem[-1:] == "i" else "") if end[0] in "ie" or stem[-1:] == "i" else ()))
        if base:
            return [base + sound.split()]
    return []


def _spellings(key):
    """一个词别的写法：heav'n 是 heaven，mornin' 是 morning，saviour 是 savior，dont 是 don't，yeahh 是 yeah。"""
    bare = key.strip("'")
    return [key, bare, bare.replace("ü", "u"), bare[:-1] + "'" + bare[-1:], bare[:-2] + "'" + bare[-2:], key.replace("'", "e"), re.sub("in'$", "ing", key), bare.replace("our", "or"), re.sub(r"(.)\1\1+", r"\1\1", bare), re.sub(r"(.)\1+", r"\1", bare)]


def _opening(word):
    """一个词的第一个音。"""
    return english_words().get(word, [[""]])[0][0]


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


OPEN = set("aa ae ah ao aw ax ay eh er ey ih iy ow oy uh uw".split())
RULES = [("ation", "ey sh ax n"), ("tion", "sh ax n"), ("eous", "iy ax s"), ("ious", "iy ax s"), ("tch", "ch"), ("dge", "jh"), ("wh", "w"), ("ce", "s eh"), ("ci", "s iy"), ("cy", "s iy"), ("igh", "ay"), ("sch", "sh"), ("ch", "ch"), ("sh", "sh"), ("th", "th"), ("ph", "f"),
         ("ng", "ng"), ("ck", "k"), ("qu", "k w"), ("ee", "iy"), ("ea", "iy"), ("oo", "uw"), ("ou", "aw"),
         ("ow", "ow"), ("ai", "ey"), ("ay", "ey"), ("oy", "oy"), ("oi", "oy"), ("ae", "ey"), ("er", "er"),
         ("ar", "aa r"), ("or", "ao r"), ("a", "aa"), ("b", "b"), ("c", "k"), ("d", "d"), ("e", "eh"), ("f", "f"),
         ("g", "g"), ("h", "hh"), ("i", "iy"), ("j", "jh"), ("k", "k"), ("l", "l"), ("m", "m"), ("n", "n"),
         ("o", "ow"), ("p", "p"), ("q", "k"), ("r", "r"), ("s", "s"), ("t", "t"), ("u", "uw"), ("v", "v"),
         ("w", "w"), ("x", "k s"), ("y", "iy"), ("z", "z")]


def guess(word):
    """单词表里没有的词（人名、拉丁文等），按字母大致猜读音。"""
    word = re.sub(r"([^aeiou])\1", r"\1", re.sub(r"[^a-z]", "", word))
    out, tail = [], []
    if re.search(r"[^aeioulr]le$", word):    # -ble、-dle
        word, tail = word[:-2], ["ax", "l"]
    elif len(word) > 3 and (found := re.search(r"(?<![aeiou])([aeiou])([bcdfgklmnpstvz])e$", word)):         # 最后的 e 不发音，前面的元音念字母的音
        word, soft = word[:found.start()], {"c": "s", "g": "jh"}
        tail = [dict(a="ey", e="iy", i="ay", o="ow", u="uw")[found[1]], soft.get(found[2], found[2])]
    elif len(word) > 3 and re.search(r"[^aeiou]e$", word):
        word, tail = (word[:-2], ["s" if word[-2] == "c" else "jh"]) if word[-2] in "cg" else (word[:-1], [])
    if len(word) > 1 and (front := {"kn": "n", "wr": "r", "ps": "s", "gn": "n"}.get(word[:2])):
        word, out = word[2:], [front]
    elif len(word) > 1 and word[0] == "y" and word[1] in "aeiou":
        word, out = word[1:], ["y"]
    while word:
        for letters, sounds in RULES:
            if word.startswith(letters):
                out += sounds.split()
                word = word[len(letters):]
                break
        else:
            word = word[1:]
    return out + tail or ["aa"]
