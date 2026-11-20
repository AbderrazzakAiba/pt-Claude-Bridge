"""PTClient: owns the bridge port, or forwards jobs to the process that does.

Several Claude clients (Claude Code sessions, Claude Desktop) each start their own
MCP server. The first one binds the port and talks to PT; later ones send their jobs
to it over POST /run. If the owner goes away, the next forwarded call takes over.
"""
import http.client
import json
from typing import Literal

from ptbridge import config
from ptbridge.bridge import Bridge

PROBE_TIMEOUT_S = 2.0


class PortInUseError(RuntimeError):
    def __init__(self, port: int):
        super().__init__(
            f"Port {port} is used by another program. Set PTB_PORT to a free port "
            f"(and restart PT's Claude Bridge window)."
        )


class PTClient:
    def __init__(self, token: str | None = None, port: int | None = None):
        self.token = token or config.load_or_create_token()
        self.port = port or config.port()
        self.role: Literal["owner", "forwarder"] = "forwarder"
        self._bridge: Bridge | None = None
        if not self._try_own():
            if not self._owner_answers():
                raise PortInUseError(self.port)

    # --- public ------------------------------------------------------------
    def run(self, code: str, timeout: float = 30.0) -> dict:
        if self._bridge:
            return self._bridge.submit(code, timeout)
        try:
            status, text = self._call("POST", f"/run?timeout={timeout}", code.encode("utf-8"),
                                      timeout=timeout + 5)
        except ConnectionRefusedError:
            if self._try_own():  # owner went away: take over
                return self._bridge.submit(code, timeout)
            raise PortInUseError(self.port)
        if status != 200:
            return {"ok": False, "error": f"bridge owner answered HTTP {status}"}
        return json.loads(text)

    def status(self) -> dict:
        if self._bridge:
            s = self._bridge.status()
        else:
            try:
                _, text = self._call("GET", "/status", timeout=PROBE_TIMEOUT_S)
                s = json.loads(text)
            except (OSError, ValueError):
                if self._try_own():
                    s = self._bridge.status()
                else:
                    s = {"connected": False, "queue": 0, "last_poll_age": None, "runtime_version": None}
        return {**s, "role": self.role}

    def close(self) -> None:
        if self._bridge:
            self._bridge.stop()
            self._bridge = None

    # --- internals ---------------------------------------------------------
    def _try_own(self) -> bool:
        bridge = Bridge(self.token, port=self.port)
        try:
            bridge.start()
        except OSError:
            return False
        self._bridge = bridge
        self.role = "owner"
        return True

    def _owner_answers(self) -> bool:
        try:
            status, text = self._call("GET", "/status", timeout=PROBE_TIMEOUT_S)
            return status == 200 and "connected" in json.loads(text)
        except (OSError, ValueError):
            return False

    def _call(self, method: str, path: str, body: bytes | None = None, timeout: float = 30.0):
        sep = "&" if "?" in path else "?"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(method, f"{path}{sep}t={self.token}", body=body)
            r = conn.getresponse()
            return r.status, r.read().decode("utf-8")
        finally:
            conn.close()
