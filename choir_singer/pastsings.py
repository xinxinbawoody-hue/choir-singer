"""以前跟唱的成绩：唱完自动存下来，关了窗口、关了软件都还在。只存每个音唱得怎么样，不存声音。

音用“第几小节、第几拍、多高、第几遍”来认，所以谱子重新打开、改过别的地方以后还对得上；改掉了的音就不画。
"""
import json
from datetime import datetime

from .pitch import Result, lean, total
from .system import app_folder, put

KEEP = 150                                   # 一共最多留几次，太早的不要了


def _path():
    return app_folder() / "sung.json"


def _all():
    try:
        return [x for x in json.loads(_path().read_text("utf-8")) if isinstance(x, dict) and {"at", "score", "part", "total", "lean", "notes"} <= x.keys()]
    except (OSError, ValueError, TypeError):
        return []


def _store(found):
    path = _path()
    half = path.with_suffix(".part")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        half.write_text(json.dumps(found, ensure_ascii=False, separators=(",", ":")), "utf-8")         # 写完再改名，中途断电也不会坏掉以前的
        put(half, path)
    except OSError:
        pass                                 # 存不了不影响唱


def _places(document, notes):
    """{音的 id: [第几小节, 第几拍, 多高, 第几遍]}"""
    found, times = {}, {}
    for note in sorted(notes, key=lambda n: n.start):
        if note.ref not in document.place:
            continue
        p, m, _, event = document.event(note.ref)
        spot = m, round(event.start / document.divisions(p, m), 3), note.midi
        turn = times[spot, note.lyric] = times.get((spot, note.lyric), -1) + 1
        found[id(note)] = [*spot, turn]
    return found


def save(document, name, line, results):
    """唱完了，存下来。name 是哪一份谱子。没唱几个音的不存。返回存了没有。"""
    if sum(r.kind != "missed" for r in results) < 3:
        return False
    places = _places(document, line.notes)
    notes = [[*places[id(r.note)], r.kind, round(r.off, 2), round(r.points, 3)] for r in results if id(r.note) in places]
    _store([dict(at=datetime.now().isoformat(timespec="seconds"), score=name, part=line.name, total=total(results), lean=lean(results), notes=notes)] + _all()[:KEEP - 1])
    return True


def of(name):
    """这份谱子以前的成绩，最近的在前。"""
    return [x for x in _all() if x["score"] == name]


def forget(name):
    """这份谱子以前的成绩都不要了。"""
    _store([x for x in _all() if x["score"] != name])


def drop(past):
    """只删掉这一次。"""
    _store([x for x in _all() if x != past])


def bring_back(past):
    """删错了，放回去。"""
    _store(sorted([past] + [x for x in _all() if x != past], key=lambda x: x["at"], reverse=True))


def again(document, line, past):
    """把存下来的一次对到现在的谱子上：[Result]。对不上的音不要。"""
    places, notes = _places(document, line.notes), {id(n): n for n in line.notes}
    here = {tuple(spot): notes[k] for k, spot in places.items()}
    return [Result(here[tuple(spot)], kind, off, 1, points) for *spot, kind, off, points in past["notes"] if tuple(spot) in here]


def when(past, now=None):
    """哪天几点：(年, 月, 日, "20:15")。"""
    at = datetime.fromisoformat(past["at"])
    return at.year, at.month, at.day, f"{at:%H:%M}"
