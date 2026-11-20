import json

from ptbridge.jobs import decode_result, encode_hex, encode_job, new_job_id


def test_roundtrip_arabic_and_large():
    payload = json.dumps({"ok": True, "value": "راوتر R1 " + "x" * 450_000})
    assert decode_result(encode_hex(payload)) == json.loads(payload)


def test_encode_hex_uses_utf16_code_units():
    # JS charCodeAt: emoji is a surrogate pair -> 8 hex digits; 'A' -> 0041
    assert encode_hex("A") == "0041"
    assert encode_hex("😀") == "d83dde00"


def test_bad_hex_is_reported():
    assert decode_result("zz12") == {"ok": False, "error": "bad result encoding"}


def test_non_json_result_is_reported():
    assert decode_result(encode_hex("not json")) == {"ok": False, "error": "bad result encoding"}


def test_encode_job_is_json():
    assert json.loads(encode_job("abc", "return 1;")) == {"id": "abc", "code": "return 1;"}


def test_new_job_ids_are_unique_hex():
    a, b = new_job_id(), new_job_id()
    assert a != b and len(a) == 32 and int(a, 16) >= 0
