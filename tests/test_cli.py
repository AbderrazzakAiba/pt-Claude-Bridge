import pytest

from ptbridge.cli import CliError, run_cli


class FakePT:
    def __init__(self, dtype, reads=None):
        self.dtype, self.reads, self.calls = dtype, list(reads or []), []

    def __call__(self, code, timeout=30.0):
        self.calls.append(code)
        if "ptb.deviceType" in code:
            return {"ok": True, "value": self.dtype}
        if "ptb.cliIos" in code:
            return {"ok": True, "value": {"output": "R1#show clock\n12:00\n", "errors": []}}
        if "ptb.hostCmdStart" in code:
            return {"ok": True, "value": {"offset": 10}}
        if "ptb.hostCmdRead" in code:
            return {"ok": True, "value": self.reads.pop(0) if self.reads else {"text": "...", "done": False}}
        return {"ok": False, "error": "unexpected"}


def test_ios_single_job():
    pt = FakePT(0)
    r = run_cli(pt, "R1", ["show clock"])
    assert r["output"].endswith("12:00\n") and r["errors"] == []
    assert sum("ptb.cliIos" in c for c in pt.calls) == 1


def test_host_polls_until_prompt():
    pt = FakePT(8, reads=[{"text": "Pinging", "done": False}, {"text": "Pinging\nReply from 10.0.0.1\n", "done": True}])
    r = run_cli(pt, "PC1", ["ping 10.0.0.1"], poll_s=0.01)
    assert "Reply from" in r["output"] and r["errors"] == []


def test_host_timeout_reported():
    pt = FakePT(8)
    r = run_cli(pt, "PC1", ["ping 10.9.9.9"], timeout=0.1, poll_s=0.02)
    assert any("timeout waiting for the prompt" in e["error"] for e in r["errors"])


def test_host_runs_each_command():
    pt = FakePT(8, reads=[{"text": "a", "done": True}, {"text": "b", "done": True}])
    r = run_cli(pt, "PC1", ["ipconfig", "arp -a"], poll_s=0.01)
    assert r["output"] == "a\nb" and sum("ptb.hostCmdStart" in c for c in pt.calls) == 2


def test_unknown_device_error():
    with pytest.raises(CliError, match="no device named 'R9'"):
        run_cli(FakePT(None), "R9", ["show clock"])


def test_command_args_are_json_quoted():
    pt = FakePT(0)
    run_cli(pt, "R1", ['banner motd #"x"#'], mode="global")
    assert '["banner motd #\\"x\\"#"]' in pt.calls[-1] and '"global"' in pt.calls[-1]
