"""下载：断了接着下，下好的部分不丢。用自己电脑上的一个小服务器试。"""
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer
from unittest import mock

from choir_singer import voices
from choir_singer.download import DownloadError, fetch

DATA = bytes(range(256)) * 8000


class Server(BaseHTTPRequestHandler):
    """plan 里每次请求取一条：发多少字节就断开；数字换成 404 这样的就是出错；没有了就全部发完。"""
    plan, asked, ranges, data = [], [], True, DATA

    def do_GET(self):
        now, wanted = type(self), self.headers.get("Range")
        now.asked.append(wanted)
        step = now.plan.pop(0) if now.plan else None
        if isinstance(step, str):
            self.send_error(int(step))
            return
        start = int(wanted[6:-1]) if wanted and now.ranges else 0
        if start >= len(now.data):
            self.send_error(416)
            return
        self.send_response(206 if wanted and now.ranges else 200)
        if wanted and now.ranges:
            self.send_header("Content-Range", f"bytes {start}-{len(now.data) - 1}/{len(now.data)}")
        self.send_header("Content-Length", str(len(now.data) - start))
        self.end_headers()
        self.wfile.write(now.data[start:] if step is None else now.data[start:start + step])

    def log_message(self, *words):
        pass


class DownloadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "voice.zip"
        Server.plan, Server.asked, Server.ranges, Server.data = [], [], True, DATA
        server = TCPServer(("127.0.0.1", 0), Server)          # HTTPServer 会去查电脑的名字，苹果电脑就弹窗问“能不能找网络上的设备”
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_address[1]}/"

    def fetch(self, **more):
        fetch(self.url, self.file, wait=lambda seconds: None, **more)
        self.assertEqual(self.file.read_bytes(), Server.data)

    def test_goes_on_where_it_stopped(self):
        Server.plan = [500000, "503", 700000]
        self.fetch()
        self.assertEqual(Server.asked, [None, "bytes=500000-", "bytes=500000-", "bytes=1200000-"])

    def test_server_that_cannot_go_on(self):
        Server.plan, Server.ranges = [500000], False
        self.fetch()

    def test_keeps_what_it_has(self):
        """网一直不好就停下来说明白；下次接着下。"""
        Server.plan = [500000] + ["503"] * 9
        with self.assertRaises(DownloadError):
            self.fetch()
        Server.plan, Server.asked = [], []
        self.fetch()
        self.assertEqual(Server.asked, ["bytes=500000-"])

    def test_stopping(self):
        got = []
        with self.assertRaises(InterruptedError):
            self.fetch(progress=lambda now, total: got.append(now), cancelled=lambda: len(got) > 2)
        self.fetch()
        self.assertNotEqual(Server.asked[-1], None)

    def test_gone(self):
        Server.plan = ["404"]
        with self.assertRaises(DownloadError):
            self.fetch()
        self.assertEqual(len(Server.asked), 1)

    def test_left_over_is_too_long(self):
        self.file.with_name("voice.zip.part").write_bytes(DATA + b"x")
        self.fetch()

    def test_installing(self):
        """两个文件：第二个断了，第一个不用再下。坏的压缩包会删掉。"""
        with zipfile.ZipFile(self.file, "w") as z:
            z.writestr("a.txt", "a" * 1000)
        Server.data = self.file.read_bytes()
        info = voices.VoiceInfo("x", "x", 1, {"bank": self.url, "vocoder": self.url}, "", "")
        with mock.patch.dict(voices.VOICES, x=info), mock.patch.object(voices, "voices_folder", lambda: self.file.parent / "voices"):
            Server.plan = [None, "404"]
            with self.assertRaises(DownloadError):
                voices.install("x")
            self.assertFalse(voices.is_installed("x"))
            whole, Server.data, Server.asked = Server.data, b"not a zip", []
            with self.assertRaises(DownloadError):
                voices.install("x")
            Server.data, shares = whole, []
            voices.install("x", shares.append)
            self.assertEqual((len(Server.asked), shares[-1], voices.is_installed("x")), (2, 1.0, True))
            self.assertEqual({p.name for p in (self.file.parent / "voices/x").rglob("*.txt")}, {"a.txt"})


if __name__ == "__main__":
    unittest.main()
