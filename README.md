# PT Claude Bridge

Lets Claude (Claude Code / Claude Desktop) drive **Cisco Packet Tracer 9** directly: describe a
network in plain words, and Claude builds it, configures the devices, runs commands and checks the
result. It can also read and explain a network that is already open.

```
Claude ──MCP(stdio)──► ptbridge (Python) ──HTTP 127.0.0.1:54321──► PT extension "Claude Bridge"
```

**Contents:** [Install](#install) · [First lab](#first-lab) · [Tools](#tools) ·
[Writing a lab.yaml](#writing-a-labyaml) · [Wi-Fi](#wi-fi) · [Troubleshooting](#troubleshooting) ·
[Security](#security) · [Development](#development)

## Requirements

- Windows (the commands below use PowerShell)
- Cisco Packet Tracer 9 (tested on 9.0.1)
- Python 3.11 or later
- Claude Code or Claude Desktop

## Install

### 1. Get the code and install the server

```powershell
git clone https://github.com/AbderrazzakAiba/pt-Claude-Bridge.git
cd pt-Claude-Bridge
python -m venv .venv
.venv\Scripts\python -m pip install -e .
```

### 2. Connect it to Claude

**Claude Code, in this folder only:** nothing to do. The repository ships `.mcp.json`; open Claude
Code in this folder and approve the `packet-tracer` server.

**Claude Code, in every project:** run this inside the `pt-Claude-Bridge` folder:

```powershell
claude mcp add --scope user packet-tracer -- "$PWD\.venv\Scripts\python.exe" -m ptbridge
```

**Claude Desktop:** open *Settings > Developer > Edit Config*, add the server with the full path to
your copy, then restart Claude Desktop:

```json
{
  "mcpServers": {
    "packet-tracer": {
      "command": "C:\\path\\to\\pt-Claude-Bridge\\.venv\\Scripts\\python.exe",
      "args": ["-m", "ptbridge"]
    }
  }
}
```

### 3. Add the extension to Packet Tracer

1. **Extensions > Scripting > Configure PT Script Modules > Add**, and pick
   `extension/dist/claude-bridge.pts`.
2. Select **Claude Bridge** in the list and press **Start**.

To build the `.pts` yourself from the sources, follow
[docs/extension-assembly.md](docs/extension-assembly.md).

### 4. Pair them with the token

Show the token (it is created the first time):

```powershell
.venv\Scripts\python -c "from ptbridge.config import load_or_create_token; print(load_or_create_token())"
```

In Packet Tracer open **Extensions > Claude Bridge**, paste the token and press **Enter**. The window
is yellow ("Waiting for the bridge") until Claude calls a tool, then green.

The token is stored in `%USERPROFILE%\.pt-claude-bridge\token`. Keep it private.

### 5. Check

Ask Claude: *"Check the Packet Tracer connection."* It calls `pt_status`, which should report
`connected: true` and `runtime_ok: true`.

## First lab

1. Open Packet Tracer with an **empty** workspace and the Claude Bridge window open.
2. Ask Claude:

   > Validate `examples/labs/vlan-router-on-a-stick.lab.yaml`, then build it in Packet Tracer.

3. Claude places one router, one switch and four PCs, cables them and configures two VLANs with
   DHCP. Then ask:

   > Run `ipconfig` on PC1 and PC3, then ping PC3 from PC1.

You do not have to write the YAML yourself. Other things to ask:

- *"Build a lab with two sites, each with a router and 3 PCs, connected with OSPF."*
- *"Read the open network and explain its topology."*
- *"PC2 cannot reach the server. Find out why and fix it."*

More examples: [OSPF over a serial link](examples/labs/ospf-two-routers.lab.yaml) ·
[VLANs with router-on-a-stick](examples/labs/vlan-router-on-a-stick.lab.yaml) ·
[Home Wi-Fi](examples/labs/wifi-home.lab.yaml)

## Tools

| Tool | What it does |
|---|---|
| `pt_lab_validate` | Check a `lab.yaml` (path or YAML text); models checked against PT's own catalog |
| `pt_lab_build` | Build a `lab.yaml` into PT; per-step / per-item report; long builds continue in the background |
| `pt_lab_patch` | Write what PT's API cannot set (IPv6 hosts, IoT, clouds, Wi-Fi clients) into a copy of the saved `.pkt` |
| `pt_lab_check` | After opening the patched file: Wi-Fi clients not associated with an AP of their SSID |
| `pt_lab_status` / `pt_lab_cancel` | Follow or stop a background build |
| `pt_cli` | Run IOS commands (routers/switches/ASA) or Command Prompt commands (PCs: ipconfig, ping) and get the output |
| `pt_program` | List, write, run and read the output of programs on MCU/SBC boards |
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

## Writing a lab.yaml

See `examples/labs/`. Main sections: `lab`, `mode` (`new` = empty canvas required, `apply` = add what is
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

- `pt_read_network` lists cable links only, not wireless associations.
- The extension talks to port 54321; changing `PTB_PORT` also needs `CB_URL` in
  `extension/interface/interface.js` and a rebuilt `.pts`.

## Troubleshooting

| Problem | What to do |
|---|---|
| Claude does not list the `packet-tracer` tools | Check that `.venv` exists and the path in the configuration is right, then restart Claude |
| `Packet Tracer is not connected` | Open **Extensions > Claude Bridge** in PT. If it is missing, select the module in *Configure PT Script Modules* and press **Start** |
| The window stays yellow | Normal until Claude calls a tool. If it stays yellow after that, paste the token again |
| The build refuses to start in `new` mode | It needs an empty canvas. Open a new file, or use `mode: apply` to add to the open one |
| PT warns that scripts "were saved in an earlier version" | Harmless, press **OK** |
| Wi-Fi clients do not connect | Save the lab, run `pt_lab_patch`, then open the `.patched.pkt` file |

## Development

```powershell
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m pytest -q          # unit tests
.venv\Scripts\python scripts\live_check.py # live checks, PT open with Claude Bridge
```

Repository layout: `src/ptbridge` (server and PT runtime), `extension` (PT module), `examples`
(ready labs), `tests`, `docs` (design and [notes on PT's API](docs/pt9-api-notes.md)),
`acceptance` (a full smart-city lab), `spike` (early experiments, not needed to use the project).

Design: [docs/design/2026-11-20-pt-claude-bridge-design.md](docs/design/2026-11-20-pt-claude-bridge-design.md).

## License

[MIT](LICENSE). This is an independent project, not affiliated with Cisco or Anthropic.
Cisco Packet Tracer is a trademark of Cisco Systems, Inc.
