from ptbridge.wifi import SECURITY


def test_security_table():
    assert SECURITY == {"open": (0, 0), "wep": (1, 1), "wpa-psk": (2, 4), "wpa2-psk": (4, 4)}


from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

from ptbridge.patch import PatchError, apply_patches, find_device  # noqa: E402
from ptbridge.spec import load_spec  # noqa: E402
from ptbridge.wifi import patch_client  # noqa: E402

FIXTURE = (Path(__file__).parent / "fixtures" / "wifi_clients.xml").read_text(encoding="utf-8")


def block(xml, name):
    s, e = find_device(xml, name)
    return xml[s:e]


def client_part(b):
    return b[b.index("<WIRELESS_CLIENT>"):b.index("</WIRELESS_CLIENT>")]


def test_client_wpa2_written():
    b = client_part(patch_client(block(FIXTURE, "Z-LAP"), "HomeNet", 4, 4, "labkey123"))
    common = b[:b.index("</WIRELESS_COMMON>")]
    assert "<SSID>HomeNet</SSID>" in common and "<AUTHEN_TYPE>4</AUTHEN_TYPE>" in common
    assert "<ENCRYPT_TYPE>4</ENCRYPT_TYPE>" in common
    assert "<KEY>labkey123</KEY>" in common and "<ENCRYPTION>4</ENCRYPTION>" in common
    profiles = b[b.index("</WIRELESS_COMMON>"):]
    assert profiles.count("<WIRELESS_PROFILE>") == 2
    assert profiles.count("<SSID>HomeNet</SSID>") == 2 and profiles.count("<WEP_KEY>labkey123</WEP_KEY>") == 2
    assert profiles.count("<AUTHEN_TYPE>4</AUTHEN_TYPE>") == 2 and profiles.count("<ENCRYPT_TYPE>4</ENCRYPT_TYPE>") == 2


def test_client_open_clears_key():
    b = patch_client(block(FIXTURE, "Z-PHONE3"), "Home", 4, 4, "labkey123")
    b = client_part(patch_client(b, "Guest", 0, 0, None))
    assert "<WEP_PROCESS>" not in b and "labkey123" not in b
    assert b.count("<SSID>Guest</SSID>") == 3 and "<WEP_KEY></WEP_KEY>" in b


def test_wifi_values_escaped_and_stable():
    once = patch_client(block(FIXTURE, "Z-LAP"), 'A&B<"', 4, 4, 'k&<>"12345')
    assert "<SSID>A&amp;B&lt;\"</SSID>" in once and "<KEY>k&amp;&lt;&gt;\"12345</KEY>" in once
    assert patch_client(once, 'A&B<"', 4, 4, 'k&<>"12345') == once


def test_client_without_wireless_port_rejected():
    wired = block(FIXTURE, "Z-LAP").replace("eHostWirelessG", "eCopperFastEthernet")
    with pytest.raises(PatchError, match="Z-LAP: no wireless port.*PT-LAPTOP-NM-1W"):
        patch_client(wired, "Home", 0, 0, None)


def test_not_a_wifi_device_rejected():
    with pytest.raises(PatchError, match="Z-AP-5: not a Wi-Fi client device"):
        patch_client(block(FIXTURE, "Z-AP-5"), "Home", 0, 0, None)


WIFI_LAB = """
lab: t
devices:
  - {name: Z-AP-5, model: AccessPoint-PT}
  - {name: Z-LAP, model: Laptop-PT}
  - {name: Z-PHONE3, model: SMARTPHONE-PT}
wireless:
  access_points: {Z-AP-5: {ssid: Open2, security: wpa2-psk, key: labkey123}}
  clients:
    Z-LAP: {ssid: Open2, security: wpa2-psk, key: labkey123}
    Z-PHONE3: {ssid: Open2, security: wpa-psk, key: secretpsk1}
"""


def test_changes_never_show_keys():
    xml, changes = apply_patches(FIXTURE, load_spec(WIFI_LAB), {})
    assert changes == ["Z-LAP: Wi-Fi 'Open2' (wpa2-psk)", "Z-PHONE3: Wi-Fi 'Open2' (wpa-psk)"]
    assert not any("labkey123" in c or "secretpsk1" in c for c in changes)
    assert "<WEP_KEY>secretpsk1</WEP_KEY>" in block(xml, "Z-PHONE3")


def test_apply_patches_needs_no_macs_for_wifi():
    xml, _ = apply_patches(FIXTURE, load_spec(WIFI_LAB), {})
    assert apply_patches(xml, load_spec(WIFI_LAB), {})[0] == xml
