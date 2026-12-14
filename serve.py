"""Launch CaiBiTV's loopback-only web interface."""

import argparse
from http.client import HTTPConnection, HTTPException
import json
import logging
import socket
import sys
import threading
import webbrowser

from caibitv.inputs import WORK
from caibitv.local_http import make_server


HOST = "127.0.0.1"


def _probe(port):
    """Distinguish a free port from an existing CaiBiTV or another service."""
    if port == 0:
        return "free"
    # On Windows an unused loopback port may time out instead of refusing
    # a connection promptly. Try binding first to avoid ten spurious retries.
    with socket.socket() as probe:
        try:
            probe.bind((HOST, port))
        except OSError:
            pass
        else:
            return "free"
    conn = HTTPConnection(HOST, port, timeout=1)
    try:
        conn.request("GET", "/api/health")
        res = conn.getresponse()
        if res.status == 200 and json.loads(res.read(512)) == {"app": "CaiBiTV"}:
            return "ours"
    except (OSError, HTTPException, ValueError):
        pass
    finally:
        conn.close()
    return "busy"


def _open(url):
    try:
        if webbrowser.open(url):
            return
    except Exception:
        logging.exception("启动浏览器失败。")
    logging.warning("请在浏览器中手动打开 %s", url)


def run(port, no_browser):
    app = None
    ports = [0] if port == 0 else range(port, min(port + 10, 65536))
    for candidate in ports:
        state = _probe(candidate)
        if state == "ours":
            url = f"http://{HOST}:{candidate}/"
            logging.info("复用已启动的彩笔 TV 服务 %s", url)
            if not no_browser:
                _open(url)
            return
        if state == "busy":
            logging.warning("端口 %d 已占用，尝试下一端口。", candidate)
            continue
        if app is None:
            from caibitv.studio import StudioApp
            app = StudioApp()
        try:
            server = make_server(app, candidate)
        except OSError as exc:
            logging.warning("端口 %d 不可用，尝试下一端口。%s", candidate, exc)
            continue
        with server:
            url = f"http://{HOST}:{server.server_port}/"
            logging.info("彩笔 TV 已启动 %s", url)
            if not no_browser:
                threading.Thread(target=_open, args=(url,), daemon=True).start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            logging.info("彩笔 TV 服务已停止 %s", url)
        return
    raise RuntimeError(f"找不到可用的本地端口，请用 --port 指定其他端口（当前 {port}）。")


def main():
    parser = argparse.ArgumentParser(description="彩笔 TV 本地网页")
    parser.add_argument("--port", type=int, default=17325, help="首选端口，0 表示自动分配")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("端口应在 0 到 65535 之间。")
    WORK.mkdir(parents=True, exist_ok=True)
    handlers = [logging.FileHandler(WORK / "serve.log", encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers, format="%(asctime)s %(levelname)s %(message)s")
    try:
        run(args.port, args.no_browser)
    except Exception:
        logging.exception("彩笔 TV 启动失败，请查看 work/serve.log。")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
