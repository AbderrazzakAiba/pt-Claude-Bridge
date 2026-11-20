"""lab.yaml: the declarative description of a Packet Tracer lab (phase 2 sections)."""
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from ptbridge.catalog import LINK_TYPES

PHASE3_SECTIONS = ("wireless", "servers", "programs", "cellular", "iot_server", "manual_steps")
Cable = Literal[tuple(LINK_TYPES)]  # type: ignore[valid-type]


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


class Host(_Strict):
    ip: IPv4Interface | None = None
    gateway: IPv4Address | None = None
    dns: IPv4Address | None = None
    dhcp: bool = False

    @model_validator(mode="after")
    def _ip_or_dhcp(self) -> "Host":
        if (self.ip is None) == (not self.dhcp):
            raise ValueError("set either ip or dhcp: true")
        return self


class Lab(_Strict):
    lab: str
    mode: Literal["new", "apply"] = "new"
    devices: list[Device] = []
    links: list[Link] = []
    ios: dict[str, str] = {}
    hosts: dict[str, Host] = {}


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
        for section in ("ios", "hosts"):
            for dev in getattr(lab, section):
                if dev not in names:
                    msgs.append(f"{section}: '{dev}' is not in devices")
    return msgs


def load_spec(text_or_path: str) -> Lab:
    text = text_or_path
    if text_or_path.strip().lower().endswith((".yaml", ".yml")) and Path(text_or_path).is_file():
        text = Path(text_or_path).read_text(encoding="utf-8")
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise SpecError([f"YAML syntax error: {e}"]) from e
    if not isinstance(raw, dict):
        raise SpecError(["the lab file must be a YAML mapping (key: value)"])
    later = [k for k in PHASE3_SECTIONS if k in raw]
    if later:
        raise SpecError([f"'{k}' is not supported yet (phase 3)" for k in later])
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
