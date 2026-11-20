import time

from conftest import http_call


def test_job_roundtrip(bridge, fake_pt):
    assert bridge.submit("return 42;", timeout=5) == {"ok": True, "value": 42}


def test_timed_out_job_is_dropped(bridge):
    r = bridge.submit("return 1;", timeout=0.5)
    assert r["ok"] is False and "timeout" in r["error"]
    assert bridge.status()["queue"] == 0


def test_rejects_bad_token(bridge):
    assert http_call(bridge.port, "GET", "/status", token="wrong").status == 403


def test_rejects_foreign_host(bridge):
    r = http_call(bridge.port, "GET", "/status", host=f"evil.example:{bridge.port}")
    assert r.status == 403


def test_rejected_run_does_not_queue(bridge):
    http_call(bridge.port, "POST", "/run?timeout=0.2", b"return 1;", token="wrong")
    assert bridge.status()["queue"] == 0


def test_run_endpoint_and_status_version(bridge, fake_pt):
    assert http_call(bridge.port, "POST", "/run?timeout=5", b"return 1;").json()["ok"] is True
    assert bridge.status()["runtime_version"] == "0.1.0"
    assert bridge.status()["connected"] is True


def test_options_preflight_has_cors(bridge):
    r = http_call(bridge.port, "OPTIONS", "/result")
    assert r.status == 204 and r.headers["Access-Control-Allow-Origin"] == "*"


def test_not_connected_without_polls(bridge):
    s = bridge.status()
    assert s["connected"] is False and s["last_poll_age"] is None


def test_late_result_is_discarded(bridge):
    from ptbridge.jobs import encode_hex
    r = http_call(bridge.port, "POST", "/result?id=unknown", encode_hex('{"ok":true}').encode())
    assert r.status == 200
    time.sleep(0.05)
    assert bridge._results == {}


def test_delivered_but_slow_job_says_it_may_have_run(bridge):
    from fake_pt import FakePT
    from conftest import TOKEN

    def slow(code):
        time.sleep(1.5)
        return {"ok": True, "value": 1}

    pt = FakePT(f"http://127.0.0.1:{bridge.port}", TOKEN, slow).start()
    try:
        r = bridge.submit("return 1;", timeout=0.7)
        assert r["ok"] is False and "may have run" in r["error"]
    finally:
        pt.stop()


def test_never_delivered_job_says_pt_did_not_answer(bridge):
    r = bridge.submit("return 1;", timeout=0.3)
    assert "did not answer" in r["error"] and "may have run" not in r["error"]
