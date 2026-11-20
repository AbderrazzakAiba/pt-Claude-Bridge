"""FakePT: polls a bridge exactly like the PT extension webview does."""
import http.client
import json
import threading
from typing import Callable

from ptbridge.jobs import encode_hex


class FakePT:
    def __init__(self, base_url: str, token: str, handler: Callable[[str], dict], version: str = "0.1.0"):
        host_port = base_url.split("//", 1)[1]
        self.host, port = host_port.split(":")
        self.port = int(port)
        self.token = token
        self.handler = handler
        self.version = version
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> "FakePT":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _request(self, method: str, path: str, body: bytes | None = None, timeout: float = 15):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            conn.request(method, path, body=body)
            r = conn.getresponse()
            return r.status, r.read().decode("utf-8")
        finally:
            conn.close()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                status, text = self._request("GET", f"/next?t={self.token}&v={self.version}")
            except OSError:
                self._stop.wait(0.1)
                continue
            if status != 200 or not text or self._stop.is_set():
                continue
            job = json.loads(text)
            try:
                result = self.handler(job["code"])
            except Exception as e:  # mirror the extension: errors become ok:false
                result = {"ok": False, "error": str(e)}
            body = encode_hex(json.dumps(result)).encode()
            try:
                self._request("POST", f"/result?t={self.token}&id={job['id']}", body)
            except OSError:
                pass
