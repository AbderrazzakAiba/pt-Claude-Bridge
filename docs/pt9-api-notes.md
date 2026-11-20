# Packet Tracer 9.0.1 — API notes (discovered 2026-11-20)

What PT's script `ipc` API can and cannot do, found by live probes and by reading the user's own
`.pkt` files (decrypted with `ptbridge.ptfile`). Source of truth for the runtime (`ptb.js`) and the
file patcher.

## Scriptable through ipc

| Topic | Calls |
|---|---|
| Device catalog | `ipc.hardwareFactory().devices().getAvailableDeviceAt(i).getModel()/getType()` (161 models), `.modules()` (192) |
| IOS CLI | `device.enterCommand(cmd, mode)` → `{first: status, second: output}`; status 0 ok, 1 ambiguous, 2 invalid, 3 incomplete; mode `"global"` enters global config first; no automatic parent-mode fallback; console prompt is not maintained |
| Host CLI | `getCommandLine().enterCommand(cmd)` + poll `getOutput()` until `getPrompt()` (ping is asynchronous) |
| Host IPv4 | port `setIpSubnetMask`, `setDefaultGateway`, `setDnsServerIp`; device `setDhcpFlag` |
| Host IPv6 | port `setIpv6Enabled`, `addIpv6Address`, `setIpv6LinkLocal`, `setv6DefaultGateway`, `getMacAddress` |
| Wi-Fi | `getProcess("WirelessServer")` (AP, Cell-Tower, Central-Office, DLC100) / `"WirelessClient"` (things, MCU, SBC, phones, servers): `setSsid`, `setAuthenType(0–7)`, `setEncryptType`, key `getWpaProcess().setKey()`; association visible via `getCurrentApMac()` |
| DNS | `getProcess("DnsServer")`: `setEnable`, `addARecordToNameServerDb(name, ip)` |
| HTTP | `getProcess("HttpServer")`: `setEnable`, `getPage`, `setPageContents` |
| DHCP pools | Server-PT `getProcess("DhcpServerMainProcess").getDhcpServerProcessByPortName("FastEthernet0")`; Central-Office/DLC100 `getProcess("DhcpServer")`; `addNewPool` argument shape still unknown |
| MCU/SBC programs | `getProcess("FileManager").getFileSystem("Dev:")`: `addDirectory(name, true)`, `dir.addTextFile(name, text, true)`, `removeFile(name, true)`; projects = folders `"<Name> (Python)"`; `runProject(name, true)`; `getProgrammingSerialOutputs()` |
| Workspace | `addDevice(type, model, x, y)`, `createLink(a, pa, b, pb, linkType)`, `removeDevice(name)`, port `deleteLink()` |
| Files | `appWindow().fileSaveToBytes()/fileOpenFromBytes()` exist but need the *File Operations* privilege (not granted, user decision 2026-11-20) |

## NOT scriptable through ipc → patch the saved .pkt XML

| Topic | XML (inside `<DEVICE><ENGINE>`) | Seen in |
|---|---|---|
| IoT registration (client) | `<IOE_CLIENT><CLIENT_MODE>REMOTE_SERVER</CLIENT_MODE><SERVER_ADDRESS>2001:DB8:100::10</SERVER_ADDRESS><USERNAME>admin</USERNAME><PASSWORD>admin</PASSWORD></IOE_CLIENT>`; modes `NO_SERVER`, `REMOTE_SERVER` (IPv6 addresses work) | LAST_completed.pkt |
| IoT server accounts | `<IOE_USER_MANAGER><USERS><USER><NAME/><PASSWORD/><DEVICES><IOE_DEVICE><NAME/><SERIAL/><ALIAS/><TYPE/></IOE_DEVICE>…</DEVICES></USER></USERS></IOE_USER_MANAGER>` | LAST_completed.pkt |
| IoT service on a server | `<REGISTRATION_SEVER>true</REGISTRATION_SEVER>` (sic) | LAST_completed.pkt |
| Cloud-PT | `<MODEM_CONNECTION_TYPES>`, `<MODEM_CONNECTIONS><CONNECTION><PORT1>Coaxial7</PORT1><PORT2>Ethernet6</PORT2></CONNECTION></MODEM_CONNECTIONS>`, `<CONNECTIONS/>` (Ethernet pass-through format: to confirm) | LAST_completed.pkt |
| custom I/O links | `<LINKS><LINK><TYPE>eCustomIOLink</TYPE><CABLE><FROM>save-ref-id:…</FROM><PORT>D2</PORT><TO>save-ref-id:…</TO><PORT>D0</PORT>…</CABLE></LINK>`; `createLink(…, 8114)` returns false for these connectors | TP2_IoT_Edge_Cloud.pkt |

Link `<TYPE>` values seen: `eStraightThrough`, `eCrossOver`, `eCopper`, `eCoaxial`, `eCustomIOLink`.
Devices are referenced by `<SAVE_REF_ID>save-ref-id:N</SAVE_REF_ID>`.

## .pkt format (verified)

`ptbridge.ptfile.decrypt_pkt / encrypt_pkt`: zlib (4-byte BE size prefix) → xor obfuscation →
Twofish-128-EAX (key 16×0x89, nonce 16×0x10, 16-byte tag) → reverse + xor. A PT 9.0.1 file
decrypts (tag verified) and our re-encrypted file opens in PT 9.0.1 (2026-11-20, TP1.pkt round trip).
Only the user's own `.pkt` files; `.pka` activity files are out of scope.

## Other PT 9 behaviour

- PT adds a `Power Distribution Device` (type 45) when devices are created.
- Type ids differ from Builder's table (MCU 36, SBC 37, Thing 39, Cell-Tower 31, Central-Office 32, …): always read from the catalog.
- MCU-PT / LED expose no ports through `getPortAt`; custom I/O connectors are `D0…D5`, `A0…A3`.
- Long-running regex over a 450 KB `serializeToXml` string can stall PT's script engine for > 60 s: use `indexOf`.
