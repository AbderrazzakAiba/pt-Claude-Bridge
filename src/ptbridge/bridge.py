"""Local HTTP bridge between the MCP server and the PT extension.

PT's webview long-polls GET /next for jobs and POSTs results to /result.
Forwarding MCP processes use POST /run. Security: 127.0.0.1 only, token on every
request, Host header must be the loopback address (DNS-rebinding defence).
"""
import hmac
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ptbridge import config
from ptbridge.jobs import decode_result, encode_job, new_job_id

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}
CONNECTED_WINDOW_S = 30.0
MAX_TIMEOUT_S = 300.0
TIMEOUT_ERROR = "timeout: Packet Tracer did not answer. Is PT open with the Claude Bridge window?"
DELIVERED_TIMEOUT_ERROR = (
    "timeout: the job was delivered to Packet Tracer but no result came back in {t:g} s; "
    "it may have run. Check the lab before retrying."
)


class _ExclusiveServer(ThreadingHTTPServer):
    allow_reuse_address = False  # never share the port with another process
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Bridge:
    def __init__(self, token: str, host: str = "127.0.0.1", port: int | None = None,
                 hold_seconds: float = 8.0):
        self.token = token
        self.host = host
        self.port = port or config.port()
        self.hold_seconds = hold_seconds
        self._cond = threading.Condition()
        self._queue: list[tuple[str, str]] = []   # (job id, payload)
        self._pending: set[str] = set()           # ids still waiting for a result
        self._delivered: set[str] = set()         # pending ids already handed to PT
        self._results: dict[str, dict] = {}
        self._last_poll: float | None = None
        self._runtime_version: str | None = None
        self._server: _ExclusiveServer | None = None

    # --- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self._server = _ExclusiveServer((self.host, self.port), _make_handler(self))
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    # --- jobs --------------------------------------------------------------
    def submit(self, code: str, timeout: float = 30.0) -> dict:
        timeout = max(0.0, min(float(timeout), MAX_TIMEOUT_S))
        job_id = new_job_id()
        with self._cond:
            self._pending.add(job_id)
            self._queue.append((job_id, encode_job(job_id, code)))
            self._cond.notify_all()
            done = self._cond.wait_for(lambda: job_id in self._results, timeout=timeout)
            self._pending.discard(job_id)
            delivered = job_id in self._delivered
            self._delivered.discard(job_id)
            self._queue = [j for j in self._queue if j[0] != job_id]
            result = self._results.pop(job_id, None) if done else None
        if result is not None:
            return result
        error = DELIVERED_TIMEOUT_ERROR.format(t=timeout) if delivered else TIMEOUT_ERROR
        return {"ok": False, "error": error}

    def status(self) -> dict:
        with self._cond:
            age = None if self._last_poll is None else time.monotonic() - self._last_poll
            return {
                "connected": age is not None and age < CONNECTED_WINDOW_S,
                "queue": len(self._queue),
                "last_poll_age": age,
                "runtime_version": self._runtime_version,
            }

    # --- called by the HTTP handler ----------------------------------------
    def _next(self, version: str | None) -> tuple[str, str] | None:
        with self._cond:
            self._last_poll = time.monotonic()
            if version:
                self._runtime_version = version
            self._cond.wait_for(lambda: self._queue, timeout=self.hold_seconds)
            self._last_poll = time.monotonic()
            if not self._queue:
                return None
            job = self._queue.pop(0)
            self._delivered.add(job[0])
            return job

    def _requeue(self, job: tuple[str, str]) -> None:
        with self._cond:
            self._delivered.discard(job[0])
            if job[0] in self._pending:
                self._queue.insert(0, job)
                self._cond.notify_all()

    def _store_result(self, job_id: str, result: dict) -> None:
        with self._cond:
            if job_id in self._pending:  # late or unknown results are discarded
                self._results[job_id] = result
                self._cond.notify_all()


def _make_handler(bridge: Bridge):
    allowed_hosts = {f"127.0.0.1:{bridge.port}", f"localhost:{bridge.port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # never log URLs: they carry the token
            pass

        def _send(self, code: int, text: str = "", ctype: str = "text/plain") -> None:
            data = text.encode("utf-8")
            self.send_response(code)
            for k, v in CORS.items():
                self.send_header(k, v)
            self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _guard(self) -> dict | None:
            q = parse_qs(urlparse(self.path).query)
            host_ok = self.headers.get("Host", "") in allowed_hosts
            token_ok = hmac.compare_digest(q.get("t", [""])[0].encode(), bridge.token.encode())
            if not (host_ok and token_ok):
                self._send(403, "forbidden")
                return None
            return q

        def _body(self) -> str:
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n).decode("utf-8") if n else ""

        def do_OPTIONS(self):
            self._send(204)

        def do_GET(self):
            q = self._guard()
            if q is None:
                return
            path = urlparse(self.path).path
            if path == "/next":
                job = bridge._next(q.get("v", [None])[0])
                try:
                    self._send(200, job[1] if job else "")
                except OSError:
                    if job:
                        bridge._requeue(job)
            elif path == "/status":
                self._send(200, json.dumps(bridge.status()), "application/json")
            else:
                self._send(404, "not found")

        def do_POST(self):
            q = self._guard()
            if q is None:
                return
            path = urlparse(self.path).path
            if path == "/result":
                bridge._store_result(q.get("id", [""])[0], decode_result(self._body()))
                self._send(200, "ok")
            elif path == "/run":
                try:
                    timeout = float(q.get("timeout", ["30"])[0])
                except ValueError:
                    timeout = 30.0
                result = bridge.submit(self._body(), timeout=timeout)
                self._send(200, json.dumps(result), "application/json")
            else:
                self._send(404, "not found")

    return Handler
