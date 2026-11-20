import pytest

from ptbridge.config import RUNTIME_VERSION
from ptbridge.runtime_install import ensure_runtime, runtime_source


class FakeRuntime:
    """Simulates PT's Script Engine: knows ptb.version, installs when sent the source."""

    def __init__(self, version="boot", install_ok=True):
        self.version, self.install_ok, self.installs = version, install_ok, 0

    def run(self, code, timeout=30.0):
        if code.strip() == "return ptb.version;":
            return {"ok": True, "value": self.version}
        if f'ptb.version = "{RUNTIME_VERSION}"' in code:
            self.installs += 1
            if not self.install_ok:
                return {"ok": False, "error": "SyntaxError: Parse error", "line": 3}
            self.version = RUNTIME_VERSION
            return {"ok": True, "value": RUNTIME_VERSION}
        return {"ok": False, "error": "unexpected code"}


def test_installs_when_version_differs():
    fake = FakeRuntime("boot")
    assert ensure_runtime(fake.run) == RUNTIME_VERSION and fake.installs == 1


def test_no_install_when_current():
    fake = FakeRuntime(RUNTIME_VERSION)
    assert ensure_runtime(fake.run) == RUNTIME_VERSION and fake.installs == 0


def test_install_failure_raises_with_pt_error():
    fake = FakeRuntime("boot", install_ok=False)
    with pytest.raises(RuntimeError, match="Parse error"):
        ensure_runtime(fake.run)


def test_unreachable_pt_raises():
    with pytest.raises(RuntimeError, match="did not answer"):
        ensure_runtime(lambda code, timeout=30.0: {"ok": False, "error": "timeout: Packet Tracer did not answer"})


def test_runtime_source_is_packaged():
    src = runtime_source()
    assert f'ptb.version = "{RUNTIME_VERSION}"' in src and "ptb.readNetwork" in src
