"""下载大文件。网断了自己接着下；下到一半关掉软件，下次也从断的地方开始。"""
import http.client
import re
import time
import urllib.error
import urllib.request

from .i18n import Text
from .system import certificates, put

TRIES = 4                                    # 连着几次一点都没下到，就先停下来


class DownloadError(Exception):
    """下载没有完成，消息可以直接给用户看。"""


def fetch(url, file, progress=lambda got, total: None, cancelled=lambda: False, wait=time.sleep):
    """把 url 存到 file。没下完的部分留在旁边的 .part 里，再调用一次就接着下。"""
    part, failed = file.with_name(file.name + ".part"), 0
    while True:
        had = part.stat().st_size if part.exists() else 0
        try:
            if _more(url, part, had, progress, cancelled):
                put(part, file)
                return
        except urllib.error.HTTPError as e:
            if e.code == 416 and had:        # 留下的部分比整个文件还长，不能用
                part.unlink()
                continue
            if e.code < 500 and e.code not in (408, 429):
                raise DownloadError(Text("下载地址打不开了（{code}）。可能是软件太旧，请看看有没有新版本。", code=e.code)) from e
            reason = str(e)
        except InterruptedError:             # 用户点了停止
            raise
        except (OSError, http.client.HTTPException) as e:
            reason = str(getattr(e, "reason", e)) or type(e).__name__
        else:
            reason = "EOF"
        failed = 0 if part.exists() and part.stat().st_size > had else failed + 1
        if failed >= TRIES:
            raise DownloadError(Text("网络断了，或者连不上下载的网站。下好的部分已经留着，网好了再点“开始演唱”会接着下载。\n（{reason}）", reason=reason))
        for _ in range(min(2 ** failed, 15) * 5):
            if cancelled():
                raise InterruptedError
            wait(.2)


def _more(url, part, had, progress, cancelled):
    """从第 had 个字节接着下，返回有没有下完。"""
    request = urllib.request.Request(url, headers={"Range": f"bytes={had}-"} if had else {})
    with urllib.request.urlopen(request, timeout=30, context=certificates()) as source:
        place = re.match(r"bytes (\d+)-\d+/(\d+)", source.headers.get("Content-Range") or "")
        if source.status != 206 or not place or int(place[1]) != had:
            had = 0                          # 对方不会接着给，只能从头来
        total = int(place[2]) if had else int(source.headers.get("Content-Length") or 0)
        with open(part, "ab" if had else "wb") as target:
            while chunk := source.read(1 << 18):
                if cancelled():
                    raise InterruptedError
                try:
                    target.write(chunk)
                    target.flush()
                except OSError as e:
                    raise DownloadError(Text("存不下来，可能是硬盘满了。腾出一些空间，再点“开始演唱”会接着下载。\n（{reason}）", reason=e)) from e
                had += len(chunk)
                progress(had, total)
    return not total or had >= total
