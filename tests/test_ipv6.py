import pytest

from ptbridge.ipv6 import eui64_address, eui64_interface_id


@pytest.mark.parametrize("mac,iid", [
    ("0060.4709.3106", "260:47ff:fe09:3106"),       # Cisco dotted, U/L bit flipped 00 -> 02
    ("00:0C:29:0C:47:D5", "20c:29ff:fe0c:47d5"),    # RFC 4291 style example
    ("0002.4AE9.16AB", "202:4aff:fee9:16ab"),
    ("02-00-00-00-00-01", "0:ff:fe00:1"),           # bit already set -> cleared
])
def test_eui64_known_vectors(mac, iid):
    assert eui64_interface_id(mac) == iid


def test_eui64_address_joins_prefix():
    assert eui64_address("2001:db8:f1::/64", "0060.4709.3106") == "2001:db8:f1:0:260:47ff:fe09:3106"


@pytest.mark.parametrize("bad", ["0060.4709", "zz60.4709.3106", ""])
def test_bad_mac(bad):
    with pytest.raises(ValueError):
        eui64_interface_id(bad)


def test_prefix_must_be_64():
    with pytest.raises(ValueError, match="/64"):
        eui64_address("2001:db8::/48", "0060.4709.3106")
