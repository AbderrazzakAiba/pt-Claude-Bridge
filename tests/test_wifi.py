from ptbridge.wifi import SECURITY


def test_security_table():
    assert SECURITY == {"open": (0, 0), "wep": (1, 1), "wpa-psk": (2, 4), "wpa2-psk": (4, 4)}
