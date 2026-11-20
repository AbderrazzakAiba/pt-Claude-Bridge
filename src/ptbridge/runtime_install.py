"""Install the ptb runtime into Packet Tracer when its version differs.

The extension only ships a bootstrap `ptb` (version "boot" + result posting). The full
runtime lives in this package, so updating it never needs a .pts rebuild.
"""
from importlib import resources
from typing import Callable

from ptbridge.config import RUNTIME_VERSION

Run = Callable[[str, float], dict]


def runtime_source() -> str:
    return resources.files("ptbridge.runtime").joinpath("ptb.js").read_text(encoding="utf-8")


def ensure_runtime(run: Run) -> str:
    current = run("return ptb.version;", 10)
    if not current.get("ok"):
        raise RuntimeError(current.get("error", "Packet Tracer did not answer"))
    if current.get("value") == RUNTIME_VERSION:
        return RUNTIME_VERSION
    installed = run(runtime_source(), 30)
    if not installed.get("ok"):
        line = installed.get("line")
        where = f" (line {line})" if line else ""
        raise RuntimeError(f"installing the ptb runtime failed{where}: {installed.get('error')}")
    if installed.get("value") != RUNTIME_VERSION:
        raise RuntimeError(f"runtime reports version {installed.get('value')!r}, expected {RUNTIME_VERSION}")
    return RUNTIME_VERSION
