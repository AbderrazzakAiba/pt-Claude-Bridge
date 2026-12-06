"""Wi-Fi: PT security numbers, build-step items for access points, client patch, association check.

Security ints were read in PT 9.0.1 from access points set by hand (Config > Wireless):
(AuthenType, EncryptType). See docs/pt9-api-notes.md.
"""

SECURITY: dict[str, tuple[int, int]] = {
    "open": (0, 0),
    "wep": (1, 1),
    "wpa-psk": (2, 4),
    "wpa2-psk": (4, 4),
}


def ap_items(lab) -> list[dict]:
    """Build-step items for the access points / Home Gateways of `lab` (ptb.configureWireless)."""
    if not lab.wireless:
        return []
    items = []
    for dev, ap in lab.wireless.access_points.items():
        auth, encrypt = SECURITY[ap.security]
        items.append({"device": dev, "ssid": ap.ssid, "auth": auth, "encrypt": encrypt,
                      "key": ap.key if ap.security != "open" else None, "channel": ap.channel})
    return items
