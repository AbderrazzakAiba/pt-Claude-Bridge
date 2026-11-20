import http.client
import json
import socket
from dataclasses import dataclass

import pytest

from fake_pt import FakePT
from ptbridge.bridge import Bridge

TOKEN = "test-token-0123456789abcdef0123"


def find_free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@dataclass
class Resp:
    status: int
    headers: dict
    text: str

    def json(self):
        return json.loads(self.text)


def http_call(port: int, method: str, path: str, body: bytes | None = None,
              token: str = TOKEN, host: str | None = None) -> Resp:
    sep = "&" if "?" in path else "?"
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Host": host} if host else {}
    try:
        conn.request(method, f"{path}{sep}t={token}", body=body, headers=headers)
        r = conn.getresponse()
        return Resp(r.status, dict(r.getheaders()), r.read().decode("utf-8"))
    finally:
        conn.close()


@pytest.fixture
def free_port():
    return find_free_port()


@pytest.fixture
def bridge(free_port):
    b = Bridge(TOKEN, port=free_port, hold_seconds=0.5)
    b.start()
    yield b
    b.stop()


@pytest.fixture
def fake_pt(bridge):
    pt = FakePT(f"http://127.0.0.1:{bridge.port}", TOKEN, lambda code: {"ok": True, "value": 42}).start()
    yield pt
    pt.stop()
