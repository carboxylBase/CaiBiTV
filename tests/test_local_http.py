import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from caibitv import local_http


class _App:
    def __init__(self, folder):
        self.folder = folder
        self.uploads = []

    def get(self, route, params):
        if route == "image":
            return b"png"
        if route in {"video", "audio", "other"}:
            return self.folder / {"video": "movie.mp4", "audio": "sound.mp3", "other": "private.txt"}[route]
        if route == "fail":
            raise RuntimeError("secret")
        return {"route": route, "params": params}

    def post(self, route, payload):
        if route == "reject":
            raise ValueError("参数错误")
        return {"route": route, "payload": payload}

    def upload(self, kind, name, path, digest, params):
        self.uploads.append((kind, name, path, digest, params, path.read_bytes()))
        if kind == "photo":
            raise ValueError("无法识别")
        if kind == "music":
            path.replace(self.folder / "saved.mp3")
        return {"saved": name}


class TestLocalHTTP(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.work = self.root / "work"
        patcher = patch.multiple(local_http, WEB=self.root, WORK=self.work)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = _App(self.root)
        self.server = local_http.make_server(self.app, port=0)
        self.host, self.port = self.server.server_address
        self.write_headers = {"X-CaiBiTV": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        self.thread = threading.Thread(target=self.server.serve_forever, args=(.01,), daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, url, data=None, headers=None):
        client = HTTPConnection(self.host, self.port, timeout=3)
        try:
            method = "GET" if data is None else "POST"
            client.request(method, url, body=data, headers=headers or {})
            response = client.getresponse()
            body = response.read()
            if response.headers.get_content_type() == "application/json":
                body = json.loads(body)
            return response.status, body, response.headers
        finally:
            client.close()

    def test_static_and_health(self):
        self.assertEqual(self.host, "127.0.0.1")
        self.assertEqual(self.request("/api/health")[:2], (200, {"app": "CaiBiTV"}))
        for filename in ("index.html", "style.css", "app.js", "private.txt"):
            (self.root / filename).write_bytes(filename.encode())
        for url, expected in (("/", b"index.html"), ("/style.css?v=1", b"style.css"), ("/app.js", b"app.js")):
            status, body, headers = self.request(url)
            self.assertEqual((status, body), (200, expected))
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        for url in ("/private.txt", "/../private.txt", "/api/other", "/api/../private.txt"):
            self.assertEqual(self.request(url)[0], 404)

    def test_local_only(self):
        self.assertEqual(self.request("/api/health", headers={"Host": "localhost"})[0], 403)
        for headers in ({}, {"X-CaiBiTV": "0"}, {**self.write_headers, "Origin": "null"},
                        {**self.write_headers, "Origin": "https://example.org"}):
            self.assertEqual(self.request("/api/test", b"{}", headers)[0], 403)
        self.assertEqual(self.request("/api/test", b"", {"X-CaiBiTV": "1"})[0], 200)

    def test_json_and_errors(self):
        self.assertEqual(self.request("/api/state?name=A%20B&x=")[1],
                         {"route": "state", "params": {"name": "A B", "x": ""}})
        self.assertEqual(self.request("/api/play", b'{"id":2}', self.write_headers)[1],
                         {"route": "play", "payload": {"id": 2}})
        for bad in (b"{", b"null", b"[]"):
            self.assertEqual(self.request("/api/play", bad, self.write_headers)[0], 400)
        self.assertEqual(self.request("/api/reject", b"{}", self.write_headers)[:2],
                         (400, {"error": "参数错误"}))
        status, body, _ = self.request("/api/fail")
        self.assertEqual(status, 500)
        self.assertNotIn("secret", str(body))

    def test_media(self):
        (self.root / "movie.mp4").write_bytes(b"0123456789")
        (self.root / "sound.mp3").write_bytes(b"mp3")
        self.assertEqual(self.request("/api/image")[2]["Content-Type"], "image/png")
        self.assertEqual(self.request("/api/audio")[2]["Content-Type"], "audio/mpeg")
        self.assertEqual(self.request("/api/video")[:2], (200, b"0123456789"))
        for span, chunk, bounds in (("2-4", b"234", "2-4"), ("7-", b"789", "7-9"),
                                    ("-2", b"89", "8-9"), ("8-15", b"89", "8-9")):
            status, body, headers = self.request("/api/video", headers={"Range": "bytes=" + span})
            self.assertEqual((status, body), (206, chunk))
            self.assertEqual(headers["Content-Range"], f"bytes {bounds}/10")
            self.assertEqual(headers["Content-Type"], "video/mp4")
        for span in ("10-", "3-1", "-0", "1-2,3-4"):
            self.assertEqual(self.request("/api/video", headers={"Range": "bytes=" + span})[0], 416)

    def test_stream_upload_and_cleanup(self):
        content = b"x" * (1024 * 1024 + 59)
        params = {"kind": "demo", "name": "比赛 1.DEM", "player": "1", "version": "3"}
        url = "/api/upload?" + urlencode(params)
        for _ in range(2):
            self.assertEqual(self.request(url, content, self.write_headers)[0], 200)
            kind, name, path, digest, query, data = self.app.uploads[-1]
            self.assertEqual((kind, name, query), ("demo", params["name"], params))
            self.assertEqual((path.parent, path.suffix), (self.work, ".dem"))
            self.assertEqual(digest, hashlib.sha256(content).hexdigest())
            self.assertEqual(content, data)
            self.assertFalse(path.exists())
        self.assertNotEqual(self.app.uploads[0][2], self.app.uploads[1][2])
        for kind, name, status in (("photo", "a.jpg", 400), ("music", "b.mp3", 200), ("board", "c.png", 200)):
            route = f"/api/upload?kind={kind}&name={name}"
            self.assertEqual(self.request(route, b"media", self.write_headers)[0], status)
        self.assertEqual((self.root / "saved.mp3").read_bytes(), b"media")
        self.assertFalse(list(self.work.iterdir()))

    def test_bad_uploads(self):
        for name in ("a.png", "a.dem.exe", "../a.dem", "x\\a.dem", ""):
            route = "/api/upload?" + urlencode({"kind": "demo", "name": name})
            self.assertEqual(self.request(route, b"x", self.write_headers)[0], 400)
        route = "/api/upload?kind=photo&name=p.jpg"
        headers = {**self.write_headers, "Content-Length": str(40 * 1024**2)}
        self.assertEqual(self.request(route, b"", headers)[0], 400)
        self.assertEqual(self.request(route, b"", self.write_headers)[0], 400)
        self.assertFalse(self.app.uploads)

    def test_rejected_upload_returns_readable_error(self):
        # Larger than the HTTP input buffer, so data can still be in transit
        # when the server rejects the file extension.
        route = "/api/upload?kind=board&name=wrong.txt"
        status, body, _ = self.request(route, b"x" * 32768, self.write_headers)
        self.assertEqual(status, 400)
        self.assertIn("扩展名", body["error"])
        self.assertFalse(self.app.uploads)
        self.assertFalse(self.work.exists())

    def test_quit(self):
        self.assertEqual(self.request("/api/quit", b"{}", self.write_headers)[0], 200)
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())
