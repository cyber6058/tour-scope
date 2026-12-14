"""Local replay server. Add --live to run the installed model on this computer."""

import argparse
import json
import mimetypes
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent / "docs"


class Agent:
    def __init__(self):
        from tourscope.model import Qwen
        from tourscope.tracing import TraceBook

        self.lock = threading.Lock()
        self.model = Qwen()
        self.book = TraceBook()

    def check(self, values):
        from tourscope.agent import POLICIES, run
        from tourscope.feed import SCENES

        key, policy, q = values["key"], values["policy"], values["question"]
        if (
            key not in SCENES
            or policy not in POLICIES
            or not isinstance(q, str)
            or not q.strip()
            or len(q) > 260
        ):
            raise ValueError("Invalid local query")
        with self.lock:
            try:
                return run(self.model, self.book, SCENES[key], q, policy)
            finally:
                self.book.rows.clear()


def byte_range(header, size):
    """Serve one interval, including a suffix or an open end, for video seeking."""
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", header.strip())
    if match is None:
        return None
    a, b = match.groups()
    if not a and not b:
        return None
    start = int(a) if a else max(0, size - int(b))
    stop = min(size, int(b) + 1) if a and b else size
    if start >= stop:
        raise ValueError("Range outside the file")
    return start, stop


class Local(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def response(self, status, msg):
        raw = json.dumps(msg).encode()
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.response(403, {"error": "Unexpected host"})
        route = urlsplit(self.path).path
        if route == "/ready":
            return self.response(
                200, {"model": "TourScope" if self.server.agent else None}
            )
        try:
            name = unquote(route.lstrip("/")) or "index.html"
            if any(part in name for part in ("..", ":", "\\", "\x00")):
                raise ValueError()
            item = (ROOT / name).resolve()
            if not item.is_relative_to(ROOT) or not item.is_file():
                raise ValueError()
            size = item.stat().st_size
        except (ValueError, OSError):
            return self.response(404, {"error": "Unknown file"})
        try:
            interval = byte_range(self.headers.get("Range", ""), size)
        except ValueError:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        start, stop = interval or (0, size)
        self.send_response(206 if interval else 200)
        self.send_header("Accept-Ranges", "bytes")
        if interval:
            self.send_header("Content-Range", f"bytes {start}-{stop - 1}/{size}")
        mime = (
            {
                ".js": "text/javascript",
                ".css": "text/css",
                ".svg": "image/svg+xml",
                ".vtt": "text/vtt",
                ".mp4": "video/mp4",
                ".woff2": "font/woff2",
            }.get(item.suffix)
            or mimetypes.guess_type(name)[0]
            or "application/octet-stream"
        )
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(stop - start))
        self.end_headers()
        if self.command == "HEAD":
            return
        with item.open("rb") as f:
            f.seek(start)
            remaining = stop - start
            try:
                while remaining:
                    block = f.read(min(remaining, 65536))
                    if not block:
                        break
                    self.wfile.write(block)
                    remaining -= len(block)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

    def do_POST(self):
        if not self.server.agent or self.path != "/agent":
            return self.response(404, {"error": "Offline replay only"})
        if (
            self.headers.get("Host") != self.server.host
            or self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.response(
                403, {"error": "Open the local page to run the agent."}
            )
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 4096:
                raise ValueError()
            data = json.loads(self.rfile.read(n))
            row = self.server.agent.check(data)
        except (KeyError, ValueError, TypeError):
            return self.response(400, {"error": "Invalid input"})
        except Exception:
            return self.response(500, {"error": "Local inference failed"})
        self.response(200, row)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--live", action="store_true")
    cli.add_argument("--port", type=int, default=8754)
    opts = cli.parse_args()
    if not 0 <= opts.port <= 65535:
        cli.error("Invalid port")
    with ThreadingHTTPServer(("127.0.0.1", opts.port), Local) as server:
        server.host = "127.0.0.1:" + str(server.server_port)
        server.agent = Agent() if opts.live else None
        print(
            "Open http://" + server.host + "/" + ("?local=1" if opts.live else ""),
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if server.agent:
                server.agent.book.finish()


if __name__ == "__main__":
    main()
