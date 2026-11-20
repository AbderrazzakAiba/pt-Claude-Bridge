"""IPv6 EUI-64 (RFC 4291 appendix A): interface id from a 48-bit MAC address."""
from ipaddress import IPv6Address, IPv6Network


def _mac_bytes(mac: str) -> bytes:
    hexdigits = "".join(c for c in mac if c not in ".:-")
    if len(hexdigits) != 12:
        raise ValueError(f"not a 48-bit MAC address: '{mac}'")
    try:
        return bytes.fromhex(hexdigits)
    except ValueError as e:
        raise ValueError(f"not a 48-bit MAC address: '{mac}'") from e


def eui64_interface_id(mac: str) -> str:
    b = bytearray(_mac_bytes(mac))
    b[0] ^= 0x02                                   # flip the universal/local bit
    iid = bytes(b[:3]) + b"\xff\xfe" + bytes(b[3:])
    return ":".join(f"{int.from_bytes(iid[i:i + 2], 'big'):x}" for i in range(0, 8, 2))


def eui64_address(prefix: str, mac: str) -> str:
    net = IPv6Network(prefix, strict=False)
    if net.prefixlen != 64:
        raise ValueError(f"EUI-64 needs a /64 prefix, got /{net.prefixlen}")
    b = bytearray(_mac_bytes(mac))
    b[0] ^= 0x02
    iid = int.from_bytes(bytes(b[:3]) + b"\xff\xfe" + bytes(b[3:]), "big")
    return str(IPv6Address(int(net.network_address) | iid))
