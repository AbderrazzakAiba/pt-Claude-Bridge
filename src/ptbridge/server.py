"""MCP server: tools that let Claude inspect and drive Packet Tracer 9."""
import os
import re
import threading
import time

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from ptbridge.config import RUNTIME_VERSION
from ptbridge.client import PortInUseError, PTClient
from ptbridge.runtime_install import ensure_runtime

mcp = MCPServer("packet-tracer")

# ipc, then a chain of root accessors or getter calls with string/number literal args.
_ARG = r"\s*(?:'[^'\\]*'|\d+)\s*"
INSPECT_PATH_RE = re.compile(
    r"^ipc(?:\.(?:network|appWindow|simulation|systemFileManager)\(\)"
    rf"|\.get\w*\((?:{_ARG}(?:,{_ARG})*)?\))*"
)  # used with fullmatch: no trailing newline sneaks through
NOT_CONNECTED_HINT = (
    "Packet Tracer is not connected. Open PT, then Extensions > Claude Bridge, "
    "and make sure the window shows 'Connected'."
)

CONNECT_GRACE_S = 4.0  # PT's webview retries every second; first poll seen after ~1.6 s

_client = None
_client_lock = threading.Lock()


def set_client(client) -> None:
    """Test hook: inject a client (or None to reset)."""
    global _client
    _client = client


def _get_client():
    global _client
    with _client_lock:  # two first calls at once must not create two clients
        if _client is None:
            try:
                _client = PTClient()
            except PortInUseError as e:
                raise ToolError(str(e)) from e
        return _client


def _run(code: str, timeout: float = 30.0):
    try:
        result = _get_client().run(code, timeout)
    except PortInUseError as e:
        raise ToolError(str(e)) from e
    except OSError as e:  # owner process died or the HTTP call timed out
        raise ToolError(f"The bridge lost the connection ({e.__class__.__name__}: {e}). Try again.") from e
    if not result.get("ok"):
        line = result.get("line")
        where = f" (line {line})" if line else ""
        raise ToolError(f"Packet Tracer error{where}: {result.get('error', 'unknown error')}")
    return result.get("value")


def _raw_run(code: str, timeout: float = 30.0) -> dict:
    """client.run with connection errors mapped like _run, but ok:false passed through."""
    try:
        return _get_client().run(code, timeout)
    except PortInUseError as e:
        raise ToolError(str(e)) from e
    except OSError as e:
        raise ToolError(f"The bridge lost the connection ({e.__class__.__name__}: {e}). Try again.") from e


def _ensure_runtime() -> str:
    try:
        return ensure_runtime(_raw_run)
    except RuntimeError as e:
        raise ToolError(str(e)) from e


@mcp.tool()
def pt_status() -> dict:
    """Bridge and Packet Tracer connection status, runtime version, device count."""
    client = _get_client()
    s = dict(client.status())
    deadline = time.monotonic() + CONNECT_GRACE_S
    while not s.get("connected") and time.monotonic() < deadline:
        time.sleep(0.2)  # bridge may have just started; give PT time to poll
        s = dict(client.status())
    s["expected_runtime"] = RUNTIME_VERSION
    s["runtime_ok"] = False
    if s.get("connected"):
        try:
            s["runtime_version"] = _ensure_runtime()
            s["runtime_ok"] = True
        except ToolError as e:
            s["runtime_error"] = str(e)
        try:
            s["device_count"] = _run("return ipc.network().getDeviceCount();", timeout=10)
        except ToolError as e:
            s["device_count_error"] = str(e)
    else:
        s["hint"] = NOT_CONNECTED_HINT
    return s


@mcp.tool()
def pt_inspect(path: str) -> dict:
    """List the methods of a PT ipc object (read-only discovery).

    `path` is a getter chain such as
    ipc.network().getDevice('MCU0').getProcess('FileManager').
    Only ipc, network()/appWindow()/simulation()/systemFileManager() and get*() calls
    with string or number literal arguments are allowed.
    """
    if not INSPECT_PATH_RE.fullmatch(path):
        raise ToolError(
            "Invalid path. Use a getter chain starting with ipc, e.g. "
            "ipc.network().getDevice('R1').getPortAt(0) (only get* methods, literal args)."
        )
    _ensure_runtime()
    return {"path": path, "methods": _run(f"return ptb.methods({path});")}


@mcp.tool()
def pt_eval(code: str, timeout: float = 30) -> dict:
    """Run raw JavaScript in PT's Script Engine (function body; use `return`).

    Disabled unless the MCP server runs with PTB_ALLOW_EVAL=1.
    """
    if os.environ.get("PTB_ALLOW_EVAL") != "1":
        raise ToolError("pt_eval is disabled. Set PTB_ALLOW_EVAL=1 in the MCP server env to enable.")
    return {"value": _run(code, timeout)}


@mcp.tool()
def pt_read_network() -> dict:
    """All devices (name, model, type, position, ports with IP/mask/link) and links."""
    _ensure_runtime()
    return _run("return ptb.readNetwork();", timeout=60)


def main() -> None:
    mcp.run()
