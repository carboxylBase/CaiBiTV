"""Loopback HTTP transport for the local CaiBiTV UI."""

import hashlib
import json
import os
import re
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from .inputs import AUDIO, DEMOS, IMAGES, ROOT, WORK


WEB = ROOT / "web"
_MIB = 1024 * 1024
_UPLOADS = {
    "demo": (DEMOS, 4096 * _MIB),
    "photo": (IMAGES, 32 * _MIB),
    "board": (IMAGES, 32 * _MIB),
    "music": (AUDIO, 256 * _MIB),
}
_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
_MEDIA = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".bmp": "image/bmp", ".mp4": "video/mp4",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac",
    ".m4a": "audio/mp4", ".aac": "audio/aac", ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
}


def _byte_range(value, size):
    """Return inclusive bounds for a single normal, open-ended or suffix range."""
    m = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", value, re.ASCII)
    if not m or not any(m.groups()):
        return None
    left, right = m.groups()
    start = int(left) if left else max(0, size - int(right))
    end = min(size - 1, int(right)) if left and right else size - 1
    return (start, end) if start <= end else None


class _Handler(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *args):
        # Do not write user-supplied filenames, query strings or IDs to a log.
        pass

    def _headers(self, status, media_type, size, extra=None):
        self._response_started = True
        self.send_response(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' blob: data:; media-src 'self' blob: data:; "
                         "base-uri 'none'; object-src 'none'; frame-ancestors 'none'")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def _json(self, data, status=200):
        if status >= 400 and self.command == "POST" and not self._body_started:
            # On Windows closing with unread POST data can reset the connection
            # before the browser sees the error. Never wait for a large upload.
            try:
                size = self._length(64 * 1024)
                if size:
                    self.connection.settimeout(0.25)
                    self.rfile.read(size)
            except (OSError, ValueError):
                pass
            finally:
                self.connection.settimeout(self.timeout)
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body))
        self.wfile.write(body)

    def _file(self, path, static_type=None):
        # Only the three static entries or an app-selected media Path can reach here.
        mime = static_type or _MEDIA.get(path.suffix.lower())
        if not mime or not path.is_file() or path.is_symlink():
            return self._json({"error": "文件不可用。"}, 404)
        with path.open("rb") as source:
            size = os.fstat(source.fileno()).st_size
            remaining = size
            extra = {} if static_type else {"Accept-Ranges": "bytes"}
            status = 200
            if not static_type and "Range" in self.headers:
                bounds = _byte_range(self.headers["Range"], size)
                if bounds is None:
                    return self._headers(416, mime, 0, {"Content-Range": f"bytes */{size}"})
                start, end = bounds
                source.seek(start)
                remaining = end - start + 1
                status = 206
                extra["Content-Range"] = f"bytes {start}-{end}/{size}"
            self._headers(status, mime, remaining, extra)
            while remaining:
                chunk = source.read(min(_MIB, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def _reply(self, value):
        if isinstance(value, dict):
            self._json(value)
        elif isinstance(value, bytes):
            self._headers(200, "image/png", len(value))
            self.wfile.write(value)
        elif isinstance(value, Path):
            self._file(value)
        else:
            raise TypeError("Unsupported response")

    def _length(self, limit):
        lengths = self.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in self.headers or len(lengths) > 1
                or (lengths and not re.fullmatch(r"[0-9]{1,12}", lengths[0]))):
            raise ValueError("无效的请求长度。")
        length = int(lengths[0]) if lengths else 0
        if length > limit:
            raise ValueError(f"文件或请求超过 {limit // _MIB} MB 上限。")
        return length

    def _upload(self, params):
        kind = params.get("kind")
        name = params.get("name", "")
        if kind not in _UPLOADS:
            raise ValueError("请选择上传类型。")
        extensions, limit = _UPLOADS[kind]
        suffix = Path(name).suffix.lower()
        if (not 0 < len(name) <= 255 or re.search(r'[\x00-\x1f\\/:<>|"?*]', name)
                or suffix not in extensions or Path(name).is_reserved()):
            raise ValueError("文件名或扩展名无效。")
        remaining = self._length(limit)
        if not remaining:
            raise ValueError("上传文件为空。")
        WORK.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        dest = tempfile.NamedTemporaryFile(dir=WORK, prefix="upload-", suffix=suffix, delete=False)
        temp = Path(dest.name)
        try:
            with dest:
                self._body_started = True
                while remaining:
                    chunk = self.rfile.read(min(remaining, _MIB))
                    if not chunk:
                        raise ValueError("上传中断，请重新选择文件。")
                    digest.update(chunk)
                    dest.write(chunk)
                    remaining -= len(chunk)
            return self.server.app.upload(kind, name, temp, digest.hexdigest(), params)
        finally:
            temp.unlink(missing_ok=True)

    def _dispatch(self):
        authority = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get_all("Host") != [authority]:
            return self._json({"error": "仅允许本机访问。"}, 403)
        if self.command == "POST":
            origins = self.headers.get_all("Origin", [])
            if (origins and origins != ["http://" + authority]) or self.headers.get_all("X-CaiBiTV") != ["1"]:
                return self._json({"error": "请从彩笔 TV 本地页面操作。"}, 403)
        target = urlsplit(self.path)
        path = target.path
        if target.scheme or target.netloc or target.fragment:
            raise ValueError("请求路径无效。")
        if self.command == "GET" and path in _STATIC:
            filename, mime = _STATIC[path]
            return self._file(WEB / filename, mime)
        if not re.fullmatch(r"/api/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", path):
            return self._json({"error": "页面不存在。"}, 404)
        route = path[len("/api/"):]
        params = dict(parse_qsl(target.query, keep_blank_values=True, max_num_fields=64))
        if self.command == "GET":
            value = {"app": "CaiBiTV"} if route == "health" else self.server.app.get(route, params)
        elif route == "upload":
            value = self._upload(params)
        else:
            size = self._length(_MIB)
            self._body_started = True
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("请求数据不完整。")
            try:
                payload = json.loads(body or b"{}")
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise ValueError("无效的 JSON 数据。") from exc
            if not isinstance(payload, dict):
                raise ValueError("请求内容必须是 JSON 对象。")
            value = self.server.app.post(route, payload)
            if route == "quit":
                try:
                    return self._reply(value)
                finally:
                    self.server.shutdown()
        self._reply(value)

    def _handle(self):
        self._response_started = False
        self._body_started = False
        try:
            self._dispatch()
        except Exception as exc:
            # A browser may cancel an in-progress media request when seeking.
            # Never append an error document to a partially sent file.
            if self._response_started:
                return
            try:
                if isinstance(exc, ValueError):
                    self._json({"error": str(exc)}, 400)
                else:
                    self._json({"error": "本地服务处理失败，请重试。"}, 500)
            except (ConnectionError, TimeoutError):
                pass

    do_GET = do_POST = _handle


def make_server(app, port=17325):
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.app = app
    return server
