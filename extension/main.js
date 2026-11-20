// Claude Bridge - PT 9 Script Module (Script Engine side).
// The webview polls the local bridge and calls $se('ptbRunJob', jobJson).
// Jobs run here with the `ptb` runtime (installed by the server); results go back via the webview.
// `window` is a global on purpose: ptb._post uses window.webview.

var CB_TITLE = "Claude Bridge";

// Bootstrap runtime. The MCP server installs the full ptb runtime on top of this
// object (it checks ptb.version and sends src/ptbridge/runtime/ptb.js when it differs).
var ptb = {
    version: "boot",

    // Encode a result and hand it to the webview, which POSTs it to the bridge.
    _post: function (id, result) {
        var s;
        try { s = JSON.stringify(result); }
        catch (e) { s = JSON.stringify({ ok: true, value: String(result.value) }); }
        var h = "";
        for (var i = 0; i < s.length; i++) {
            h += ("000" + s.charCodeAt(i).toString(16)).slice(-4);
        }
        window.webview.evaluateJavaScriptAsync("ptbPostResult('" + id + "','" + h + "')");
    }
};
var CB_JOB_ID = /^[0-9a-f]{32}$/;

function cbWindow() {
    this.webview = null;
    this.webviewId = "";
}

cbWindow.prototype.show = function () {
    if (webViewManager.getWebView(this.webviewId) == null) {
        this.webview = webViewManager.createWebView(CB_TITLE, "this-sm:index.html", 440, 360);
        this.webviewId = this.webview.getWebViewId();
        this.webview.registerEvent("closed", this, this.closed);
    }
    this.webview.hide();
    this.webview.show();
};

cbWindow.prototype.closed = function (src, args) {
    this.webview.unregisterEvent("closed", this, this.closed);
    this.webviewId = "";
};

function cbMenu() {
    this.uuid = "";
}

cbMenu.prototype.init = function () {
    var menu = ipc.appWindow().getMenuBar().getExtensionsPopupMenu();
    this.uuid = menu.insertItem("", CB_TITLE);
    menu.getMenuItemByUuid(this.uuid).registerEvent("onClicked", this, this.clicked);
};

cbMenu.prototype.clicked = function (src, args) {
    window.show();
};

cbMenu.prototype.cleanUp = function () {
    if (this.uuid != "") {
        var menu = ipc.appWindow().getMenuBar().getExtensionsPopupMenu();
        _ScriptModule.unregisterIpcEventByID("MenuItem", this.uuid, "onClicked", this, this.clicked);
        menu.removeItemUuid(this.uuid);
        this.uuid = "";
    }
};

var cbMenuInstance;

function main() {
    window = new cbWindow();
    cbMenuInstance = new cbMenu();
    cbMenuInstance.init();
    window.show();  // open on start so the bridge connects without a click
}

function cleanUp() {
    cbMenuInstance.cleanUp();
}

// Runs one job. Never throws and never opens a message box: every outcome,
// including syntax errors, is posted back as {ok, value | error, line}.
function ptbRunJob(jobJson) {
    var job;
    try {
        job = JSON.parse(jobJson);
    } catch (e) {
        return;  // not a job; nothing to answer
    }
    if (!CB_JOB_ID.test(job.id)) { return; }
    var fn;
    try {
        fn = new Function("ptb", job.code);
    } catch (e) {
        ptb._post(job.id, { ok: false, error: "SyntaxError: " + e.message, line: e.lineNumber || null });
        return;
    }
    try {
        var value = fn(ptb);
        ptb._post(job.id, { ok: true, value: value === undefined ? null : value });
    } catch (e) {
        ptb._post(job.id, { ok: false, error: String(e), line: e.lineNumber || null });
    }
}
