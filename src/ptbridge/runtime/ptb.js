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
                up: attempt(function () { return p.isPortUp(); }, null),
                mac: attempt(function () { return p.getMacAddress(); }, null)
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

// ---- build functions: each takes a list of items and returns one result per item
// ---- ({item, ok, error?, detail?}); a failing item never stops the others.

var BOOTS = { 0: 1, 1: 1, 16: 1 };              // router, switch, L3 switch
var SYSLOG = /^%[A-Za-z0-9_]+-\d-[A-Z0-9_]+:/;      // %LINK-5-CHANGED: ... is not an error

function device(name) {
    var d = ipc.network().getDevice(name);
    if (!d) { throw new Error("no device named '" + name + "'"); }
    return d;
}

function workspace() {
    return ipc.appWindow().getActiveWorkspace().getLogicalWorkspace();
}

function portNames(d) {
    var out = [];
    var n = attempt(function () { return d.getPortCount(); }, 0);
    for (var i = 0; i < n; i++) { out.push(attempt(function () { return d.getPortAt(i).getName(); }, "?")); }
    return out;
}

// device.enterCommand returns {first: status, second: output}; PT 9 reports errors as status
// codes (verified live: 1 ambiguous, 2 invalid, 3 incomplete); the "% ..." text is not in the output.
var IOS_STATUS = { 1: "% Ambiguous command", 2: "% Invalid input", 3: "% Incomplete command" };

function iosErrors(line, res) {
    var errs = [];
    var code = res ? res.first : 0;
    if (code) { errs.push({ line: line, error: IOS_STATUS[code] || ("% IOS status " + code) }); }
    String((res && res.second) || "").split("\n").forEach(function (l) {
        var t = l.replace(/^\s+/, "");
        if (t.charAt(0) === "%" && !SYSLOG.test(t)) { errs.push({ line: line, error: t }); }
    });
    return errs;
}

function each(items, label, fn) {
    var results = [];
    for (var i = 0; i < items.length; i++) {
        var it = items[i];
        try {
            var r = fn(it) || {};
            results.push({ item: label(it), ok: r.ok !== false, error: r.error, detail: r.detail });
        } catch (e) {
            results.push({ item: label(it), ok: false, error: String(e.message || e) });
        }
    }
    return results;
}

// MCU-PT (36) and SBC-PT (37) created through ipc get empty I/O slots, so they have no D0..D5 /
// A0..A3 connectors and custom I/O links fail. PT's GUI fills them with PT-IOT-CUSTOM-IO
// modules; device.addModule("1/<i>", 26, model) does the same (found live, PT 9.0.1).
var IO_BOARDS = { 36: 1, 37: 1 };
// devices whose default NIC may be replaced by a module from the spec (IoT boards/things, PC, server, laptop)
var REPLACEABLE = { 36: 1, 37: 1, 39: 1, 8: 1, 9: 1, 18: 1 };
var CUSTOM_IO_TYPE = 26;
var POWER_ADAPTER_TYPE = 27;  // without PT-IOT-POWER-ADAPTER in slot 2 the board's network port stays down

function fillCustomIo(d) {
    var wasOn = attempt(function () { return d.getPower(); }, true);
    d.setPower(false);
    for (var i = 0; i < 10; i++) {
        attempt(function () { return d.addModule("1/" + i, CUSTOM_IO_TYPE, "PT-IOT-CUSTOM-IO"); }, false);
    }
    attempt(function () { return d.addModule("2", POWER_ADAPTER_TYPE, "PT-IOT-POWER-ADAPTER"); }, false);
    if (wasOn) { d.setPower(true); }
}

// Things (39) created through ipc carry I/O sub-modules without connectors (no D0/A0 port, custom
// I/O links fail); removing and re-adding each one at the same index gives them their connectors
// (live PT 9.0.1). Only the slots the thing already uses are touched.
var THING_TYPE = 39;
function refitThingIo(d) {
    var io = attempt(function () { return d.getRootModule().getModuleAt(1); }, null);
    if (!io) { return; }
    var wasOn = attempt(function () { return d.getPower(); }, true);
    attempt(function () { d.setPower(false); }, null);
    try {
        for (var i = 0; i < io.getSlotCount(); i++) {
            if (io.getModuleAt(i)) {
                // replaced by PT-IOT-CUSTOM-IO whatever it was: verified live on PT 9.0.1 for every thing
                // used here (the GUI shows the same model in these slots)
                attempt(function () { io.removeModuleAt(i); io.addModuleAt("PT-IOT-CUSTOM-IO", i); }, null);
            }
        }
    } finally {
        if (wasOn) { attempt(function () { d.setPower(true); }, null); }
    }
    // the thing's own script started at creation and attached its interrupts to the old modules
    // (an RGB LED ignored every write until restarted, live PT 9): restart what is running
    attempt(function () {
        var fs = d.getProcess("FileManager").getFileSystem("Dev:");
        for (var j = 0; j < fs.getFileCount(); j++) {
            var name = fs.getFileAt(j).getName();
            if (d.isProjectRunning(name)) { d.stopProject(name); d.runProject(name, true); }
        }
    }, null);
}

// Custom variables (getDeviceProperty in device scripts), e.g. ALLOY on a car for metal sensors
function setProperties(d, props) {
    for (var k in props) {
        if (d.hasCustomVar(k)) { d.removeCustomVar(k); }
        d.addCustomVar(k, String(props[k]));
    }
}

ptb.addDevices = function (items) {
    return each(items, function (it) { return it.name; }, function (it) {
        if (ipc.network().getDevice(it.name)) { return { ok: false, error: "a device named '" + it.name + "' already exists" }; }
        var orig = workspace().addDevice(it.type, it.model, it.x, it.y);
        if (!orig) { return { ok: false, error: "PT refused to create model '" + it.model + "'" }; }
        var d = device(orig);
        d.setName(it.name);
        if (BOOTS[it.type]) { d.skipBoot(); }
        if (IO_BOARDS[it.type]) { fillCustomIo(d); }
        if (it.type === THING_TYPE) { refitThingIo(d); }
        if (it.properties) { setProperties(d, it.properties); }
        return { ok: true };
    });
};

ptb.addModules = function (items) {
    return each(items, function (it) { return it.device + " " + it.slot; }, function (it) {
        var d = device(it.device);
        var wasOn = d.getPower();
        var numeric = /^\d+$/.test(it.slot);
        function put(model, type) {
            var done = attempt(function () { return d.addModule(it.slot, type, model); }, false);
            if (!done && numeric) {
                // IoT devices (MCU-PT, SBC-PT, things): only the root module accepts it (live PT 9)
                done = attempt(function () { return d.getRootModule().addModuleAt(model, parseInt(it.slot, 10)); }, false);
            }
            return done;
        }
        // module in that root slot now, read through its descriptor (getModuleNameAsString says "None")
        var current = numeric ? attempt(function () { return d.getRootModule().getModuleAt(parseInt(it.slot, 10)); }, null) : null;
        var old = current ? attempt(function () {
            var desc = current.getDescriptor();
            return { model: String(desc.getModel()), type: desc.getType() };
        }, { model: null, type: null }) : null;
        if (old && old.model === it.model) { return { ok: true, detail: { unchanged: true } }; }
        d.setPower(false);
        var error = null;
        var ok = put(it.model, it.type);
        if (!ok && old && REPLACEABLE[d.getType()]) {
            // the slot holds the default NIC (FastEthernet on a PC/server, Wireless on a thing): replace it,
            // and put the old one back if PT refuses the new model so the device keeps a network port
            if (attempt(function () { return d.removeModule(it.slot); }, false)) {
                ok = put(it.model, it.type);
                if (!ok) {
                    error = "PT refused module " + it.model + " in slot " + it.slot + "; the previous module " + (old.model || "(unknown)") +
                        (old.model && put(old.model, old.type) ? " was restored" : " could NOT be restored");
                }
            }
        }
        if (wasOn) {
            d.setPower(true);
            if (BOOTS[d.getType()]) { d.skipBoot(); }
        }
        if (ok) { return { ok: true }; }
        return { ok: false, error: error || ("PT refused module " + it.model + " in slot " + it.slot + " (wrong slot or slot in use)") };
    });
};

ptb.addLinks = function (items) {
    return each(items, function (it) { return it.a_dev + ":" + it.a_port + " - " + it.b_dev + ":" + it.b_port; }, function (it) {
        var ends = [[it.a_dev, it.a_port], [it.b_dev, it.b_port]];
        for (var i = 0; i < 2; i++) {
            var d = device(ends[i][0]);
            var p = d.getPort(ends[i][1]);
            if (!p) {
                return { ok: false, error: "no port '" + ends[i][1] + "' on " + ends[i][0] + "; ports on " + ends[i][0] + ": " + portNames(d).join(", ") };
            }
            if (attempt(function () { var l = p.getLink(); return l !== null && l !== undefined; }, false)) {
                return { ok: false, error: ends[i][0] + ":" + ends[i][1] + " is already linked" };
            }
        }
        var ok = workspace().createLink(it.a_dev, it.a_port, it.b_dev, it.b_port, it.type);
        return ok ? { ok: true } : { ok: false, error: "PT refused the link (ports already linked or cable type does not fit these ports)" };
    });
};

// Real IOS runs a command that is invalid in a sub-mode (config-if, config-dhcp, ...) in the
// parent mode. PT's enterCommand does not, and its console prompt does not show the mode
// (verified live: stuck on the setup dialog). So we track the sub-mode ourselves: lines that
// open one are remembered; an invalid line inside a sub-mode is retried in global config
// (enterCommand mode "global", deterministic at any nesting depth); if the retry also fails it
// is a real error and we re-enter the sub-mode for the following lines. When a line that opens
// a sub-mode itself fails, its body is skipped (reported) instead of landing in the wrong mode.
// Openers must be followed by a space or end: `router-id` and `crypto key generate` are not.
var OPENS_SUBMODE = /^(interface|router|line|ip dhcp pool|vlan|ip access-list|ipv6 access-list|class-map|policy-map|crypto isakmp policy|crypto map|crypto ipsec profile|crypto ipsec transform-set|key chain|ipv6 router|object-group|zone security|zone-pair security|spanning-tree mst configuration|ip sla|dial-peer|telephony-service|ephone|ephone-dn|voice register)(?=\s|$)/i;

ptb._opensSubmode = function (line) { return OPENS_SUBMODE.test(line); };

var SKIP = "skipped: the line that opens this mode failed";

function enterWithFallback(d, line, mode, ctx) {
    var opener = OPENS_SUBMODE.test(line);
    if (ctx.broken && !opener && !/^(exit|end)$/i.test(line)) {
        return { first: -1, skipped: true };
    }
    var res = d.enterCommand(line, ctx.broken ? "global" : mode);
    if (res && res.first === 2 && ctx.sub && !ctx.broken) {
        var retry = d.enterCommand(line, "global");  // what IOS would do: run it in the parent mode
        if (retry && retry.first === 0) {
            ctx.sub = opener ? line : null;
            return retry;
        }
        var back = d.enterCommand(ctx.sub, "global");  // real error: go back where we were
        if (!back || back.first !== 0) { ctx.sub = null; }
        if (opener) { ctx.broken = true; ctx.sub = null; }
        return res;
    }
    if (res && res.first === 0) {
        ctx.broken = false;
        if (opener) { ctx.sub = line; } else if (/^(exit|end)$/i.test(line)) { ctx.sub = null; }
    } else if (opener) {
        ctx.broken = true;
        ctx.sub = null;
    }
    return res;
}

ptb.configureIos = function (items) {
    return each(items, function (it) { return it.device; }, function (it) {
        var d = device(it.device);
        if (BOOTS[d.getType()]) { d.skipBoot(); }
        var errors = [];
        var ctx = { sub: null, broken: false };
        for (var i = 0; i < it.lines.length; i++) {
            var res = enterWithFallback(d, it.lines[i], i === 0 ? "global" : "", ctx);
            if (res && res.skipped) {
                errors.push({ line: it.lines[i], error: SKIP });
                continue;
            }
            errors = errors.concat(iosErrors(it.lines[i], res));
        }
        d.enterCommand("end", "");
        d.enterCommand("write memory", "enable");
        return { ok: errors.length === 0, error: errors.length ? errors.length + " IOS line(s) failed" : undefined, detail: { errors: errors } };
    });
};

function hostPort(d) {
    var p = d.getPort("FastEthernet0");
    if (p) { return p; }
    var n = d.getPortCount();
    for (var i = 0; i < n; i++) {
        var q = d.getPortAt(i);
        if (q && typeof q.setIpSubnetMask === "function") { return q; }
    }
    throw new Error("no IP-capable port on " + d.getName());
}

ptb.configureHosts = function (items) {
    return each(items, function (it) { return it.device; }, function (it) {
        var d = device(it.device);
        if (it.dhcp) {
            d.setDhcpFlag(true);
            return { ok: true };
        }
        var p = hostPort(d);
        d.setDhcpFlag(false);
        p.setIpSubnetMask(it.ip, it.mask);
        if (it.gateway) { p.setDefaultGateway(it.gateway); }
        if (it.dns) { p.setDnsServerIp(it.dns); }
        return { ok: true };
    });
};

ptb.removeDevice = function (name) {
    if (!ipc.network().getDevice(name)) { return { ok: false, error: "no device named '" + name + "'" }; }
    return workspace().removeDevice(name) === false ? { ok: false, error: "PT refused to remove " + name } : { ok: true };
};

ptb.removeLink = function (name, port) {
    try {
        var p = device(name).getPort(port);
        if (!p) { return { ok: false, error: "no port '" + port + "' on " + name }; }
        p.deleteLink();
        return { ok: true };
    } catch (e) {
        return { ok: false, error: String(e.message || e) };
    }
};

// Devices the user placed. PT adds a Power Distribution Device (type 45) by itself
// when devices are created, so it does not make a canvas "not empty".
var AUTO_TYPES = { 45: 1 };
ptb.labDeviceCount = function () {
    var net = ipc.network(), n = 0;
    for (var i = 0; i < net.getDeviceCount(); i++) {
        if (!AUTO_TYPES[attempt(function () { return net.getDeviceAt(i).getType(); }, -1)]) { n++; }
    }
    return n;
};

// ---- CLI ----

ptb.deviceType = function (name) {
    var d = ipc.network().getDevice(name);
    return d ? d.getType() : null;
};

// IOS devices answer synchronously through device.enterCommand.
ptb.cliIos = function (name, commands, mode) {
    var d = device(name);
    var out = [], errors = [];
    for (var i = 0; i < commands.length; i++) {
        var res = d.enterCommand(commands[i], i === 0 ? (mode || "enable") : "");
        out.push(res && res.second ? res.second : "");
        errors = errors.concat(iosErrors(commands[i], res));
    }
    return { output: out.join(""), errors: errors };
};

// Hosts (PC/Server) answer asynchronously (ping): start, then poll until the prompt returns.
ptb.hostCmdStart = function (name, command) {
    var cl = device(name).getCommandLine();
    var offset = cl.getOutput().length;
    cl.enterCommand(command);
    return { offset: offset };
};

// Some hosts (smartphones) page long output with " --More-- " and print the prompt only after a key:
// answer each new pager mark with a space (enterChar(32, 0), found live in PT 9.0.1).
var pagerAnswered = {};
ptb.hostCmdRead = function (name, offset) {
    var cl = device(name).getCommandLine();
    var text = String(cl.getOutput()).slice(offset);
    var marks = text.split("--More--").length - 1, key = name + "@" + offset;
    if (marks > (pagerAnswered[key] || 0)) {
        pagerAnswered[key] = marks;
        cl.enterChar(32, 0);
        text = String(cl.getOutput()).slice(offset);
    }
    text = text.replace(/ ?--More-- ?\n?/g, "");
    var prompt = String(cl.getPrompt() || "").replace(/\s+$/, "");
    var trimmed = text.replace(/\s+$/, "");
    var firstBreak = trimmed.indexOf("\n");
    var done = prompt.length > 0 && firstBreak >= 0 && trimmed.slice(-prompt.length) === prompt;
    if (done) { text = trimmed.slice(0, trimmed.length - prompt.length); }
    return { text: text, done: done };
};

// ---- programs (MCU-PT / SBC-PT). Projects are folders "<Name> (Python)" / "<Name> (JavaScript)"
// in the "Dev:" file system; the undocumented trailing `true` arguments were found by trial.
var LANG_DIR = { python: "Python", javascript: "JavaScript" };

function devFs(name) {
    var fm = device(name).getProcess("FileManager");
    if (!fm) { throw new Error(name + " has no file system (not an MCU/SBC?)"); }
    return fm.getFileSystem("Dev:");
}

ptb.writePrograms = function (items) {
    return each(items, function (it) { return it.device + " " + it.project; }, function (it) {
        var fs = devFs(it.device);
        var dirName = it.project + " (" + LANG_DIR[it.language] + ")";
        if (!fs.fileExist(dirName)) { fs.addDirectory(dirName, true); }
        var dir = fs.getFile(dirName);
        var names = Object.keys(it.files);
        for (var i = 0; i < names.length; i++) {
            if (dir.fileExist(names[i])) { dir.removeFile(names[i], true); }
            dir.addTextFile(names[i], it.files[names[i]], true);
        }
        if (it.run) { device(it.device).runProject(dirName, true); }
        return { ok: true, detail: { project: dirName, files: names.length, running: !!it.run } };
    });
};

ptb.listPrograms = function (name) {
    var fs = devFs(name), out = [];
    for (var i = 0; i < fs.getFileCount(); i++) {
        var d = fs.getFileAt(i), files = [];
        var n = attempt(function () { return d.getFileCount(); }, 0);
        for (var j = 0; j < n; j++) { files.push(d.getFileAt(j).getName()); }
        out.push({ project: d.getName(), files: files });
    }
    return out;
};

ptb.runProgram = function (name, project) { return device(name).runProject(project, true); };
ptb.programOutput = function (name) { return String(device(name).getProgrammingSerialOutputs()); };

// Wi-Fi access points / Home Gateways (WirelessServer). Security ints: ptbridge.wifi.SECURITY.
// Keys never appear in results.
ptb.configureWireless = function (items) {
    return each(items, function (it) { return it.device; }, function (it) {
        var d = device(it.device);
        var s = attempt(function () { return d.getProcess("WirelessServer"); }, null);
        if (!s) { throw new Error(it.device + " has no wireless access point"); }
        if (it.key) {
            var kp = it.auth === 1 ? s.getWepProcess() : s.getWpaProcess();
            kp.setKey(it.key);
        }
        s.setEncryptType(it.encrypt);
        s.setAuthenType(it.auth);
        s.setSsid(it.ssid);
        if (it.channel) { s.setStandardChannel(it.channel); }
        return { ok: true, detail: { ssid: it.ssid } };
    });
};

// Live associations. Note: PT updates them only when a device is created or a file is opened.
ptb.wirelessStatus = function (names) {
    var aps = [], clients = [];
    for (var i = 0; i < names.length; i++) {
        var d = ipc.network().getDevice(names[i]);
        if (!d) { continue; }
        var s = attempt(function () { return d.getProcess("WirelessServer"); }, null);
        var c = attempt(function () { return d.getProcess("WirelessClient"); }, null);
        if (s) {
            var macs = [];
            var n = attempt(function () { return d.getPortCount(); }, 0);
            for (var j = 0; j < n; j++) {
                var m = attempt(function () { return String(d.getPortAt(j).getMacAddress()); }, "");
                if (m) { macs.push(m); }
            }
            aps.push({ device: names[i], ssid: String(s.getSsid()), macs: macs });
        } else if (c) {
            var ap = attempt(function () { return c.getCurrentApMac(); }, null);
            ap = (ap === undefined || ap === null || String(ap) === "" || String(ap) === "undefined") ? null : String(ap);
            clients.push({ device: names[i], ssid: String(c.getSsid()), ap_mac: ap });
        }
    }
    return { aps: aps, clients: clients };
};

ptb.version = "0.4.1";
return ptb.version;
