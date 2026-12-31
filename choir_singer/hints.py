"""歌词下面的发音提示：汉字写带声调的拼音，英文和拉丁文写国际音标。软件怎么唱，就怎么写。只画在谱子上，不改谱子。"""
import xml.etree.ElementTree as ET

from .lyrics import _given, _letters, to_sounds
from .reading import toned
from .score import HANZI

SIGN = "\u2060"                              # 看不见的字，放在提示的最前面：排版以后靠它认出来，好画得小一些
IPA = dict(zip("aa ae ah ax ao aw ay b ch d dh dx eh er ey f g hh ih iy jh k l m n ng ow oy p r s sh t th uh uw v w y z zh cl q".split(),
               "ɑ æ ʌ ə ɔ aʊ aɪ b tʃ d ð ɾ ɛ ɝ eɪ f ɡ h ɪ i dʒ k l m n ŋ oʊ ɔɪ p r s ʃ t θ ʊ u v w j z ʒ   ".split(" ")))
IPA |= {"~ü": "y", "~ö": "ø", "~e": "e", "~o": "o", "~ch": "x", "~ich": "ç", "~r": "r"}


class _Plain:
    """不用声库也能查读音：音素就用词典里的名字，汉字的“音素”就是整个拼音。"""
    vowels = set("aa ae ah ax ao aw ay eh er ey ih iy ow oy uh uw ~ü ~ö ~e ~o".split())
    glides, english = (), {}

    class chinese:
        @staticmethod
        def get(key):
            return ["zh:" + key]
    english_symbol = staticmethod(lambda phoneme: phoneme)


# 能放在一个音节开头的两三个辅音
ONSETS = set("""p l,p r,p y,b l,b r,b y,t r,t w,d r,d w,k l,k r,k w,k y,g l,g r,g w,f l,f r,f y,v y,th r,sh r,s p,s t,s k,s l,s m,s n,s w,s f,m y,hh y,n y,
    s p l,s p r,s p y,s t r,s k r,s k w,s k y,t s,d z""".replace("\n    ", "").split(","))


def _settled(notes, sounds):
    """一个词里两个元音中间的辅音，照着写的断开的地方分给前后两个音：moon-light 是 mun laɪt。唱的时候它们都算在后一个音上。"""
    made, last = [None] * len(notes), None
    for i, (n, sound) in enumerate(zip(notes, sounds)):
        if not sound:
            continue
        before = list(sound.before)
        if last is not None and n.joined and not HANZI.search(n.lyric or ""):
            most = next((k for k in range(min(len(before), 3), -1, -1) if k < 2 and before[-1:] != ["ng"] or " ".join(before[len(before) - k:]) in ONSETS), 0)
            if most and most == len(before) and _letters(notes[last].lyric)[-1:] not in tuple("aeiouy'"):
                most -= 1
            made[last] += before[:len(before) - most]
            before = before[len(before) - most:]
        made[i], last = before + sound.body, i
    return made


def of_line(notes, latin):
    """{音的编号: 提示}。没有歌词的、本来就写着拼音的不用提示。"""
    sounds, found = to_sounds(notes, _Plain, latin)[0], {}
    plain, given = _given(notes)
    made = _settled(plain, sounds)
    tones = iter(toned("".join(" " + n.lyric if n.lyric and (not i or n.start - notes[i - 1].end > .4) else n.lyric or "" for i, n in enumerate(plain))))
    for i, (n, sound) in enumerate(zip(plain, sounds)):
        words = HANZI.findall(n.lyric or "")
        marks = [next(tones, "") for _ in words]
        if not sound or not n.ref or n.ref in found:
            continue
        if words:
            found[n.ref] = given[i] if i in given and _letters(marks[0]) != given[i] else " ".join(marks)
        elif latin != "pinyin":
            found[n.ref] = "".join(IPA.get(p, p.replace("zh:", " ")) for p in made[i]).strip()
    return found


known = {}                                   # 查过的：改一个音的高低，读音不变，不用再查


def of_score(score, latin):
    found = {}
    for line in score.lines:
        if not line.piano:
            key = latin, tuple((n.ref, n.lyric, n.joined, n.start) for n in line.notes)
            if key not in known:
                if len(known) > 60:
                    known.clear()
                known[key] = of_line(line.notes, latin)
            found = known[key] | found
    return found


def only_hint(words):
    """画出来的这几个字是不是发音提示。猜的歌词不算：它写在歌词的位置上，点得到，也能改。"""
    words = "".join(words.itertext()).strip()
    return words.startswith(SIGN) and not words.startswith(SIGN * 2)


def put_guesses(root, found):
    """猜的歌词写在第一行歌词的位置上：前面两个看不见的字，画的时候就小一点、斜一点，看得出不是谱上写的。"""
    chord = None                             # 和弦里的歌词写在第一个音上
    for note in root.iterfind("part/measure/note") if found else ():
        if note.find("chord") is None:
            chord = note
        word = found.get(note.get("id"))
        if word and chord.find("lyric") is None:
            new = ET.SubElement(chord, "lyric", number="1")
            ET.SubElement(new, "syllabic").text = "single"
            ET.SubElement(new, "text").text = SIGN * 2 + word.partition("=")[0]


def put(root, found, alone=False):
    """在要排版的谱子里，把提示加成最后一段歌词的下面一行。alone 是没有歌词的音也写，和弦里的几个音都写。"""
    if not found:
        return
    for part in root.findall("part"):
        number = lambda lyric: int(lyric.get("number")) if (lyric.get("number") or "").isdigit() else 1
        deep = {}
        for note in part.iter("note"):
            for lyric in note.findall("lyric"):
                key = note.findtext("staff"), note.findtext("voice")
                deep[key] = max(deep.get(key, 0), number(lyric))
        for measure in part.findall("measure"):
            notes = measure.findall("note")
            for i, note in enumerate(notes):
                lyrics = note.findall("lyric")
                if note.find("chord") is not None or not alone and not any(lyric.findtext("text") for lyric in lyrics):
                    continue
                ids = [note.get("id")]       # 和弦里的歌词写在第一个音上，唱它的可能是别的音
                for other in notes[i + 1:]:
                    if other.find("chord") is None:
                        break
                    ids.append(other.get("id"))
                said = [found[x] for x in ids if x in found]
                hint = said and ("/".join(dict.fromkeys(reversed(said))) if alone else said[0])
                if hint:
                    new = note.makeelement("lyric", {"number": str(deep.get((note.findtext("staff"), note.findtext("voice")), 0) + 1)})
                    for tag, text in ("syllabic", "single"), ("text", SIGN + hint):
                        child = note.makeelement(tag, {})
                        child.text = text
                        new.append(child)
                    note.insert(list(note).index(lyrics[-1]) + 1 if lyrics else len(note), new)
