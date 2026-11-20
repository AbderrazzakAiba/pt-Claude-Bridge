// ptb runtime: helpers available to every job as `ptb`. Version must match
// ptbridge.config.RUNTIME_VERSION and PTB_VERSION in interface/interface.js.
var ptb = {
    version: "0.1.0",

    _plumbing: /^(_parser|registerObjectEvent|unregisterObjectEvent|registerEvent|registerDelegate|unregisterEvent|unregisterDelegate)$/,

    // Method names of an ipc object, minus event plumbing.
    methods: function (obj) {
        if (obj === null || obj === undefined) { throw new Error("object not found"); }
        var out = [];
        for (var k in obj) { if (!ptb._plumbing.test(k)) { out.push(k); } }
        return out.sort();
    },

    _try: function (fn, fallback) {
        try { return fn(); } catch (e) { return fallback; }
    },

    // Devices with ports, plus cable links. Wireless associations come in phase 3.
    readNetwork: function () {
        var net = ipc.network();
        var devices = [];
        var portIndex = {};   // port uuid -> "Device:Port"
        for (var i = 0; i < net.getDeviceCount(); i++) {
            var d = net.getDeviceAt(i);
            var dev = {
                name: d.getName(),
                model: ptb._try(function () { return d.getModel(); }, ""),
                type: ptb._try(function () { return d.getType(); }, null),
                x: ptb._try(function () { return d.getXCoordinate(); }, null),
                y: ptb._try(function () { return d.getYCoordinate(); }, null),
                ports: []
            };
            var count = ptb._try(function () { return d.getPortCount(); }, 0);
            for (var j = 0; j < count; j++) {
                var p = d.getPortAt(j);
                var pname = ptb._try(function () { return p.getName(); }, "?");
                var ip = ptb._try(function () { return p.getIpAddress(); }, "");
                var port = {
                    name: pname,
                    linked: ptb._try(function () { return p.getLink() !== null && p.getLink() !== undefined; }, false),
                    up: ptb._try(function () { return p.isPortUp(); }, null)
                };
                if (ip && ip !== "0.0.0.0") {
                    port.ip = ip;
                    port.mask = ptb._try(function () { return p.getSubnetMask(); }, "");
                }
                dev.ports.push(port);
                var uuid = ptb._try(function () { return p.getObjectUuid(); }, null);
                if (uuid) { portIndex[uuid] = dev.name + ":" + pname; }
            }
            devices.push(dev);
        }
        var links = [];
        for (var k = 0; k < net.getLinkCount(); k++) {
            var l = net.getLinkAt(k);
            if (ptb._try(function () { return l.getClassName(); }, "") !== "Cable") { continue; }
            var a = ptb._try(function () { return portIndex[l.getPort1().getObjectUuid()]; }, null);
            var b = ptb._try(function () { return portIndex[l.getPort2().getObjectUuid()]; }, null);
            links.push({ a: a, b: b, type: ptb._try(function () { return l.getConnectionType(); }, null) });
        }
        return { devices: devices, links: links };
    },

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
