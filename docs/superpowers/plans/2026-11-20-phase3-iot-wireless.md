# PT Claude Bridge — Phase 3 (IoT & wireless) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `lab.yaml` also describes Wi-Fi (APs, clients, security), server services (DNS, HTTP, DHCP pools, IoT service), IoT registration, MCU/SBC programs, custom I/O cabling, ISP clouds and IPv6 EUI-64 end devices, so Claude can build IoT labs from a lab statement and verify them.

> **Revision 2026-11-20 (user-approved):** the primary acceptance target is the user's next TP, *Smart City & Smart Grid* (`acceptance/smart-city-grid.design.md`). It makes IoT Server registration mandatory, needs Cloud-PT and IPv6 EUI-64 on end devices. Task 1 adds those discoveries, new Task 6b adds EUI-64 hosts and clouds, Task 7 (IoT server) becomes a core task, Task 8 builds the TP. The smart-home TP stays the discovery source and a second regression check.

**Architecture:** Same pipeline as phase 2 (spec → planner → runtime batch steps → report). New steps after `hosts`: `wireless`, `servers`, `programs`. A discovery task first pins the PT 9 API details still unknown; its findings are written to `docs/pt9-api-notes.md` and drive the runtime code. IoT Registration Server conditions get a time-boxed spike.

**Tech Stack:** as phase 2 (Python 3.13, mcp 2.x, pydantic, pyyaml, pytest, Node tests for `ptb.js`).

**Spec:** `docs/design/2026-11-20-pt-claude-bridge-design.md` §2, §9, §13 phase 3, §12 acceptance. Phase 2 plan for conventions.

## Global Constraints

- All phase 1/2 constraints hold. Runtime version bumps on every `ptb.js` change (`0.3.x`).
- Known PT 9 facts (probed 2026-11-20):
  - Wi-Fi: `getProcess("WirelessServer")` on AccessPoint-PT, Cell-Tower, Central-Office-Server, DLC100 (Home Gateway); `getProcess("WirelessClient")` on things, MCU, SBC, smartphone, server. Setters: `setSsid`, `setAuthenType(int 0–7)`, `setEncryptType(int)`, key via `getWpaProcess().setKey()` / `getWepProcess().setKey()`. A thing set to the AP's SSID/security associates (`getCurrentApMac()` non-empty).
  - DNS: `Server.getProcess("DnsServer")`: `setEnable(true)`, `addARecordToNameServerDb(name, ip)`.
  - HTTP: `getProcess("HttpServer")`: `setEnable`, `getPage(name)`, `setPageContents(name, html)`.
  - DHCP: Server-PT `getProcess("DhcpServerMainProcess").getDhcpServerProcessByPortName("FastEthernet0")`; Central-Office-Server / DLC100 `getProcess("DhcpServer")`; both expose `setEnable, addNewPool, getPool, removePool, addExcludedAddress` (argument shapes unknown → Task 1).
  - MCU/SBC files: `getProcess("FileManager").getFileSystem("Dev:")`; `addDirectory(name, true)`; `dir.addTextFile(name, text, true)`; `removeFile(name, true)`; projects are directories `"<Name> (Python)"` / `"<Name> (JavaScript)"`; `runProject(name, true)`; output `getProgrammingSerialOutputs()`.
  - Ports: things/smartphone `Wireless0`, `Bluetooth`; SBC `Wireless3`; Cell-Tower `Coaxial0`; Central-Office-Server `Backbone`, `Coaxial0/0…5`; DLC100 `Internet`, `Ethernet1…4`. MCU and LED expose **no ports**: custom I/O connector names unknown → Task 1.
- Security setting names in `lab.yaml`: `open`, `wep`, `wpa-psk`, `wpa2-psk` (mapped to PT ints found in Task 1). Keys are lab placeholders; the report never echoes keys.

## Review Focus

1. **Wrong SSID/key for a client** → build ok but `pt_read_network` shows the client not associated; the verification helper flags it (Task 6 test `test_unassociated_client_flagged`).
2. **Program file with non-ASCII / large text** (Arabic comments, 100 KB) → stored exactly (Task 3 node test `program text round-trip`).
3. **Re-running a program build** (apply) → files overwritten, not duplicated; project re-run only if `run: true` (Task 3 node test `programs overwrite`).
4. **Unknown security name or a key that is too short for WPA2 (< 8 chars)** → spec error before PT is touched (Task 2 tests).
5. **`iot_server` section when the spike failed** → clear "not supported: use programs or manual_steps" error, not a silent skip (Task 2 test `test_iot_server_rejected_until_supported`).

---

## File structure

```
docs/pt9-api-notes.md            Task 1 findings (custom I/O names, auth ints, DHCP pool args, stopProject)
src/ptbridge/spec.py             + Wireless, Servers, Programs, manual_steps sections; custom_io endpoints
src/ptbridge/planner.py          + steps wireless, servers, programs; program files loaded relative to the lab file
src/ptbridge/runtime/ptb.js      + configureWireless, configureServers, writePrograms, programOutput, stopProject;
                                   readNetwork + wireless associations, custom I/O links, programs
src/ptbridge/server.py           + pt_program tool; pt_lab_build report carries manual_steps
scripts/compare_labs.py          compare two pt_read_network snapshots (acceptance)
acceptance/smart-home.lab.yaml   written from the user's solved TP (Task 7)
tests/test_spec_p3.py tests/test_planner_p3.py tests/test_compare.py tests/js/runtime_iot.test.js
```

---

### Task 1: Discovery on the user's smart-home TP (with the user)

The user opens a **copy** of the solved smart-home TP. Read-only probes except where noted (temporary devices in a scratch file are allowed and removed).

**Files:** Create `docs/pt9-api-notes.md`.

- [ ] **Step 1: custom I/O** — for every link with `getConnectionType() == 8114`: owner devices and `getPort1()/getPort2()` names and classes; from those, the name pattern (e.g. `D0`, `A0`) and how `createLink` must be called; reproduce one custom I/O link in a scratch file (MCU-PT + LED) and remove it.
- [ ] **Step 2: Wi-Fi security ints** — read `getAuthenType/getEncryptType` on the TP's AP/clients; set each int 0–7 on a scratch AP and ask the user to read the AP's Config > Wireless page names (one screenshot) → table int ↔ `open/wep/wpa-psk/wpa2-psk/…`.
- [ ] **Step 3: DHCP pools** — find `addNewPool` / pool setter argument shapes on Central-Office-Server (`DhcpServer`) and Server-PT (`DhcpServerMainProcess`) by trial in a scratch file; record exact calls.
- [ ] **Step 4: programs** — `stopProject` argument shape; reading a file's text (`getContent` failed: try `getFileContent`/XML); SBC project layout same as MCU?
- [ ] **Step 5: cellular** — how the TP links Cell-Tower ↔ Central-Office-Server (cable type, ports) and whether the smartphone associates automatically.
- [ ] **Step 5b: Cloud-PT** (scratch file) — modules for Gigabit (`PT-CLOUD-NM-1CGE`), how to configure Ethernet-to-Ethernet pass-through by code, and whether IPv6 crosses it (two routers, ping6).
- [ ] **Step 5c: IPv6 on end devices** — port setters for IPv6 (`setIpv6Enabled`, `addIpv6Address`, gateway), MAC read (`getMacAddress`), and whether PCs/servers/IoT devices accept a manual global address + gateway `FE80::1`.
- [ ] **Step 5d: IoT registration** — Server-PT IoT service on/off, a thing/MCU set to "Remote Server" with server address/user/password, over IPv4 and IPv6; whether registration succeeds (server device list).
- [ ] **Step 5e: smart grid things** — Solar Panel, Wind Turbine, Power Meter, Battery: their custom I/O slots, values readable by an MCU script, how charging/switching is modelled.
- [ ] **Step 6:** write `docs/pt9-api-notes.md` (table per topic, exact calls, PT version), commit `docs: PT 9 API notes for IoT/wireless`.

### Task 2: Spec sections

**Files:** Modify `src/ptbridge/spec.py`. Test: `tests/test_spec_p3.py`.

**Interfaces:**
- `Security = Literal["open","wep","wpa-psk","wpa2-psk"]`
- `class AccessPoint(ssid: str, security: Security = "open", key: str | None = None, channel: int | None = None)`; `class WifiClient(ssid: str, security: Security = "open", key: str | None = None)`; validators: key required unless open; WPA/WPA2 key 8–63 chars; WEP key 10 or 26 hex.
- `class Wireless(access_points: dict[str, AccessPoint] = {}, clients: dict[str, WifiClient] = {})` — clients' SSIDs must match a declared AP SSID (warning list on the Lab, not an error, because APs may pre-exist in apply mode).
- `class DhcpPool(name: str, network: IPv4Network, gateway: IPv4Address, dns: IPv4Address | None = None, start: IPv4Address | None = None, max_users: int | None = None)`; `class DnsRecord(name: str, ip: IPv4Address)`; `class Server(dns: list[DnsRecord] = [], http: bool | None = None, dhcp_pools: list[DhcpPool] = [])`.
- `class ProgramFile` = `str` (inline text) or `{file: str}` (path relative to the lab file); `class Program(project: str, language: Literal["python","javascript"] = "python", files: dict[str, str | ProgramFileRef], run: bool = True)`; `main.py`/`main.js` required for the language.
- `Lab` gains `wireless: Wireless | None`, `servers: dict[str, Server] = {}`, `programs: dict[str, Program] = {}`, `manual_steps: list[str] = []`. `PHASE3_SECTIONS` reduced to `("iot_server",)` with message `"'iot_server' is not supported: put the logic in programs (MCU/SBC) or in manual_steps"` (changed by Task 7 if the spike succeeds).
- `load_spec` resolves `{file: …}` relative to the lab file's folder (text input: relative to CWD) and stores the text; missing file → SpecError naming the path.
- Cross-checks (mode new): every wireless/servers/programs device exists.

- [ ] Tests: valid smart-home-like snippet; `test_wpa2_key_too_short`; `test_unknown_security`; `test_client_ssid_not_declared_is_warning`; `test_program_needs_main_for_language`; `test_program_file_reference_loaded` (tmp_path); `test_program_file_missing`; `test_iot_server_rejected_until_supported`; `test_manual_steps_kept`. RED → implement → GREEN → commit `feat: phase 3 spec sections`.

### Task 3: Runtime functions

**Files:** Modify `src/ptbridge/runtime/ptb.js` (version `0.3.0`). Test: `tests/js/runtime_iot.test.js` (fake ipc with WirelessServer/Client, DnsServer, HttpServer, DhcpServer, FileManager, run/stop).

**Interfaces (batch → per-item results, as phase 2):**
- `ptb.configureWireless({access_points: [{device, ssid, auth, encrypt, key, channel}], clients: [{device, ssid, auth, encrypt, key}]})` → results for APs then clients; client result `detail.associated` read after setting (may be false until PT settles; Task 6 re-checks).
- `ptb.configureServers([{device, dns: [{name, ip}], http, dhcp_pools: [...] }])` — enables DNS when records given; DHCP via the process found for the device type (Task 1 calls).
- `ptb.writePrograms([{device, project, language, files: {name: text}, run}])` — create the directory `"<project> (Python|JavaScript)"` if missing; for each file: remove then `addTextFile(name, text, true)`; `run` → `runProject(dir, true)`.
- `ptb.programOutput(device) -> string`, `ptb.stopProgram(device, project)`, `ptb.listPrograms(device) -> [{project, files: [names]}]`, `ptb.readProgramFile(device, project, file) -> text` (Task 1 method).
- `ptb.readNetwork` adds: `wireless: [{device, ssid, ap_mac, role: "ap"|"client"}]`, custom I/O links in `links` (with names from Task 1), `programs: {device: [projects]}`.

- [ ] Node tests: `wireless ap and client set`, `wpa key set on the right process`, `servers dns http dhcp`, `programs create run`, `programs overwrite` (second write → one file, new text), `program text round-trip` (Arabic + 100 KB), `readNetwork lists wireless and custom io`. RED → implement → GREEN → commit `feat: runtime IoT/wireless/server functions`.

### Task 4: Planner steps

**Files:** Modify `src/ptbridge/planner.py`. Test: `tests/test_planner_p3.py`.

- Step names extend to `wireless, servers, programs` (after `hosts`); `STEP_FUNCS` gains `configureWireless, configureServers, writePrograms`. Security names → ints via a table in `planner.py` filled from `docs/pt9-api-notes.md`.
- `custom_io` links keep the `Device:Connector` names from the spec (Task 1 pattern); validation of connector names happens in PT (runtime error lists valid connectors).
- Report gains `manual_steps` and `warnings` (from the Lab).
- [ ] Tests: order with all sections; security mapping; program items carry file text; apply mode keeps wireless/servers/programs (re-applied). RED → GREEN → commit `feat: planner phase 3 steps`.

### Task 5: `pt_program` tool and lab report

**Files:** Modify `src/ptbridge/server.py`. Test: `tests/test_server.py`.

- `pt_program(device: str, action: Literal["list","read","write","run","stop","output"], project: str | None = None, file: str | None = None, text: str | None = None, language: str = "python") -> dict`.
- `pt_lab_build` report includes `manual_steps` and `warnings`.
- [ ] Tests per action incl. `write` requires `project`+`file`+`text`; unknown device → ToolError. RED → GREEN → commit `feat: pt_program`.

### Task 6: Verification helpers

**Files:** Create `scripts/compare_labs.py` (also importable as `ptbridge.compare`? — keep as `src/ptbridge/compare.py` + thin script). Test: `tests/test_compare.py`.

- `compare(reference: dict, rebuilt: dict) -> {missing_devices, model_mismatch, missing_links, ip_mismatch, ssid_mismatch, unassociated_clients, missing_programs}` from two `pt_read_network` snapshots; volatile fields ignored (positions, MACs, port up/down).
- Tool `pt_lab_check()` → `{unassociated_clients, hosts_without_ip}` on the live canvas.
- [ ] Tests: identical snapshots → all empty; each category detected; `test_unassociated_client_flagged`. RED → GREEN → commit `feat: lab comparison and checks`.

### Task 6b: IPv6 EUI-64 end devices and ISP clouds

**Files:** Modify `spec.py` (`Host.ipv6: {prefix: IPv6Network, eui64: bool = True, address: IPv6Address | None, gateway: IPv6Address}`; new `clouds: {device: {pass_through: [[portA, portB], …]}}`), `planner.py` (hosts IPv6 items; `clouds` step after links), `ptb.js` (`configureHosts` IPv6 using the device MAC to compute EUI-64 when `eui64`; `configureClouds`). Pure function `eui64_interface_id(mac: str) -> str` in Python **and** JS, tested against the RFC 4291 example (`0060.4709.3106` → `260:47ff:fe09:3106`) and the IOS-computed address of a real router port.
- [ ] Tests: `test_eui64_known_vectors`, `test_host_ipv6_requires_gateway`, node `hosts ipv6 eui64 from MAC`, `clouds pass-through`. RED → GREEN → commit `feat: IPv6 EUI-64 hosts and ISP clouds`.

### Task 6c: .pkt patch stage (proven 2026-11-20, see docs/pt9-api-notes.md)

Things the ipc API cannot set are written into the saved file: the user saves (Ctrl+S), the tool
patches, the user opens the patched copy (user decision: no File Operations privilege).

**Files:** `src/ptbridge/ptfile.py` (done: crypto), create `src/ptbridge/patch.py`; tool `pt_lab_patch(spec, pkt_path) -> {patched_path, changes}`.
- `patch_xml(xml: str, lab: Lab) -> (xml, changes)` applies: `iot_server` (REGISTRATION_SEVER true + IOE_USER_MANAGER user), device `iot` registration (IOE_CLIENT REMOTE_SERVER/address/user/password; address = server's configured IPv6/IPv4), `clouds` connections, `custom_io` links (LINK eCustomIOLink FROM/TO save-ref-id + PORT).
- Writes `<name>.patched.pkt` next to the original; never overwrites the user's file.
- Tests: unit tests on XML fixtures cut from the decrypted samples (registration, users, custom I/O link, cloud); round-trip test encrypt→decrypt; live: user opens the patched file, devices registered.

### Task 7: IoT Registration Server (core task; the TP requires it)

- [ ] In a scratch file: Server-PT with IoT service; try (a) `IoeServer`/`IoeClient` methods (`setupRemoteApi`, `reportStates`) with argument trials, (b) the thing's remote-server settings in its XML + any setter, (c) the server's web pages (`CHttpFormExtractor.submitIoeLogin`) driven from a PC web browser API if PT exposes one.
- [ ] Required: IoT service enabled on a server, and every IoT device/controller registered to its server (`iot: {server: City-IoT-Server, user, password}` per device in the spec), from code. Conditions (rules) are optional: only if found; the TP's logic lives in controller scripts.
- [ ] If registration cannot be scripted: stop and tell the user (manual registration steps in `manual_steps` is the fallback, the user decides).

### Task 8: Acceptance on the Smart City & Smart Grid TP

- [ ] Write `acceptance/smart-city-grid.lab.yaml` from `acceptance/smart-city-grid.design.md` (scripts in `acceptance/scripts/*.py`), `pt_lab_validate` ok.
- [ ] (user) new empty file; `pt_lab_build` → `done`.
- [ ] Checks: ping6 Admin-PC → every router/server/controller; every IoT device registered on its server; parking LED colour follows the metal sensor; street lamp follows webcam + light; grid MCU switches source; `pt_lab_check` clean.
- [ ] TP report in French (`templates` of the skill) with design choices and EUI-64 explanation.

### Task 9: Regression on the smart-home TP

- [ ] **Step 1 (user):** open the solved TP copy. `pt_read_network` → save `acceptance/smart-home.reference.json` (scrubbed of keys).
- [ ] **Step 2:** write `acceptance/smart-home.lab.yaml` from the reference (programs copied from the MCU/SBC files via `pt_program read`), `pt_lab_validate` → ok.
- [ ] **Step 3 (user):** new empty file; `pt_lab_build acceptance/smart-home.lab.yaml` → `done` (or only `manual_steps` left).
- [ ] **Step 4:** `pt_read_network` → `compare` with the reference → all categories empty except documented differences; `pt_lab_check` → no unassociated clients; MCU output shows the fire logic (`pt_program output MCU0`); PC0 ping Server0.
- [ ] **Step 5:** README (phase 3 sections, pt_program, pt_lab_check), commit `feat: smart-home acceptance; phase 3 complete`.
