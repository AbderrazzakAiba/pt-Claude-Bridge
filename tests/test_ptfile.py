from pathlib import Path

import pytest

from ptbridge.ptfile import (PtFileError, Twofish, decrypt_pkt, eax_decrypt, eax_encrypt,
                             encrypt_pkt)

SAMPLE = Path(__file__).parent.parent / ".superpowers" / "probe" / "sample-TP1.pkt"


@pytest.mark.parametrize("key,pt,ct", [
    # Twofish 128-bit known-answer test (ECB_TBL / KAT iterations 1 and 2)
    ("00" * 16, "00" * 16, "9F589F5CF6122C32B6BFEC2F2AE8C35A"),
    ("00" * 16, "9F589F5CF6122C32B6BFEC2F2AE8C35A", "D491DB16E7B1C39E86CB086B789F5419"),
    ("9F589F5CF6122C32B6BFEC2F2AE8C35A", "D491DB16E7B1C39E86CB086B789F5419", "019F9809DE1711858FAAC3A3BA20FBC3"),
])
def test_twofish_known_answers(key, pt, ct):
    assert Twofish(bytes.fromhex(key)).encrypt_block(bytes.fromhex(pt)).hex().upper() == ct


def test_eax_roundtrip_and_tamper():
    key, nonce = bytes([137]) * 16, bytes([16]) * 16
    msg = bytes(range(256)) * 3 + b"tail"
    sealed = eax_encrypt(key, nonce, msg)
    assert len(sealed) == len(msg) + 16
    assert eax_decrypt(key, nonce, sealed) == msg
    broken = bytearray(sealed)
    broken[5] ^= 1
    with pytest.raises(PtFileError, match="tag"):
        eax_decrypt(key, nonce, bytes(broken))


def test_pkt_roundtrip_of_own_xml():
    xml = b'<PACKETTRACER5><VERSION>9.0.1.0858</VERSION><NETWORK>\xd8\xb1</NETWORK></PACKETTRACER5>'
    assert decrypt_pkt(encrypt_pkt(xml)) == xml


def test_garbage_is_reported():
    with pytest.raises(PtFileError):
        decrypt_pkt(b"not a packet tracer file at all" * 4)


@pytest.mark.skipif(not SAMPLE.exists(), reason="no local PT 9 sample file")
def test_decrypts_real_pt9_file_and_re_encrypts_identically():
    raw = SAMPLE.read_bytes()
    xml = decrypt_pkt(raw)
    assert xml.startswith(b"<PACKETTRACER5") and b"<VERSION>9." in xml[:400]
    assert decrypt_pkt(encrypt_pkt(xml)) == xml
