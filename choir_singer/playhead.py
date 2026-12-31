"""播放光标走的路：每个时刻在谱子的哪里。窗口里的光标和导出的视频用的是同一份。"""
from bisect import bisect_right


def trace(pages, times, more=(), silent=()):
    """[(秒, 第几页, 第几行, x)]，按先后排好。times 是 {音: [什么时候响]}。more 是别的已经知道的 (秒, 第几页, 第几行, x)。silent 是整小节的休止：画在小节中间，其实从小节开头就开始了。"""
    first, waiting = {}, {}
    for i, page in enumerate(pages):
        for name, (x, _, r) in page.spots.items():
            found = first
            if name in silent:
                right = next((b for a, b in page.systems[r].measures if a <= x < b), None)
                if right is not None:        # 它在拍号和小节线的正中间
                    found, x = waiting, max(2 * x - right, 0) + .04 * (right - x)
            for at in times.get(name, ()):
                key = round(at, 3), i, r
                found[key] = min(x, found.get(key, x))
    for at, i, r, x in more:
        key = round(at, 3), i, r
        first[key] = min(x, first.get(key, x))
    path = []
    for (at, i, r), x in sorted((waiting | first).items()):
        if not path or path[-1][0] != at:
            path.append((at, i, r, x))
    return path


def place_at(path, starts, pages, end, seconds):
    """第 seconds 秒在哪里：(第几页, 第几行, x)。starts 是 path 里的时间，end 是整首多长。"""
    k = bisect_right(starts, seconds + 1e-3) - 1
    if k < 0:
        return path[0][1:] if path else None
    at, i, r, x = path[k]
    after = path[k + 1] if k + 1 < len(path) else None
    stop, until = (after[3], after[0]) if after and after[1:3] == (i, r) and after[3] > x else (
        pages[i].systems[r].right, after[0] if after else end)
    return i, r, x + (stop - x) * min(max((seconds - at) / max(until - at, .01), 0), 1)
