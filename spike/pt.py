"""Spike client: send JS to Packet Tracer through bridge.py.

  python pt.py status
  python pt.py bootstrap
  python pt.py eval "return getDevices();"
  python pt.py run probe.js            (file holds a JS function body; use `return`)
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
BASE = "http://127.0.0.1:54321"


def call(path: str, body: str | None = None, timeout: float = 35) -> str:
    token = (HERE / ".token").read_text(encoding="utf-8").strip()
    sep = "&" if "?" in path else "?"
    req = urllib.request.Request(f"{BASE}{path}{sep}t={token}",
                                 data=body.encode("utf-8") if body is not None else None,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.read().decode("utf-8")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "status":
        print(call("/status"))
    elif cmd == "bootstrap":
        print(call("/bootstrap"))
    elif cmd in ("eval", "run"):
        code = sys.argv[2] if cmd == "eval" else Path(sys.argv[2]).read_text(encoding="utf-8")
        out = call("/run?timeout=30", code)
        try:
            print(json.dumps(json.loads(out), indent=2, ensure_ascii=False))
        except json.JSONDecodeError:
            print(out)
    else:
        print(__doc__)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
