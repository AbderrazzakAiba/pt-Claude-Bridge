# PT Claude Bridge — Phase 3b (Wi-Fi) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the `lab.yaml` `wireless` section (access points, Home Gateways, Wi-Fi clients with open/WEP/WPA/WPA2 security) is built, and the tools report which clients did not associate.

**Architecture:** Access points are set live through ipc in a new `wireless` build step (PT keeps their settings in the saved file). Clients cannot be set live in a way that survives a save (see below), so the `.pkt` patch stage writes their settings into the saved file; PT associates them when the user opens the patched file. A new `pt_lab_check` tool reads associations live.

**Tech Stack:** Python 3.13, pydantic, pytest, Node tests for `ptb.js` (as phases 2/3).

**Spec:** `docs/design/2026-11-20-pt-claude-bridge-design.md` §9 (`wireless` example), §13 phase 3; phase 3 plan `docs/superpowers/plans/2026-11-20-phase3-iot-wireless.md` (conventions, patch stage).

## Live findings this plan rests on (PT 9.0.1, 2026-11-20 / 2026-12-06, scratch file `wifi-probe.pkt`)

- Security ints, read from APs the user set by hand: `open` auth 0 / encrypt 0; `wep` 1/1 (10-hex key); `wpa-psk` 2/4; `wpa2-psk` (AES) 4/4. Key: `getWpaProcess().setKey(k)` for WPA/WPA2, `getWepProcess().setKey(k)` for WEP.
- `WirelessServer` on AccessPoint-PT(-N/-A/-AC) and DLC100 (Home Gateway): `setSsid`, `setAuthenType`, `setEncryptType`, `setStandardChannel(n)`; saved in `<WIRELESS_SERVER><WIRELESS_COMMON>` (key in `<WEP_PROCESS><KEY>`). AP settings set by code **survive save/reopen**.
- Client setters (`WirelessClient.setSsid/…`) change the live object, but PT never re-associates after a change (8 triggers tried: port/device power, `resetAllAssociations`, NIC swap, dummy AP…), and the saved file still holds `Default` in `WIRELESS_COMMON` and `CURRENT_PROFILE`. `addProfile`/`setCurrentProfile` reject every argument shape tried.
- Writing the client's `<WIRELESS_CLIENT>` (WIRELESS_COMMON SSID/AUTHEN_TYPE/ENCRYPT_TYPE + `<WEP_PROCESS>` key, and SSID/AUTHEN_TYPE/ENCRYPT_TYPE/WEP_KEY in every `<WIRELESS_PROFILE>`) into the saved file **works**: on open, phone/laptop/Smart LED clients associated with the matching AP or Home Gateway (open and WPA2); a wrong WPA2 key did not associate.
- Association is readable live: `WirelessClient.getCurrentApMac()` = MAC of the AP's radio port (`Port 1` on AccessPoint-PT, `Wireless` on DLC100), `undefined` when not associated. It is stale until the file is reopened.
- Wireless NICs: laptop `PT-LAPTOP-NM-1W` (slot 0, replaces the wired NIC, gives `Wireless0`), things `PT-IOT-NM-1W` (slot 0); smartphones have `Wireless0` built in. These use the existing `modules` section.

## Global Constraints

- All phase 1–3 constraints hold. Runtime version bump on the `ptb.js` change: `0.4.0`.
- Security names stay `open | wep | wpa-psk | wpa2-psk`. Table (one place, `src/ptbridge/wifi.py`): `open (0,0)`, `wep (1,1)`, `wpa-psk (2,4)`, `wpa2-psk (4,4)`.
- WEP keys: exactly 10 hex digits (the only form tested live; 26-hex is refused with a message, cost: no 128-bit WEP).
- Keys are lab placeholders but are never echoed: not in build reports, patch `changes`, `pt_lab_check` output or error messages.
- Client settings are written only by the patch stage; APs only by the build step.

## Review Focus

1. **Client device with no wireless port** (e.g. a laptop whose `PT-LAPTOP-NM-1W` module was forgotten, or a thing still on its wired NIC) → the saved block has a `<WIRELESS_CLIENT>` but no `Wireless*` port: patch error naming the device and the module to add (Task 3 `test_client_without_wireless_port_rejected`).
2. **SSID or key with XML special characters** (`&`, `<`, `"`) → escaped in the file, patching twice gives the same XML (Task 3 `test_wifi_values_escaped_and_stable`).
3. **Keys leaking into output** → no key text in `changes`, build step results or check output (Task 2 node `wireless results carry no key`, Task 3 `test_changes_never_show_keys`).
4. **Client whose SSID no AP of the lab declares** → spec warning (existing) and `pt_lab_check` lists it as `no access point with SSID 'X'` (Task 4 `test_check_ssid_without_ap`).
5. **pt_lab_check before the patched file is opened** → clients show stale or no association: the tool result says the check is valid only after opening the patched file (Task 4 `test_check_result_carries_hint`).

---

## File structure

```
src/ptbridge/wifi.py           security table, AP step items, client patch, association check (pure)
src/ptbridge/spec.py           WEP 10-hex rule, SSID 1–32 chars, channel 1–13, remove the wireless refusal
src/ptbridge/planner.py        step "wireless" (after hosts) -> ptb.configureWireless
src/ptbridge/runtime/ptb.js    configureWireless (APs), wirelessStatus (associations); version 0.4.0
src/ptbridge/patch.py          apply_patches also writes wireless clients (calls wifi.patch_client)
src/ptbridge/server.py         pt_lab_check tool; pt_lab_patch docstring
examples/labs/wifi-home.lab.yaml   live test lab
docs/pt9-api-notes.md, README.md   findings and usage
tests/test_wifi.py, tests/js/runtime_wifi.test.js
```

### Task 1: Spec rules and the security table

**Files:** Create `src/ptbridge/wifi.py`. Modify `src/ptbridge/spec.py`. Test: `tests/test_wifi.py`, `tests/test_spec_p3.py`.

**Interfaces:**
- Produces: `SECURITY: dict[str, tuple[int, int]]` (name → (auth, encrypt)) in `wifi.py`; spec `AccessPoint(ssid, security, key, channel: int | None)`, `WifiClient(ssid, security, key)` unchanged in shape.

- [ ] **Step 1: tests.** `test_security_table` asserts the exact four tuples above. In `test_spec_p3.py`: `test_wep_key_must_be_10_hex` (26 hex → error containing `10`), `test_ssid_length` (`""` and 33 chars → error), `test_channel_range` (0 and 14 → error, 6 ok), and change `test_wireless_refused_until_built` into `test_wireless_section_accepted` (a lab with one AP and one matching client loads with no errors). Old behaviour intentionally changed: note it in the ledger.
- [ ] **Step 2:** run `pytest tests/test_wifi.py tests/test_spec_p3.py -q` → FAIL.
- [ ] **Step 3:** implement: `SECURITY` in `wifi.py`; in `spec.py` `ssid: str = Field(min_length=1, max_length=32)`, `channel: int | None = Field(None, ge=1, le=13)`, WEP rule = 10 hex digits, delete the `wireless … not supported yet` message in `_cross_check`.
- [ ] **Step 4:** full suite `pytest -q` → all pass.
- [ ] **Step 5:** commit `feat: wireless spec rules and PT security table`.

### Task 2: Access points in the build (runtime + planner)

**Files:** Modify `src/ptbridge/runtime/ptb.js`, `src/ptbridge/config.py` (`RUNTIME_VERSION = "0.4.0"`), `src/ptbridge/planner.py`, `src/ptbridge/wifi.py`. Test: `tests/js/runtime_wifi.test.js`, `tests/test_planner.py`.

**Interfaces:**
- Produces: `wifi.ap_items(lab) -> list[dict]` → `{"device", "ssid", "auth", "encrypt", "key", "channel"}` (key `None` for open, channel `None` when unset).
- `ptb.configureWireless(items)` → per-item results (`each`), item label = device; sets `setSsid`, `setEncryptType`, `setAuthenType`, key via `getWpaProcess()` (auth 2/4) or `getWepProcess()` (auth 1), `setStandardChannel` when given. Throws `"<device> has no wireless access point"` when `getProcess("WirelessServer")` is missing. `detail: {ssid}` only.
- `ptb.wirelessStatus(names)` → `{aps: [{device, ssid, macs: [MAC of every port]}], clients: [{device, ssid, ap_mac: string|null}]}` for the given names (APs = devices with WirelessServer, clients = with WirelessClient); `ap_mac` null when `getCurrentApMac()` is undefined/empty.
- Planner: `StepName` gains `"wireless"`; `STEP_FUNCS` order `devices, modules, links, ios, hosts, wireless, programs`; items from `wifi.ap_items`. Clients are not a build step.

- [ ] **Step 1: node tests** (fake ipc with WirelessServer/WirelessClient recording calls): `wireless ap wpa2` (calls in order key → encrypt 4 → auth 4 → ssid, channel 6 set), `wireless ap wep uses the WEP process`, `wireless ap open sets no key`, `device without WirelessServer fails alone`, `wireless results carry no key` (JSON of results has no key text), `wirelessStatus reports ap macs and client ap_mac null when undefined`.
- [ ] **Step 2: pytest** `test_wireless_step_after_hosts_has_only_aps` (lab with AP + client: one `wireless` step, one item, auth/encrypt 4/4, key passed, no client item), `test_no_wireless_step_without_aps`.
- [ ] **Step 3:** run `node tests/js/runtime_wifi.test.js` and `pytest tests/test_planner.py -q` → FAIL.
- [ ] **Step 4:** implement as in Interfaces; `ptb.version = "0.4.0"`.
- [ ] **Step 5:** all node tests + `pytest -q` → pass. Commit `feat: wireless build step for access points (runtime 0.4.0)`.

### Task 3: Wi-Fi clients in the patch stage

**Files:** Modify `src/ptbridge/wifi.py`, `src/ptbridge/patch.py`, `src/ptbridge/server.py` (docstring only). Test: `tests/test_wifi.py`.

**Interfaces:**
- Produces: `wifi.patch_client(block: str, ssid: str, auth: int, encrypt: int, key: str | None) -> str` (one `<DEVICE>` block in, block out; raises `PatchError`); `apply_patches` calls it for every `lab.wireless.clients` entry and appends `"<device>: Wi-Fi '<ssid>' (<security>)"` to changes.
- Edits inside `<WIRELESS_CLIENT>` only: in `<WIRELESS_COMMON>` set `SSID`, `ENCRYPT_TYPE`, `AUTHEN_TYPE`; remove any `<WEP_PROCESS>…</WEP_PROCESS>` and, when a key is given, insert `<WEP_PROCESS><KEY>k</KEY><USERID></USERID><PASSWORD></PASSWORD><ENCRYPTION>e</ENCRYPTION></WEP_PROCESS>` before `<STANDARD_CHANNEL5G>`; in every `<WIRELESS_PROFILE>` set `SSID`, `AUTHEN_TYPE`, `ENCRYPT_TYPE`, `WEP_KEY` (empty for open). All values escaped (`_sub_tag`).
- Errors: no `<WIRELESS_CLIENT>` → `"<dev>: not a Wi-Fi client device"`; no `<NAME>Wireless…` port in the block (check `<PORT>` names / `TYPE` text containing `Wireless`; use the fixture cut from `wifi-probe.pkt` to pick the marker) → `"<dev>: no wireless port — add a wireless module (laptop PT-LAPTOP-NM-1W, thing PT-IOT-NM-1W) in modules"`.

- [ ] **Step 1: fixture.** Cut the `Z-PHONE3` (smartphone) and `Z-LAP` (laptop with PT-LAPTOP-NM-1W) device blocks from the decrypted `wifi-probe.pkt` into `tests/fixtures/wifi_clients.xml` (scratch devices, no user data, no keys besides the test placeholders) plus one block of a wired-only device (Z-LED before its NIC swap is not available: use the PC block from an existing fixture or a minimal hand-written block with `<WIRELESS_CLIENT>` and only a `FastEthernet0` port).
- [ ] **Step 2: tests** `test_client_wpa2_written` (common + both profiles carry SSID `HomeNet`, 4/4, key; WEP_PROCESS ENCRYPTION 4), `test_client_open_clears_key` (patch WPA2 then open → no WEP_PROCESS, empty WEP_KEY), `test_wifi_values_escaped_and_stable` (SSID `A&B<"`, key `k&<>"12345`: escaped, second patch identical), `test_client_without_wireless_port_rejected`, `test_not_a_wifi_device_rejected`, `test_changes_never_show_keys` (apply_patches changes contain no key text), `test_apply_patches_needs_no_macs_for_wifi` (lab with only wireless clients patches with `macs={}`).
- [ ] **Step 3:** `pytest tests/test_wifi.py -q` → FAIL. **Step 4:** implement. **Step 5:** `pytest -q` → pass. Commit `feat: patch stage writes Wi-Fi client settings`.

### Task 4: `pt_lab_check` (association check)

**Files:** Modify `src/ptbridge/wifi.py`, `src/ptbridge/server.py`. Test: `tests/test_wifi.py`, `tests/test_server.py`.

**Interfaces:**
- Produces: `wifi.check_associations(lab: Lab, status: dict) -> list[dict]` → one entry per unassociated or wrongly associated client `{"device", "problem"}`; problems: `"not associated"`, `"no access point with SSID '<ssid>'"` (no AP in the lab nor in `status.aps` with that SSID), `"associated with <AP device> (SSID '<x>'), expected SSID '<y>'"`.
- Tool `pt_lab_check(spec: str) -> {"unassociated_clients": [...], "checked": n, "note": "Valid after opening the patched file: PT associates Wi-Fi clients when it loads a file."}`; calls `ptb.wirelessStatus` with every AP and client name of the lab.

- [ ] **Step 1: tests** `test_check_all_associated` (empty list), `test_check_not_associated`, `test_check_wrong_ap`, `test_check_ssid_without_ap`, server `test_check_result_carries_hint` (fake client returning a status dict).
- [ ] **Step 2:** FAIL → implement → `pytest -q` pass. Commit `feat: pt_lab_check reports Wi-Fi clients that did not associate`.

### Task 5: Live test lab and docs

**Files:** Create `examples/labs/wifi-home.lab.yaml`. Modify `docs/pt9-api-notes.md` (Wi-Fi row: ints, client patch, stale `getCurrentApMac`, NIC modules), `README.md` (wireless section, `pt_lab_check`, workflow build → save → patch → open → check).

Lab: `HGW` DLC100 SSID `HomeNet` wpa2-psk; `AP1` AccessPoint-PT-N SSID `Guest` open, channel 6, cabled to `HGW:Ethernet 1`; `Laptop1` Laptop-PT + `PT-LAPTOP-NM-1W` → HomeNet; `Phone1` SMARTPHONE-PT → HomeNet; `Lamp1` Smart LED + `PT-IOT-NM-1W` → Guest; hosts all `dhcp: true` (the Home Gateway serves DHCP by default).

- [ ] **Step 1:** `pt_lab_validate` → ok, no warnings.
- [ ] **Step 2 (user):** new empty file; `pt_lab_build` → done (wireless step ok for HGW and AP1).
- [ ] **Step 3 (user):** save as `wifi-home.pkt`; `pt_lab_patch` → 3 client changes; user opens `wifi-home.patched.pkt`.
- [ ] **Step 4:** `pt_lab_check` → empty list; `pt_cli Laptop1 ipconfig` shows a 192.168.0.x address; `ping` Laptop1 → Phone1 succeeds. Record results in the ledger.
- [ ] **Step 5:** commit `docs: Wi-Fi notes, README and live test lab`.

### Final

- [ ] Fresh whole-branch review (most capable model) of the range; fix Critical/Important with tests; ledger entries for each fix.
- [ ] Tell the user (Arabic): what works, what does not (WEP 128-bit, client settings need the save/patch/open round trip, Enterprise modes not covered).

Branch: `feat/phase3b-wifi` from `feat/phase3-iot`. Ledger: `.superpowers/sdd/2026-12-06-phase3b-wifi/progress.md`.
