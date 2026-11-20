from pathlib import Path

import pytest

from ptbridge.spec import Lab, SpecError, load_spec

EXAMPLES = Path(__file__).parent.parent / "examples" / "labs"

BASE = """
lab: t
devices:
  - {name: R1, model: "2911"}
  - {name: PC1, model: PC-PT}
"""


def errors(text):
    with pytest.raises(SpecError) as e:
        load_spec(text)
    return " | ".join(e.value.messages)


@pytest.mark.parametrize("name", ["vlan-router-on-a-stick.lab.yaml", "ospf-two-routers.lab.yaml"])
def test_valid_example_loads(name):
    lab = load_spec(str(EXAMPLES / name))
    assert isinstance(lab, Lab) and lab.devices and lab.links


def test_example_details():
    lab = load_spec(str(EXAMPLES / "ospf-two-routers.lab.yaml"))
    assert lab.devices[0].modules[0].model == "HWIC-2T"
    assert lab.links[0].cable == "serial"
    assert str(lab.hosts["PC1"].ip) == "192.168.1.10/24"


def test_duplicate_device():
    assert "duplicate device name 'R1'" in errors(BASE + '  - {name: R1, model: "2911"}\n')


def test_link_unknown_device():
    msg = errors(BASE + "links:\n  - {a: R1:GigabitEthernet0/0, b: R9:FastEthernet0}\n")
    assert "R9" in msg and "not in devices" in msg


def test_port_used_twice():
    text = BASE + "  - {name: PC2, model: PC-PT}\nlinks:\n" \
        "  - {a: R1:GigabitEthernet0/0, b: PC1:FastEthernet0}\n" \
        "  - {a: R1:GigabitEthernet0/0, b: PC2:FastEthernet0}\n"
    assert "R1:GigabitEthernet0/0 is used by more than one link" in errors(text)


def test_link_endpoint_format():
    assert "Device:Interface" in errors(BASE + "links:\n  - {a: R1, b: PC1:FastEthernet0}\n")


def test_unknown_cable():
    msg = errors(BASE + "links:\n  - {a: R1:G0/0, b: PC1:F0, cable: rope}\n")
    assert "cable" in msg


def test_host_needs_ip_or_dhcp():
    assert "set ip, dhcp or ipv6" in errors(BASE + "hosts:\n  PC1: {gateway: 10.0.0.1}\n")


def test_bad_ip():
    assert "hosts.PC1.ip" in errors(BASE + "hosts:\n  PC1: {ip: 300.1.1.1/24}\n")


def test_ios_unknown_device():
    assert "ios: 'R7' is not in devices" in errors(BASE + "ios:\n  R7: hostname R7\n")


def test_ip_and_dhcp_together_rejected():
    assert "not both" in errors(BASE + "hosts:\n  PC1: {ip: 10.0.0.2/24, dhcp: true}\n")


def test_unknown_key_rejected():
    assert "colour" in errors(BASE + "colour: red\n")


def test_apply_mode_allows_existing_devices():
    lab = load_spec("lab: t\nmode: apply\ndevices: []\nios:\n  R7: hostname R7\n")
    assert lab.mode == "apply" and lab.ios["R7"] == "hostname R7"


def test_yaml_syntax_error_is_spec_error():
    assert "YAML" in errors("lab: [unclosed\n")
