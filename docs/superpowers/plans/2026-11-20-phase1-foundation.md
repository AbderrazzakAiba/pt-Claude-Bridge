# PT Claude Bridge — Phase 1 (Foundation) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A working connection Claude ⇄ Packet Tracer 9 through our own `.pts` extension and a Python MCP server exposing `pt_status`, `pt_inspect`, `pt_eval`, `pt_read_network`.

**Architecture:** The MCP server (stdio) starts an in-process HTTP bridge on `127.0.0.1`. Our PT extension's webview long-polls the bridge for jobs, hands each job to the extension's Script Engine (`$se('ptbRunJob', …)`), which runs it with a small `ptb` runtime and posts the result back through the webview. A second MCP process forwards its jobs to the process that owns the port.

**Tech Stack:** Python ≥ 3.11 (3.13 installed), `mcp` SDK (FastMCP, stdio), stdlib `http.server`/`threading`, pytest; PT 9 Script Module (JavaScript + HTML webview).

**Spec:** `docs/design/2026-11-20-pt-claude-bridge-design.md` (sections 2, 6, 8, 10, 11, 13 phase 1, 14.1–14.2). Reference spike: `spike/bridge.py`, `spike/pt.py`.

## Global Constraints

- Bind `127.0.0.1` only; default port `54321`, override with env `PTB_PORT`.
- Reject any request whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>` (403).
- Every bridge endpoint requires query param `t=<token>`, compared with `hmac.compare_digest`.
- Token: `secrets.token_urlsafe(24)`, stored in `%APPDATA%\pt-claude-bridge\token`, never logged, never returned by a tool.
- CORS headers on every response: `Access-Control-Allow-Origin: *`, methods `GET, POST, OPTIONS`, headers `Content-Type`; `OPTIONS` → 204.
- Results travel as hex of UTF-16 code units (4 hex digits per char), decoded to JSON `{ok: bool, value?: any, error?: str, line?: int}`.
- `pt_eval` disabled unless env `PTB_ALLOW_EVAL=1`.
- Runtime version constant: `0.1.0` (Python `RUNTIME_VERSION`, JS `ptb.version`); mismatch is reported by `pt_status`.
- Runtime dependencies: `mcp` only in phase 1 (stdlib otherwise). No outbound network.
- PT device types are read from PT (`device.getType()`), never from Builder's table.
- Code, identifiers, commits in English.

## Review Focus

1. **PT closed or extension window closed mid-job** → the tool returns a clear timeout error within its timeout, and the undelivered job is removed so it does not run later in a fresh session. (Task 4 test `test_timed_out_job_is_dropped`.)
2. **Non-ASCII and large results** (Arabic device names, 450 KB `serializeToXml`) → round-trip exactly. (Task 3 test `test_roundtrip_arabic_and_large`.)
3. **Request without token or with a foreign Host header** (DNS rebinding from a browser) → 403, job queue untouched. (Task 4 tests `test_rejects_bad_token`, `test_rejects_foreign_host`.)
4. **Port already used by an unrelated program** → server fails with an explicit message naming `PTB_PORT`, instead of "forwarding" to a stranger. (Task 5 test `test_port_used_by_stranger_raises`.)
5. **A job that throws or has a syntax error** → `{ok:false,error}` returned, no PT modal dialog, no hang. (Task 7 live check step; Python side Task 6 test `test_eval_error_is_reported`.)

---

## File structure

```
D:\pt-Claude-Bridge\
  pyproject.toml            package "ptbridge", console script "ptbridge"
  .gitignore                .venv/, __pycache__/, *.token, spike/.token, spike/*.out
  src/ptbridge/
    __init__.py
    __main__.py             python -m ptbridge → server.main()
    config.py               port, data dir, token, RUNTIME_VERSION
    jobs.py                 job message encoding, result hex decoding
    bridge.py               HTTP bridge: queue, long-poll, results, security
    client.py               PTClient: owner vs forwarder, run(), status()
    server.py               FastMCP tools
  extension/
    main.js                 Script Engine: menu, window, ptbRunJob
    runtime.js              ptb runtime (version, readNetwork, methods)
    interface/index.html    webview UI
    interface/interface.js  poll loop, token, status, ptbPostResult
  docs/extension-assembly.md  how to build/install the .pts (written from Task 1 reality)
  tests/
    test_config.py  test_jobs.py  test_bridge.py  test_client.py  test_server.py
    fake_pt.py              FakePT: thread that polls a bridge like the extension
```

---

### Task 1: Feasibility — assemble our own `.pts` in PT 9

Decides the path (design 14.2). Done with the user at the PT GUI. Uses the running spike server.

**Files:**
- Create: `extension/main.js`, `extension/interface/index.html`, `extension/interface/interface.js` (minimal versions)
- Create: `docs/extension-assembly.md`

**Interfaces:**
- Consumes: spike protocol (`spike/bridge.py`): `GET /next?t=` returns JS for `$se('runCode', js)`.
- Produces: proof that a module we author loads in PT and talks to the bridge; the exact assembly steps.

- [ ] **Step 1: Write the minimal module**
  - `main.js`: like Builder's `main.js`/`window.js` pattern — `main()` inserts menu item `"Claude Bridge (test)"` in `ipc.appWindow().getMenuBar().getExtensionsPopupMenu()`, opens `webViewManager.createWebView("Claude Bridge", "this-sm:index.html", 420, 320)`; defines `runCode(scriptText)` that runs `new Function(scriptText)()` inside try/catch (no message box); `cleanUp()` removes the menu item.
  - `index.html` + `interface.js`: a token text box (value saved with `$putData("token", …)`, restored with `$getData("token")`), a status line, and the spike's poll loop (`GET http://127.0.0.1:54321/next?t=<token>` → `$se('runCode', text)`).
- [ ] **Step 2: Assemble with the user.** Ask the user to open *Extensions > Scripting > Configure PT Script Modules > New*, share a screenshot of each dialog, and guide them to add the three files and save as `extension/dist/claude-bridge-test.pts`. Record every click in `docs/extension-assembly.md`.
- [ ] **Step 3: Verify.** User closes Builder's window, opens *Extensions > Claude Bridge (test)*, pastes the token from `spike/.token`.
  Run: `python spike/pt.py eval "return ipc.network().getDeviceCount();"`
  Expected: `{"ok": true, "value": <number>}`.
- [ ] **Step 4: Decide.** Pass → continue with Task 2. Fail (PT cannot author/save a module) → stop, record the failure in `docs/extension-assembly.md`, and revise this plan for the Builder-bootstrap fallback (design 14.2) before continuing.
- [ ] **Step 5: Commit** (after `git init` with `.gitignore` from the file structure)

```bash
git init
git add .gitignore extension docs/extension-assembly.md docs/design docs/superpowers
git commit -m "feat: minimal PT script module proven loadable"
```

---

### Task 2: Package scaffold and config

**Files:**
- Create: `pyproject.toml`, `src/ptbridge/__init__.py`, `src/ptbridge/__main__.py`, `src/ptbridge/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `def port() -> int` — `int(os.environ.get("PTB_PORT", "54321"))`, read at call time
  - `RUNTIME_VERSION: str = "0.1.0"`
  - `def data_dir() -> Path` — `%APPDATA%\pt-claude-bridge` (fallback `~/.pt-claude-bridge`), created if missing
  - `def load_or_create_token(path: Path | None = None) -> str` — default path `data_dir()/"token"`; reuses existing non-empty file

- [ ] **Step 1: Set up the venv** — `python -m venv .venv` then `.venv\Scripts\pip install -e .[dev]` (`[dev]` = pytest). Expected: install succeeds.
- [ ] **Step 2: Write failing tests**

```python
def test_token_is_created_then_reused(tmp_path):
    p = tmp_path / "token"
    t1 = load_or_create_token(p)
    assert len(t1) >= 32 and p.read_text().strip() == t1
    assert load_or_create_token(p) == t1

def test_port_env_override(monkeypatch):
    monkeypatch.setenv("PTB_PORT", "55000")
    assert port() == 55000
```
- [ ] **Step 3: Run** `.venv\Scripts\pytest tests/test_config.py -v` → FAIL (import error).
- [ ] **Step 4: Implement `config.py`** per Interfaces.
- [ ] **Step 5: Run** → PASS.
- [ ] **Step 6: Commit** `git commit -m "feat: package scaffold and config"`

---

### Task 3: Job encoding and result decoding

**Files:**
- Create: `src/ptbridge/jobs.py`
- Test: `tests/test_jobs.py`

**Interfaces:**
- Produces:
  - `def new_job_id() -> str` — `uuid.uuid4().hex`
  - `def encode_job(job_id: str, code: str) -> str` — JSON text `{"id": job_id, "code": code}` (what `/next` returns)
  - `def encode_hex(text: str) -> str` — 4 lowercase hex digits per UTF-16 code unit (mirror of the JS side; used by tests and FakePT)
  - `def decode_result(hex_text: str) -> dict` — hex → text → `json.loads`; any failure → `{"ok": False, "error": "bad result encoding"}`

- [ ] **Step 1: Write failing tests**

```python
def test_roundtrip_arabic_and_large():
    payload = json.dumps({"ok": True, "value": "راوتر R1 " + "x" * 450_000})
    assert decode_result(encode_hex(payload)) == json.loads(payload)

def test_bad_hex_is_reported():
    assert decode_result("zz12") == {"ok": False, "error": "bad result encoding"}

def test_encode_job_is_json():
    assert json.loads(encode_job("abc", "return 1;")) == {"id": "abc", "code": "return 1;"}
```
  Note: `encode_hex` must encode UTF-16 *code units* (surrogate pairs for emoji), matching JS `charCodeAt`.
- [ ] **Step 2: Run** `pytest tests/test_jobs.py -v` → FAIL.
- [ ] **Step 3: Implement** per Interfaces (`text.encode("utf-16-be").hex()` gives code units; decode with `bytes.fromhex(...).decode("utf-16-be")`).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: job and result encoding"`

---

### Task 4: HTTP bridge

**Files:**
- Create: `src/ptbridge/bridge.py`, `tests/fake_pt.py`
- Test: `tests/test_bridge.py`

**Interfaces:**
- Consumes: `config.port`, `jobs.*`
- Produces:
  - `class Bridge(token: str, host: str = "127.0.0.1", port: int | None = None, hold_seconds: float = 8.0)`
    - `start() -> None` — binds (raises `OSError` if port busy), serves in a daemon thread
    - `stop() -> None`
    - `submit(code: str, timeout: float = 30.0) -> dict` — queue job, wait for result; on timeout remove the job if still queued and return `{"ok": False, "error": "timeout: Packet Tracer did not answer. Is PT open with the Claude Bridge window?"}`
    - `status() -> dict` — `{"connected": bool, "queue": int, "last_poll_age": float | None, "runtime_version": str | None}`; connected = a poll seen within 30 s
  - HTTP endpoints (all need `t`, Host check, CORS):
    - `GET /next?t=&v=<runtime version>` — long-poll up to `hold_seconds`; body = `encode_job(...)` or empty; records `v` and poll time; if the write fails, re-insert the job at the queue head
    - `POST /result?t=&id=` — body hex; stores `decode_result` under `id`; results for unknown/expired ids are discarded
    - `POST /run?t=&timeout=` — body = JS; returns `submit()` JSON (used by forwarders)
    - `GET /status?t=` — `status()` JSON
  - `tests/fake_pt.py`: `class FakePT(base_url: str, token: str, handler: Callable[[str], dict], version: str = "0.1.0")` with `start()/stop()`; polls `/next`, calls `handler(code)`, posts `encode_hex(json.dumps(result))` to `/result`.

- [ ] **Step 1: Write failing tests** (use a free port per test, e.g. bind `port=0` is not possible for the Host check, so pick `55xxx` via a helper that finds a free port)

```python
def test_job_roundtrip(bridge, fake_pt):          # fake handler returns {"ok":True,"value":42}
    assert bridge.submit("return 42;", timeout=5) == {"ok": True, "value": 42}

def test_timed_out_job_is_dropped(bridge):        # no FakePT running
    r = bridge.submit("return 1;", timeout=0.5)
    assert r["ok"] is False and "timeout" in r["error"]
    assert bridge.status()["queue"] == 0

def test_rejects_bad_token(bridge):
    assert http_get(bridge, "/status", token="wrong").status == 403

def test_rejects_foreign_host(bridge):
    assert http_get(bridge, "/status", host="evil.example:%d" % bridge.port).status == 403

def test_run_endpoint_and_status_version(bridge, fake_pt):
    assert http_post(bridge, "/run", b"return 1;").json()["ok"] is True
    assert bridge.status()["runtime_version"] == "0.1.0"

def test_options_preflight_has_cors(bridge):
    r = http_options(bridge, "/result")
    assert r.status == 204 and r.headers["Access-Control-Allow-Origin"] == "*"
```
- [ ] **Step 2: Run** `pytest tests/test_bridge.py -v` → FAIL.
- [ ] **Step 3: Implement `bridge.py`** — `ThreadingHTTPServer`, one `threading.Condition` guarding `queue: list[tuple[id, payload]]` and `results: dict`; port logic carried over from `spike/bridge.py` (incl. requeue on dropped poll). Never log the token: log path only.
- [ ] **Step 4: Run** → PASS (all six).
- [ ] **Step 5: Commit** `git commit -m "feat: hardened HTTP bridge"`

---

### Task 5: PTClient — owner or forwarder

**Files:**
- Create: `src/ptbridge/client.py`
- Test: `tests/test_client.py`

**Interfaces:**
- Consumes: `Bridge`, `config.load_or_create_token`, `config.port`
- Produces:
  - `class PortInUseError(RuntimeError)` — message: `"Port {port} is used by another program. Set PTB_PORT to a free port (and restart PT's Claude Bridge window)."`
  - `class PTClient(token: str | None = None, port: int | None = None)`
    - `role: Literal["owner", "forwarder"]`
    - `run(code: str, timeout: float = 30.0) -> dict`
    - `status() -> dict` — bridge status plus `"role"`
    - `close() -> None` — owner stops its bridge; forwarder does nothing
  - Startup: try `Bridge.start()`; on `OSError`, `GET /status` with our token: HTTP 200 + JSON → forwarder; anything else → `PortInUseError`.
  - Forwarder `run`: `POST /run`; on connection refused, try to become owner once, then `submit`.

- [ ] **Step 1: Write failing tests**

```python
def test_first_is_owner_second_forwards(tmp_token, free_port, fake_pt_factory):
    a = PTClient(tmp_token, free_port); b = PTClient(tmp_token, free_port)
    fake_pt_factory(free_port)                       # FakePT answers {"ok":True,"value":"x"}
    assert (a.role, b.role) == ("owner", "forwarder")
    assert b.run("return 'x';", timeout=5)["value"] == "x"

def test_port_used_by_stranger_raises(free_port):
    with plain_socket_listening(free_port):          # not a ptbridge
        with pytest.raises(PortInUseError, match="PTB_PORT"):
            PTClient("tok", free_port)

def test_forwarder_takes_over_when_owner_stops(tmp_token, free_port, fake_pt_factory):
    a = PTClient(tmp_token, free_port); b = PTClient(tmp_token, free_port)
    a.close(); fake_pt_factory(free_port)
    assert b.run("return 1;", timeout=5)["ok"] is True and b.role == "owner"
```
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat: PT client with forwarding"`

---

### Task 6: MCP server and tools

**Files:**
- Create: `src/ptbridge/server.py`
- Modify: `src/ptbridge/__main__.py` (call `server.main()`), `pyproject.toml` (`[project.scripts] ptbridge = "ptbridge.server:main"`)
- Test: `tests/test_server.py`

**Interfaces:**
- Consumes: `PTClient`, `RUNTIME_VERSION`
- Produces (FastMCP server name `"packet-tracer"`, client created lazily on first tool call so a busy port does not crash startup):
  - `pt_status() -> dict` — `client.status()` + `"expected_runtime": RUNTIME_VERSION` + `"runtime_ok": bool` + `"device_count"` (via `return ipc.network().getDeviceCount();` when connected) + a `"hint"` string when not connected (open PT → Extensions > Claude Bridge).
  - `pt_inspect(path: str) -> dict` — `path` must match `INSPECT_PATH_RE` and every called method name must start with `get`; runs `return ptb.methods(<path>);` → `{"path", "methods": [...]}`; invalid path → error naming the allowed form.
    `INSPECT_PATH_RE = r"^ipc(\.get\w*\((\s*('[^'\\]*'|\d+)\s*(,\s*('[^'\\]*'|\d+)\s*)*)?\)|\.(network|appWindow|simulation|systemFileManager)\(\))*$"`
  - `pt_eval(code: str, timeout: float = 30) -> dict` — if `os.environ.get("PTB_ALLOW_EVAL") != "1"` → error `"pt_eval is disabled. Set PTB_ALLOW_EVAL=1 in the MCP server env to enable."`
  - `pt_read_network() -> dict` — runs `return ptb.readNetwork();`
  - Tool results with `ok: false` are raised as tool errors carrying PT's message and line.
  - `def main() -> None` — `mcp.run()` (stdio)

- [ ] **Step 1: Write failing tests** (inject a fake client via a module-level `set_client()` hook)

```python
def test_eval_disabled_by_default(monkeypatch):
    monkeypatch.delenv("PTB_ALLOW_EVAL", raising=False)
    with pytest.raises(ToolError, match="PTB_ALLOW_EVAL"): pt_eval("return 1;")

def test_eval_error_is_reported(monkeypatch, fake_client):   # fake returns ok:false
    monkeypatch.setenv("PTB_ALLOW_EVAL", "1")
    with pytest.raises(ToolError, match="ReferenceError"): pt_eval("nope();")

@pytest.mark.parametrize("path", ["ipc.network().getDevice('MCU0')",
    "ipc.network().getDevice('R1').getProcess('FileManager').getFileSystem('Dev:')"])
def test_inspect_accepts_getter_chains(path, fake_client):
    assert pt_inspect(path)["path"] == path

@pytest.mark.parametrize("path", ["ipc.network().getDevice('R1').setPower(false)",
    "ipc.network().getDevice('x');alert(1)", "window.webview"])
def test_inspect_rejects_non_getters(path, fake_client):
    with pytest.raises(ToolError): pt_inspect(path)

def test_status_flags_runtime_mismatch(fake_client_version_009):
    assert pt_status()["runtime_ok"] is False
```
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `pytest -v` (whole suite) → PASS.
- [ ] **Step 5: Register with Claude Code**

```bash
claude mcp add --scope user packet-tracer -- "D:\pt-Claude-Bridge\.venv\Scripts\python.exe" -m ptbridge
```
  Expected: `claude mcp list` shows `packet-tracer` (connected).
- [ ] **Step 6: Commit** `git commit -m "feat: MCP server with status, inspect, eval, read_network"`

---

### Task 7: Extension v1 with `ptb` runtime, live verification

**Files:**
- Modify: `extension/main.js`, `extension/interface/index.html`, `extension/interface/interface.js` (from Task 1)
- Create: `extension/runtime.js`
- Modify: `docs/extension-assembly.md` (rebuild/re-install steps), `README.md` (create: install + register + use)

**Interfaces:**
- Consumes: bridge HTTP protocol (Task 4), `RUNTIME_VERSION = "0.1.0"`
- Produces (PT side):
  - Webview polls `GET /next?t=<token>&v=<ptb.version>`; non-empty body → `$se('ptbRunJob', body)`.
  - Script Engine `ptbRunJob(jobJson)`: parse `{id, code}`; `new Function("ptb", code)(ptb)` inside try/catch (syntax errors included, never a message box); result → `ptb._post(id, {ok, value|error, line})` which hex-encodes and calls the webview's `ptbPostResult(id, hex)` via `evaluateJavaScriptAsync`.
  - Webview `ptbPostResult(id, hex)`: `POST /result?t=&id=` with the hex body.
  - `ptb.version = "0.1.0"`; `ptb.methods(obj) -> string[]` (for-in, minus `_parser`/event plumbing); `ptb.readNetwork() -> {devices: [{name, model, type, x, y, ports: [{name, ip, mask, linked: bool}]}], links: [{a: "Dev:Port", b: "Dev:Port"}]}` — discover the link-reading methods first with `pt_inspect` on a port object (`…getPortAt(0)`); if no link API exists, return `links: []` and note it in README.
  - UI: status dot (green = polled OK in last 10 s, yellow = retrying, red = token missing), token box, last 20 job lines (job id prefix + ok/error), Pause toggle.

- [ ] **Step 1: Discover link API** — with Task 1's test extension still installed and `PTB_ALLOW_EVAL=1`, call `pt_inspect("ipc.network().getDevice('Router2').getPortAt(0)")`; note the methods used for `readNetwork` links.
- [ ] **Step 2: Implement** the files per Interfaces.
- [ ] **Step 3: Re-assemble the `.pts`** following `docs/extension-assembly.md` → `extension/dist/claude-bridge.pts`; user removes the test module and adds this one.
- [ ] **Step 4: Live checks** (PT open on a **copy** of the smart-home lab, our window open, Builder window closed):
  - `pt_status` → `connected: true, runtime_ok: true, device_count: 26`
  - `pt_read_network` → 26 devices incl. `MCU0 | MCU-PT | 36`; Router2 port IPs present
  - `pt_inspect("ipc.network().getDevice('MCU0')")` → list contains `runProject`
  - `pt_eval("throw new Error('boom');")` → tool error containing `boom`, no PT dialog
  - `pt_eval("return (;")` → tool error (syntax), no PT dialog
  - Close our PT window, call `pt_eval("return 1;", timeout=3)` → timeout error; reopen window, `pt_status` → connected and the old job did **not** run
  - Start a second Claude Code session; its `pt_status` shows `role: forwarder` and works
- [ ] **Step 5: Retire the spike** — stop `spike/bridge.py`; add `spike/README.md` ("throwaway spike, superseded by src/ptbridge; kept for reference").
- [ ] **Step 6: Commit**

```bash
git add extension src docs README.md spike/README.md
git commit -m "feat: PT extension v1 with ptb runtime; phase 1 complete"
```
