"""Wire format between the bridge and the PT extension.

/next returns a job as JSON {"id", "code"}. The Script Engine sends results back as
hex of UTF-16 code units (4 hex digits per unit, same as JS charCodeAt), which keeps
the payload safe inside the JS string the extension builds.
"""
import json
import uuid

BAD_RESULT = {"ok": False, "error": "bad result encoding"}


def new_job_id() -> str:
    return uuid.uuid4().hex


def encode_job(job_id: str, code: str) -> str:
    return json.dumps({"id": job_id, "code": code})


def encode_hex(text: str) -> str:
    return text.encode("utf-16-be", "surrogatepass").hex()


def decode_result(hex_text: str) -> dict:
    try:
        text = bytes.fromhex(hex_text.strip()).decode("utf-16-be", "surrogatepass")
        result = json.loads(text)
    except (ValueError, UnicodeDecodeError):
        return dict(BAD_RESULT)
    return result if isinstance(result, dict) else dict(BAD_RESULT)
