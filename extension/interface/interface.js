// Webview side: long-poll the bridge, hand jobs to the Script Engine, post results.
// PTB_VERSION must match ptb.version (runtime.js) and ptbridge RUNTIME_VERSION.
var PTB_VERSION = "0.1.0";
var CB_URL = "http://127.0.0.1:54321";
var cbToken = "";
var cbPaused = false;
var cbLastOk = 0;
var cbLog = [];
var cbPoll = null;   // the in-flight long-poll, aborted on Pause

function setStatus(color, text) {
    document.getElementById("dot").className = color;
    document.getElementById("status").textContent = text;
}

function logLine(text) {
    var t = new Date().toTimeString().slice(0, 8);
    cbLog.unshift(t + "  " + text);
    cbLog = cbLog.slice(0, 20);
    document.getElementById("log").textContent = cbLog.join("\n");
}

function saveToken() {
    cbToken = document.getElementById("token").value.trim();
    $putData("token", cbToken);
}

function togglePause() {
    cbPaused = !cbPaused;
    if (cbPaused && cbPoll) { cbPoll.abort(); }  // a job must not slip through after Pause
    document.getElementById("pause").textContent = cbPaused ? "Resume" : "Pause";
    setStatus("yellow", cbPaused ? "Paused" : "Resuming...");
}

function loadTokenAndStart() {
    $getData("token").then(function (t) {
        cbToken = (t || "").trim();
        document.getElementById("token").value = cbToken;
        poll();
    }, function () { poll(); });
}

function retry(color, text, ms) {
    setStatus(color, text);
    setTimeout(poll, ms);
}

function poll() {
    if (cbPaused) { setTimeout(poll, 500); return; }
    if (!cbToken) { retry("red", "Paste the bridge token", 1000); return; }
    var x = new XMLHttpRequest();
    cbPoll = x;
    x.open("GET", CB_URL + "/next?t=" + encodeURIComponent(cbToken) + "&v=" + PTB_VERSION, true);
    x.timeout = 25000;
    x.onload = function () {
        cbPoll = null;
        if (cbPaused) {  // job arrived after Pause: do not run it; the bridge times it out
            if (x.responseText) { logLine("skipped (paused)"); }
            setTimeout(poll, 500);
            return;
        }
        if (x.status === 200) {
            cbLastOk = Date.now();
            setStatus("green", "Connected");
            if (x.responseText) {
                try {
                    var id = JSON.parse(x.responseText).id;
                    logLine("run    " + id.slice(0, 8));
                } catch (e) { /* ignore */ }
                $se("ptbRunJob", x.responseText);
            }
            setTimeout(poll, 0);
        } else if (x.status === 403) {
            retry("red", "Wrong token", 2000);
        } else {
            retry("yellow", "Bridge answered " + x.status, 1000);
        }
    };
    x.onabort = function () { cbPoll = null; setTimeout(poll, 500); };
    x.onerror = x.ontimeout = function () {
        cbPoll = null;
        retry("yellow", "Waiting for the bridge (start Claude)...", 1000);
    };
    x.send();
}

// Called by the Script Engine (ptb._post) with a finished job.
function ptbPostResult(id, hex) {
    var x = new XMLHttpRequest();
    x.open("POST", CB_URL + "/result?t=" + encodeURIComponent(cbToken) + "&id=" + id, true);
    x.onload = function () { logLine("done   " + id.slice(0, 8)); };
    x.onerror = function () { logLine("failed " + id.slice(0, 8) + " (could not send result)"); };
    x.send(hex);
}
