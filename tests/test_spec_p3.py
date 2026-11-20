import pytest

from ptbridge.spec import SpecError, load_spec

BASE = """
lab: t
devices:
  - {name: SRV, model: Server-PT}
  - {name: PC, model: PC-PT}
  - {name: MCU, model: MCU-PT}
  - {name: LED, model: LED}
  - {name: AP, model: AccessPoint-PT}
  - {name: Cloud, model: Cloud-PT}
"""


def errors(text):
    with pytest.raises(SpecError) as e:
        load_spec(text)
    return " | ".join(e.value.messages)


def test_full_phase3_snippet_loads(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "parking.py").write_text("# مرحبا\nprint('hi')\n", encoding="utf-8")
    lab_file = tmp_path / "lab.yaml"
    lab_file.write_text(BASE + """
links:
  - {a: MCU:D0, b: LED:D0, cable: custom_io}
hosts:
  SRV: {ipv6: {prefix: "2001:db8:f1::/64", gateway: "fe80::1"}}
  PC: {ipv6: {prefix: "2001:db8:f1::/64", address: "2001:db8:f1::10", gateway: "fe80::1"}}
wireless:
  access_points: {AP: {ssid: LAB, security: wpa2-psk, key: labpass123}}
  clients: {LED: {ssid: LAB, security: wpa2-psk, key: labpass123}}
servers:
  SRV: {iot: {user: admin, password: admin}, dns: [{name: www.lab.local, ip: 10.0.0.5}], http: true}
iot:
  MCU: {server: SRV, user: admin, password: admin}
clouds:
  Cloud: {connections: [[Ethernet6, Ethernet7]]}
programs:
  MCU: {project: Parking, files: {main.py: {file: scripts/parking.py}}}
manual_steps: ["check the lamp"]
""", encoding="utf-8")
    lab = load_spec(str(lab_file))
    assert lab.programs["MCU"].files["main.py"].startswith("# مرحبا")
    assert lab.hosts["SRV"].ipv6.address is None and str(lab.hosts["PC"].ipv6.address) == "2001:db8:f1::10"
    assert lab.iot["MCU"].server == "SRV" and lab.servers["SRV"].iot.user == "admin"
    assert lab.clouds["Cloud"].connections == [["Ethernet6", "Ethernet7"]]
    assert lab.manual_steps == ["check the lamp"]


def test_wpa2_key_too_short():
    assert "8" in errors(BASE + "wireless:\n  access_points: {AP: {ssid: L, security: wpa2-psk, key: short}}\n")


def test_unknown_security():
    assert "security" in errors(BASE + "wireless:\n  access_points: {AP: {ssid: L, security: wpa9}}\n")


def test_key_required_unless_open():
    assert "key" in errors(BASE + "wireless:\n  clients: {LED: {ssid: L, security: wpa-psk}}\n")


def test_client_ssid_not_declared_is_warning():
    lab = load_spec(BASE + "wireless:\n  clients: {LED: {ssid: OTHER}}\n")
    assert any("OTHER" in w for w in lab.warnings())


def test_program_needs_main_for_language():
    assert "main.py" in errors(BASE + "programs:\n  MCU: {project: P, files: {helper.py: 'x=1'}}\n")


def test_program_file_missing(tmp_path):
    f = tmp_path / "lab.yaml"
    f.write_text(BASE + "programs:\n  MCU: {project: P, files: {main.py: {file: nope.py}}}\n")
    assert "nope.py" in errors(str(f))


def test_iot_registration_needs_iot_server():
    assert "SRV" in errors(BASE + "iot:\n  MCU: {server: SRV}\n")


def test_host_ipv4_and_ipv6_together_allowed():
    lab = load_spec(BASE + 'hosts:\n  PC: {ip: 10.0.0.2/24, ipv6: {prefix: "2001:db8::/64", gateway: "fe80::1"}}\n')
    assert lab.hosts["PC"].ip and lab.hosts["PC"].ipv6


def test_host_needs_some_address():
    assert "ip, dhcp or ipv6" in errors(BASE + "hosts:\n  PC: {}\n")


def test_unknown_section_still_rejected():
    assert "iot_server" in errors(BASE + "iot_server: {}\n")


def test_sections_check_device_names():
    msg = errors(BASE + "programs:\n  NOPE: {project: P, files: {main.py: 'x'}}\n")
    assert "programs: 'NOPE' is not in devices" in msg


def test_ipv6_gateway_can_name_a_router_port():
    lab = load_spec(BASE + 'hosts:\n  PC: {ipv6: {prefix: "2001:db8::/64", gateway: "SRV:GigabitEthernet0"}}\n')
    assert lab.hosts["PC"].ipv6.gateway == "SRV:GigabitEthernet0"


def test_ipv6_gateway_port_rules():
    assert "gateway" in errors(BASE + 'hosts:\n  PC: {ipv6: {prefix: "2001:db8::/64", gateway: "nonsense"}}\n')
    assert "R9" in errors(BASE + 'hosts:\n  PC: {ipv6: {prefix: "2001:db8::/64", gateway: "R9:GigabitEthernet0/0"}}\n')
