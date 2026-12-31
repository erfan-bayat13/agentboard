"""Loopback HTTP interface for the dashboard."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .board import encode

HERE = Path(__file__).resolve().parent / "dashboard"


def serve(board, port, demo_mode=False):
    token = secrets.token_hex(24)

    class Handler(BaseHTTPRequestHandler):
        def send_data(self, content, mime):
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.send_error(403)
            route, _, run = self.path.partition("?")
            if route in ("/", "/board.css", "/board.js"):
                name = route[1:] or "index.html"
                self.send_data(
                    (HERE / name).read_bytes(),
                    {
                        "/": "text/html",
                        "/board.css": "text/css",
                        "/board.js": "text/javascript",
                    }[route],
                )
            elif route == "/data":
                try:
                    data = board.read(run)
                except ValueError as exc:
                    data = dict(error=str(exc))
                self.send_data(
                    encode(dict(data, csrf=token, demo=demo_mode)).encode(),
                    "application/json",
                )
            else:
                self.send_error(404)

        def do_POST(self):
            if (
                self.path != "/review"
                or self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or self.headers.get("X-Board") != token
            ):
                return self.send_error(403)
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 16384:
                    raise ValueError()
                data = json.loads(self.rfile.read(size))
                board.review(data["run"], data["item"], data["state"], data["note"])
            except (TypeError, KeyError, ValueError):
                return self.send_error(400)
            self.send_data(b"{}", "application/json")

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        print(f"Open http://{host}", flush=True)
        server.serve_forever()
