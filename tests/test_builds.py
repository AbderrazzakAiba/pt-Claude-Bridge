import threading
import time

from ptbridge.builds import BuildRunner
from ptbridge.planner import Step


def step(name, n=1):
    items = [{"name": f"{name}{i}"} for i in range(n)]
    return Step(name, items, f"return ptb.x_{name}();")


def ok_items(code):
    n = 1
    return {"ok": True, "value": [{"item": f"i{k}", "ok": True} for k in range(n)]}


class FakeRun:
    def __init__(self, answers=None, delay=0.0):
        self.answers = answers or {}
        self.delay = delay
        self.calls = []

    def __call__(self, code, timeout=30.0):
        self.calls.append(code)
        if self.delay:
            time.sleep(self.delay)
        for key, ans in self.answers.items():
            if key in code:
                return ans
        return ok_items(code)


STEPS = [step("devices"), step("links"), step("ios")]


def test_build_new_refuses_non_empty_canvas():
    run = FakeRun()
    r = BuildRunner(run)
    bid = r.start("lab", STEPS, mode="new", device_count=3)
    rep = r.wait(bid, 2)
    assert rep["state"] == "refused" and "not empty" in rep["reason"] and run.calls == []


def test_successful_build_reports_steps():
    r = BuildRunner(FakeRun())
    rep = r.wait(r.start("lab", STEPS, mode="new", device_count=0), 5)
    assert rep["state"] == "done" and [s["name"] for s in rep["steps"]] == ["devices", "links", "ios"]
    assert all(s["ok"] for s in rep["steps"])


def test_report_marks_failed_items():
    bad = {"ok": True, "value": [{"item": "R1:g0/0 - S1:G0/1", "ok": False, "error": "no port 'g0/0' on R1"}]}
    r = BuildRunner(FakeRun({"x_links": bad}))
    rep = r.wait(r.start("lab", STEPS, mode="new", device_count=0), 5)
    links = rep["steps"][1]
    assert links["ok"] is False and links["items"][0]["error"].startswith("no port")
    assert rep["state"] == "done_with_errors" and rep["steps"][2]["name"] == "ios"  # later steps still run


def test_build_stops_on_timeout_without_retry():
    timeout = {"ok": False, "error": "timeout: the job was delivered to Packet Tracer but no result came back; it may have run."}
    run = FakeRun({"x_links": timeout})
    r = BuildRunner(run)
    rep = r.wait(r.start("lab", STEPS, mode="new", device_count=0), 5)
    assert rep["state"] == "failed" and "may have run" in rep["steps"][1]["error"]
    assert sum("x_links" in c for c in run.calls) == 1
    assert [s["name"] for s in rep["steps"]] == ["devices", "links"]


def test_cancel_stops_before_next_step():
    run = FakeRun(delay=0.4)
    r = BuildRunner(run)
    bid = r.start("lab", STEPS, mode="new", device_count=0)
    time.sleep(0.1)
    r.cancel(bid)
    rep = r.wait(bid, 5)
    assert rep["state"] == "cancelled" and len(rep["steps"]) == 1


def test_long_build_returns_while_running():
    r = BuildRunner(FakeRun(delay=0.5))
    bid = r.start("lab", STEPS, mode="new", device_count=0)
    rep = r.wait(bid, 0.2)
    assert rep["state"] == "running" and rep["build_id"] == bid
    assert r.wait(bid, 5)["state"] == "done"


def test_unknown_build_id():
    r = BuildRunner(FakeRun())
    assert r.status("nope")["state"] == "unknown"


def test_step_timeout_scales_with_items():
    seen = []

    def run(code, timeout=30.0):
        seen.append(timeout)
        return {"ok": True, "value": []}

    r = BuildRunner(run)
    r.wait(r.start("lab", [step("ios", 50)], mode="new", device_count=0), 5)
    assert seen == [120]


def test_exception_in_run_marks_build_failed():
    def boom(code, timeout=30.0):
        raise ConnectionResetError("owner died")
    r = BuildRunner(boom)
    rep = r.wait(r.start("lab", STEPS, mode="new", device_count=0), 3)
    assert rep["state"] == "failed" and "owner died" in rep["steps"][0]["error"]
    assert "may have run" in rep["steps"][0]["error"]


def test_second_build_refused_while_running():
    r = BuildRunner(FakeRun(delay=0.4))
    first = r.start("lab", STEPS, mode="new", device_count=0)
    second = r.wait(r.start("lab2", STEPS, mode="new", device_count=0), 1)
    assert second["state"] == "refused" and first in second["reason"]
    assert r.wait(first, 5)["state"] == "done"


def test_ios_step_timeout_counts_lines():
    seen = []

    def run(code, timeout=30.0):
        seen.append(timeout)
        return {"ok": True, "value": []}

    ios = Step("ios", [{"device": f"R{i}", "lines": ["x"] * 300} for i in range(3)], "return ptb.configureIos([]);")
    r = BuildRunner(run)
    r.wait(r.start("lab", [ios], mode="new", device_count=0), 5)
    assert seen[0] >= 20 + 0.2 * 900
