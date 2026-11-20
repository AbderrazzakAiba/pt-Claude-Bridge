import socket

import pytest

from conftest import TOKEN
from fake_pt import FakePT
from ptbridge.client import PortInUseError, PTClient


@pytest.fixture
def fake_pt_factory():
    started = []

    def make(port, value="x"):
        pt = FakePT(f"http://127.0.0.1:{port}", TOKEN, lambda code: {"ok": True, "value": value}).start()
        started.append(pt)
        return pt

    yield make
    for pt in started:
        pt.stop()


@pytest.fixture
def clients():
    made = []
    yield made
    for c in made:
        c.close()


def test_first_is_owner_second_forwards(free_port, fake_pt_factory, clients):
    a = PTClient(TOKEN, free_port); clients.append(a)
    b = PTClient(TOKEN, free_port); clients.append(b)
    fake_pt_factory(free_port)
    assert (a.role, b.role) == ("owner", "forwarder")
    assert b.run("return 'x';", timeout=5)["value"] == "x"
    assert b.status()["role"] == "forwarder" and b.status()["connected"] is True


def test_port_used_by_stranger_raises(free_port):
    with socket.socket() as s:
        s.bind(("127.0.0.1", free_port))
        s.listen()
        with pytest.raises(PortInUseError, match="PTB_PORT"):
            PTClient(TOKEN, free_port)


def test_forwarder_takes_over_when_owner_stops(free_port, fake_pt_factory, clients):
    a = PTClient(TOKEN, free_port)
    b = PTClient(TOKEN, free_port); clients.append(b)
    a.close()
    fake_pt_factory(free_port)
    assert b.run("return 1;", timeout=5)["ok"] is True and b.role == "owner"


def test_owner_status_has_role(free_port, clients):
    a = PTClient(TOKEN, free_port); clients.append(a)
    s = a.status()
    assert s["role"] == "owner" and s["connected"] is False
