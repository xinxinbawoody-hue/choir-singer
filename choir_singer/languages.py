"""德文和意大利文歌词怎么读。规则都很整齐，照字母就能读对绝大多数的词；例外写在表里。

前面带 ~ 的是英文里没有的音，每个声库用它自己有的（见 SOUNDS）。
"""
import re
import unicodedata

# 每个声库里叫什么，用第一个有的
SOUNDS = {"~ü": ("yu", "zh/v"), "~ö": ("oe", "de/oe", "en/er"), "~e": ("ee", "de/e", "ja/e"), "~o": ("oo", "de/o", "ja/o"),
          "~ch": ("hx", "zh/h"), "~ich": ("xy", "zh/x"), "~r": ("dx", "it/r", "en/dx")}
VOWELS = {"~ü", "~ö", "~e", "~o"}
KNOWN = {word: sounds.split() for word, sounds in {
    "und": "uh n t", "unds": "uh n t s", "ist": "ih s t", "bist": "b ih s t", "der": "d ~e ~r", "den": "d ~e n", "dem": "d ~e m", "des": "d eh s", "die": "d iy", "sie": "z iy", "nie": "n iy", "wie": "v iy",
    "das": "d aa s", "was": "v aa s", "es": "eh s", "er": "~e ~r", "wer": "v ~e ~r", "wem": "v ~e m", "wen": "v ~e n", "her": "hh ~e ~r", "mehr": "m ~e ~r", "sehr": "z ~e ~r", "schwer": "sh v ~e ~r",
    "mir": "m iy ~r", "dir": "d iy ~r", "wir": "v iy ~r", "ihr": "iy ~r", "nur": "n uw ~r", "zur": "t s uw ~r", "tag": "t aa k", "tod": "t ~o t", "rot": "~r ~o t", "gut": "g uw t", "schon": "sh ~o n",
    "von": "f ao n", "vom": "f ao m", "vor": "f ~o ~r", "vergiss": "f eh ~r g ih s", "viel": "f iy l", "vielleicht": "f iy l ay ~ich t", "weg": "v eh k", "gott": "g ao t", "ab": "aa p", "ob": "ao p", "grab": "g ~r aa p",
    "hier": "hh iy ~r", "maria": "m aa ~r iy aa", "marie": "m aa ~r iy", "christ": "k ~r ih s t", "christus": "k ~r ih s t uh s", "jesus": "y ~e z uh s", "jesu": "y ~e z uw", "amen": "aa m ax n",
    "halleluja": "hh aa l eh l uw y aa", "hosianna": "hh ao z iy aa n aa", "gloria": "g l ~o ~r iy aa", "engel": "eh ng ax l", "engelein": "eh ng ax l ay n", "bethlehem": "b ~e t l ax hh eh m", "bäche": "b eh ~ich ax",
    "jerusalem": "y ~e ~r uw z aa l eh m", "israel": "ih s ~r aa eh l", "melodie": "m eh l ao d iy", "melodien": "m eh l ao d iy ax n", "familie": "f aa m iy l y ax", "lilie": "l iy l y ax", "lilien": "l iy l y ax n",
    "sprach": "sh p ~r aa ~ch", "nach": "n aa ~ch", "hoch": "hh ~o ~ch", "buch": "b uw ~ch", "mond": "m ~o n t", "wohl": "v ~o l", "heil": "hh ay l", "erde": "~e ~r d ax", "erden": "~e ~r d ax n", "herd": "hh ~e ~r t",
    "wert": "v ~e ~r t", "schwert": "sh v ~e ~r t", "pferd": "p f ~e ~r t", "erst": "~e ~r s t", "lebendig": "l ~e b eh n d ih ~ich", "warum": "v aa ~r uh m", "darum": "d aa ~r uh m", "herum": "hh eh ~r uh m", "wiederum": "v iy d ax ~r uh m",
    "hinab": "hh ih n aa p", "herab": "hh eh ~r aa p", "hinauf": "hh ih n aw f", "herauf": "hh eh ~r aw f", "daheim": "d aa hh ay m", "woher": "v ~o hh ~e ~r", "wohin": "v ~o hh ih n", "dahin": "d aa hh ih n", "ohne": "~o n ax",
    "werden": "v ~e ~r d ax n", "ewig": "~e v ih ~ich", "mondnacht": "m ~o n t n aa ~ch t", "gibt": "g iy p t", "gebt": "g ~e p t", "lebt": "l ~e p t", "lob": "l ~o p", "lobt": "l ~o p t", "liebt": "l iy p t", "habt": "hh aa p t", "sagt": "z aa k t", "tön": "t ~ö n", "schön": "sh ~ö n", "grün": "g ~r ~ü n", "für": "f ~ü ~r", "tür": "t ~ü ~r", "all": "aa l",
}.items()}
PREFIXES = "ge be ver er ent hoch wohl all heraus herein hinein hervor zer emp an auf aus ein ab zu un um über unter vor hin her durch miss frühlings himmels morgen abend wald nacht".split()
ENDS = "e en er el em es et est end ens ern eln ers els ert elt erst ende enden ene enen ener enes ete eten eter etes ere eren erer eres este esten ester estes erne ernen erte erten elte elten".split()
VOWEL = "aeiouyäöü"


def _one(word, k):
    """第 k 个字母的元音是不是长音：后面只有一个辅音再接元音，或者后面是 h、是词尾。"""
    rest = word[k + 1:]
    if not rest or rest[0] == "h" and not rest.startswith("hh"):
        return True
    m = re.match(rf"(sch|ch|ck|ph|th|ß|[^{VOWEL}])([{VOWEL}]|$)", rest)
    return bool(m) and m[1] not in ("sch", "ch", "ck", "x") and bool(m[2])


def german(word):
    """一个德文词怎么读。"""
    word = re.sub("[^a-zäöüß]", "", unicodedata.normalize("NFC", word.lower()))
    word = re.sub("ae(?!u|l$)", "ä", word)   # 老写法：Aengste
    if word in KNOWN:
        return list(KNOWN[word])
    cut = next((len(p) for p in sorted(PREFIXES, key=len, reverse=True) if word.startswith(p) and re.search(f"[{VOWEL}]", word[len(p):])
                and (len(p) > 2 or not re.match(f"[{VOWEL}]", word[len(p)])) and len(word) - len(p) > 2 and re.match(rf"([{VOWEL}]|[^{VOWEL}]+[{VOWEL}])", word[len(p):])
                and not (p in ("ge", "be", "er", "un", "an", "um", "ab", "zu", "her", "hin", "aus") and re.match("(n[gkdt]|(ben|gen|ten|hen|te|be|de|den|der|n|r|t|d|h|he|ht|hst|hend|hest|ser|sen|ter|tern)$)", word[len(p):]))), 0)
    sounds, i = [], 0
    first = next((m.start() for m in re.finditer(rf"[{VOWEL}]+", word[cut:])), 0) + cut
    while i < len(word):
        rest, start = word[i:], i in (0, cut)
        before = word[i - 1] if i else ""
        after = lambda n: word[i + n:i + n + 1]
        size, sound = 1, ""
        if m := re.match("(ei|ai|ey|ay)", rest):
            size, sound = 2, "ay"
        elif m := re.match("(eu|äu)", rest):
            size, sound = 2, "oy"
        elif rest.startswith("au"):
            size, sound = 2, "aw"
        elif rest.startswith("ie"):
            size, sound = 2, "iy"
        elif m := re.match("aa|ee|oo", rest):
            size, sound = 2, {"a": "aa", "e": "~e", "o": "~o"}[rest[0]]
        elif rest[0] == "e":
            weak = i == 1 and cut == 2 and word[:2] in ("ge", "be") or cut and i == cut + 1 and re.match(f"[gb]e[^{VOWEL}]+[{VOWEL}]", word[cut:]) and rest not in ENDS and not re.match("ge[bghn]|be[bt]e", word[cut:]) or i > first and (rest in ENDS or re.match("e(lein|risch|rung|rin|lig|rig|gen|(?!ll|rr|r$|l$)[lr][^aeiouyäöü])", rest))
            sound = "ax" if weak else "~e" if _one(word, i) and i >= cut else "eh"
        elif rest[0] in VOWEL:
            long = _one(word, i)
            sound = {"a": "aa aa", "i": "iy ih", "o": "~o ao", "u": "uw uh", "ä": "eh eh", "ö": "~ö ~ö", "ü": "~ü ~ü", "y": "~ü ~ü"}[rest[0]].split()[not long]
            if rest == "ig" or re.match("ig(s?t|keit|lich)", rest):
                size, sound = 2, "ih ~ich"
        elif rest.startswith("sch"):
            size, sound = 3, "sh"
        elif start and re.match("s[tp]", rest):
            sound = "sh"
        elif rest.startswith("chs") and not re.match("chst", rest):
            size, sound = 3, "k s"
        elif rest.startswith("ch"):
            size, sound = 2, "k" if i == 0 and after(2) in tuple("aoulr") else "~ch" if before in tuple("aou") else "~ich"
        elif re.match("t(?=heit|haft|haus|hal[lt])", rest):
            sound = "t"
        elif m := re.match("(tz|zz|z|ts(?!ch))|(tsch)|(ck|kk)|(ph|ff)|(th|dt|tt)|(ss|ß)|(qu)|(nk)|(ng)(?![aouäöü])", rest) if not (rest.startswith("n") and i + 1 == cut) else None:
            size = len(m[0]) - (m[0] == "nk") * 0
            sound = ("t s", "ch", "k", "f", "t", "s", "k v", "ng k", "ng")[m.lastindex - 1]
        elif rest[0] == "h":
            sound = "hh" if i == 0 or i == cut or before not in VOWEL or re.match("h(eit|aft|ei|au|a|o[^l]|u)", rest) else ""
        elif m := re.match(r"(bb|dd|gg|ll|mm|nn|pp|rr)", rest):
            size, sound = 2, {"b": "b", "d": "d", "g": "g", "l": "l", "m": "m", "n": "n", "p": "p", "r": "~r"}[rest[0]]
        elif re.match("[bdg](s?t?$|s[tk]?[^aeiouäöü]|t|lich|nis|heit|keit|sam|lein|chen)", rest) and not re.match("[bdg]lich", rest):
            sound = {"b": "p", "d": "t", "g": "k"}[rest[0]]
        elif re.match("[bdg]lich", rest):
            sound = {"b": "p", "d": "t", "g": "k"}[rest[0]]
        elif rest[0] == "s":
            sound = "z" if after(1) and after(1) in VOWEL and (start or before in VOWEL or before in "lmnr") else "s"
        elif rest[0] == "c":
            sound = "t s" if after(1) and after(1) in "eiäy" else "k"
        else:
            sound = {"r": "~r", "w": "v", "v": "f", "j": "y", "x": "k s", "q": "k"}.get(rest[0], rest[0])
        sounds += sound.split()
        i += size
    return sounds or ["aa"]


ITALIAN = [(re.compile(rule), sounds.split()) for rule, sounds in (
    ("sci(?=[aou])", "sh"), ("sc(?=[ei])", "sh"), ("sch(?=[ei])", "s k"), ("cci(?=[aou])", "t ch"), ("cc(?=[ei])", "t ch"), ("ci(?=[aou])", "ch"), ("c(?=[ei])", "ch"), ("cch|ch|cqu(?!.)", "k"),
    ("ggi(?=[aou])", "d jh"), ("gg(?=[ei])", "d jh"), ("gi(?=[aou])", "jh"), ("g(?=[ei])", "jh"), ("ggh|gh", "g"), ("gli(?=[aeou])", "l y"), ("gli", "l y iy"), ("gn", "n y"), ("c?qu", "k w"), ("c+|k+|q", "k"),
    ("(?<=[gc])u(?=[aeio])", "w"), ("u(?=o)", "w"), ("(?<![aeiou])i(?=[aeou](?!$))|^i(?=[aeou])|j", "y"),
    ("à|a", "aa"), ("è|é|e", "eh"), ("ì|í|i|y", "iy"), ("ò|ó|o", "ao"), ("ù|ú|u", "uw"), ("(?<=[aeiou])s(?=[aeiou])|s(?=[bdglmnrv])", "z"), ("zz|z", "t s"), ("h", ""), ("x", "k s"), ("w", "v"), ("r+", "~r"),
    *((f"{x}+", x) for x in "bdfglmnpstv"))]


def italian(word):
    """一个意大利文词怎么读。"""
    word, sounds, i = re.sub("[^a-zàèéìíòóùú]", "", unicodedata.normalize("NFC", word.lower())), [], 0
    while i < len(word):
        rule, found = next((r, s) for r, s in ITALIAN if r.match(word, i))
        sounds += found
        i = rule.match(word, i).end()
    return sounds or ["aa"]


KANA = re.compile("[\u3041-\u3096\u30a1-\u30fa\u30fc]")
ROWS = dict(zip("かがさざただなはばぱまら", "k g s z t d n h b p m r".split()))            # 每一行的辅音；一行五个，按 a i u e o
KANAS = {chr(ord(first) + (2 if first in "かがさざただ" else 1 if first in "なまら" else 3) * k + (first in "ただ" and k > 1)): [sound, vowel]
         for first, sound in ROWS.items() for k, vowel in enumerate("aiueo")}
KANAS |= {char: sounds.split() for char, sounds in zip("あいうえおやゆよわゐゑをんゔしじちぢつづふっ", "a|i|u|e|o|y a|y u|y o|w a|i|e|o|N|b u|sh i|j i|ch i|j i|ts u|z u|f u|cl".split("|"))}
SMALL = dict(zip("ぁぃぅぇぉゃゅょゎ", "a i u e o ya yu yo a".split()))
NEAR = {"a": ["aa"], "i": ["iy"], "u": ["uw"], "e": ["~e"], "o": ["~o"], "N": ["n"], "cl": [], "h": ["hh"], "r": ["~r"], "j": ["jh"], "ts": ["t", "s"]}


def japanese(text, bank):
    """假名怎么读。有日文音素的声库用日文的，没有的用最接近的。"""
    sounds = []
    for char in text:
        char = chr(ord(char) - 0x60) if "ァ" <= char <= "ヶ" else char
        if char in SMALL and sounds:         # きゃ、ふぁ：换掉前面的元音
            small = SMALL[char]
            sounds.pop()
            if small[0] == "y" and sounds and sounds[-1] not in ("sh", "ch", "j"):
                sounds[-1] += "y"
            sounds.append(small[-1])
        else:
            sounds += KANAS.get(char) or ([SMALL[char][-1]] if char in SMALL else [])
    have = getattr(bank, "tokens", {}).get("dur", ())
    made = []
    for p in sounds:
        plain = p[:-1] if len(p) == 2 and p[1] == "y" else p
        made += ["ja/" + p] if "ja/" + p in have else fitted(NEAR.get(plain, [plain]) + (["y"] if plain != p else []), bank)
    return made


def fitted(sounds, bank):
    """换成这个声库里有的音。英文的 o 张得太大，像 a，这里都用圆的 o。"""
    if not hasattr(bank, "tokens"):          # 只是查读音
        return sounds
    have, sounds = bank.tokens["dur"], ["~o" if p == "ao" else p for p in sounds]
    return [next((x for x in SOUNDS[p] if x in have), SOUNDS[p][-1]) if p in SOUNDS else p for p in sounds]


GERMAN = set("der die das und ich nicht ist ein eine zu mit dem den des von auf wie es mir dir du wir sie er im am zum zur durch dein mein sein uns nur auch noch nach".split())
ROMANCE = set("il di che è non per un una mi ti si sono con del della nel al alla dal più ma ed io tu mio mia tuo tua amor amore cor core o e la le lo gli i se quando".split())
ENGLISH = set("the and of to in is it you that my your we are with for his her me be not".split())


def guess(words, known):
    """歌词像哪种语言：看有没有 und、nicht，di、che 这些小词。words 是各个词，known 是英文词典。没有把握就是 None。"""
    if len(words) < 6:
        return None
    strange = sum(word not in known for word in words) / len(words)
    counts = {name: len(words & small) for name, small in (("german", GERMAN), ("italian", ROMANCE), ("english", ENGLISH))}
    best = max(counts, key=counts.get)
    if best == "english" or counts[best] < 3 or counts[best] < 2 * counts["english"] or strange < .2:
        return None
    return best
