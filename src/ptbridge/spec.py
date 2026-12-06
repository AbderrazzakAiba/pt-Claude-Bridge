"""lab.yaml: the declarative description of a Packet Tracer lab."""
from ipaddress import IPv4Address, IPv4Interface, IPv6Address, IPv6Network
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ptbridge.catalog import LINK_TYPES

Cable = Literal[tuple(LINK_TYPES)]  # type: ignore[valid-type]
Security = Literal["open", "wep", "wpa-psk", "wpa2-psk"]


class SpecError(ValueError):
    def __init__(self, messages: list[str]):
        super().__init__("\n".join(messages))
        self.messages = messages


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Module(_Strict):
    slot: str
    model: str


class Device(_Strict):
    name: str
    model: str
    x: int = 0
    y: int = 0
    modules: list[Module] = []
    properties: dict[str, str] = {}  # custom variables read by device scripts (getDeviceProperty)

    @field_validator("properties", mode="before")
    @classmethod
    def _props_as_text(cls, v):
        return {str(k): str(val) for k, val in (v or {}).items()}


class Link(_Strict):
    a: str
    b: str
    cable: Cable = "straight"

    @field_validator("a", "b")
    @classmethod
    def _endpoint(cls, v: str) -> str:
        dev, sep, port = v.partition(":")
        if not (sep and dev.strip() and port.strip()):
            raise ValueError(f"use Device:Interface, got '{v}'")
        return v

    def ends(self) -> list[tuple[str, str]]:
        return [tuple(e.split(":", 1)) for e in (self.a, self.b)]  # type: ignore[misc]


class Ipv6Host(_Strict):
    prefix: IPv6Network
    address: IPv6Address | None = None   # None = EUI-64 from the device MAC
    # an IPv6 address, or a router port "Device:Port" = that port's EUI-64 link-local (computed
    # from its MAC at patch time; PT rewrites an 'eui-64' global address after a manual link-local)
    gateway: IPv6Address | str

    @field_validator("gateway", mode="before")
    @classmethod
    def _gateway(cls, v):
        try:
            return IPv6Address(str(v))
        except ValueError:
            pass
        dev, sep, port = str(v).partition(":")
        if not (sep and dev.strip() and port.strip()) or ":" in port:
            raise ValueError(f"gateway must be an IPv6 address or a router port 'Device:Port', got '{v}'")
        return str(v)

    def gateway_port(self) -> str | None:
        return self.gateway if isinstance(self.gateway, str) else None


class Host(_Strict):
    ip: IPv4Interface | None = None
    gateway: IPv4Address | None = None
    dns: IPv4Address | None = None
    dhcp: bool = False
    ipv6: Ipv6Host | None = None

    @model_validator(mode="after")
    def _some_address(self) -> "Host":
        if self.ip is not None and self.dhcp:
            raise ValueError("set either ip or dhcp: true, not both")
        if self.ip is None and not self.dhcp and self.ipv6 is None:
            raise ValueError("set ip, dhcp or ipv6")
        return self


class _WifiBase(_Strict):
    ssid: str = Field(min_length=1, max_length=32)
    security: Security = "open"
    key: str | None = None

    @model_validator(mode="after")
    def _key_rules(self):
        if self.security == "open":
            if self.key:
                raise ValueError("key is set but security is open: add security (wpa2-psk, wpa-psk or wep)")
            return self
        if not self.key:
            raise ValueError(f"key is required for security {self.security}")
        if self.security in ("wpa-psk", "wpa2-psk") and not 8 <= len(self.key) <= 63:
            raise ValueError("WPA/WPA2 key must be 8 to 63 characters")
        # only the 10-hex (64-bit) WEP key was tested in PT 9.0.1
        if self.security == "wep" and not (len(self.key) == 10 and all(c in "0123456789abcdefABCDEF" for c in self.key)):
            raise ValueError("WEP key must be exactly 10 hex digits")
        return self


class AccessPoint(_WifiBase):
    channel: int | None = Field(None, ge=1, le=13)


class WifiClient(_WifiBase):
    pass


class Wireless(_Strict):
    access_points: dict[str, AccessPoint] = {}
    clients: dict[str, WifiClient] = {}


class DnsRecord(_Strict):
    name: str
    ip: IPv4Address | IPv6Address


class IotService(_Strict):
    user: str = "admin"
    password: str = "admin"


class Server(_Strict):
    iot: IotService | None = None
    dns: list[DnsRecord] = []
    http: bool | None = None


class IotRegistration(_Strict):
    server: str
    user: str = "admin"
    password: str = "admin"


class Cloud(_Strict):
    connections: list[list[str]] = []

    @field_validator("connections")
    @classmethod
    def _pairs(cls, v):
        for pair in v:
            if len(pair) != 2:
                raise ValueError("each connection is a pair of cloud port names")
        return v


MAIN_FILE = {"python": "main.py", "javascript": "main.js"}


class Program(_Strict):
    project: str
    language: Literal["python", "javascript"] = "python"
    files: dict[str, str]
    run: bool = True

    @model_validator(mode="after")
    def _main(self) -> "Program":
        if MAIN_FILE[self.language] not in self.files:
            raise ValueError(f"a {self.language} program needs {MAIN_FILE[self.language]}")
        return self


class Lab(_Strict):
    lab: str
    mode: Literal["new", "apply"] = "new"
    devices: list[Device] = []
    links: list[Link] = []
    ios: dict[str, str] = {}
    hosts: dict[str, Host] = {}
    wireless: Wireless | None = None
    servers: dict[str, Server] = {}
    iot: dict[str, IotRegistration] = {}
    clouds: dict[str, Cloud] = {}
    programs: dict[str, Program] = {}
    manual_steps: list[str] = []

    def warnings(self) -> list[str]:
        out = []
        if self.wireless:
            ssids = {ap.ssid for ap in self.wireless.access_points.values()}
            for dev, c in self.wireless.clients.items():
                if c.ssid not in ssids:
                    out.append(f"wireless: client {dev} uses SSID '{c.ssid}' that no access point in this lab declares")
        return out


def _cross_check(lab: Lab) -> list[str]:
    msgs: list[str] = []
    names: set[str] = set()
    for d in lab.devices:
        if d.name in names:
            msgs.append(f"devices: duplicate device name '{d.name}'")
        names.add(d.name)
    used: set[str] = set()
    for i, link in enumerate(lab.links):
        for side, (dev, port) in zip("ab", link.ends()):
            if lab.mode == "new" and dev not in names:
                msgs.append(f"links[{i}].{side}: '{dev}' is not in devices")
            key = f"{dev}:{port}"
            if key in used:
                msgs.append(f"links[{i}].{side}: {key} is used by more than one link")
            used.add(key)
    if lab.mode == "new":
        sections = {"ios": lab.ios, "hosts": lab.hosts, "servers": lab.servers, "iot": lab.iot,
                    "clouds": lab.clouds, "programs": lab.programs}
        if lab.wireless:
            sections["wireless.access_points"] = lab.wireless.access_points
            sections["wireless.clients"] = lab.wireless.clients
        for section, entries in sections.items():
            for dev in entries:
                if dev not in names:
                    msgs.append(f"{section}: '{dev}' is not in devices")
        for dev, host in lab.hosts.items():
            ref = host.ipv6.gateway_port() if host.ipv6 else None
            if ref and ref.split(":", 1)[0] not in names:
                msgs.append(f"hosts.{dev}.ipv6.gateway: '{ref.split(':', 1)[0]}' is not in devices")
    # parsed and checked, but pt_lab_build does not configure these yet: refuse, never skip silently
    later = "is not supported yet (deferred): configure it by hand and list it in manual_steps"
    for name, srv in lab.servers.items():
        if srv.dns:
            msgs.append(f"servers.{name}.dns {later}")
        if srv.http is not None:
            msgs.append(f"servers.{name}.http {later}")
    iot_servers = {name for name, s in lab.servers.items() if s.iot}
    for dev, reg in lab.iot.items():
        if reg.server not in iot_servers:
            msgs.append(f"iot: {dev} registers on '{reg.server}', which has no servers.{reg.server}.iot section")
    return msgs


def _load_program_files(raw: dict, base: Path | None) -> list[str]:
    """Replace {file: path} program entries by the file text. Paths must stay inside the lab
    file's folder (a shared lab.yaml must not pull other files from the disk into PT)."""
    msgs = []
    for dev, prog in (raw.get("programs") or {}).items():
        if not isinstance(prog, dict):
            continue
        for fname, content in (prog.get("files") or {}).items():
            if not (isinstance(content, dict) and set(content) == {"file"}):
                continue
            where = f"programs.{dev}.files.{fname}"
            if base is None:
                msgs.append(f"{where}: {{file: ...}} needs a lab file (give the path of the .yaml, not its text)")
                continue
            path = (base / str(content["file"])).resolve()
            if not path.is_relative_to(base):
                msgs.append(f"{where}: {content['file']} is outside the lab file's folder")
                continue
            if not path.is_file():
                msgs.append(f"{where}: file not found: {content['file']}")
                continue
            try:
                prog["files"][fname] = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                msgs.append(f"{where}: cannot read {content['file']} as UTF-8 text ({e.__class__.__name__})")
    return msgs


def load_spec(text_or_path: str) -> Lab:
    text, base = text_or_path, None
    if text_or_path.strip().lower().endswith((".yaml", ".yml")) and Path(text_or_path).is_file():
        text = Path(text_or_path).read_text(encoding="utf-8")
        base = Path(text_or_path).resolve().parent
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise SpecError([f"YAML syntax error: {e}"]) from e
    if not isinstance(raw, dict):
        raise SpecError(["the lab file must be a YAML mapping (key: value)"])
    missing = _load_program_files(raw, base)
    if missing:
        raise SpecError(missing)
    try:
        lab = Lab.model_validate(raw)
    except ValidationError as e:
        raise SpecError(
            [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()]
        ) from e
    msgs = _cross_check(lab)
    if msgs:
        raise SpecError(msgs)
    return lab
