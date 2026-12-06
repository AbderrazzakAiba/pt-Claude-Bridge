"""Turn a Lab into ordered build steps, each one ptb batch call."""
import json
from dataclasses import dataclass, field
from typing import Literal

from ptbridge.catalog import LINK_TYPES, Catalog
from ptbridge.spec import Lab, SpecError
from ptbridge.wifi import ap_items

StepName = Literal["devices", "modules", "links", "ios", "hosts", "wireless", "programs"]
STEP_FUNCS: dict[str, str] = {
    "devices": "addDevices", "modules": "addModules", "links": "addLinks",
    "ios": "configureIos", "hosts": "configureHosts", "wireless": "configureWireless",
    "programs": "writePrograms",
}
# Wi-Fi clients are not a build step: PT keeps neither their live settings across a save nor
# re-associates them; ptbridge.patch writes them into the saved .pkt (see docs/pt9-api-notes.md).
# IPv6 host addresses cannot be set through PT's ipc API:
# they are written into the saved .pkt by ptbridge.patch (pt_lab_patch).


# Lines people copy from lab statements that the build handles itself.
_MODE_ENTRY = {"enable", "en", "configure terminal", "conf t", "config t", "configure t"}


def _ios_lines(text: str) -> list[str]:
    lines = [ln.strip() for ln in text.splitlines()]
    return [ln for ln in lines if ln and not ln.startswith("!") and ln.lower() not in _MODE_ENTRY]


@dataclass
class Step:
    name: StepName
    items: list[dict]
    js: str


@dataclass
class Existing:
    devices: set[str] = field(default_factory=set)
    links: set[frozenset[str]] = field(default_factory=set)


def _check_models(lab: Lab, catalog: Catalog) -> None:
    msgs = []
    for d in lab.devices:
        try:
            catalog.type_of(d.model)
        except KeyError as e:
            msgs.append(f"devices: {d.name}: {e.args[0]}")
        for m in d.modules:
            try:
                catalog.module_type_of(m.model)
            except KeyError as e:
                msgs.append(f"devices: {d.name} slot {m.slot}: {e.args[0]}")
    if msgs:
        raise SpecError(msgs)


def plan_build(lab: Lab, catalog: Catalog, existing: Existing | None = None) -> list[Step]:
    _check_models(lab, catalog)
    existing = existing or Existing()
    new_devices = [d for d in lab.devices if d.name not in existing.devices]
    items: dict[str, list[dict]] = {
        "devices": [
            {"name": d.name, "model": d.model, "type": catalog.type_of(d.model), "x": d.x, "y": d.y,
             **({"properties": d.properties} if d.properties else {})}
            for d in new_devices
        ],
        "modules": [
            {"device": d.name, "slot": m.slot, "model": m.model, "type": catalog.module_type_of(m.model)}
            for d in new_devices for m in d.modules
        ],
        "links": [
            {"a_dev": a[0], "a_port": a[1], "b_dev": b[0], "b_port": b[1], "type": LINK_TYPES[link.cable]}
            for link in lab.links
            for a, b in [link.ends()]
            if frozenset({link.a, link.b}) not in existing.links
        ],
        "ios": [
            {"device": dev, "lines": _ios_lines(text)}
            for dev, text in lab.ios.items()
        ],
        "hosts": [
            {
                "device": dev,
                "dhcp": h.dhcp,
                "ip": str(h.ip.ip) if h.ip else None,
                "mask": str(h.ip.netmask) if h.ip else None,
                "gateway": str(h.gateway) if h.gateway else None,
                "dns": str(h.dns) if h.dns else None,
            }
            for dev, h in lab.hosts.items()
            if h.ip is not None or h.dhcp
        ],
        "wireless": ap_items(lab),
        "programs": [
            {"device": dev, "project": p.project, "language": p.language, "files": dict(p.files), "run": p.run}
            for dev, p in lab.programs.items()
        ],
    }
    return [
        Step(name, items[name], f"return ptb.{STEP_FUNCS[name]}({json.dumps(items[name])});")
        for name in STEP_FUNCS
        if items[name]
    ]
