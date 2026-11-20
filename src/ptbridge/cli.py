"""Run commands on a device CLI: IOS devices answer at once, hosts (ping) are polled."""
import json
import time
from typing import Callable

Run = Callable[[str, float], dict]
IOS_TYPES = {0, 1, 16, 27}  # router, switch, L3 switch, ASA


class CliError(RuntimeError):
    pass


def _value(run: Run, code: str, timeout: float = 30.0):
    r = run(code, timeout)
    if not r.get("ok"):
        raise CliError(r.get("error", "Packet Tracer error"))
    return r.get("value")


def run_cli(run: Run, device: str, commands: list[str], mode: str = "enable",
            timeout: float = 30.0, poll_s: float = 0.5) -> dict:
    dtype = _value(run, f"return ptb.deviceType({json.dumps(device)});")
    if dtype is None:
        raise CliError(f"no device named '{device}'")
    if dtype in IOS_TYPES:
        res = _value(run, f"return ptb.cliIos({json.dumps(device)}, {json.dumps(commands)}, {json.dumps(mode)});",
                     timeout)
        return {"device": device, "output": res["output"], "errors": res["errors"]}
    outputs, errors = [], []
    for cmd in commands:
        start = _value(run, f"return ptb.hostCmdStart({json.dumps(device)}, {json.dumps(cmd)});")
        deadline = time.monotonic() + timeout
        text, done = "", False
        while not done:
            read = _value(run, f"return ptb.hostCmdRead({json.dumps(device)}, {int(start['offset'])});")
            text, done = read["text"], read["done"]
            if done:
                break
            if time.monotonic() >= deadline:
                errors.append({"line": cmd, "error": f"timeout waiting for the prompt after {timeout:g} s"})
                break
            time.sleep(poll_s)
        outputs.append(text)
    return {"device": device, "output": "\n".join(outputs), "errors": errors}
