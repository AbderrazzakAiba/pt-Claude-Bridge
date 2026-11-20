// Webview side (Task 1 test): poll the spike bridge and hand each job to the Script Engine.
var CB_URL = "http://127.0.0.1:54321";
var cbToken = "";
var cbJobs = 0;

function setStatus(text) {
    document.getElementById("status").textContent = text;
}

function saveToken() {
    cbToken = document.getElementById("token").value.trim();
    $putData("token", cbToken);
}

function loadTokenAndStart() {
    $getData("token").then(function (t) {
        cbToken = t || "";
        document.getElementById("token").value = cbToken;
        poll();
    });
}

function poll() {
    if (!cbToken) {
        setStatus("Paste the token, then press Enter");
        setTimeout(poll, 1000);
        return;
    }
    var x = new XMLHttpRequest();
    x.open("GET", CB_URL + "/next?t=" + encodeURIComponent(cbToken), true);
    x.timeout = 25000;
    x.onload = function () {
        try {
            if (x.status === 200) {
                setStatus("Connected");
                if (x.responseText) {
                    cbJobs++;
                    document.getElementById("log").textContent = "jobs run: " + cbJobs;
                    $se("runCode", x.responseText);
                }
            } else {
                setStatus("Bridge refused (" + x.status + "): check the token");
            }
        } finally {
            setTimeout(poll, x.status === 200 ? 0 : 1000);
        }
    };
    x.onerror = x.ontimeout = function () {
        setStatus("Waiting for bridge...");
        setTimeout(poll, 1000);
    };
    x.send();
}
