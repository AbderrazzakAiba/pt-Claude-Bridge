"""MCP server: tools that let Claude inspect and drive Packet Tracer 9."""
import json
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

CONNECT_GRACE_S = 10.0  # PT retries every second; first poll seen after 1.6 s, once after >4 s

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


# ---- lab tools (phase 2) ----
from ptbridge.builds import BuildRunner  # noqa: E402
from ptbridge.catalog import Catalog, get_catalog  # noqa: E402
from ptbridge.planner import STEP_FUNCS, Existing, plan_build  # noqa: E402
from ptbridge.spec import Lab, SpecError, load_spec  # noqa: E402

BUILD_WAIT_S = 50.0
_runner: BuildRunner | None = None
_runner_lock = threading.Lock()


def _get_runner() -> BuildRunner:
    global _runner
    with _runner_lock:
        if _runner is None:
            _runner = BuildRunner(_raw_run)
        return _runner


def _connected() -> bool:
    client = _get_client()
    deadline = time.monotonic() + CONNECT_GRACE_S
    while not client.status().get("connected"):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)
    return True


def _catalog() -> Catalog:
    _ensure_runtime()
    try:
        return get_catalog(_raw_run)
    except RuntimeError as e:
        raise ToolError(str(e)) from e


def _counts(lab: Lab) -> list[dict]:
    counts = {"devices": len(lab.devices), "modules": sum(len(d.modules) for d in lab.devices),
              "links": len(lab.links), "ios": len(lab.ios), "hosts": len(lab.hosts),
              "wireless": len(lab.wireless.access_points) if lab.wireless else 0,
              "programs": len(lab.programs)}
    return [{"name": n, "count": counts[n]} for n in STEP_FUNCS if counts[n]]


def _extras(lab) -> dict:
    """What the user still has to do by hand, and spec warnings, for validate/build reports."""
    out = {}
    if lab.manual_steps:
        out["manual_steps"] = lab.manual_steps
    if lab.warnings():
        out["warnings"] = lab.warnings()
    return out


@mcp.tool()
def pt_lab_validate(spec: str) -> dict:
    """Check a lab.yaml (file path or YAML text) without changing PT.

    Returns {ok, errors} or {ok, steps:[{name,count}]}. Device/module models are checked
    against PT's own catalog when PT is connected.
    """
    try:
        lab = load_spec(spec)
    except SpecError as e:
        return {"ok": False, "errors": e.messages}
    if not _connected():
        return {"ok": True, "steps": _counts(lab), **_extras(lab),
                "note": "device models not checked: Packet Tracer is not connected"}
    try:
        steps = plan_build(lab, _catalog())
    except SpecError as e:
        return {"ok": False, "errors": e.messages}
    return {"ok": True, "steps": [{"name": s.name, "count": len(s.items)} for s in steps], **_extras(lab)}


@mcp.tool()
def pt_lab_build(spec: str) -> dict:
    """Build a lab.yaml (file path or YAML text) in the open PT workspace.

    mode new (default) needs an empty canvas; mode apply adds what is missing and re-sends
    IOS/hosts. Waits up to 50 s; if still running, returns state 'running' and a build_id
    for pt_lab_status. Failed steps are never retried automatically.
    """
    try:
        lab = load_spec(spec)
    except SpecError as e:
        raise ToolError("lab spec errors:\n" + "\n".join(e.messages)) from e
    catalog = _catalog()
    existing = None
    if lab.mode == "apply":
        net = _run("return ptb.readNetwork();", 60)
        existing = Existing(
            devices={d["name"] for d in net["devices"]},
            links={frozenset({lk["a"], lk["b"]}) for lk in net["links"] if lk.get("a") and lk.get("b")},
        )
    try:
        steps = plan_build(lab, catalog, existing)
    except SpecError as e:
        raise ToolError("lab spec errors:\n" + "\n".join(e.messages)) from e
    device_count = _run("return ptb.labDeviceCount();", 10)
    runner = _get_runner()
    build_id = runner.start(lab.lab, steps, mode=lab.mode, device_count=device_count)
    return {**runner.wait(build_id, BUILD_WAIT_S), **_extras(lab)}


@mcp.tool()
def pt_lab_status(build_id: str) -> dict:
    """Progress/report of a build started by pt_lab_build."""
    return _get_runner().status(build_id)


@mcp.tool()
def pt_lab_cancel(build_id: str) -> dict:
    """Stop a running build before its next step (the current step finishes)."""
    return _get_runner().cancel(build_id)


@mcp.tool()
def pt_remove(device: str, port: str | None = None) -> dict:
    """Remove a device, or (with port) the cable plugged into device:port."""
    _ensure_runtime()
    args = json.dumps([device, port]) if port else json.dumps([device])
    fn = "removeLink" if port else "removeDevice"
    result = _run(f"return ptb.{fn}.apply(null, {args});")
    if not result.get("ok"):
        raise ToolError(result.get("error", "remove failed"))
    return {"ok": True}


from ptbridge.cli import CliError, run_cli  # noqa: E402


@mcp.tool()
def pt_cli(device: str, commands: list[str], mode: str = "enable", timeout: float = 30) -> dict:
    """Run commands on a device CLI and return the output.

    Routers/switches/ASA: IOS commands (mode 'enable' or 'global' for the first command).
    PCs/servers: Command Prompt commands (ipconfig, ping, tracert), polled until the prompt returns.
    IOS errors come back in 'errors' as {line, error}.
    """
    _ensure_runtime()
    try:
        return run_cli(_raw_run, device, commands, mode=mode, timeout=timeout)
    except CliError as e:
        raise ToolError(str(e)) from e


# ---- phase 3: .pkt patch stage and programs ----
from pathlib import Path  # noqa: E402

from ptbridge.patch import PatchError, apply_patches  # noqa: E402
from ptbridge.wifi import check_associations  # noqa: E402
from ptbridge.ptfile import PtFileError, decrypt_pkt, encrypt_pkt  # noqa: E402

_SKIP_PORTS = ("Bluetooth", "Vlan", "Virtual")


def _read_macs(names: set[str], ports: set[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Read live from PT: MAC of each host's data port (linked port first), and of each
    'Device:Port' in `ports` (router ports used as IPv6 gateways)."""
    if not names and not ports:
        return {}, {}
    _ensure_runtime()
    net = _run("return ptb.readNetwork();", 60)
    macs: dict[str, str] = {}
    port_macs: dict[str, str] = {}
    for d in net["devices"]:
        for p in d.get("ports", []):
            key = f"{d['name']}:{p['name']}"
            if key in ports and p.get("mac"):
                port_macs[key] = p["mac"]
        if d["name"] not in names:
            continue
        data = [p for p in d.get("ports", []) if p.get("mac") and not p["name"].startswith(_SKIP_PORTS)]
        # cabled ports first (a Webcam's Wireless0 reports a link too), then linked ones
        data.sort(key=lambda p: (not p.get("linked"), p["name"].startswith("Wireless")))
        if data:
            macs[d["name"]] = data[0]["mac"]
    return macs, port_macs


@mcp.tool()
def pt_lab_patch(spec: str, pkt_path: str) -> dict:
    """Write what PT's API cannot set into a SAVED copy of the lab file.

    Covers IPv6 host addresses (EUI-64 from each device MAC), IoT service + accounts on servers,
    IoT registration of devices, Cloud-PT connections and Wi-Fi client settings (PT associates
    the clients when it opens the patched file). Reads `pkt_path` (the user saved the lab
    there), writes `<name>.patched.pkt` next to it and never modifies the original. The user then
    opens the patched file in Packet Tracer.
    """
    try:
        lab = load_spec(spec)
    except SpecError as e:
        raise ToolError("lab spec errors:\n" + "\n".join(e.messages)) from e
    src = Path(pkt_path)
    if src.suffix.lower() != ".pkt" or not src.is_file():
        raise ToolError(f"not a saved .pkt file: {pkt_path} (save the lab in PT first, File > Save As)")
    try:
        xml = decrypt_pkt(src.read_bytes()).decode("utf-8")
    except (PtFileError, UnicodeDecodeError) as e:
        raise ToolError(f"cannot read this Packet Tracer file: {e}") from e
    v6 = {n: h.ipv6 for n, h in lab.hosts.items() if h.ipv6}
    macs, port_macs = _read_macs(set(v6), {g.gateway_port() for g in v6.values() if g.gateway_port()})
    try:
        new_xml, changes = apply_patches(xml, lab, macs, port_macs)
    except PatchError as e:
        raise ToolError(str(e)) from e
    # never overwrite an earlier patched copy: the user may have kept working in it (Ctrl+S)
    out, n = src.with_name(src.stem + ".patched.pkt"), 2
    while out.exists():
        out, n = src.with_name(f"{src.stem}.patched-{n}.pkt"), n + 1
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_bytes(encrypt_pkt(new_xml.encode("utf-8")))
    os.replace(tmp, out)
    return {"patched_path": str(out), "changes": changes,
            "next": f"In Packet Tracer: File > Open > {out}, then run the checks."}


@mcp.tool()
def pt_lab_check(spec: str) -> dict:
    """Check a built lab live: Wi-Fi clients of `spec` that are not associated with an access point
    of their SSID. PT associates Wi-Fi clients only when it opens a file, so run this after
    opening the patched file (pt_lab_patch)."""
    try:
        lab = load_spec(spec)
    except SpecError as e:
        raise ToolError("lab spec errors:\n" + "\n".join(e.messages)) from e
    names = list(lab.wireless.access_points) + list(lab.wireless.clients) if lab.wireless else []
    problems: list[dict] = []
    if names:
        _ensure_runtime()
        problems = check_associations(lab, _run(f"return ptb.wirelessStatus({json.dumps(names)});", 30))
    return {"unassociated_clients": problems, "checked": len(lab.wireless.clients) if lab.wireless else 0,
            "note": "Valid after opening the patched file: PT associates Wi-Fi clients when it loads a file."}


@mcp.tool()
def pt_program(device: str, action: str, project: str | None = None, file: str | None = None,
               text: str | None = None, language: str = "python") -> dict:
    """MCU-PT/SBC-PT programs. action: list | write | run | output.

    write: creates/overwrites `file` in `project` (does not run it); run: starts the project
    (folder name as listed, e.g. 'Parking (Python)'); output: the device's program console.
    """
    _ensure_runtime()
    dev = json.dumps(device)
    if action == "list":
        return {"device": device, "projects": _run(f"return ptb.listPrograms({dev});")}
    if action == "write":
        if not (project and file and text is not None):
            raise ToolError("write needs project, file and text")
        item = {"device": device, "project": project, "language": language, "files": {file: text}, "run": False}
        res = _run(f"return ptb.writePrograms({json.dumps([item])});")[0]
        if not res.get("ok"):
            raise ToolError(res.get("error", "write failed"))
        return {"ok": True}
    if action == "run":
        if not project:
            raise ToolError("run needs project (as listed, e.g. 'Parking (Python)')")
        return {"ok": bool(_run(f"return ptb.runProgram({dev}, {json.dumps(project)});"))}
    if action == "output":
        return {"device": device, "output": _run(f"return ptb.programOutput({dev});")}
    raise ToolError("action must be list, write, run or output")
