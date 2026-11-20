# PT Claude Bridge — Phase 2 (Core labs) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Claude builds a complete routing/switching lab from one `lab.yaml` (devices, modules, cables, IOS, host IPs) into PT 9 with a per-step report, and verifies it through device CLIs.

**Architecture:** A pydantic spec model validates `lab.yaml`; a pure-Python planner turns it into ordered steps, each one bridge job calling batch functions of the `ptb` runtime, which reports per item. Builds run in a background thread (`build_id`, status, cancel). The `ptb` runtime moves from the `.pts` into the Python package and is installed into PT by the server on connect (one last `.pts` rebuild).

**Tech Stack:** Python 3.13, `mcp` 2.x (`MCPServer`), `pydantic` (already a dependency of `mcp`), `pyyaml`, pytest, Node (tests of the JS runtime against a fake `ipc`).

**Spec:** `docs/design/2026-11-20-pt-claude-bridge-design.md` (sections 9, 10, 13 phase 2, 14.2–14.4). Phase 1 plan: `docs/superpowers/plans/2026-11-20-phase1-foundation.md`.

## Global Constraints

- All phase 1 constraints still hold (127.0.0.1, token, Host check, `pt_eval` gate, no File Operations privilege).
- Model → PT type ids come **only** from PT's catalog: `ipc.hardwareFactory().devices().getAvailableDeviceAt(i).getModel()/getType()` (172 models in PT 9.0.1). Never from Builder's table.
- Link type ids (verified in PT 9): `straight 8100, cross 8101, roll 8102, fiber 8103, phone 8104, cable 8105, serial 8106, auto 8107, console 8108, wireless 8109, coaxial 8110, octal 8111, cellular 8112, usb 8113, custom_io 8114`.
- IOS lines go through `device.enterCommand(line, mode)`, which returns `{first: status, second: output}` synchronously; an IOS error is any output line starting with `%` (`% Invalid input`, `% Incomplete command`, `% Ambiguous command`).
- Host (PC/Server/Laptop) CLI output is asynchronous (`ping`): poll `getCommandLine().getOutput()` until it ends with the prompt (`getPrompt()`), max `timeout` s.
- Build order is fixed: devices → modules → links → ios → hosts.
- `mode: new` refuses a canvas with ≥ 1 device; `mode: apply` follows design §14.3.
- `pt_lab_build` waits ≤ 50 s, then returns `build_id`.
- Runtime version: `RUNTIME_VERSION = "0.2.0"`; the runtime source lives in `src/ptbridge/runtime/ptb.js`.

## Review Focus

1. **Wrong interface name in a link** (e.g. `g0/0` or a port the model lacks) → that link fails with an error that lists the device's real port names; other links still get created. (Task 6 node test `addLinks reports real ports`, Task 10 live.)
2. **`mode: new` on a non-empty canvas** → refused before any change; report says why. (Task 7 test `test_build_new_refuses_non_empty_canvas`.)
3. **A bad IOS line** → reported as `{device, line, error}`, the remaining lines and devices still run, the step is marked failed. (Task 6 node test `ios collects % errors`, Task 7 test `test_report_marks_failed_items`.)
4. **PT closes mid-build** → the report lists finished steps and the step that timed out, using the "may have run" wording; no automatic retry. (Task 7 test `test_build_stops_on_timeout_without_retry`.)
5. **A large lab** (60 devices, 500 IOS lines) → build continues in the background past 50 s; `pt_lab_status` answers while it runs. (Task 7 test `test_long_build_returns_build_id`.)

---

## File structure

```
src/ptbridge/
  runtime/__init__.py         package marker (ptb.js is package data)
  runtime/ptb.js              the ptb runtime (moved from extension/runtime.js, extended)
  runtime_install.py          ensure_runtime(client): install ptb.js when PT's version differs
  catalog.py                  Catalog (models→types, module models) loaded from PT, cached per connection
  spec.py                     pydantic Lab models + load_spec()
  planner.py                  Step dataclass + plan_build(lab, catalog, mode, existing) -> list[Step]
  builds.py                   BuildRunner: background builds, status, cancel, reports
  cli.py                      run_cli(client, device, commands, timeout) (IOS sync, hosts async)
  server.py                   + tools pt_lab_validate, pt_lab_build, pt_lab_status, pt_lab_cancel, pt_cli, pt_remove
extension/
  main.js                     minimal ptb bootstrap (version "boot", _post, run) — runtime.js removed
  interface/interface.js      stops sending v= (server asks the runtime itself)
examples/labs/
  vlan-router-on-a-stick.lab.yaml
  ospf-two-routers.lab.yaml
tests/
  test_runtime_install.py test_catalog.py test_spec.py test_planner.py test_builds.py test_cli.py
  js/runtime_build.test.js    ptb batch functions against a fake ipc
```

---

### Task 1: Phase-1 leftovers

**Files:** Modify `src/ptbridge/server.py`. Test: `tests/test_server.py`.

**Interfaces:** Produces `pt_status` field `device_count_error: str` when counting fails; `_get_client()` guarded by `threading.Lock`; `INSPECT_PATH_RE.fullmatch`.

- [ ] **Step 1: Failing tests**
```python
def test_inspect_rejects_trailing_newline(fake_client):
    with pytest.raises(ToolError): pt_inspect("ipc.network()\n")

def test_status_survives_count_failure(fake_client):
    fake_client.results = {"getDeviceCount": {"ok": False, "error": "boom"}}
    s = pt_status(); assert s["connected"] is True and "boom" in s["device_count_error"]

def test_get_client_is_created_once_under_concurrency(monkeypatch):
    # 8 threads call _get_client at once with a slow PTClient factory -> exactly 1 instance
```
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** `pytest -q` → PASS. **Step 5:** commit `fix: phase-1 deferred minors`.

---

### Task 2: Server-delivered runtime

**Files:** Create `src/ptbridge/runtime/__init__.py`, `src/ptbridge/runtime/ptb.js` (from `extension/runtime.js`, version `0.2.0`), `src/ptbridge/runtime_install.py`; Modify `extension/main.js`, `extension/interface/interface.js`, `pyproject.toml` (package data `runtime/*.js`, add `pyyaml>=6`), `src/ptbridge/config.py` (`RUNTIME_VERSION = "0.2.0"`), `src/ptbridge/server.py`, `tests/fake_pt.py`; Delete `extension/runtime.js`. Test: `tests/test_runtime_install.py`.

**Interfaces:**
- Extension (Script Engine) keeps a global object `ptb = {version: "boot", _post: <as before>}` and `ptbRunJob` unchanged (jobs get `ptb` as parameter, so they can mutate it).
- `ptb.js` is a function body that **mutates** the `ptb` it receives: sets every runtime function and finally `ptb.version = "0.2.0"`; returns `ptb.version`.
- `def runtime_source() -> str` (reads package data).
- `def ensure_runtime(run: Callable[[str, float], dict]) -> str` — runs `return ptb.version;`; if ≠ `RUNTIME_VERSION`, runs `runtime_source()` and returns the new version; raises `RuntimeError` with PT's error otherwise. Cached per `PTClient` until a status shows `last_poll_age` reset (reconnect) — simplest correct rule: call `ensure_runtime` before every tool job batch, it costs one tiny job.
- `pt_status.runtime_version` = what `ptb.version` returns; `runtime_ok` compares it.
- FakePT gains `runtime_version` state: code `return ptb.version;` answers it; code containing `ptb.version = "0.2.0"` sets it.

- [ ] **Step 1: Failing tests**
```python
def test_installs_when_version_differs(fake_runtime):   # FakePT starts at "boot"
    assert ensure_runtime(fake_runtime.run) == "0.2.0" and fake_runtime.installs == 1

def test_no_install_when_current(fake_runtime):
    fake_runtime.version = "0.2.0"; ensure_runtime(fake_runtime.run); assert fake_runtime.installs == 0

def test_runtime_source_is_packaged():
    assert 'ptb.version = "0.2.0"' in runtime_source()
```
- [ ] **Step 2:** FAIL. **Step 3:** implement; `node --check` cannot parse a bare function body, so the node test in Task 6 wraps it in `new Function("ptb", src)`. **Step 4:** PASS.
- [ ] **Step 5: Rebuild the `.pts` with the user** (`docs/extension-assembly.md` → *Update*: remove `runtime.js`, re-import `main.js` and `interface.js`, export `claude-bridge.pts` version `0.2.0`). Live: `pt_status` → `runtime_version: "0.2.0", runtime_ok: true`; Pause now aborts in-flight polls.
- [ ] **Step 6:** commit `feat: runtime delivered by the server`.

---

### Task 3: Catalog from PT

**Files:** Create `src/ptbridge/catalog.py`; Modify `runtime/ptb.js` (`ptb.catalog()`). Test: `tests/test_catalog.py`.

**Interfaces:**
- JS `ptb.catalog() -> {devices: [{model, type}], modules: [string]}` (dedupe models).
- `@dataclass Catalog: models: dict[str, int]; modules: set[str]`; `Catalog.from_pt(value: dict) -> Catalog`; `catalog.type_of(model) -> int` raises `KeyError` with up to 5 close matches (`difflib.get_close_matches`).
- `def get_catalog(run) -> Catalog` cached module-level until `clear_catalog()`.
- `LINK_TYPES: dict[str, int]` (Global Constraints values) lives here.

- [ ] Tests: `test_from_pt_dedupes`, `test_unknown_model_suggests` (`"2960"` → suggestions contain `"2960-24TT"`), `test_link_types_values`. FAIL → implement → PASS → commit `feat: device catalog from PT`.

---

### Task 4: Lab spec

**Files:** Create `src/ptbridge/spec.py`. Test: `tests/test_spec.py`.

**Interfaces:**
- `class Module(slot: str, model: str)`, `class Device(name: str, model: str, x: int = 0, y: int = 0, modules: list[Module] = [])`
- `class Link(a: str, b: str, cable: Literal[...LINK_TYPES keys...] = "straight")`; `a`/`b` format `Device:Interface` (split on the **first** `:`), validated.
- `class Host(ip: IPv4Interface | None = None, gateway: IPv4Address | None = None, dns: IPv4Address | None = None, dhcp: bool = False)`; exactly one of `ip` or `dhcp=True`.
- `class Lab(lab: str, mode: Literal["new","apply"] = "new", devices: list[Device], links: list[Link] = [], ios: dict[str, str] = {}, hosts: dict[str, Host] = {})`, `extra="forbid"`; cross-checks: unique device names; every link/ios/hosts name exists in `devices` **or** (mode apply) is allowed to pre-exist — so cross-checks only in mode `new`; no port used twice.
- Unknown top-level keys from later phases (`wireless, servers, programs, cellular, iot_server, manual_steps`) fail with `"… is not supported yet (phase 3)"`.
- `def load_spec(text_or_path: str) -> Lab` — path if it ends with `.yaml/.yml` and exists, else YAML text; `SpecError(messages: list[str])` with pydantic `loc` joined by `.`.

- [ ] Tests (each one assertion on the message): `test_valid_example_loads` (both example files from Task 10 written here as fixtures), `test_duplicate_device`, `test_link_unknown_device`, `test_port_used_twice`, `test_host_needs_ip_or_dhcp`, `test_bad_ip`, `test_phase3_section_message`, `test_link_endpoint_format`. FAIL → implement → PASS → commit `feat: lab spec model`.

---

### Task 5: Planner

**Files:** Create `src/ptbridge/planner.py`. Test: `tests/test_planner.py`.

**Interfaces:**
- `@dataclass Step(name: Literal["devices","modules","links","ios","hosts"], items: list[dict], js: str)`
- `def plan_build(lab: Lab, catalog: Catalog, existing: Existing | None = None) -> list[Step]`
  - `Existing(devices: set[str], links: set[frozenset[str]])` (from `pt_read_network`), used in apply mode to drop existing devices/links (and modules whose slot already holds that model — v1: skip modules for existing devices).
  - Empty steps are omitted. JS = `return ptb.<fn>(<json.dumps(items)>);` with `fn` per step: `addDevices, addModules, addLinks, configureIos, configureHosts`.
  - Items: devices `{name, model, type, x, y}`; modules `{device, slot, model}`; links `{a_dev, a_port, b_dev, b_port, type}`; ios `{device, lines}` (text split on newlines, blank lines dropped, leading spaces kept only for readability—stripped); hosts `{device, dhcp, ip, mask, gateway, dns}`.
  - Unknown model → `SpecError` before any step (catalog check).

- [ ] Tests: `test_order_is_fixed`, `test_empty_steps_omitted`, `test_apply_skips_existing`, `test_js_is_json_args` (`json.loads` of the call argument equals items), `test_unknown_model_fails_before_steps`, `test_ios_lines_split`. FAIL → implement → PASS → commit `feat: build planner`.

---

### Task 6: Runtime batch functions

**Files:** Modify `src/ptbridge/runtime/ptb.js`. Test: `tests/js/runtime_build.test.js` (fake `ipc`), run by existing `tests/test_extension_js.py` (extend its glob to all `*.test.js`).

**Interfaces (all return `[{item: <name or a-b>, ok: bool, error?: str, detail?: any}]`, never throw per item):**
- `ptb.addDevices(items)` — `lw.addDevice(type, model, x, y)` → rename (`setName`) → `skipBoot()` for router/switch/L3 (types 0,1,16).
- `ptb.addModules(items)` — power off, `addModule(slot, moduleType, model)`, power back, skipBoot; module type looked up via `hardwareFactory().modules()`.
- `ptb.addLinks(items)` — `lw.createLink(...)`; on false/throw, error = `"cannot link <dev>:<port>; ports on <dev>: <comma list>"` (both ends checked).
- `ptb.configureIos(items)` — per device: `enterCommand("", "")`, `"enable"`, `"configure terminal"`, each line, then `"end"`, `"write memory"`; collect output lines starting with `%` as `{line, error}`; item ok = no errors; `detail.errors`.
- `ptb.configureHosts(items)` — port `FastEthernet0` (fallback first port with IP support); `setDhcpFlag(true)` or `setIpSubnetMask/setDefaultGateway/setDnsServerIp`.
- `ptb.removeDevice(name)`, `ptb.removeLink(dev, port)` — `{ok, error?}`.
- `ptb.cliIos(device, commands, mode)` → `{output, errors}` via `device.enterCommand(cmd, mode)`; `ptb.hostCmdStart(device, command) -> {offset}`, `ptb.hostCmdRead(device, offset) -> {text, done}` (`done` = output ends with prompt).

- [ ] Node tests (fake ipc records calls): `addDevices renames and skips boot`, `addLinks reports real ports`, `ios collects % errors`, `ios continues after an error`, `hosts static and dhcp`, `hostCmdRead done at prompt`. FAIL → implement → PASS (`pytest -q`) → commit `feat: runtime build functions`.

---

### Task 7: Build runner and lab tools

**Files:** Create `src/ptbridge/builds.py`; Modify `src/ptbridge/server.py`. Test: `tests/test_builds.py`, `tests/test_server.py`.

**Interfaces:**
- `class BuildRunner(run: Callable[[str, float], dict])` with `start(lab: Lab, catalog, existing, device_count: int) -> str` (build_id), `status(build_id) -> dict`, `cancel(build_id) -> dict`, `wait(build_id, seconds) -> dict`.
- Report: `{build_id, lab, state: "running"|"done"|"failed"|"cancelled"|"refused", steps: [{name, ok, items: [...], error?}], started, finished}`; `ok` per step = all items ok.
- Rules: `mode new` and `device_count > 0` → state `refused` with reason, no job sent. Job error/timeout → step error = PT's message, state `failed`, **no retry**, later steps not run. Cancel → stops before the next step.
- Step timeout: `min(300, 20 + 2 × items)` s.
- Tools: `pt_lab_validate(spec: str) -> {ok, errors?, steps?: [{name, count}]}` (needs PT only for the catalog; without PT, model check skipped and noted); `pt_lab_build(spec: str) -> report` (waits ≤ 50 s); `pt_lab_status(build_id)`; `pt_lab_cancel(build_id)`; `pt_remove(device: str, port: str | None = None)` (link when `port` given). All lab tools call `ensure_runtime` first.

- [ ] Tests: `test_build_new_refuses_non_empty_canvas`, `test_report_marks_failed_items`, `test_build_stops_on_timeout_without_retry` (fake run returns the delivered-timeout error once; assert called once for that step and later steps absent), `test_cancel_stops_before_next_step`, `test_long_build_returns_build_id` (fake run sleeps; `pt_lab_build` returns `state: running` + id; `pt_lab_status` later `done`), `test_validate_without_pt_skips_models`. FAIL → implement → PASS → commit `feat: lab build tools`.

---

### Task 8: `pt_cli`

**Files:** Create `src/ptbridge/cli.py`; Modify `server.py`. Test: `tests/test_cli.py`.

**Interfaces:**
- `def run_cli(run, device: str, commands: list[str], mode: Literal["enable","global"] = "enable", timeout: float = 30) -> dict` → `{device, output, errors}`. Device type from `ptb.deviceType(name)` (add to runtime): IOS types (0,1,16, ASA 27) → one `ptb.cliIos` job; host types (8,9,18,…) → for each command `hostCmdStart` then poll `hostCmdRead` every 0.5 s until `done` or timeout (`errors` gets `"timeout waiting for prompt"`).
- Tool `pt_cli(device: str, commands: list[str], mode: str = "enable", timeout: float = 30)`.

- [ ] Tests with a fake run: `test_ios_single_job`, `test_host_polls_until_prompt`, `test_host_timeout_reported`, `test_unknown_device_error`. FAIL → implement → PASS → commit `feat: pt_cli`.

---

### Task 9: Example labs and live acceptance

**Files:** Create `examples/labs/vlan-router-on-a-stick.lab.yaml` (R1 2911, S1 2960-24TT, 4 PCs, VLAN 10/20, subinterfaces, DHCP pools, hardening base config), `examples/labs/ospf-two-routers.lab.yaml` (R1/R2 2911 + HWIC-2T serial link, OSPF area 0, one switch + PC per side); Modify `README.md` (lab.yaml reference + tools), `docs/extension-assembly.md` (runtime no longer imported).

- [ ] **Step 1:** `pt_lab_validate` both files → `ok`.
- [ ] **Step 2 (user):** open a **new empty** PT file. Build `vlan-router-on-a-stick` → report all steps ok.
- [ ] **Step 3:** `pt_cli PC1 ["ipconfig"]` shows a 192.168.10.x lease; `pt_cli PC1 ["ping 192.168.20.11"]` → replies (allow first-packet loss).
- [ ] **Step 4:** build the same file again → `refused` (canvas not empty). Introduce a wrong port in a copy → that link fails with the real port list, others ok.
- [ ] **Step 5 (user):** new empty file, build `ospf-two-routers`; `pt_cli R1 ["show ip ospf neighbor"]` → `FULL`; ping across.
- [ ] **Step 6:** commit `feat: example labs; phase 2 complete`.
