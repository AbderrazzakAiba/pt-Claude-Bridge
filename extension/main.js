// Claude Bridge (test) - minimal PT 9 Script Module, Task 1 feasibility.
// Speaks the spike protocol: the webview fetches JS and calls $se('runCode', js).
// `window` is a global on purpose: jobs post results through window.webview.

var CB_TITLE = "Claude Bridge (test)";

function cbWindow() {
    this.webview = null;
    this.webviewId = "";
}

cbWindow.prototype.show = function () {
    if (webViewManager.getWebView(this.webviewId) == null) {
        this.webview = webViewManager.createWebView(CB_TITLE, "this-sm:index.html", 420, 320);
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
}

function cleanUp() {
    cbMenuInstance.cleanUp();
}

// Called from the webview. Never shows a message box: errors are swallowed here
// because spike jobs already catch and report their own errors.
function runCode(scriptText) {
    try {
        new Function(scriptText)();
        return true;
    } catch (e) {
        return false;
    }
}
