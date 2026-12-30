"""给一段旋律写上 ooh、ah、mm 这些没有意思的歌词，伴唱声部常用。"""
from .document import EditError, midi_of
from .form import Form
from .i18n import Text, t

WORDS = ("ooh", "ah", "oh", "mm", "la", "da", "doo", "呜", "啊")
ONCE, BARS, EACH = range(3)                  # 休止符以前连着唱一次、每小节唱一次、每个音唱一次


def fill(document, names, word, way=ONCE):
    """选中的音都写成 word，原来的第一段歌词去掉。返回写了的音。"""
    done, last = [], {}
    for name in document.in_order(names):
        p, m, voice, event = document.event(document.main(name))
        note = event.notes[0]
        if event.rest or note.get("id") in done or any(x.get("type") == "stop" for x in note.findall("tie")):
            if (p, voice) in last and not event.rest:
                last[p, voice] = m, event
            continue
        begin = way == EACH or (p, voice) not in last
        if not begin:
            bar, before = last[p, voice]
            follows = document.around(note.get("id"), -1)
            begin = follows is None or document.event(follows)[3].notes[0] is not before.notes[0] or way == BARS and bar != m or (
                midi_of(before.notes[0]) == midi_of(note))           # 一样高的音不重新起头，听起来就是一个音
        document.set_lyric(note.get("id"), "", verse=1)
        if begin:
            document.set_lyric(note.get("id"), word, False, False)
        elif done:
            first = document.sung_at(note.get("id"))
            if first in done and not document.extended(first):
                document.set_lyric(first, word, False, True)
        done.append(note.get("id"))
        last[p, voice] = m, event
    if not done:
        raise EditError(Text("选中的地方没有音"))
    return done


def ask(app):
    """问唱什么、怎么连。返回 (字, 怎么连)，不要了就是 None。"""
    form = Form(app, t("给选中的一段写上 ooh、ah、mm…"))
    form.menu(t("唱什么"), [t("mm（闭着嘴哼）") if x == "mm" else x for x in WORDS], 0, 170)
    form.menu(t("怎么唱"), [t("一口气连着唱"), t("每小节重新唱一次"), t("每个音唱一次")], 0, 200)
    found = form.ask(t("写上"))
    return (WORDS[found[0]], found[1]) if found else None
