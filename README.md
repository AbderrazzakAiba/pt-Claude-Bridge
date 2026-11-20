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

## Tools (phase 1)

| Tool | What it does |
|---|---|
| `pt_status` | Connection, role (owner/forwarder), runtime version check, device count |
| `pt_read_network` | Devices (name, model, PT type id, position, ports with IP/mask/link) and cable links |
| `pt_inspect` | Methods of a PT object, read-only getter paths like `ipc.network().getDevice('MCU0')` |
| `pt_eval` | Raw JavaScript in PT. **Off** unless the server env has `PTB_ALLOW_EVAL=1` |

## Security

- Bridge listens on `127.0.0.1` only; every request needs the token; requests with a foreign
  `Host` header are refused (DNS-rebinding defence).
- Least-privilege PT extension (no *File Operations* privilege).
- `pt_eval` disabled by default.

## Known limits (phase 1)

- `pt_read_network` lists cable links only; wireless associations come in phase 3.
- The extension talks to port 54321; changing `PTB_PORT` also needs `CB_URL` in
  `extension/interface/interface.js` and a rebuilt `.pts`.

## Development

```bash
.venv\Scripts\python -m pytest -q          # unit tests
.venv\Scripts\python scripts\live_check.py # live checks, PT open with Claude Bridge
```
