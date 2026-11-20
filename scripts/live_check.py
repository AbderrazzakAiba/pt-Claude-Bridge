"""Live smoke test through the real MCP stdio server (PT must be open with Claude Bridge).

Usage: .venv\\Scripts\\python scripts\\live_check.py [hold_seconds]
Runs the phase-1 live checks and prints one line per check. With hold_seconds,
keeps the server (bridge owner) alive afterwards so a second client can be tested.
"""
import asyncio
import json
import os
import sys

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

PY = sys.executable


async def call(s, name, args=None):
    r = await s.call_tool(name, args or {})
    text = "".join(getattr(c, "text", "") for c in r.content)
    return r.is_error, text


async def main(hold: float) -> None:
    env = {**os.environ, "PTB_ALLOW_EVAL": "1"}
    params = StdioServerParameters(command=PY, args=["-m", "ptbridge"], env=env)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            await asyncio.sleep(3)  # let PT's webview find the freshly started bridge
            err, out = await call(s, "pt_status")
            print("pt_status        ", "ERROR" if err else "", out[:300])
            err, out = await call(s, "pt_read_network")
            if err:
                print("pt_read_network   ERROR", out[:300])
            else:
                net = json.loads(out)
                mcu = [d for d in net["devices"] if d["name"] == "MCU0"]
                r2 = [d for d in net["devices"] if d["name"] == "Router2"]
                print("pt_read_network  ", len(net["devices"]), "devices,", len(net["links"]), "cable links;",
                      "MCU0:", mcu and (mcu[0]["model"], mcu[0]["type"]),
                      "Router2 IPs:", r2 and [p.get("ip") for p in r2[0]["ports"] if p.get("ip")])
            err, out = await call(s, "pt_inspect", {"path": "ipc.network().getDevice('MCU0')"})
            print("pt_inspect MCU0  ", "ERROR" if err else "", "runProject" in out)
            err, out = await call(s, "pt_eval", {"code": "throw new Error('boom');"})
            print("eval throw       ", "isError=%s" % err, out[:120])
            err, out = await call(s, "pt_eval", {"code": "return (;"})
            print("eval syntax      ", "isError=%s" % err, out[:120])
            if hold:
                print(f"holding bridge for {hold}s ...", flush=True)
                await asyncio.sleep(hold)


if __name__ == "__main__":
    asyncio.run(main(float(sys.argv[1]) if len(sys.argv) > 1 else 0))
