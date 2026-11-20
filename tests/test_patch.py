import pytest

from ptbridge.patch import PatchError, apply_patches, find_device
from ptbridge.spec import load_spec


def device(name, ref, body):
    return (f"   <DEVICE>\n    <ENGINE>\n     <TYPE model=\"x\">x</TYPE>\n     <NAME translate=\"true\">{name}</NAME>\n"
            f"{body}     <SAVE_REF_ID>save-ref-id:{ref}</SAVE_REF_ID>\n    </ENGINE>\n   </DEVICE>\n")


PORT = ("      <PORT>\n       <MACADDRESS>{mac}</MACADDRESS>\n       <IPV6_ENABLED>false</IPV6_ENABLED>\n"
        "       <IPV6_ADDRESS_AUTOCONFIG>false</IPV6_ADDRESS_AUTOCONFIG>\n       <IPV6_PORT_GATEWAY/>\n"
        "       <IPV6_LINK_LOCAL>FE80::1</IPV6_LINK_LOCAL>\n       <IPV6_PORT_DHCP_ENABLED>false</IPV6_PORT_DHCP_ENABLED>\n"
        "       <IPV6_ADDRESSES/>\n      </PORT>\n")
IOE = ("     <IOE_CLIENT>\n      <CLIENT_MODE>NO_SERVER</CLIENT_MODE>\n      <SERVER_ADDRESS></SERVER_ADDRESS>\n"
       "      <USERNAME></USERNAME>\n      <PASSWORD></PASSWORD>\n     </IOE_CLIENT>\n")
SRV_IOT = ("     <IOE_USER_MANAGER>\n      <USERS/>\n     </IOE_USER_MANAGER>\n"
           "     <REGISTRATION_SEVER>false</REGISTRATION_SEVER>\n")

XML = ("<PACKETTRACER5>\n <NETWORK>\n  <DEVICES>\n"
       + device("SRV", 111, PORT.format(mac="0002.4AE9.16AB") + SRV_IOT)
       + device("MCU", 222, PORT.format(mac="0060.4709.3106") + IOE)
       + device("LED", 333, "")
       + "  </DEVICES>\n  <LINKS>\n  </LINKS>\n </NETWORK>\n</PACKETTRACER5>\n")

LAB = """
lab: t
devices:
  - {name: SRV, model: Server-PT}
  - {name: MCU, model: MCU-PT}
  - {name: LED, model: LED}
links:
  - {a: MCU:D0, b: LED:D0, cable: custom_io}
hosts:
  SRV: {ipv6: {prefix: "2001:db8:f1::/64", gateway: "fe80::1"}}
  MCU: {ipv6: {prefix: "2001:db8:c1::/64", address: "2001:db8:c1::50", gateway: "fe80::1"}}
servers:
  SRV: {iot: {user: admin, password: s3cret}}
iot:
  MCU: {server: SRV, user: admin, password: s3cret}
"""
MACS = {"SRV": "0002.4AE9.16AB", "MCU": "0060.4709.3106"}


def patched():
    return apply_patches(XML, load_spec(LAB), MACS)


def block(xml, name):
    s, e = find_device(xml, name)
    return xml[s:e]


def test_find_device_and_unknown():
    assert "save-ref-id:222" in block(XML, "MCU")
    with pytest.raises(PatchError, match="NOPE"):
        find_device(XML, "NOPE")


def test_host_ipv6_eui64_written():
    xml, changes = patched()
    srv = block(xml, "SRV")
    assert "<IPV6_ENABLED>true</IPV6_ENABLED>" in srv
    assert "<ADDRESS>2001:DB8:F1:0:202:4AFF:FEE9:16AB</ADDRESS>" in srv and "<PREFIX>64</PREFIX>" in srv
    assert "<IPV6_PORT_GATEWAY>FE80::1</IPV6_PORT_GATEWAY>" in srv
    assert any("SRV" in c and "2001:DB8:F1:0:202:4AFF:FEE9:16AB" in c for c in changes)


def test_host_ipv6_explicit_address():
    assert "<ADDRESS>2001:DB8:C1::50</ADDRESS>" in block(patched()[0], "MCU")


def test_iot_service_and_user():
    srv = block(patched()[0], "SRV")
    assert "<REGISTRATION_SEVER>true</REGISTRATION_SEVER>" in srv
    assert "<NAME>admin</NAME>" in srv and "<PASSWORD>s3cret</PASSWORD>" in srv


def test_iot_registration_uses_server_ipv6():
    mcu = block(patched()[0], "MCU")
    assert "<CLIENT_MODE>REMOTE_SERVER</CLIENT_MODE>" in mcu
    assert "<SERVER_ADDRESS>2001:DB8:F1:0:202:4AFF:FEE9:16AB</SERVER_ADDRESS>" in mcu
    assert "<USERNAME>admin</USERNAME>" in mcu


def test_custom_io_link_added_with_refs():
    xml = patched()[0]
    links = xml[xml.index("<LINKS>"):xml.index("</LINKS>")]
    assert "<TYPE>eCustomIOLink</TYPE>" in links
    assert "<FROM>save-ref-id:222</FROM>" in links and "<TO>save-ref-id:333</TO>" in links
    assert links.count("<PORT>D0</PORT>") == 2


def test_patching_twice_is_stable():
    once = patched()[0]
    twice = apply_patches(once, load_spec(LAB), MACS)[0]
    assert twice.count("<USER>") == 1 and twice.count("eCustomIOLink") == 1
    assert twice.count("<IPV6_ADDRESS>") == once.count("<IPV6_ADDRESS>")


def test_missing_mac_reported():
    with pytest.raises(PatchError, match="MAC"):
        apply_patches(XML, load_spec(LAB), {"MCU": "0060.4709.3106"})


def test_registration_needs_server_address():
    lab = load_spec(LAB.replace('  SRV: {ipv6: {prefix: "2001:db8:f1::/64", gateway: "fe80::1"}}\n', ""))
    with pytest.raises(PatchError, match="address"):
        apply_patches(XML, lab, MACS)
