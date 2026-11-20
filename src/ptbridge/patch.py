"""Patch a decrypted .pkt XML with settings PT's ipc API cannot set (see docs/pt9-api-notes.md).

Text-level surgical edits (no XML re-serialisation): PT files contain CDATA and formatting that
an XML library would rewrite. Every patch is idempotent, so patching twice changes nothing.
"""
import re
from ipaddress import IPv6Address

from ptbridge.ipv6 import eui64_address
from ptbridge.spec import Lab


class PatchError(ValueError):
    pass


_DEVICE_OPEN, _DEVICE_CLOSE = "\n   <DEVICE>\n", "\n   </DEVICE>\n"


def find_device(xml: str, name: str) -> tuple[int, int]:
    """(start, end) of the top-level <DEVICE> block whose engine NAME is `name`."""
    tag = f'<NAME translate="true">{name}</NAME>'
    pos = 0
    while True:
        s = xml.find(_DEVICE_OPEN, pos)
        if s < 0:
            raise PatchError(f"no device named '{name}' in the saved file")
        e = xml.find(_DEVICE_CLOSE, s)
        if e < 0:
            raise PatchError("unexpected file structure: unterminated <DEVICE>")
        head = xml[s:s + 600]
        if tag in head:
            return s, e + len(_DEVICE_CLOSE)
        pos = e


def _ref_id(block: str) -> str:
    m = re.search(r"<SAVE_REF_ID>(save-ref-id:\d+)</SAVE_REF_ID>", block)
    if not m:
        raise PatchError("device has no SAVE_REF_ID")
    return m.group(1)


def _sub_tag(text: str, tag: str, value: str) -> str:
    """Replace <tag>…</tag> or <tag/> (first occurrence) with <tag>value</tag>."""
    pattern = re.compile(rf"<{tag}>[^<]*</{tag}>|<{tag}/>")
    if not pattern.search(text):
        raise PatchError(f"<{tag}> not found")
    return pattern.sub(f"<{tag}>{value}</{tag}>", text, count=1)


def _upper(addr: str) -> str:
    return str(IPv6Address(addr)).upper()


def _host_ipv6(block: str, mac: str, address: str, gateway: str) -> str:
    i = block.find(f"<MACADDRESS>{mac.upper()}</MACADDRESS>")
    if i < 0:
        raise PatchError(f"port with MAC {mac} not found")
    ps, pe = block.rfind("<PORT>", 0, i), block.find("</PORT>", i)
    port = block[ps:pe]
    port = _sub_tag(port, "IPV6_ENABLED", "true")
    port = _sub_tag(port, "IPV6_ADDRESS_AUTOCONFIG", "false")
    port = _sub_tag(port, "IPV6_PORT_GATEWAY", _upper(gateway))
    entry = (f"<IPV6_ADDRESSES>\n        <IPV6_ADDRESS>\n         <ADDRESS>{_upper(address)}</ADDRESS>\n"
             f"         <PREFIX>64</PREFIX>\n         <TYPE>0</TYPE>\n        </IPV6_ADDRESS>\n       </IPV6_ADDRESSES>")
    port, n = re.subn(r"<IPV6_ADDRESSES>.*?</IPV6_ADDRESSES>|<IPV6_ADDRESSES/>", entry, port, count=1, flags=re.S)
    if not n:
        raise PatchError("<IPV6_ADDRESSES> not found")
    return block[:ps] + port + block[pe:]


def _iot_service(block: str, user: str, password: str) -> str:
    block = _sub_tag(block, "REGISTRATION_SEVER", "true")
    m = re.search(r"<IOE_USER_MANAGER>.*?</IOE_USER_MANAGER>", block, re.S)
    if not m:
        raise PatchError("<IOE_USER_MANAGER> not found (not a server?)")
    manager = m.group(0)
    if f"<NAME>{user}</NAME>" in manager:
        return block
    new_user = (f"<USER>\n        <NAME>{user}</NAME>\n        <PASSWORD>{password}</PASSWORD>\n"
                f"        <DEVICES/>\n       </USER>\n      ")
    if "<USERS/>" in manager:
        manager2 = manager.replace("<USERS/>", f"<USERS>\n       {new_user}</USERS>", 1)
    else:
        manager2 = manager.replace("</USERS>", f"{new_user}</USERS>", 1)
    return block[:m.start()] + manager2 + block[m.end():]


def _iot_client(block: str, address: str, user: str, password: str) -> str:
    new = (f"<IOE_CLIENT>\n      <CLIENT_MODE>REMOTE_SERVER</CLIENT_MODE>\n      <SERVER_ADDRESS>{address}</SERVER_ADDRESS>\n"
           f"      <USERNAME>{user}</USERNAME>\n      <PASSWORD>{password}</PASSWORD>\n     </IOE_CLIENT>")
    block2, n = re.subn(r"<IOE_CLIENT>.*?</IOE_CLIENT>", new, block, count=1, flags=re.S)
    if not n:
        raise PatchError("<IOE_CLIENT> not found (device cannot register on an IoT server)")
    return block2


def _add_custom_io(xml: str, a_ref: str, a_port: str, b_ref: str, b_port: str) -> tuple[str, bool]:
    for f, fp, t, tp in ((a_ref, a_port, b_ref, b_port), (b_ref, b_port, a_ref, a_port)):
        if re.search(rf"<TYPE>eCustomIOLink</TYPE>\s*<CABLE>.*?<FROM>{f}</FROM>\s*<PORT>{fp}</PORT>\s*<TO>{t}</TO>\s*<PORT>{tp}</PORT>",
                     xml, re.S):
            return xml, False
    link = (f"<LINK>\n    <TYPE>eCustomIOLink</TYPE>\n    <CABLE>\n     <LENGTH>50</LENGTH>\n"
            f"     <FROM>{a_ref}</FROM>\n     <PORT>{a_port}</PORT>\n     <TO>{b_ref}</TO>\n     <PORT>{b_port}</PORT>\n"
            f"     <GEO_VIEW_COLOR>#000000</GEO_VIEW_COLOR>\n     <IS_MANAGED_IN_RACK_VIEW>false</IS_MANAGED_IN_RACK_VIEW>\n"
            f"    </CABLE>\n   </LINK>\n  ")
    if "<LINKS/>" in xml:
        return xml.replace("<LINKS/>", f"<LINKS>\n   {link}</LINKS>", 1), True
    i = xml.find("</LINKS>")
    if i < 0:
        raise PatchError("<LINKS> not found")
    return xml[:i] + link + xml[i:], True


def _cloud_connection(block: str, a: str, b: str) -> tuple[str, bool]:
    """Cloud-PT: link a Coaxial (Cable) or Modem (DSL) port to an Ethernet port."""
    side = {p: p.startswith(("Coaxial", "Modem")) for p in (a, b)}
    if side[a] == side[b]:
        raise PatchError(f"cloud connection {a} - {b}: one side must be a Coaxial or Modem port "
                         "(Cloud-PT links Cable/DSL to Ethernet, not Ethernet to Ethernet)")
    wan, eth = (a, b) if side[a] else (b, a)
    dsl = "true" if wan.startswith("Modem") else "false"
    if f"<PORT1>{wan}</PORT1>" in block and f"<PORT2>{eth}</PORT2>" in block:
        return block, False
    conn = (f"<CONNECTION>\n        <PORT1>{wan}</PORT1>\n        <PORT2>{eth}</PORT2>\n"
            f"       </CONNECTION>\n      ")
    ctype = (f"<CONNECTION_TYPE>\n        <PORT>{eth}</PORT>\n        <DSL>{dsl}</DSL>\n"
             f"       </CONNECTION_TYPE>\n      ")
    for tag, entry in (("MODEM_CONNECTIONS", conn), ("MODEM_CONNECTION_TYPES", ctype)):
        if f"<{tag}/>" in block:
            block = block.replace(f"<{tag}/>", f"<{tag}>\n       {entry}</{tag}>", 1)
        elif f"</{tag}>" in block:
            block = block.replace(f"</{tag}>", f"{entry}</{tag}>", 1)
        else:
            raise PatchError(f"<{tag}> not found (not a Cloud-PT?)")
    return block, True


def _host_address(lab: Lab, name: str, macs: dict[str, str]) -> str | None:
    host = lab.hosts.get(name)
    if host and host.ipv6:
        if host.ipv6.address is not None:
            return _upper(str(host.ipv6.address))
        if name not in macs:
            raise PatchError(f"{name}: MAC address needed for EUI-64 (read it from PT first)")
        return _upper(eui64_address(str(host.ipv6.prefix), macs[name]))
    if host and host.ip:
        return str(host.ip.ip)
    return None


def apply_patches(xml: str, lab: Lab, macs: dict[str, str]) -> tuple[str, list[str]]:
    changes: list[str] = []

    def edit(name: str, fn):
        nonlocal xml
        s, e = find_device(xml, name)
        xml = xml[:s] + fn(xml[s:e]) + xml[e:]

    for name, host in lab.hosts.items():
        if not host.ipv6:
            continue
        if name not in macs:
            raise PatchError(f"{name}: MAC address of its port is needed (read it from PT first)")
        addr = _host_address(lab, name, macs)
        edit(name, lambda b: _host_ipv6(b, macs[name], addr, str(host.ipv6.gateway)))
        changes.append(f"{name}: IPv6 {addr}/64 gateway {_upper(str(host.ipv6.gateway))}")

    for name, server in lab.servers.items():
        if server.iot:
            edit(name, lambda b: _iot_service(b, server.iot.user, server.iot.password))
            changes.append(f"{name}: IoT service on, user {server.iot.user}")

    for name, reg in lab.iot.items():
        addr = _host_address(lab, reg.server, macs)
        if not addr:
            raise PatchError(f"iot: {name} registers on {reg.server}, which has no address in hosts")
        edit(name, lambda b: _iot_client(b, addr, reg.user, reg.password))
        changes.append(f"{name}: registered on {reg.server} ({addr})")

    for link in lab.links:
        if link.cable != "custom_io":
            continue
        (a, ap), (b, bp) = link.ends()
        a_ref = _ref_id(xml[slice(*find_device(xml, a))])
        b_ref = _ref_id(xml[slice(*find_device(xml, b))])
        xml, added = _add_custom_io(xml, a_ref, ap, b_ref, bp)
        if added:
            changes.append(f"custom I/O {a}:{ap} - {b}:{bp}")

    for name, cloud in lab.clouds.items():
        for a, b in cloud.connections:
            s, e = find_device(xml, name)
            new_block, added = _cloud_connection(xml[s:e], a, b)
            xml = xml[:s] + new_block + xml[e:]
            if added:
                changes.append(f"{name}: cloud connection {a} - {b}")
    return xml, changes
