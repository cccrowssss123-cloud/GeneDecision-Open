"""Two local transports for one API. The Mac app uses pipes and opens no port."""
from __future__ import annotations

import hmac
import http.server
import secrets
import sys
from importlib import resources
from threading import BoundedSemaphore

from . import WARNING, service
from .validation import Problem, decode, dumps

MAX_REQUEST = 48 * 1024 * 1024
MAX_RESPONSE = 64 * 1024 * 1024
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/common.js": ("common.js", "text/javascript; charset=utf-8"),
    "/discovery.js": ("discovery.js", "text/javascript; charset=utf-8"),
    "/review.js": ("review.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
       "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")


def _error(code, row=None):
    return dumps({"ok": False, "error": code, "row": row}).encode()


def respond(workspace, raw: bytes) -> bytes:
    try:
        if len(raw) > MAX_REQUEST:
            return _error("REQUEST_TOO_LARGE")
        data = decode(raw)
        if type(data) is not dict or set(data) != {"op", "args"}:
            return _error("INVALID_REQUEST")
        result = service.call(workspace, data["op"], data["args"])
        body = dumps(dict(ok=True, result=result, warning=WARNING)).encode()
        if len(body) > MAX_RESPONSE:
            return _error("RESPONSE_TOO_LARGE")
        return body
    except Problem as exc:
        return _error(exc.code, exc.row)
    except Exception:
        # Never log exception text, requests, paths, identifiers or SQL.
        return _error("LOCAL_REQUEST_FAILED")


def serve_pipes(workspace, reader=None, writer=None):
    reader = reader or sys.stdin.buffer
    writer = writer or sys.stdout.buffer
    while line := reader.readline(MAX_REQUEST + 2):
        if not line.endswith(b"\n") or len(line) > MAX_REQUEST + 1:
            while line and not line.endswith(b"\n"):
                line = reader.readline(MAX_REQUEST + 2)
            body = _error("REQUEST_TOO_LARGE")
        else:
            body = respond(workspace, line[:-1])
        writer.write(body + b"\n")
        writer.flush()


class LocalHTTP(http.server.ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = False

    def __init__(self, workspace, port=0):
        self.workspace = workspace
        self.token = secrets.token_urlsafe(32)
        self.capacity = BoundedSemaphore(8)
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host

    def server_bind(self):
        # Avoid even an incidental hostname / reverse DNS lookup.
        import socketserver
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def process_request(self, request, client_address):
        if self.capacity.acquire(blocking=False):
            try:
                super().process_request(request, client_address)
            except Exception:
                self.capacity.release()
                raise
        else:
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.capacity.release()

    def handle_error(self, request, client_address):
        pass

    @property
    def address(self):
        return self.origin + "/#" + self.token


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "GeneDecision"
    sys_version = ""
    timeout = 20

    def log_message(self, *args):
        pass

    def _send(self, status, content=b"", mime="application/json; charset=utf-8"):
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Connection", "close")
        self.end_headers()
        if content:
            self.wfile.write(content)

    def send_error(self, code, *args, **kwargs):
        self._send(code)

    def _host(self):
        return (self.client_address[0] == "127.0.0.1" and
                self.headers.get_all("Host") == [self.server.host])

    def do_GET(self):
        if not self._host() or self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self._send(403)
        if self.path not in ASSETS:
            return self._send(404)
        name, mime = ASSETS[self.path]
        body = resources.files(__package__).joinpath("static", name).read_bytes()
        self._send(200, body, mime)

    def do_POST(self):
        tokens = self.headers.get_all("X-GeneDecision") or []
        if (not self._host() or self.path != "/api" or
                self.headers.get_all("Origin") != [self.server.origin] or
                self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin" or
                len(tokens) != 1 or not hmac.compare_digest(tokens[0].encode(), self.server.token.encode())):
            return self._send(403)
        lengths = self.headers.get_all("Content-Length") or []
        if ("Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers or
                self.headers.get_all("Content-Type") != ["application/json"] or len(lengths) != 1 or
                not lengths[0].isascii() or not lengths[0].isdigit() or len(lengths[0]) > 9):
            return self._send(400)
        size = int(lengths[0])
        if size > MAX_REQUEST:
            return self._send(413, _error("REQUEST_TOO_LARGE"))
        body = self.rfile.read(size)
        if len(body) != size:
            return self._send(400)
        self._send(200, respond(self.server.workspace, body))
