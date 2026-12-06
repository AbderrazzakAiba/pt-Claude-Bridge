# PT Claude Bridge

Lets Claude (Claude Code / Claude Desktop) drive **Cisco Packet Tracer 9** directly: read the
network, inspect PT's internal API, and (from phase 2) build complete labs from a `lab.yaml`.

```
Claude ──MCP(stdio)──► ptbridge (Python) ──HTTP 127.0.0.1:54321──► PT extension "Claude Bridge"
```

Design: `docs/design/2026-11-20-pt-claude-bridge-design.md`.

## Install

1. Python ≥ 3.11:
   ```bash
   python -m venv .venv
   .venv\Scripts\pip install -e .[dev]
   ```
2. Build and install the PT extension: follow `docs/extension-assembly.md`
   (sources in `extension/`; PT must assemble the `.pts` itself).
3. Register the MCP server. This repo ships `.mcp.json`, so Claude Code sessions opened in this
   folder see the `packet-tracer` server. For all projects, with the `claude` CLI:
   ```bash
   claude mcp add --scope user packet-tracer -- "D:\pt-Claude-Bridge\.venv\Scripts\python.exe" -m ptbridge
   ```
4. Paste the token from `%USERPROFILE%\.pt-claude-bridge\token` into the Claude Bridge window in PT.
   (Not `%APPDATA%`: Claude desktop is an MSIX app and its AppData writes are redirected.)

The window is yellow ("Waiting for the bridge") until Claude calls a tool, then green.

## Tools

| Tool | What it does |
|---|---|
| `pt_lab_validate` | Check a `lab.yaml` (path or YAML text); models checked against PT's own catalog |
| `pt_lab_build` | Build a `lab.yaml` into PT; per-step / per-item report; long builds continue in the background |
| `pt_lab_patch` | Write what PT's API cannot set (IPv6 hosts, IoT, clouds, Wi-Fi clients) into a copy of the saved `.pkt` |
| `pt_lab_check` | After opening the patched file: Wi-Fi clients not associated with an AP of their SSID |
| `pt_lab_status` / `pt_lab_cancel` | Follow or stop a background build |
| `pt_cli` | Run IOS commands (routers/switches/ASA) or Command Prompt commands (PCs: ipconfig, ping) and get the output |
| `pt_remove` | Remove a device, or the cable on `device:port` |
| `pt_status` | Connection, role (owner/forwarder), runtime version check, device count |
| `pt_read_network` | Devices (name, model, PT type id, position, ports with IP/mask/link) and cable links |
| `pt_inspect` | Methods of a PT object, read-only getter paths like `ipc.network().getDevice('MCU0')` |
| `pt_eval` | Raw JavaScript in PT. **Off** unless the server env has `PTB_ALLOW_EVAL=1` |

## Security

- Bridge listens on `127.0.0.1` only; every request needs the token; requests with a foreign
  `Host` header are refused (DNS-rebinding defence).
- Least-privilege PT extension (no *File Operations* privilege).
- `pt_eval` disabled by default.

## lab.yaml (phase 2)

See `examples/labs/`. Sections: `lab`, `mode` (`new` = empty canvas required, `apply` = add what is
missing and re-send IOS/hosts), `devices` (name, model, x, y, modules), `links` (`a`/`b` as
`Device:Interface`, `cable`: straight, cross, serial, fiber, console, custom_io, …), `ios`
(device → config text), `hosts` (`ip: a.b.c.d/nn`, `gateway`, `dns`, or `dhcp: true`).
Build order: devices → modules → links → ios → hosts. A failing item never stops the others;
a failed step is never retried automatically.

PT 9 quirks handled: IOS errors come back as status codes (1 ambiguous, 2 invalid,
3 incomplete); PT does not leave IOS sub-modes by itself (tracked by the runtime); PT adds a
`Power Distribution Device` on its own (ignored by the empty-canvas check).

The `ptb` JavaScript runtime (`src/ptbridge/runtime/ptb.js`) is installed into PT by the server,
so runtime changes never need a `.pts` rebuild.

## Wi-Fi

`wireless.access_points` (AccessPoint-PT*, Home Gateway DLC100) are set during the build;
`wireless.clients` (laptops with `PT-LAPTOP-NM-1W`, smartphones, things with `PT-IOT-NM-1W`) are
written by `pt_lab_patch`, because PT keeps neither client settings set by code nor re-associates
them. Workflow: `pt_lab_build` → save → `pt_lab_patch` → open the `.patched.pkt` → `pt_lab_check`.
Security: `open`, `wep` (10 hex digits), `wpa-psk`, `wpa2-psk` (8–63 characters). Not covered:
128-bit WEP, WPA/WPA2 Enterprise. Example: `examples/labs/wifi-home.lab.yaml`.

## Known limits

- `pt_read_network` lists cable links only; wireless, IoT programs, servers come in phase 3.
- The extension talks to port 54321; changing `PTB_PORT` also needs `CB_URL` in
  `extension/interface/interface.js` and a rebuilt `.pts`.

## Development

```bash
.venv\Scripts\python -m pytest -q          # unit tests
.venv\Scripts\python scripts\live_check.py # live checks, PT open with Claude Bridge
```
