// ptb runtime, installed into PT by the MCP server (ptbridge.runtime_install).
// This file is a FUNCTION BODY: it runs as new Function("ptb", source)(ptb) and
// mutates the `ptb` object the extension keeps (which already has _post).
// The last statement sets ptb.version; it must equal ptbridge.config.RUNTIME_VERSION.

var PLUMBING = /^(_parser|registerObjectEvent|unregisterObjectEvent|registerEvent|registerDelegate|unregisterEvent|unregisterDelegate)$/;

function attempt(fn, fallback) {
    try { return fn(); } catch (e) { return fallback; }
}
ptb._try = attempt;

// Method names of an ipc object, minus event plumbing.
ptb.methods = function (obj) {
    if (obj === null || obj === undefined) { throw new Error("object not found"); }
    var out = [];
    for (var k in obj) { if (!PLUMBING.test(k)) { out.push(k); } }
    return out.sort();
};

// Devices with ports, plus cable links. Wireless associations come in phase 3.
ptb.readNetwork = function () {
    var net = ipc.network();
    var devices = [];
    var portIndex = {};   // port uuid -> "Device:Port"
    for (var i = 0; i < net.getDeviceCount(); i++) {
        var d = net.getDeviceAt(i);
        var dev = {
            name: d.getName(),
            model: attempt(function () { return d.getModel(); }, ""),
            type: attempt(function () { return d.getType(); }, null),
            x: attempt(function () { return d.getXCoordinate(); }, null),
            y: attempt(function () { return d.getYCoordinate(); }, null),
            ports: []
        };
        var count = attempt(function () { return d.getPortCount(); }, 0);
        for (var j = 0; j < count; j++) {
            var p = d.getPortAt(j);
            var pname = attempt(function () { return p.getName(); }, "?");
            var ip = attempt(function () { return p.getIpAddress(); }, "");
            var port = {
                name: pname,
                linked: attempt(function () { var l = p.getLink(); return l !== null && l !== undefined; }, false),
                up: attempt(function () { return p.isPortUp(); }, null)
            };
            if (ip && ip !== "0.0.0.0") {
                port.ip = ip;
                port.mask = attempt(function () { return p.getSubnetMask(); }, "");
            }
            dev.ports.push(port);
            var uuid = attempt(function () { return p.getObjectUuid(); }, null);
            if (uuid) { portIndex[uuid] = dev.name + ":" + pname; }
        }
        devices.push(dev);
    }
    var links = [];
    for (var k = 0; k < net.getLinkCount(); k++) {
        var l = net.getLinkAt(k);
        if (attempt(function () { return l.getClassName(); }, "") !== "Cable") { continue; }
        links.push({
            a: attempt(function () { return portIndex[l.getPort1().getObjectUuid()]; }, null),
            b: attempt(function () { return portIndex[l.getPort2().getObjectUuid()]; }, null),
            type: attempt(function () { return l.getConnectionType(); }, null)
        });
    }
    return { devices: devices, links: links };
};

// Every device and module model PT can create, with its PT type id.
ptb.catalog = function () {
    var hf = ipc.hardwareFactory();
    var devs = hf.devices(), mods = hf.modules();
    var devices = [], modules = [], seen = {};
    for (var i = 0; i < devs.getAvailableDeviceCount(); i++) {
        var d = devs.getAvailableDeviceAt(i);
        var key = "d:" + d.getModel();
        if (!seen[key]) { seen[key] = 1; devices.push({ model: d.getModel(), type: d.getType() }); }
    }
    for (var j = 0; j < mods.getAvailableModuleCount(); j++) {
        var m = mods.getAvailableModuleAt(j);
        var mkey = "m:" + m.getModel();
        if (!seen[mkey]) { seen[mkey] = 1; modules.push({ model: m.getModel(), type: m.getType() }); }
    }
    return { devices: devices, modules: modules };
};

ptb.version = "0.2.1";
return ptb.version;
