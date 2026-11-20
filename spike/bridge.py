"""Throwaway spike: local HTTP bridge between Claude and Cisco Packet Tracer 9.

PT side: a webview (borrowed from the Builder extension) long-polls GET /next,
runs the JS it receives in PT's Script Engine via $se('runCode', ...), and the
Script Engine posts the result back to POST /result (hex-encoded UTF-16).

Claude side: POST /run with a JS function body -> waits for PT's result.

Security: binds to 127.0.0.1 only; every endpoint requires the random token
written to .token next to this file. Stdlib only, no dependencies.
"""
import hmac
import json
import secrets
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HOST, PORT = "127.0.0.1", 54321
HERE = Path(__file__).parent
_tok = HERE / ".token"
TOKEN = _tok.read_text(encoding="utf-8").strip() if _tok.exists() else secrets.token_urlsafe(24)
_tok.write_text(TOKEN, encoding="utf-8")

BASE = f"http://{HOST}:{PORT}"
CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
}

cond = threading.Condition()
queue: list[str] = []          # JS payloads waiting for PT
results: dict[str, str] = {}   # job id -> JSON text from PT
state = {"last_poll": None}


def wrap(job_id: str, body: str) -> str:
    """Wrap a JS function body so its return value (or error) is posted back."""
    post_url = f"{BASE}/result?t={TOKEN}&id={job_id}"
    return (
        "function __post(s){var h='';for(var i=0;i<s.length;i++){h+=('000'+s.charCodeAt(i).toString(16)).slice(-4);}"
        "window.webview.evaluateJavaScriptAsync(\"(function(){var x=new XMLHttpRequest();"
        f"x.open('POST','{post_url}',true);x.send('\"+h+\"');}})()\");}}\n"
        "function __safe(v){try{return JSON.stringify({ok:true,value:(v===undefined?null:v)});}"
        "catch(e){return JSON.stringify({ok:true,value:String(v)});}}\n"
        "try{var __r=(function(){\n" + body + "\n})();__post(__safe(__r));}"
        "catch(e){__post(JSON.stringify({ok:false,error:String(e),line:(e&&e.lineNumber)||null}));}"
    )


def bootstrap() -> str:
    """One line to paste into Builder's editor: starts the poll loop in its webview."""
    poll = (
        "(function poll(){var x=new XMLHttpRequest();"
        f"x.open('GET','{BASE}/next?t={TOKEN}',true);x.timeout=25000;"
        "x.onload=function(){try{if(x.status===200&&x.responseText){$se('runCode',x.responseText);}}"
        "finally{setTimeout(poll,x.status===200?0:1000);}};"
        "x.onerror=x.ontimeout=function(){setTimeout(poll,1000);};x.send();})()"
    )
    return f"window.webview.evaluateJavaScriptAsync({json.dumps(poll)});"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):  # log everything except the idle poll
        if "/next" not in self.path:
            print(self.command, self.path.split("?")[0], fmt % a, flush=True)

    def _send(self, code: int, text: str = "", ctype: str = "text/plain"):
        data = text.encode("utf-8")
        self.send_response(code)
        for k, v in CORS.items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _auth(self, q) -> bool:
        given = q.get("t", [""])[0]
        if not hmac.compare_digest(given, TOKEN):
            self._send(403, "forbidden")
            return False
        return True

    def _body(self) -> str:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n).decode("utf-8") if n else ""

    def do_OPTIONS(self):
        self._send(204)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if not self._auth(q):
            return
        if u.path == "/next":
            import time
            state["last_poll"] = time.time()
            with cond:
                cond.wait_for(lambda: queue, timeout=8)
                payload = queue.pop(0) if queue else ""
            try:
                self._send(200, payload)
            except OSError:  # PT dropped this poll: put the job back for the next one
                if payload:
                    with cond:
                        queue.insert(0, payload)
                        cond.notify_all()
                    print("requeued job after dropped poll", flush=True)
        elif u.path == "/status":
            import time
            lp = state["last_poll"]
            connected = lp is not None and time.time() - lp < 30
            self._send(200, json.dumps({"connected": connected, "queue": len(queue)}), "application/json")
        elif u.path == "/log":  # debug beacon from PT: /log?m=...
            print("PT LOG:", q.get("m", [""])[0], flush=True)
            self._send(200, "ok")
        elif u.path == "/bootstrap":
            self._send(200, bootstrap())
        else:
            self._send(404, "not found")

    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if not self._auth(q):
            return
        if u.path == "/raw":  # debug: enqueue JS as-is, no wrapper, no wait
            with cond:
                queue.append(self._body())
                cond.notify_all()
            self._send(200, "queued")
        elif u.path == "/result":
            hexs = self._body().strip()
            try:
                text = "".join(chr(int(hexs[i:i + 4], 16)) for i in range(0, len(hexs), 4))
            except ValueError:
                text = json.dumps({"ok": False, "error": "bad result encoding"})
            with cond:
                results[q.get("id", [""])[0]] = text
                cond.notify_all()
            self._send(200, "ok")
        elif u.path == "/run":
            body = self._body()
            timeout = float(q.get("timeout", ["30"])[0])
            job_id = uuid.uuid4().hex
            with cond:
                queue.append(wrap(job_id, body))
                cond.notify_all()
                got = cond.wait_for(lambda: job_id in results, timeout=timeout)
                text = results.pop(job_id, None) if got else None
            if text is None:
                self._send(504, json.dumps({"ok": False, "error": "timeout: is the Builder window open and the bootstrap pasted?"}), "application/json")
            else:
                self._send(200, text, "application/json")
        else:
            self._send(404, "not found")


if __name__ == "__main__":
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    print(f"bridge listening on {BASE} (token in {HERE / '.token'})", flush=True)
    print("BOOTSTRAP (paste into Builder Code Editor, then Run):", flush=True)
    print(bootstrap(), flush=True)
    srv.serve_forever()
