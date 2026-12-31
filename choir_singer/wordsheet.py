"""把歌词从谱子里抄出来，变成一行一行的文字：发给大家背，或者贴进投影。"""
import re
from fractions import Fraction

from .document import voice_of
from .marks import rehearsals
from .score import SINGLE


def _joined(pieces):
    """一个个音节拼回句子：汉字挨着写，英文单词中间空一格。"""
    text, inside, last = "", False, ""
    for words, joined in pieces:
        close = inside or text and (SINGLE.match(words) and re.search(r"[\u3041-\u30ff\u3400-\u9fff，。、！？；：”）]$", text))
        again = inside and last and words.lower().startswith(last.lower())            # ri-ri-rise、la-la-la 留着减号
        text, inside, last = text + ("-" if again else "" if close or not text else " ") + words, joined, words
    return re.sub(r"\s+", " ", text).strip()


def _passages(document, p, voice, verse, marks):
    """一个声部的一段歌词：[(排练记号或者空的, 一行)]。歇一拍，或者一行已经不短了又正好歇一下，就换一行。"""
    lines, pieces, bars, quiet = [], [], [], Fraction(0)

    def close():
        if pieces:                           # 弱起的句子算后面那一段的
            begin = bars[0] + (bars[-1] > bars[0])
            lines.append((next((text for (bar, _), text in reversed(marks.items()) if bar <= begin), ""), _joined(pieces)))
            pieces.clear(), bars.clear()

    for m, measure in enumerate(document.parts[p].findall("measure")):
        unit = document.divisions(p, m)
        for event in document.events(measure, voice):
            if event.rest:
                quiet += Fraction(event.length, unit)
                continue
            words, joined = document.lyric(event.notes[0].get("id"), verse)
            words = words.partition("=")[0].rstrip("_").strip()
            if words:
                if pieces and not pieces[-1][1]:
                    ended = re.search(r"[.,;:!?，。、；：！？—…”\"]$", pieces[-1][0])
                    full = re.search(r"[.!?。！？]$", pieces[-1][0])
                    turned = bool(SINGLE.match(words)) != bool(SINGLE.search(pieces[-1][0]))             # 中文唱完接英文
                    if quiet >= 1 or turned and len(pieces) > 5 or quiet and (ended or len(pieces) > 7) or full and len(pieces) > 3 or ended and len(pieces) > 15:
                        close()
                pieces.append((words, joined)), bars.append(m)
            quiet = Fraction(0)
    close()
    return lines


def text(document):
    """整份谱子的歌词。几个声部唱的一样就写在一起。"""
    marks, sheets = rehearsals(document), {}
    for p in range(len(document.parts)):
        voices = sorted({voice_of(n) for n in document.parts[p].iter("note") if n.find("lyric") is not None})
        for voice in voices:
            for verse in range(1, 10):
                lines = _passages(document, p, voice, verse, marks)
                if lines:
                    sheets.setdefault((verse, tuple(lines)), []).append(document.title(p))
    made, many = [], len({verse for verse, _ in sheets}) > 1
    for (verse, lines), names in sheets.items():
        block, last = [", ".join(dict.fromkeys(names)) + (f"  {verse}." if many else "")], ""
        for mark, line in lines:
            if mark != last:
                block += ["", f"[{mark}]"]
                last = mark
            block.append(line)
        made.append("\n".join(block))
    return "\n\n\n".join(made)
