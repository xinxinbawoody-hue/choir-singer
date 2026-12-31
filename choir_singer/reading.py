"""汉字怎么读：多音字按歌词里的习惯来，繁体字和简体字读得一样。"""
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from pypinyin import lazy_pinyin, load_single_dict, pinyin, Style

# 单独出现时，歌词里通常的读音（pypinyin 按字典排第一的读音来，不一定常用）
load_single_dict({ord(char): sounds for char, sounds in (
    ("弹", "tán,dàn"), ("长", "cháng,zhǎng"), ("嚼", "jiáo,jué,jiào"), ("佛", "fó,fú"), ("匙", "chí,shi"), ("泊", "bó,pō"),
    ("勒", "lè,lēi"), ("似", "sì,shì"), ("祢", "nǐ,mí"), ("嗯", "en"), ("呣", "en"), ("唔", "wú"))})

# (括号里的字, 读音)：有几个括号时是其中最后对上的那个；写在后面的说了算
RULES = [(re.compile(where), sound) for where, sound in (
    (r"(?:(\S)\1|温柔|不停|永远|自由|安静|平静|宁静|幸福|快乐|孤单|孤独|寂寞|勇敢|尽情|拼命|用力|努力|忽然|突然|不断|不住|不觉|轻柔|"
     r"轻易|认真|默然|悄然|依然|仍然|一样|这样|那样|怎样|疯狂|热烈|深情|温暖|坚定|骄傲|大声|小声|无声|轻声|不经意|一次次|一步步|一遍遍|"
     r"一点点|一天天|一直)(地)(?![方球上下面图铁位平狱址点板])", "de"),
    (r"(落)下", "luo"),
    (r"(长)(?:[大高出满成起进胖胡]|了|不[大高出])", "zhang"),
    (r"(长)相", "chang"),
    (r"(长)成一[片条]", "chang"),
    (r"(?:[生成增滋助]|(?<![天情久路夜日])(?=长在))(长)", "zhang"),
    (r"[悠漫绵细太很多好最更么不路夜梦情日水天年影](长)(?![大高出满成])", "chang"),
    (r"(着)(?![急迷火凉魔慌落陆])", "zhe"),
    (r"[执沉附](着)", "zhuo"),
    (r"[不得睡](着)", "zhao"),
    (r"(着)[名作称]|[显名](着)", "zhu"),              # 繁体的“著”换成了“着”
    (r"(弹)[起奏琴唱指拨吉钢一着出]", "tan"),
    (r"[一二两三四五六七八九十几数](行)(?!人)", "hang"),
    (r"一行(行)", "hang"),
    (r"同(行)", "xing"),
    (r"(重)(?:[回见写山来逢复新现唱返聚温生叠演拾围]|头再)", "chong"),
    (r"[一二两三九几千万百](重)", "chong"),
    (r"(?<![事难机疑虑山])(重)(?=重[的地])|(?<![事难机疑虑山]重)(?<=重)(重)(?=[的地])", "zhong"),
    (r"(血)", "xue"),
    (r"(?<!咯)(咯)(?!咯)", "lo"),
    (r"(?<!磋)(琢)磨", "zuo"),
    (r"(还)(?:[给我债乡家]|你(?!是|会|要|在|有|没|不|能|想|好|爱|记))", "huan"),
    (r"(系)[着住在上紧]", "ji"),
    (r"(?<!大)(都)会(?!里|的)", "dou"),
    (r"(?:民|奏|(?<!喜怒)哀)(乐)|(?<![快欢享])(乐)[声曲章器队谱]", "yue"),
    (r"(盛)满", "cheng"),
    (r"(似)水", "si"),
    (r"(干)坤", "qian"),
    (r"(彷)[佛彿]", "fang"),
)]


@lru_cache(maxsize=1)
def _simple():
    old, new = (Path(__file__).parent / "data" / "traditional.txt").read_text("utf-8").split()
    return str.maketrans(old, new)


def read(text):
    """每个汉字的拼音（不带声调，ü 写成 v）。text 里的空格是一句的结尾，不会连成词。"""
    simple = text.translate(_simple())
    sounds = []
    for piece, simple in zip(text.split(), simple.split()):
        here = lazy_pinyin(simple, v_to_u=False)
        for rule, sound in RULES:
            for found in rule.finditer(simple):
                here[found.start(found.lastindex)] = sound
        for i, (old, new) in enumerate(zip(piece, simple)):
            if old != new:                   # 简体把几个字并成了一个（乾、干），读音要是原来那个字有的
                known = {x.replace("ü", "v") for x in pinyin(old, style=Style.NORMAL, heteronym=True)[0]}
                if here[i] not in known:
                    here[i] = lazy_pinyin(piece, v_to_u=False)[i]
        sounds += here
    return sounds


def toned(text):
    """每个汉字带声调的拼音。读音和 read 的一样，只是写上声调；对不上的（轻声）就不写。"""
    text = re.sub("[^\u3400-\u9fff\uf900-\ufaff ]", " ", text)
    simple, bare, found = text.translate(_simple()), read(text), []
    marked = [x for piece in simple.split() for x in lazy_pinyin(piece, style=Style.TONE)]
    letters = "".join(simple.split())
    for char, sound, plain in zip(letters, marked, bare):
        ways = [sound, *pinyin(char, style=Style.TONE, heteronym=True)[0]]
        found.append(next((way for way in ways if _bare(way) == plain), plain.replace("v", "ü")))
    return found


def tones(text):
    """每个汉字说话时是第几声，5 是轻声。text 里的空格是一句的结尾。两个三声连着，前一个变二声；“不”和“一”看后面的字变。"""
    marks = {"\u0304": 1, "\u0301": 2, "\u030c": 3, "\u0300": 4}
    found = [next((marks[c] for c in unicodedata.normalize("NFD", sound) if c in marks), 5) for sound in toned(text)]
    chars, last = [], []
    for piece in text.split():
        chars += piece
        last += [False] * (len(piece) - 1) + [True]
    for i in reversed(range(len(found) - 1)):
        if last[i]:
            continue
        if chars[i] == "不" and found[i + 1] == 4 or found[i] == 3 and found[i + 1] == 3:
            found[i] = 2
        elif chars[i] == "一" and found[i] == 1 and (last[i - 1] or not i or chars[i - 1] not in "第十二三四五六七八九"):
            found[i] = 2 if found[i + 1] == 4 else 4 if found[i + 1] in (1, 2, 3) else 1
    return found


def _bare(sound):
    """去掉声调。"""
    return "".join(c for c in unicodedata.normalize("NFD", sound.replace("ü", "v").translate(UMLAUT)) if not unicodedata.combining(c))


UMLAUT = str.maketrans("ǖǘǚǜ", "vvvv")
