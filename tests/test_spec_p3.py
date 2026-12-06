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
servers:
  SRV: {iot: {user: admin, password: admin}}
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


def test_wireless_section_accepted():
    lab = load_spec(BASE + "wireless:\n  access_points: {AP: {ssid: Home, security: wpa2-psk, key: labkey123, channel: 6}}\n"
                    "  clients: {LED: {ssid: Home, security: wpa2-psk, key: labkey123}}\n")
    assert lab.wireless.access_points["AP"].channel == 6 and lab.warnings() == []


def test_wep_key_must_be_10_hex():
    assert "10" in errors(BASE + "wireless:\n  access_points: {AP: {ssid: L, security: wep, key: " + "a" * 26 + "}}\n")
    load_spec(BASE + "wireless:\n  access_points: {AP: {ssid: L, security: wep, key: '0123456789'}}\n")


def test_ssid_length():
    assert "ssid" in errors(BASE + "wireless:\n  access_points: {AP: {ssid: ''}}\n")
    assert "ssid" in errors(BASE + "wireless:\n  access_points: {AP: {ssid: " + "s" * 33 + "}}\n")


def test_channel_range():
    for ch in (0, 14):
        assert "channel" in errors(BASE + f"wireless:\n  access_points: {{AP: {{ssid: L, channel: {ch}}}}}\n")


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


def test_program_file_must_stay_inside_the_lab_folder(tmp_path):
    (tmp_path / "secret.txt").write_text("key", encoding="utf-8")
    lab_dir = tmp_path / "lab"; lab_dir.mkdir()
    (lab_dir / "bad.bin").write_bytes(b"\xff\xfe\x00bad")
    lab_file = lab_dir / "lab.yaml"
    lab_file.write_text(BASE + "programs:\n  MCU: {project: P, files: {main.py: {file: ../secret.txt}}}\n", encoding="utf-8")
    assert "outside" in errors(str(lab_file))
    lab_file.write_text(BASE + "programs:\n  MCU: {project: P, files: {main.py: {file: bad.bin}}}\n", encoding="utf-8")
    assert "bad.bin" in errors(str(lab_file))


def test_program_file_reference_needs_a_lab_file():
    assert "lab file" in errors(BASE + "programs:\n  MCU: {project: P, files: {main.py: {file: x.py}}}\n")


def test_dns_http_refused_until_built():
    msg = errors(BASE + "servers:\n  SRV: {dns: [{name: a.lab, ip: 10.0.0.5}], http: true}\n")
    assert "servers.SRV.dns" in msg and "servers.SRV.http" in msg and "not supported yet" in msg


def test_key_with_open_security_refused():
    assert "security" in errors(BASE + "wireless:\n  access_points: {AP: {ssid: L, key: labkey123}}\n")
