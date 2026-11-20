# PT Claude Bridge: design

Date: 2026-11-20 · Owner: personal project (not Sahem) · Status: draft for approval

## 1. Intent

Let Claude build **complete, interconnected Cisco Packet Tracer 9 labs** directly inside PT,
from a description or a lab-statement PDF, then verify them. Typical target: university IoT &
networking TPs like the user's smart-home lab (MCU-PT/SBC-PT with sensors and actuators on
custom I/O, IoT things on Wi-Fi via an access point, smartphone over Cell Tower + Central
Office Server, cable modem, 2911 routers, 2960 switches, servers).

Why build our own: existing extensions are incomplete. Builder strips newlines from code (so
big scripts and `//` comments break), only places devices and pushes IOS, and cannot do
MCU/SBC code, wireless association, or servers. Existing MCP projects (jcorderop02,
A-Town-corp) cover routing/switching and some services but not IoT programming, thing Wi-Fi
setup, or Cell Tower/Central Office; they rely on documented methods only.

## 2. What the spike proved (2026-11-20, PT 9, user's lab copy)

A throwaway bridge (`spike/`) borrowed Builder's webview and showed:

- Transport works: webview long-polls `GET /next` on `127.0.0.1`, runs JS via
  `$se('runCode', js)`; the Script Engine sends results back by injecting an XHR into the
  webview with `window.webview.evaluateJavaScriptAsync(...)`, POSTing hex-encoded UTF-16.
- Any `ipc` object can be **introspected** (`for…in` lists its methods). This is how we find APIs.
- Confirmed by write tests:
  - MCU files: `getProcess("FileManager").getFileSystem("Dev:")` →
    `addDirectory(name, true)`, `dir.addTextFile(name, text, true)`, `removeFile(name, true)`.
    Projects are directories named `"<Name> (Python)"` / `"<Name> (JavaScript)"` holding `main.py`/`main.js`.
  - `device.runProject(name, true)` runs a project (stops the running one);
    `getProgrammingSerialOutputs()` returns its console output.
  - Thing Wi-Fi: `getProcess("WirelessClient").setSsid/getSsid` (also auth/encrypt setters).
- Seen but not write-tested: AP/Cell Tower `WirelessServer` (SSID, auth, encryption, channel,
  MAC filter), Server `DnsServer` (A/CNAME/NS records), `HttpServer` (page contents),
  `DhcpServer` (Central Office), `DhcpClient`, device `getCommandLine()` with
  `enterCommand`/`getOutput`/`getPrompt`/`getMode` (routers and PCs), logical workspace
  `addDevice/createLink/removeDevice/deleteLink/addNote/addCluster`, `ipc.simulation()`.
- **No direct API found yet:** IoT Registration Server conditions (`IoeServer` exposes no
  methods; its web UI inside the simulation calls PT internals, untested).
- PT 9 device type IDs differ from Builder's table (MCU = 36, SBC = 37, Thing = 39, Cell Tower = 31,
  Central Office = 32…). Our code must read types from PT, never hard-code Builder's list.
- Several methods need an undocumented extra argument (`true`). Found by trial.

## 3. Goals

1. One PT extension (`.pts`) of our own: install once, connects automatically when PT opens it, shows status.
2. A Python MCP server that Claude Code (and Claude Desktop) uses as tools.
3. A **lab spec file** (`lab.yaml`) describing a whole lab; one tool builds it in PT with a
   per-step report (what succeeded, what failed, why).
4. Read & verify tools: network inventory, device CLI output (`show …`), host ping, MCU/SBC output.
5. Coverage for the user's TPs: devices, modules, cabling (incl. custom I/O, serial, console,
   coaxial), IOS config, host IPs/DHCP, AP/Wi-Fi and client association, Cell Tower/Central
   Office, server services (DNS, HTTP, DHCP), MCU/SBC programs (write + run).
6. Updated `packet-tracer` skill: PDF → spec → plan shown to user → build → verify → optional report.

## 4. Non-goals (v1)

- Guaranteeing IoT Registration Server conditions in v1. Strategy instead (see 13, phase 3):
  default = implement the automation logic as MCU/SBC code (fully scriptable); a time-boxed
  research spike tries to drive the server's own pages (they call PT internals such as
  `CHttpFormExtractor.submitIoeLogin`); only if both are unsuitable, exact manual steps go in
  `manual_steps`.
- Full two-way sync/diff (deleting things that disappear from the spec).
- Decrypting `.pka`/`.pkt` files, Activity Wizard, multi-user, physical workspace layout.
- Supporting PT versions before 9.

## 5. Anti-goals (would count as failure even if it "works")

- A half-built network with no clear report of where it stopped.
- Damaging the user's open work: `build` refuses a non-empty canvas unless `mode: apply` is
  given explicitly; the skill always reminds to work on a copy.
- A bridge reachable by other programs or machines.
- Hard-coding behaviour that only works on the spike lab.

## 6. Constraints

- Windows 11, PT 9.0, Python 3.13 available. User stack: Python/FastAPI, so the server is Python.
- PT's Script Engine has no network; the webview has XHR but cannot listen. So PT must poll us.
- `.pts` files are encrypted; they can only be produced by PT's own Script Module editor
  (Extensions > Scripting > Configure PT Script Modules > New/Edit). Our repo keeps the
  extension **source**; the `.pts` is assembled once in PT (documented step) and committed as a build artifact.
- Webview origin is `pt-sm://…`: bridge must send CORS headers.
- One MCP server process per machine owns the port; a second one must fail with a clear message.

## 7. Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| **1. Python MCP server + lab spec file + small tools + escape hatch** | Biggest to build; one call builds a whole lab, spec is saved/re-runnable/reviewable | **Chosen by user** |
| 2. MCP server with only granular tools | Hundreds of calls per lab, slow, token-heavy, half-built on interruption (the Builder pain) | Rejected |
| 3. Skill + CLI script, no MCP | Cheapest, Claude Code only, no input schemas | Rejected |
| Fork jcorderop02 (TypeScript/Bun) | Not the user's stack; user wants own project | Rejected |

## 8. Architecture

```
Claude (Code/Desktop)
   │ MCP (stdio)
   ▼
ptbridge MCP server (Python)  ── lab.yaml files on disk
   │ in-process HTTP bridge on 127.0.0.1:54321 (token, CORS, Host check)
   ▼
PT 9 ── our .pts extension
          ├─ webview: status UI + long-poll loop (XHR)
          └─ Script Engine: runs jobs with PT's ipc API, returns results
```

- **Single process:** the MCP server starts the HTTP bridge in a background thread at startup.
- **Jobs:** each job = JS snippet + id. Bridge queues jobs, delivers one per poll, requeues if
  the poll connection dropped (bug found in spike), waits for the result with a timeout.
  Results are JSON `{ok, value | error, line}`.
- **PT runtime library:** a JS helper library (`ptb.*`) shipped inside the extension's Script
  Engine code: device/link/module helpers, file-system helpers, wireless, services, CLI capture,
  error collection, type lookup by asking PT. Jobs call `ptb.*` instead of raw `ipc`, so JS sent
  over the wire stays small and logic is versioned in one place. The server checks
  `ptb.version` on connect and reports a mismatch ("re-install the .pts").
- **Extension UI (webview):** status dot (connected / waiting / no server), token field (pasted
  once, stored with `$putData`), last 20 log lines, "Pause" toggle. Polling starts when the
  window opens; the extension adds an Extensions menu entry and opens its window on PT start if possible.

## 9. Lab spec (`lab.yaml`)

YAML, validated with pydantic; errors point to the exact field. Sketch:

```yaml
lab: Smart Home IoT
devices:
  - {name: R2, model: "2911", x: 1060, y: 410}
  - {name: SW0, model: 2960-24TT, x: 910, y: 80}
  - {name: MCU0, model: MCU-PT, x: 320, y: 130}
  - {name: FireMon, model: Fire Monitor, x: 60, y: 80}
  - {name: R1, model: "1941", x: 100, y: 100, modules: [{slot: "0/0", model: HWIC-2T}]}
links:
  - {a: R2:GigabitEthernet0/0, b: SW0:GigabitEthernet0/1, cable: straight}
  - {a: MCU0:D0, b: FireMon:D0, cable: custom_io}
ios:
  R2: |
    hostname R2
    interface GigabitEthernet0/0
     ip address 192.168.1.1 255.255.255.0
     no shutdown
hosts:
  PC0: {ip: 192.168.1.10/24, gateway: 192.168.1.1, dns: 192.168.1.5}
  PC1: {dhcp: true}
wireless:
  access_points:
    AP0: {ssid: HomeGateway, security: wpa2-psk, key: "change-me-123"}
  clients:
    Motion1: {ssid: HomeGateway, key: "change-me-123"}
cellular: {tower: CellTower0, central_office: CO0}     # details from the lab
servers:
  Server0:
    dns: [{name: www.lab.local, ip: 192.168.1.5}]
    http: {enabled: true}
programs:
  MCU0:
    project: FireControl
    language: python
    files: {main.py: !include programs/fire_control.py}
    run: true
iot_server:                 # used only if the phase-3 spike succeeds
  Server0:
    accounts: [{user: admin, password: "change-me"}]
    conditions:
      - {name: Intruder, if: "Motion1.On == true", then: "Siren1.On = true"}
manual_steps:               # fallback when something cannot be scripted
  - "IoT Server: create condition Motion1 On -> Siren1 On"
```

Default for IoT automation is a `programs` entry (MCU/SBC code implementing the rule); the
skill chooses `iot_server` only when the lab explicitly requires the Registration Server.

Build order (fixed): devices → modules → links → power/boot wait → IOS → hosts → wireless →
servers → programs → notes. Each step is a separate job group, so a failure stops cleanly
and the report says which steps ran. `dry_run` validates and returns the ordered plan without touching PT.

## 10. MCP tools (v1)

| Tool | Purpose |
|---|---|
| `pt_status` | Bridge connected? PT runtime version, canvas device count |
| `pt_read_network` | Devices (name, model, type, position), ports with IP/mask/link state, links |
| `pt_lab_validate` | Validate a spec (path or text); returns errors or the ordered plan |
| `pt_lab_build` | Build a spec; `mode: new` (empty canvas required) or `apply` (skip existing names); per-step report |
| `pt_cli` | Run commands on a router/switch/PC CLI and return output (`show …`, `ping`, `ipconfig`) |
| `pt_program` | Read/write/run/stop MCU/SBC/thing projects; return console output |
| `pt_device_config` | Small edits without a spec: add/remove device or link, set host IP, SSID |
| `pt_inspect` | List methods of an ipc object path (discovery) |
| `pt_eval` | Run raw JS in PT. **Disabled unless** env `PTB_ALLOW_EVAL=1` |

## 11. Security

- Bind `127.0.0.1` only; reject requests whose `Host` is not `127.0.0.1:PORT`/`localhost:PORT`
  (DNS-rebinding defence); every request needs the token (constant-time compare).
- Token: random, stored in `%APPDATA%\pt-claude-bridge\token`, never logged or returned by tools.
- `pt_eval` off by default; `pt_inspect` is read-only.
- No outbound network; stdlib + `mcp` + `pyyaml` (+ pydantic via `mcp`) only.
- The skill sets lab hardening defaults and never puts real credentials in specs.

## 12. Testing

- Unit tests (pytest): spec validation, build-plan ordering, JS job generation (snapshot), bridge
  queue/requeue/timeout using a fake PT poller in-process.
- Live smoke test script (manual, PT open): status → build a 5-device lab → `pt_cli show ip int brief`
  → write+run an MCU program → clean up.
- **Acceptance (decided by user: no lab PDF, use the solved `.pkt`):** the reference is the
  user's solved smart-home lab (a copy, opened in PT). Steps: (1) read it live with the bridge
  (devices, models, positions, links, port IPs, IOS running-configs, SSIDs/security, server
  services, MCU/SBC project files); (2) write `acceptance/smart-home.lab.yaml` from that reading;
  (3) build the spec into a new empty canvas; (4) compare. **Pass** = same device set and models,
  same links (port pairs and cable types), same IP settings, IOS running-configs equal after
  ignoring volatile lines (timestamps, keys, `Building configuration`), same SSIDs/security,
  same MCU/SBC project files and the same projects running, plus live checks that worked in
  the reference also work in the rebuild (PC0 ping to Server0, MCU console shows the fire logic,
  things associated to the AP). IoT Server conditions are compared only if the phase-3 spike
  succeeded; otherwise they appear in `manual_steps` and are excluded from the comparison.

## 13. Delivery phases

1. **Foundation:** repo layout, bridge (from spike, hardened), our `.pts` (source + assembly
   guide), `ptb` runtime skeleton, `pt_status`, `pt_inspect`, `pt_eval`, `pt_read_network`.
2. **Core labs:** spec v1 (devices, modules, links, IOS, hosts), `pt_lab_validate/build`, `pt_cli`.
3. **IoT & wireless:** programs, thing/AP wireless, Cell Tower/Central Office, server DNS/HTTP/DHCP.
   Plus a **time-boxed spike (max ~half a day) on IoT Server conditions**: drive the
   Registration Server pages/internals (account creation, thing registration, conditions).
   Success → implement the `iot_server` spec section and include it in acceptance.
   Failure → document why; MCU/SBC code stays the default and `manual_steps` the fallback.
4. **Workflow:** update `packet-tracer` skill (PDF flow, report template), acceptance on the smart-home TP.

## 14. Decisions after builder review (Claude's calls, user may override)

1. **Several Claude clients:** the first MCP server process owns port 54321. A later process
   detects it and becomes a *forwarding client*: it sends its jobs to the owner's `/run`
   endpoint with the same token (token file is shared). All clients keep working; jobs are
   serialized by the owner. If the owner exits, the next tool call in another process takes over the port.
2. **If our own `.pts` cannot be assembled:** fallback is the spike's method (paste a one-line
   bootstrap into Builder's editor each PT session). Then the `ptb` library is sent by the server
   on connect and cached in the Script Engine by version. Phase 1 starts with the `.pts`
   assembly test so we know early which path we are on.
3. **`mode: apply` semantics** (per section, all reported as created / updated / skipped / failed):
   devices and links that already exist (same name / same port pair) are skipped; modules skipped
   if the slot is filled; IOS blocks are re-sent (IOS commands are mostly idempotent; the report
   warns that removed lines are not undone); host IP/DHCP settings overwritten; wireless settings
   overwritten; program files overwritten, project re-run only if `run: true`; DNS records added if missing.
4. **Long builds:** `pt_lab_build` starts a background build job and waits up to 50 s; if not done
   it returns a `build_id`. New tool `pt_lab_status(build_id)` returns progress/report;
   `pt_lab_cancel(build_id)` stops after the current step.
5. **Skill:** the skill's source moves into this repo (`skill/packet-tracer/`) with an install
   script that copies it to `~/.claude/skills`. The Builder-code path is dropped; when the bridge
   is not connected the skill explains how to connect instead.
6. **Thing projects:** v1 `pt_program` targets MCU-PT and SBC-PT. Thing-level programming is
   tested in phase 3 and added only if it uses the same file-system API.

## 15. Left to the builder

Internal module layout, exact JS of `ptb.*`, log format, retry/timeout values, YAML include
mechanism, how wait-for-boot is detected, CLI output polling strategy.

## 16. Open risks

- Assembling our `.pts` with PT's Script Module editor (exact steps unverified).
- CLI output capture is asynchronous (`getOutput` after `enterCommand`): needs polling; ping output takes seconds.
- Cell Tower/Central Office and server service setters seen but not write-tested.
- Undocumented argument shapes: each new method needs a discovery test.
