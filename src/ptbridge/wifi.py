"""Wi-Fi: PT security numbers, build-step items for access points, client patch, association check.

Security ints were read in PT 9.0.1 from access points set by hand (Config > Wireless):
(AuthenType, EncryptType). See docs/pt9-api-notes.md.
"""
import re
from xml.sax.saxutils import escape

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


_WIRELESS_PORT = re.compile(r"<TYPE>eHostWireless\w*</TYPE>")
_PROFILE = re.compile(r"<WIRELESS_PROFILE>.*?</WIRELESS_PROFILE>", re.S)


def patch_client(block: str, ssid: str, auth: int, encrypt: int, key: str | None) -> str:
    """Write Wi-Fi client settings into one saved <DEVICE> block (PT applies them when it opens
    the file; live setters are neither saved nor re-associated). Idempotent; values escaped."""
    from ptbridge.patch import PatchError, _sub_tag  # patch.py imports this module

    name = re.search(r'<NAME translate="true">([^<]*)</NAME>', block)
    dev = name.group(1) if name else "device"
    start, end = block.find("<WIRELESS_CLIENT>"), block.find("</WIRELESS_CLIENT>")
    if start < 0 or end < 0:
        raise PatchError(f"{dev}: not a Wi-Fi client device")
    if not _WIRELESS_PORT.search(block):
        raise PatchError(f"{dev}: no wireless port — add a wireless module in modules "
                         "(laptop PT-LAPTOP-NM-1W, thing PT-IOT-NM-1W)")
    part = block[start:end]
    c0, c1 = part.find("<WIRELESS_COMMON>"), part.find("</WIRELESS_COMMON>")
    if c0 < 0 or c1 < 0:
        raise PatchError(f"{dev}: <WIRELESS_COMMON> not found")
    common = part[c0:c1]
    for tag, value in (("SSID", ssid), ("ENCRYPT_TYPE", str(encrypt)), ("AUTHEN_TYPE", str(auth))):
        common = _sub_tag(common, tag, value)
    common = re.sub(r"\s*<WEP_PROCESS>.*?</WEP_PROCESS>", "", common, flags=re.S)
    if key:
        wep = (f"<WEP_PROCESS>\n        <KEY>{escape(key)}</KEY>\n        <USERID></USERID>\n"
               f"        <PASSWORD></PASSWORD>\n        <ENCRYPTION>{encrypt}</ENCRYPTION>\n       </WEP_PROCESS>\n       ")
        if "<STANDARD_CHANNEL5G>" not in common:
            raise PatchError(f"{dev}: <STANDARD_CHANNEL5G> not found")
        common = common.replace("<STANDARD_CHANNEL5G>", wep + "<STANDARD_CHANNEL5G>", 1)

    def profile(m: re.Match) -> str:
        p = m.group(0)
        for tag, value in (("SSID", ssid), ("AUTHEN_TYPE", str(auth)), ("ENCRYPT_TYPE", str(encrypt)),
                           ("WEP_KEY", key or "")):
            p = _sub_tag(p, tag, value)
        return p

    rest = _PROFILE.sub(profile, part[c1:])
    return block[:start] + part[:c0] + common + rest + block[end:]


def check_associations(lab, status: dict) -> list[dict]:
    """Clients of `lab.wireless` that are not associated with an access point of their SSID.
    `status` is ptb.wirelessStatus(...) output: {aps: [{device, ssid, macs}], clients: [{device, ssid, ap_mac}]}."""
    if not lab.wireless:
        return []
    by_mac = {m.upper(): ap for ap in status.get("aps", []) for m in ap.get("macs", [])}
    ssids = {ap.ssid for ap in lab.wireless.access_points.values()} | {ap["ssid"] for ap in status.get("aps", [])}
    live = {c["device"]: c for c in status.get("clients", [])}
    problems = []
    for dev, client in lab.wireless.clients.items():
        c = live.get(dev)
        if c is None:
            problem = "not a Wi-Fi client in Packet Tracer"
        elif c.get("ssid") != client.ssid:
            problem = (f"Packet Tracer has SSID '{c.get('ssid')}' for this client, expected '{client.ssid}': "
                       "patch the saved file and open it")
        elif client.ssid not in ssids:
            problem = f"no access point with SSID '{client.ssid}'"
        elif not c.get("ap_mac"):
            problem = "not associated"
        else:
            ap = by_mac.get(c["ap_mac"].upper())
            if ap is None or ap["ssid"] == client.ssid:
                continue
            problem = f"associated with {ap['device']} (SSID '{ap['ssid']}'), expected SSID '{client.ssid}'"
        problems.append({"device": dev, "problem": problem})
    return problems
