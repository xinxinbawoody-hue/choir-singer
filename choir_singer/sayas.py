"""“改读音”的小窗口：看见现在怎么唱，写一个读音一样的词，或者按字母读。写好的和自己在歌词后面打等号一样。"""
import re
from dataclasses import replace

from . import hints
from .form import Form
from .i18n import t
from .score import HANZI


def letters(word):
    """按字母读该怎么写：LA 是 L.A.，单独的 A 是 ay。不是一两个字母的缩写就是空的。"""
    bare = re.sub("[^A-Za-z]", "", word)
    if HANZI.search(word) or not (0 < len(bare) <= 2 or bare.isupper() and len(bare) <= 5):
        return ""
    bare = bare.upper()
    return "ay" if bare == "A" else bare if len(bare) == 1 else ".".join(bare) + "."


def heard(line, name, word, latin):
    """这个音的歌词换成 word（可以带等号）以后唱成什么：音标或者拼音。"""
    return hints.of_line([replace(n, lyric=word) if n.ref == name and n.lyric else n for n in line.notes], latin).get(name, "")


def ask(app, line, name, written):
    """written 是现在的歌词，例如 read=red。返回新的写法，取消是 None。"""
    word, _, now = written.partition("=")
    form = Form(app, t("改读音"))
    form.note(t("汉字写拼音，例如 de") if HANZI.search(word) else t("写一个读音一样的词，例如 red。空着就是自动"))
    typed = form.entry(word, now, 170)
    field, spelled = form.first, letters(word)
    if spelled:
        app._button(field.master, t("按字母读"), lambda: (field.delete(0, "end"), field.insert(0, spelled), form.check()), width=90).pack(side="left", padx=(8, 0))
    shown = form.note(" ")
    whole = lambda sound: word + ("=" + sound if sound else "")

    def check():
        shown.configure(text=t("唱成：{sound}", sound=heard(line, name, whole(typed()), app.latin_way) or typed() or word))
        return ""
    form.checks.append(check)
    found = form.ask()
    return whole(found[0]) if found else None
