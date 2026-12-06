import pytest
from mcp.server.mcpserver.exceptions import ToolError

from ptbridge import server
from ptbridge.config import RUNTIME_VERSION
from ptbridge.server import pt_eval, pt_inspect, pt_read_network, pt_status


class FakeClient:
    """Fake PTClient. Behaves like PT's runtime for version checks and installs."""

    def __init__(self, version=RUNTIME_VERSION, connected=True, results=None):
        self.version, self.connected = version, connected
        self.install_ok = True
        self.results = results or {}
        self.codes = []

    def run(self, code, timeout=30.0):
        self.codes.append(code)
        if code.strip() == "return ptb.version;":
            return {"ok": True, "value": self.version}
        if f'ptb.version = "{RUNTIME_VERSION}"' in code:
            if not self.install_ok:
                return {"ok": False, "error": "SyntaxError: Parse error"}
            self.version = RUNTIME_VERSION
            return {"ok": True, "value": RUNTIME_VERSION}
        for key, result in self.results.items():
            if key in code:
                return result
        return {"ok": True, "value": 26}

    def status(self):
        return {"connected": self.connected, "queue": 0, "last_poll_age": 1.0,
                "runtime_version": self.version, "role": "owner"}


@pytest.fixture
def fake_client():
    c = FakeClient()
    server.set_client(c)
    yield c
    server.set_client(None)


def test_eval_disabled_by_default(monkeypatch, fake_client):
    monkeypatch.delenv("PTB_ALLOW_EVAL", raising=False)
    with pytest.raises(ToolError, match="PTB_ALLOW_EVAL"):
        pt_eval("return 1;")
    assert fake_client.codes == []


def test_eval_error_is_reported(monkeypatch, fake_client):
    monkeypatch.setenv("PTB_ALLOW_EVAL", "1")
    fake_client.results = {"nope": {"ok": False, "error": "ReferenceError: nope is not defined", "line": 1}}
    with pytest.raises(ToolError, match="ReferenceError"):
        pt_eval("nope();")


def test_eval_returns_value(monkeypatch, fake_client):
    monkeypatch.setenv("PTB_ALLOW_EVAL", "1")
    assert pt_eval("return 26;") == {"value": 26}


@pytest.mark.parametrize("path", [
    "ipc.network().getDevice('MCU0')",
    "ipc.network().getDevice('R1').getProcess('FileManager').getFileSystem('Dev:')",
    "ipc.network().getDeviceAt(3).getPortAt(0)",
    "ipc",
])
def test_inspect_accepts_getter_chains(path, fake_client):
    fake_client.results = {"ptb.methods": {"ok": True, "value": ["getName"]}}
    out = pt_inspect(path)
    assert out == {"path": path, "methods": ["getName"]}
    assert fake_client.codes[-1] == f"return ptb.methods({path});"


@pytest.mark.parametrize("path", [
    "ipc.network().getDevice('R1').setPower(false)",
    "ipc.network().getDevice('x');alert(1)",
    "ipc.network().getDevice('a\\')+x+(\\'')",
    "window.webview",
    "ipc.network().removeDevice('R1')",
])
def test_inspect_rejects_non_getters(path, fake_client):
    with pytest.raises(ToolError):
        pt_inspect(path)
    assert fake_client.codes == []


def test_status_installs_outdated_runtime(fake_client):
    fake_client.version = "boot"
    s = pt_status()
    assert s["runtime_ok"] is True and s["runtime_version"] == RUNTIME_VERSION


def test_status_flags_failed_runtime_install(fake_client):
    fake_client.version, fake_client.install_ok = "boot", False
    s = pt_status()
    assert s["runtime_ok"] is False and "Parse error" in s["runtime_error"]
    assert s["expected_runtime"] == RUNTIME_VERSION


def test_tools_install_runtime_before_using_ptb(fake_client):
    fake_client.version = "boot"
    fake_client.results = {"ptb.readNetwork": {"ok": True, "value": {"devices": [], "links": []}}}
    pt_read_network()
    assert fake_client.version == RUNTIME_VERSION and fake_client.codes[-1] == "return ptb.readNetwork();"


def test_status_connected_reports_device_count(fake_client):
    s = pt_status()
    assert s["runtime_ok"] is True and s["device_count"] == 26 and "hint" not in s


def test_status_disconnected_gives_hint(fake_client, monkeypatch):
    monkeypatch.setattr(server, "CONNECT_GRACE_S", 0.1)
    fake_client.connected = False
    s = pt_status()
    assert "Claude Bridge" in s["hint"] and fake_client.codes == []


def test_status_waits_for_first_poll(fake_client, monkeypatch):
    # the bridge starts on the first tool call; PT needs ~1.6 s to find it
    monkeypatch.setattr(server, "CONNECT_GRACE_S", 2.0)
    fake_client.connected = False
    calls = {"n": 0}
    orig = fake_client.status

    def status():
        calls["n"] += 1
        if calls["n"] >= 3:
            fake_client.connected = True
        return orig()

    fake_client.status = status
    s = pt_status()
    assert s["connected"] is True and s["device_count"] == 26


def test_status_gives_up_after_grace(fake_client, monkeypatch):
    monkeypatch.setattr(server, "CONNECT_GRACE_S", 0.3)
    fake_client.connected = False
    import time
    t0 = time.monotonic()
    s = pt_status()
    assert s["connected"] is False and "hint" in s and time.monotonic() - t0 < 1.5


@pytest.mark.parametrize("exc", [ConnectionResetError("reset"), TimeoutError("timed out")])
def test_connection_errors_become_tool_errors(fake_client, exc):
    def boom(code, timeout=30.0):
        raise exc
    fake_client.run = boom
    with pytest.raises(ToolError, match="lost the connection"):
        pt_read_network()


def test_port_in_use_during_run_becomes_tool_error(fake_client):
    from ptbridge.client import PortInUseError

    def busy(code, timeout=30.0):
        raise PortInUseError(54321)
    fake_client.run = busy
    with pytest.raises(ToolError, match="PTB_PORT"):
        pt_read_network()


def test_inspect_rejects_trailing_newline(fake_client):
    with pytest.raises(ToolError):
        pt_inspect("ipc.network()\n")


def test_status_survives_count_failure(fake_client):
    fake_client.results = {"getDeviceCount": {"ok": False, "error": "boom"}}
    s = pt_status()
    assert s["connected"] is True and "boom" in s["device_count_error"]


def test_get_client_is_created_once_under_concurrency(monkeypatch):
    import threading
    import time as _t
    made = []

    class Slow:
        def __init__(self):
            _t.sleep(0.2)
            made.append(self)

    server.set_client(None)
    monkeypatch.setattr(server, "PTClient", Slow)
    threads = [threading.Thread(target=server._get_client) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    server.set_client(None)
    assert len(made) == 1


def test_read_network_calls_runtime(fake_client):
    fake_client.results = {"ptb.readNetwork": {"ok": True, "value": {"devices": [], "links": []}}}
    assert pt_read_network() == {"devices": [], "links": []}


# ---- lab tools ----
from pathlib import Path

from ptbridge.catalog import clear_catalog
from ptbridge.server import pt_lab_build, pt_lab_cancel, pt_lab_status, pt_lab_validate, pt_remove

LABS = Path(__file__).parent.parent / "examples" / "labs"
CATALOG = {"ok": True, "value": {
    "devices": [{"model": "2911", "type": 0}, {"model": "2960-24TT", "type": 1}, {"model": "PC-PT", "type": 8}],
    "modules": [{"model": "HWIC-2T", "type": 2}]}}


def items_ok(n=1):
    return {"ok": True, "value": [{"item": f"i{k}", "ok": True} for k in range(n)]}


@pytest.fixture
def lab_client(fake_client):
    clear_catalog()
    fake_client.results = {"ptb.catalog": CATALOG, "ptb.labDeviceCount": {"ok": True, "value": 0},
                           "ptb.add": items_ok(), "ptb.configure": items_ok()}
    yield fake_client
    clear_catalog()


def test_validate_ok_lists_steps(lab_client):
    r = pt_lab_validate(str(LABS / "ospf-two-routers.lab.yaml"))
    assert r["ok"] is True and [s["name"] for s in r["steps"]] == ["devices", "modules", "links", "ios", "hosts"]


def test_validate_reports_spec_errors(lab_client):
    r = pt_lab_validate("lab: t\ndevices:\n  - {name: R1, model: '2960'}\n")
    assert r["ok"] is False and any("2960-24TT" in e for e in r["errors"])


def test_validate_without_pt_skips_models(fake_client, monkeypatch):
    clear_catalog()
    monkeypatch.setattr(server, "CONNECT_GRACE_S", 0.1)
    fake_client.connected = False
    r = pt_lab_validate(str(LABS / "ospf-two-routers.lab.yaml"))
    assert r["ok"] is True and "not checked" in r["note"] and fake_client.codes == []


def test_build_runs_steps_and_reports(lab_client):
    rep = pt_lab_build(str(LABS / "vlan-router-on-a-stick.lab.yaml"))
    assert rep["state"] == "done" and [s["name"] for s in rep["steps"]] == ["devices", "links", "ios", "hosts"]
    assert any(c.startswith("return ptb.addDevices(") for c in lab_client.codes)


def test_build_new_refuses_non_empty_canvas(lab_client):
    lab_client.results["ptb.labDeviceCount"] = {"ok": True, "value": 5}
    rep = pt_lab_build(str(LABS / "vlan-router-on-a-stick.lab.yaml"))
    assert rep["state"] == "refused" and not any("ptb.addDevices" in c for c in lab_client.codes)


def test_build_spec_error_is_tool_error(lab_client):
    with pytest.raises(ToolError, match="duplicate device name"):
        pt_lab_build("lab: t\ndevices:\n  - {name: R1, model: '2911'}\n  - {name: R1, model: '2911'}\n")


def test_build_apply_skips_existing(lab_client):
    lab_client.results["ptb.readNetwork"] = {"ok": True, "value": {
        "devices": [{"name": "R1"}, {"name": "S1"}], "links": [{"a": "R1:GigabitEthernet0/0", "b": "S1:GigabitEthernet0/1"}]}}
    text = Path(LABS / "vlan-router-on-a-stick.lab.yaml").read_text().replace("mode: new", "mode: apply")
    rep = pt_lab_build(text)
    adds = [c for c in lab_client.codes if c.startswith("return ptb.addDevices(")][0]
    assert '"R1"' not in adds and '"PC1"' in adds and rep["state"] == "done"


def test_status_and_cancel_unknown(lab_client):
    assert pt_lab_status("nope")["state"] == "unknown"
    assert pt_lab_cancel("nope")["state"] == "unknown"


def test_remove_device_and_link(lab_client):
    lab_client.results["ptb.removeDevice"] = {"ok": True, "value": {"ok": True}}
    lab_client.results["ptb.removeLink"] = {"ok": True, "value": {"ok": False, "error": "no port 'x' on R1"}}
    assert pt_remove("R1") == {"ok": True}
    with pytest.raises(ToolError, match="no port"):
        pt_remove("R1", port="x")


def test_pt_cli_returns_output(lab_client):
    from ptbridge.server import pt_cli
    lab_client.results["ptb.deviceType"] = {"ok": True, "value": 0}
    lab_client.results["ptb.cliIos"] = {"ok": True, "value": {"output": "OK\n", "errors": []}}
    assert pt_cli("R1", ["show clock"]) == {"device": "R1", "output": "OK\n", "errors": []}


def test_pt_cli_unknown_device_is_tool_error(lab_client):
    from ptbridge.server import pt_cli
    lab_client.results["ptb.deviceType"] = {"ok": True, "value": None}
    with pytest.raises(ToolError, match="no device named 'R9'"):
        pt_cli("R9", ["show clock"])


# ---- phase 3 tools ----
from ptbridge.ptfile import decrypt_pkt, encrypt_pkt
from ptbridge.server import pt_lab_patch, pt_program


def _pkt(tmp_path, xml):
    p = tmp_path / "lab.pkt"
    p.write_bytes(encrypt_pkt(xml.encode("utf-8")))
    return p


def test_lab_patch_writes_new_copy_and_keeps_original(tmp_path, lab_client):
    from test_patch import LAB, XML
    lab_client.results["ptb.readNetwork"] = {"ok": True, "value": {"links": [], "devices": [
        {"name": "SRV", "ports": [{"name": "Bluetooth", "mac": "1111.2222.3333", "linked": False},
                                  {"name": "FastEthernet0", "mac": "0002.4AE9.16AB", "linked": True}]},
        {"name": "MCU", "ports": [{"name": "FastEthernet0", "mac": "0060.4709.3106", "linked": True}]}]}}
    src = _pkt(tmp_path, XML)
    before = src.read_bytes()
    out = pt_lab_patch(LAB, str(src))
    assert out["patched_path"].endswith("lab.patched.pkt") and src.read_bytes() == before
    xml = decrypt_pkt(open(out["patched_path"], "rb").read()).decode("utf-8")
    assert "<CLIENT_MODE>REMOTE_SERVER</CLIENT_MODE>" in xml
    assert any("registered on SRV" in c for c in out["changes"])


def test_lab_patch_bad_file_is_tool_error(tmp_path, lab_client):
    from test_patch import LAB
    p = tmp_path / "x.pkt"
    p.write_bytes(b"garbage" * 10)
    with pytest.raises(ToolError, match="Packet Tracer file"):
        pt_lab_patch(LAB, str(p))


def test_pt_program_write_and_output(lab_client):
    lab_client.results["ptb.writePrograms"] = {"ok": True, "value": [{"item": "MCU P", "ok": True}]}
    lab_client.results["ptb.programOutput"] = {"ok": True, "value": "hello\n"}
    assert pt_program("MCU", "write", project="P", file="main.py", text="print(1)")["ok"] is True
    assert '"main.py": "print(1)"' in [c for c in lab_client.codes if "writePrograms" in c][-1]
    assert pt_program("MCU", "output") == {"device": "MCU", "output": "hello\n"}


def test_pt_program_write_needs_text(lab_client):
    with pytest.raises(ToolError, match="project, file and text"):
        pt_program("MCU", "write", project="P")


def test_read_macs_hosts_and_gateway_ports(fake_client):
    net = {"devices": [
        {"name": "PC", "ports": [{"name": "Bluetooth", "mac": "0000.0000.0001", "linked": False},
                                 {"name": "GigabitEthernet0", "mac": "0060.4709.3106", "linked": True}]},
        {"name": "R1", "ports": [{"name": "GigabitEthernet0/0", "mac": "000A.F389.D001", "linked": True},
                                 {"name": "GigabitEthernet0/1", "mac": "000A.F389.D002", "linked": True}]}]}
    fake_client.results["ptb.readNetwork()"] = {"ok": True, "value": net}
    macs, port_macs = server._read_macs({"PC"}, {"R1:GigabitEthernet0/0", "R1:GigabitEthernet0/9"})
    assert macs == {"PC": "0060.4709.3106"}
    assert port_macs == {"R1:GigabitEthernet0/0": "000A.F389.D001"}


def test_read_macs_prefers_the_wired_port(fake_client):
    # live PT 9: a Webcam's Wireless0 reports a link too; the cabled GigabitEthernet3 is its data port
    net = {"devices": [{"name": "CAM", "ports": [
        {"name": "Wireless0", "mac": "0040.0B10.B718", "linked": True},
        {"name": "GigabitEthernet3", "mac": "0002.1674.4814", "linked": True},
        {"name": "Bluetooth", "mac": "00E0.8FAE.559B", "linked": False}]}]}
    fake_client.results["ptb.readNetwork()"] = {"ok": True, "value": net}
    macs, _ = server._read_macs({"CAM"}, set())
    assert macs == {"CAM": "0002.1674.4814"}


def test_lab_patch_never_overwrites_an_existing_patched_file(tmp_path, lab_client):
    from test_patch import LAB, XML
    lab_client.results["ptb.readNetwork"] = {"ok": True, "value": {"links": [], "devices": [
        {"name": "SRV", "ports": [{"name": "FastEthernet0", "mac": "0002.4AE9.16AB", "linked": True}]},
        {"name": "MCU", "ports": [{"name": "FastEthernet0", "mac": "0060.4709.3106", "linked": True}]}]}}
    src = _pkt(tmp_path, XML)
    first = pt_lab_patch(LAB, str(src))["patched_path"]
    saved = open(first, "rb").read()                      # the user kept working in it and saved
    second = pt_lab_patch(LAB, str(src))["patched_path"]
    assert second != first and second.endswith("lab.patched-2.pkt")
    assert open(first, "rb").read() == saved


def test_validate_reports_manual_steps(monkeypatch):
    monkeypatch.setattr(server, "_connected", lambda: False)
    out = server.pt_lab_validate("lab: t\ndevices:\n  - {name: PC, model: PC-PT}\nmanual_steps: [open the browser]\n")
    assert out["ok"] and out["manual_steps"] == ["open the browser"]


def test_check_result_carries_hint(fake_client):
    fake_client.results["ptb.wirelessStatus"] = {"ok": True, "value": {
        "aps": [{"device": "AP", "ssid": "Home", "macs": ["0060.47AD.2A8C"]}],
        "clients": [{"device": "PH", "ssid": "Home", "ap_mac": None}]}}
    lab = ("lab: t\ndevices:\n  - {name: AP, model: AccessPoint-PT}\n  - {name: PH, model: SMARTPHONE-PT}\n"
           "wireless:\n  access_points: {AP: {ssid: Home}}\n  clients: {PH: {ssid: Home}}\n")
    r = server.pt_lab_check(lab)
    assert r["unassociated_clients"] == [{"device": "PH", "problem": "not associated"}] and r["checked"] == 1
    assert "patched file" in r["note"]
    assert any('ptb.wirelessStatus(["AP", "PH"])' in c for c in fake_client.codes)
