// Runs extension/interface/interface.js in a fake webview and checks Pause semantics.
// Exit code 0 = pass. Invoked by tests/test_extension_js.py.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "..", "..", "extension", "interface", "interface.js"), "utf8");
const xhrs = [];
const ran = [];
const els = {};
const el = (id) => (els[id] = els[id] || { value: "tok", textContent: "", className: "" });

class FakeXHR {
    constructor() { this.aborted = false; xhrs.push(this); }
    open(method, url) { this.method = method; this.url = url; }
    send() {}
    abort() { this.aborted = true; }
}

const ctx = {
    XMLHttpRequest: FakeXHR,
    document: { getElementById: el },
    $se: (fn, arg) => ran.push(arg),
    $putData: () => {},
    $getData: () => ({ then: (ok) => ok("tok") }),
    setTimeout: () => 0,
    Date,
};
vm.createContext(ctx);
vm.runInContext(src, ctx);

function fail(msg) { console.error("FAIL: " + msg); process.exit(1); }

// 1) an in-flight poll is aborted when Pause is pressed
vm.runInContext("loadTokenAndStart()", ctx);
const inflight = xhrs.find((x) => x.method === "GET");
if (!inflight) fail("no poll started");
vm.runInContext("togglePause()", ctx);
if (!inflight.aborted) fail("in-flight poll was not aborted on Pause");

// 2) a job that still arrives while paused is not run
inflight.status = 200;
inflight.responseText = JSON.stringify({ id: "a".repeat(32), code: "return 1;" });
inflight.onload();
if (ran.length !== 0) fail("job ran while paused");

console.log("PASS");
