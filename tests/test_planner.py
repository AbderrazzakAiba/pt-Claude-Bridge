import json
from pathlib import Path

import pytest

from ptbridge.catalog import Catalog
from ptbridge.planner import Existing, plan_build
from ptbridge.spec import SpecError, load_spec

EXAMPLES = Path(__file__).parent.parent / "examples" / "labs"
CAT = Catalog(models={"2911": 0, "2960-24TT": 1, "PC-PT": 8}, modules={"HWIC-2T": 2})


def arg(step):
    js = step.js
    assert js.startswith("return ptb.") and js.endswith(");")
    return json.loads(js[js.index("(") + 1:-2])


def test_order_is_fixed():
    lab = load_spec(str(EXAMPLES / "ospf-two-routers.lab.yaml"))
    assert [s.name for s in plan_build(lab, CAT)] == ["devices", "modules", "links", "ios", "hosts"]


def test_empty_steps_omitted():
    lab = load_spec(str(EXAMPLES / "vlan-router-on-a-stick.lab.yaml"))  # no modules
    assert [s.name for s in plan_build(lab, CAT)] == ["devices", "links", "ios", "hosts"]


def test_js_is_json_args():
    lab = load_spec(str(EXAMPLES / "ospf-two-routers.lab.yaml"))
    steps = {s.name: s for s in plan_build(lab, CAT)}
    assert steps["devices"].js.startswith("return ptb.addDevices(")
    assert arg(steps["devices"])[0] == {"name": "R1", "model": "2911", "type": 0, "x": 250, "y": 100}
    assert arg(steps["modules"])[0] == {"device": "R1", "slot": "0/0", "model": "HWIC-2T", "type": 2}
    assert arg(steps["links"])[0] == {"a_dev": "R1", "a_port": "Serial0/0/0", "b_dev": "R2",
                                      "b_port": "Serial0/0/0", "type": 8106}
    assert arg(steps["hosts"])[0] == {"device": "PC1", "dhcp": False, "ip": "192.168.1.10",
                                      "mask": "255.255.255.0", "gateway": "192.168.1.1", "dns": None}
    assert all(arg(s) == s.items for s in steps.values())


def test_ios_lines_split():
    lab = load_spec(str(EXAMPLES / "ospf-two-routers.lab.yaml"))
    ios = {s.name: s for s in plan_build(lab, CAT)}["ios"].items[0]
    assert ios["device"] == "R1" and ios["lines"][:3] == [
        "hostname R1", "no ip domain-lookup", "interface GigabitEthernet0/0"]
    assert "" not in ios["lines"] and all(line == line.strip() for line in ios["lines"])


def test_apply_skips_existing():
    lab = load_spec(str(EXAMPLES / "ospf-two-routers.lab.yaml"))
    existing = Existing(devices={"R1", "S1"},
                        links={frozenset({"R1:GigabitEthernet0/0", "S1:GigabitEthernet0/1"})})
    steps = {s.name: s for s in plan_build(lab, CAT, existing)}
    assert {d["name"] for d in steps["devices"].items} == {"R2", "S2", "PC1", "PC2"}
    assert [m["device"] for m in steps["modules"].items] == ["R2"]
    assert len(steps["links"].items) == 4
    assert {i["device"] for i in steps["ios"].items} == {"R1", "R2"}  # IOS always re-sent


def test_unknown_model_fails_before_steps():
    lab = load_spec("lab: t\ndevices:\n  - {name: S1, model: '2960'}\n  - {name: X, model: Foo}\n")
    with pytest.raises(SpecError) as e:
        plan_build(lab, CAT)
    assert "2960-24TT" in str(e.value) and "Foo" in str(e.value)


def test_unknown_module_fails():
    lab = load_spec("lab: t\ndevices:\n  - {name: R1, model: '2911', modules: [{slot: '0/0', model: HWIC-9T}]}\n")
    with pytest.raises(SpecError, match="HWIC-9T"):
        plan_build(lab, CAT)


def test_items_with_quotes_stay_valid_js_json():
    lab = load_spec("lab: t\ndevices:\n  - {name: R1, model: '2911'}\nios:\n  R1: |\n    banner motd #it's \"quoted\" </script>#\n")
    ios = {s.name: s for s in plan_build(lab, CAT)}["ios"]
    assert arg(ios)[0]["lines"] == ["banner motd #it's \"quoted\" </script>#"]


def test_ios_drops_comments_and_mode_entry_lines():
    lab = load_spec("lab: t\ndevices:\n  - {name: R1, model: '2911'}\nios:\n  R1: |\n"
                    "    enable\n    configure terminal\n    ! base config\n    hostname R1\n    !\n    conf t\n    end\n")
    ios = {s.name: s for s in plan_build(lab, CAT)}["ios"].items[0]
    assert ios["lines"] == ["hostname R1", "end"]


def test_custom_io_links_built_live_ipv6_only_hosts_go_to_patch_stage():
    lab = load_spec("lab: t\ndevices:\n  - {name: R1, model: '2911'}\n  - {name: PC1, model: PC-PT}\n"
                    "  - {name: PC2, model: PC-PT}\nlinks:\n  - {a: PC1:D0, b: PC2:D0, cable: custom_io}\n"
                    "  - {a: R1:GigabitEthernet0/0, b: PC1:FastEthernet0}\nhosts:\n"
                    "  PC1: {ipv6: {prefix: '2001:db8::/64', gateway: 'fe80::1'}}\n  PC2: {ip: 10.0.0.2/24}\n")
    steps = {s.name: s for s in plan_build(lab, CAT)}
    assert len(steps["links"].items) == 2 and {i["type"] for i in steps["links"].items} == {8114, 8100}
    assert [h["device"] for h in steps["hosts"].items] == ["PC2"]


def test_programs_step_after_hosts():
    lab = load_spec("lab: t\ndevices:\n  - {name: PC1, model: PC-PT}\nprograms:\n"
                    "  PC1: {project: P, files: {main.py: 'print(1)'}}\n")
    steps = plan_build(lab, CAT)
    assert [s.name for s in steps][-1] == "programs"
    assert steps[-1].items == [{"device": "PC1", "project": "P", "language": "python",
                                "files": {"main.py": "print(1)"}, "run": True}]
    assert steps[-1].js.startswith("return ptb.writePrograms(")


def test_device_properties_passed_to_runtime():
    lab = load_spec("lab: t\ndevices:\n  - {name: CAR, model: PC-PT, properties: {ALLOY: 80}}\n  - {name: PC2, model: PC-PT}\n")
    items = {s.name: s for s in plan_build(lab, CAT)}["devices"].items
    assert items[0]["properties"] == {"ALLOY": "80"}
    assert "properties" not in items[1]


WIFI_CAT = Catalog(models={"PC-PT": 8, "AccessPoint-PT": 7, "SMARTPHONE-PT": 20}, modules={})


def test_wireless_step_after_hosts_has_only_aps():
    lab = load_spec("lab: t\ndevices:\n  - {name: AP, model: AccessPoint-PT}\n  - {name: PH, model: SMARTPHONE-PT}\n"
                    "  - {name: PC, model: PC-PT}\nhosts:\n  PC: {dhcp: true}\nprograms:\n"
                    "  PC: {project: P, files: {main.py: 'x'}}\nwireless:\n"
                    "  access_points: {AP: {ssid: Home, security: wpa2-psk, key: labkey123, channel: 6}}\n"
                    "  clients: {PH: {ssid: Home, security: wpa2-psk, key: labkey123}}\n")
    steps = plan_build(lab, WIFI_CAT)
    names = [s.name for s in steps]
    assert names.index("hosts") < names.index("wireless") < names.index("programs")
    step = steps[names.index("wireless")]
    assert step.items == [{"device": "AP", "ssid": "Home", "auth": 4, "encrypt": 4, "key": "labkey123", "channel": 6}]
    assert step.js.startswith("return ptb.configureWireless(")


def test_no_wireless_step_without_aps():
    lab = load_spec("lab: t\ndevices:\n  - {name: PH, model: SMARTPHONE-PT}\nwireless:\n  clients: {PH: {ssid: Home}}\n")
    assert "wireless" not in [s.name for s in plan_build(lab, WIFI_CAT)]
