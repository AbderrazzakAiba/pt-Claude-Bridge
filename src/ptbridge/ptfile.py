"""Read and write Packet Tracer .pkt files (the user's own lab files) as XML.

Format (documented by the pka2xml project, verified on PT 9.0.1 files):
  encrypt(xml) = obfuscate2( Twofish-EAX( obfuscate1( zlib(xml) ) ) )
  - zlib payload is prefixed with the uncompressed size (4 bytes, big endian)
  - obfuscate1: b[i] = a[i] ^ (len - i)
  - Twofish-128 in EAX mode, key = 16 x 0x89, nonce = 16 x 0x10, 16-byte tag appended
  - obfuscate2: out[len-1-i] = enc[i] ^ (len - i*len)        (all xors on the low 8 bits)

Pure Python (no extra dependency). Twofish follows the AES-candidate specification
(Schneier et al., 1998) and is checked against its published known-answer vectors.
Only for .pkt files the user owns; graded .pka activity files are out of scope.
"""
import struct
import zlib

PKT_KEY = bytes([137]) * 16
PKT_NONCE = bytes([16]) * 16


class PtFileError(ValueError):
    pass


# ---------------------------------------------------------------- Twofish-128

_Q0 = ([8, 1, 7, 13, 6, 15, 3, 2, 0, 11, 5, 9, 14, 12, 10, 4],
       [14, 12, 11, 8, 1, 2, 3, 5, 15, 4, 10, 6, 7, 0, 9, 13],
       [11, 10, 5, 14, 6, 13, 9, 0, 12, 8, 15, 3, 2, 4, 7, 1],
       [13, 7, 15, 4, 1, 2, 6, 14, 9, 11, 3, 0, 8, 5, 12, 10])
_Q1 = ([2, 8, 11, 13, 15, 7, 6, 14, 3, 1, 9, 4, 0, 10, 12, 5],
       [1, 14, 2, 11, 4, 12, 3, 7, 6, 13, 10, 5, 15, 9, 0, 8],
       [4, 12, 7, 5, 1, 6, 9, 10, 0, 14, 13, 8, 2, 11, 3, 15],
       [11, 9, 5, 1, 12, 3, 13, 14, 6, 4, 7, 15, 2, 0, 8, 10])
_MDS = ((0x01, 0xEF, 0x5B, 0x5B), (0x5B, 0xEF, 0xEF, 0x01),
        (0xEF, 0x5B, 0x01, 0xEF), (0xEF, 0x01, 0xEF, 0x5B))
_RS = ((0x01, 0xA4, 0x55, 0x87, 0x5A, 0x58, 0xDB, 0x9E),
       (0xA4, 0x56, 0x82, 0xF3, 0x1E, 0xC6, 0x68, 0xE5),
       (0x02, 0xA1, 0xFC, 0xC1, 0x47, 0xAE, 0x3D, 0x19),
       (0xA4, 0x55, 0x87, 0x5A, 0x58, 0xDB, 0x9E, 0x03))
_M32 = 0xFFFFFFFF


def _ror4(x: int, n: int) -> int:
    return ((x >> n) | (x << (4 - n))) & 0xF


def _q(t, x: int) -> int:
    a0, b0 = x >> 4, x & 0xF
    a1, b1 = a0 ^ b0, a0 ^ _ror4(b0, 1) ^ ((8 * a0) & 0xF)
    a2, b2 = t[0][a1], t[1][b1]
    a3, b3 = a2 ^ b2, a2 ^ _ror4(b2, 1) ^ ((8 * a2) & 0xF)
    a4, b4 = t[2][a3], t[3][b3]
    return (b4 << 4) | a4


Q0 = [_q(_Q0, x) for x in range(256)]
Q1 = [_q(_Q1, x) for x in range(256)]


def _gf_mul(a: int, b: int, poly: int) -> int:
    r = 0
    while b:
        if b & 1:
            r ^= a
        a <<= 1
        if a & 0x100:
            a ^= poly
        b >>= 1
    return r


def _rol(x: int, n: int) -> int:
    return ((x << n) | (x >> (32 - n))) & _M32


def _ror(x: int, n: int) -> int:
    return ((x >> n) | (x << (32 - n))) & _M32


def _mds_column(j: int, y: int) -> int:
    return sum(_gf_mul(_MDS[i][j], y, 0x169) << (8 * i) for i in range(4))


def _h(x: int, l0: int, l1: int) -> int:
    """h function for a 128-bit key (k = 2); l0, l1 are 32-bit words."""
    y = [(x >> (8 * i)) & 0xFF for i in range(4)]
    L0 = [(l0 >> (8 * i)) & 0xFF for i in range(4)]
    L1 = [(l1 >> (8 * i)) & 0xFF for i in range(4)]
    y0 = Q1[Q0[Q0[y[0]] ^ L1[0]] ^ L0[0]]
    y1 = Q0[Q0[Q1[y[1]] ^ L1[1]] ^ L0[1]]
    y2 = Q1[Q1[Q0[y[2]] ^ L1[2]] ^ L0[2]]
    y3 = Q0[Q1[Q1[y[3]] ^ L1[3]] ^ L0[3]]
    return _mds_column(0, y0) ^ _mds_column(1, y1) ^ _mds_column(2, y2) ^ _mds_column(3, y3)


class Twofish:
    """Twofish with a 128-bit key, block encryption only (EAX needs no decryption)."""

    def __init__(self, key: bytes):
        if len(key) != 16:
            raise PtFileError("Twofish key must be 16 bytes")
        m = list(key)
        words = struct.unpack("<4I", key)
        me, mo = (words[0], words[2]), (words[1], words[3])
        s = []
        for i in range(2):
            col = m[8 * i:8 * i + 8]
            v = 0
            for r in range(4):
                b = 0
                for c in range(8):
                    b ^= _gf_mul(_RS[r][c], col[c], 0x14D)
                v |= b << (8 * r)
            s.append(v)
        s0, s1 = s[0], s[1]                       # g uses S = (S1, S0)
        rho = 0x01010101
        self.k = []
        for i in range(20):
            a = _h((2 * i * rho) & _M32, me[0], me[1])
            b = _rol(_h(((2 * i + 1) * rho) & _M32, mo[0], mo[1]), 8)
            self.k.append((a + b) & _M32)
            self.k.append(_rol((a + 2 * b) & _M32, 9))
        # key-dependent g tables: g(X) = T0[x0] ^ T1[x1] ^ T2[x2] ^ T3[x3]
        S0 = [(s1 >> (8 * i)) & 0xFF for i in range(4)]   # L0 = S1
        S1 = [(s0 >> (8 * i)) & 0xFF for i in range(4)]   # L1 = S0
        self.t = [
            [_mds_column(0, Q1[Q0[Q0[x] ^ S1[0]] ^ S0[0]]) for x in range(256)],
            [_mds_column(1, Q0[Q0[Q1[x] ^ S1[1]] ^ S0[1]]) for x in range(256)],
            [_mds_column(2, Q1[Q1[Q0[x] ^ S1[2]] ^ S0[2]]) for x in range(256)],
            [_mds_column(3, Q0[Q1[Q1[x] ^ S1[3]] ^ S0[3]]) for x in range(256)],
        ]

    def _g(self, x: int) -> int:
        t = self.t
        return t[0][x & 0xFF] ^ t[1][(x >> 8) & 0xFF] ^ t[2][(x >> 16) & 0xFF] ^ t[3][x >> 24]

    def encrypt_block(self, block: bytes) -> bytes:
        k, g = self.k, self._g
        r0, r1, r2, r3 = struct.unpack("<4I", block)
        r0 ^= k[0]; r1 ^= k[1]; r2 ^= k[2]; r3 ^= k[3]
        for rnd in range(16):
            t0 = g(r0)
            t1 = g(_rol(r1, 8))
            f0 = (t0 + t1 + k[2 * rnd + 8]) & _M32
            f1 = (t0 + 2 * t1 + k[2 * rnd + 9]) & _M32
            r2 = _ror(r2 ^ f0, 1)
            r3 = _rol(r3, 1) ^ f1
            r0, r1, r2, r3 = r2, r3, r0, r1
        return struct.pack("<4I", r2 ^ k[4], r3 ^ k[5], r0 ^ k[6], r1 ^ k[7])


# ---------------------------------------------------------------- EAX (OMAC1 + CTR)

def _dbl(block: bytes) -> bytes:
    n = int.from_bytes(block, "big") << 1
    if n >> 128:
        n = (n ^ 0x87) & ((1 << 128) - 1)
    return n.to_bytes(16, "big")


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def _omac(cipher: Twofish, t: int, data: bytes) -> bytes:
    msg = bytes(15) + bytes([t]) + data
    k1 = _dbl(cipher.encrypt_block(bytes(16)))
    k2 = _dbl(k1)
    blocks = [msg[i:i + 16] for i in range(0, len(msg), 16)]
    last = blocks[-1]
    last = _xor(last, k1) if len(last) == 16 else _xor(last + b"\x80" + bytes(15 - len(last)), k2)
    x = bytes(16)
    for b in blocks[:-1]:
        x = cipher.encrypt_block(_xor(x, b))
    return cipher.encrypt_block(_xor(x, last))


def _ctr(cipher: Twofish, counter: bytes, data: bytes) -> bytes:
    c = int.from_bytes(counter, "big")
    out = bytearray()
    for i in range(0, len(data), 16):
        ks = cipher.encrypt_block((c & ((1 << 128) - 1)).to_bytes(16, "big"))
        out += bytes(a ^ b for a, b in zip(data[i:i + 16], ks))
        c += 1
    return bytes(out)


def eax_encrypt(key: bytes, nonce: bytes, plaintext: bytes) -> bytes:
    cipher = Twofish(key)
    n = _omac(cipher, 0, nonce)
    h = _omac(cipher, 1, b"")
    c = _ctr(cipher, n, plaintext)
    tag = _xor(_xor(n, h), _omac(cipher, 2, c))
    return c + tag


def eax_decrypt(key: bytes, nonce: bytes, sealed: bytes) -> bytes:
    if len(sealed) < 16:
        raise PtFileError("data too short")
    cipher = Twofish(key)
    c, tag = sealed[:-16], sealed[-16:]
    n = _omac(cipher, 0, nonce)
    h = _omac(cipher, 1, b"")
    if _xor(_xor(n, h), _omac(cipher, 2, c)) != tag:
        raise PtFileError("authentication tag mismatch: not a PT 5+ .pkt file, or corrupted")
    return _ctr(cipher, n, c)


# ---------------------------------------------------------------- .pkt

def decrypt_pkt(data: bytes) -> bytes:
    n = len(data)
    stage1 = bytes(data[n - 1 - i] ^ ((n - i * n) & 0xFF) for i in range(n))
    plain = eax_decrypt(PKT_KEY, PKT_NONCE, stage1)
    m = len(plain)
    stage3 = bytes(plain[i] ^ ((m - i) & 0xFF) for i in range(m))
    size = int.from_bytes(stage3[:4], "big")
    try:
        xml = zlib.decompress(stage3[4:])
    except zlib.error as e:
        raise PtFileError(f"zlib payload broken: {e}") from e
    if len(xml) != size:
        raise PtFileError(f"size mismatch: header {size}, got {len(xml)}")
    return xml


def encrypt_pkt(xml: bytes) -> bytes:
    compressed = len(xml).to_bytes(4, "big") + zlib.compress(xml)
    m = len(compressed)
    stage2 = bytes(compressed[i] ^ ((m - i) & 0xFF) for i in range(m))
    enc = eax_encrypt(PKT_KEY, PKT_NONCE, stage2)
    n = len(enc)
    out = bytearray(n)
    for i in range(n):
        out[n - 1 - i] = enc[i] ^ ((n - i * n) & 0xFF)
    return bytes(out)
