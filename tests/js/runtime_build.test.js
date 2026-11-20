// Tests the ptb runtime batch functions against a fake PT ipc. Exit 0 = pass.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "..", "src", "ptbridge", "runtime", "ptb.js"), "utf8");
let failures = 0;
function check(name, cond, info) {
    if (!cond) { failures++; console.error("FAIL: " + name + (info ? " :: " + JSON.stringify(info) : "")); }
}

function makePT() {
    const log = [];
    const devices = {};
    const hooks = {};
    let counter = 0;
    const PORTS = { 0: ["GigabitEthernet0/0", "GigabitEthernet0/1"], 1: ["FastEthernet0/1", "GigabitEthernet0/1"], 8: ["FastEthernet0"] };
    function makePort(name) {
        return {
            name, ip: "0.0.0.0", mask: "0.0.0.0", gw: null, dns: null, linked: false,
            getName() { return this.name; },
            getLink() { return this.linked ? {} : null; },
            setIpSubnetMask(ip, m) { this.ip = ip; this.mask = m; },
            setDefaultGateway(g) { this.gw = g; },
            setDnsServerIp(d) { this.dns = d; },
            deleteLink() { this.linked = false; log.push("deleteLink " + this.name); },
        };
    }
    function makeDevice(type, model, name) {
        const ports = (PORTS[type] || []).map(makePort);
        const out = { text: "" };
        const d = {
            name, type, model, dhcp: false, power: true, modules: [], skipped: 0, entered: [],
            getName() { return this.name; }, setName(n) { delete devices[this.name]; this.name = n; devices[n] = this; },
            getType() { return this.type; }, getModel() { return this.model; },
            skipBoot() { this.skipped++; },
            getPower() { return this.power; }, setPower(p) { this.power = p; log.push(this.name + " power " + p); },
            addModule(slot, type, model) { this.modules.push([slot, type, model]); return slot !== "9/9"; },
            getPortCount() { return ports.length; }, getPortAt(i) { return ports[i]; },
            getPort(n) { return ports.find((p) => p.name === n) || null; },
            setDhcpFlag(f) { this.dhcp = f; },
            enterCommand(cmd, mode) {
                this.entered.push([cmd, mode]);
                // real PT 9: errors come back as a status code, output is just "\n"
                if (cmd === "bad") { return { first: 2, second: "\n" }; }
                if (cmd === "interface") { return { first: 3, second: "\n" }; }
                if (cmd === "sh i") { return { first: 1, second: "\n" }; }
                if (cmd === "ipv6 router ospf 1") { return { first: 0, second: "%OSPFv3-4-NORTRID: OSPFv3 process 1 could not pick a router-id,please configure manually\n" }; }
                if (cmd === "shut") { return { first: 0, second: "%LINK-5-CHANGED: Interface Gi0/0, changed state to administratively down\n" }; }
                if (cmd === "show x") { return { first: 0, second: "x output\n" }; }
                return { first: 0, second: "" };
            },
            getCommandLine() {
                return {
                    getOutput() { return out.text; },
                    getPrompt() { return "C:\\>"; },
                    enterCommand(c) { out.text += "C:\\>" + c + "\n"; log.push("host " + c); },
                };
            },
            _out: out,
        };
        devices[name] = d;
        if (hooks.onMake) { hooks.onMake(d); }
        return d;
    }
    const lw = {
        addDevice(type, model, x, y) {
            if (model === "Broken") { return ""; }
            const n = "Dev" + (counter++); makeDevice(type, model, n); log.push("add " + model + " " + x + "," + y); return n;
        },
        createLink(a, ap, b, bp, t) {
            const A = devices[a], B = devices[b];
            if (!A || !B || !A.getPort(ap) || !B.getPort(bp)) { return false; }
            if (A.getPort(ap).linked || B.getPort(bp).linked) { return false; }
            A.getPort(ap).linked = B.getPort(bp).linked = true; log.push("link " + [a, ap, b, bp, t].join(" ")); return true;
        },
        removeDevice(n) { if (!devices[n]) { return false; } delete devices[n]; return true; },
    };
    const ipc = {
        network() { return { getDevice(n) { return devices[n] || null; }, getDeviceCount() { return Object.keys(devices).length; }, getDeviceAt(i) { return devices[Object.keys(devices)[i]]; } }; },
        appWindow() { return { getActiveWorkspace() { return { getLogicalWorkspace() { return lw; } }; } }; },
    };
    return { ipc, devices, log, makeDevice, hooks };
}

function load(pt) {
    const ctx = { ipc: pt.ipc, JSON };
    vm.createContext(ctx);
    const ptb = vm.runInContext("(function(){ var ptb = {}; new Function('ptb', " + JSON.stringify(SRC) + ")(ptb); return ptb; })()", ctx);
    return ptb;
}

// addDevices renames and skips boot
{
    const pt = makePT(); const ptb = load(pt);
    const r = ptb.addDevices([{ name: "R1", model: "2911", type: 0, x: 10, y: 20 }, { name: "PC1", model: "PC-PT", type: 8, x: 0, y: 0 },
        { name: "X", model: "Broken", type: 0, x: 0, y: 0 }]);
    check("addDevices ok R1", r[0].ok && pt.devices.R1 && pt.devices.R1.skipped === 1, r);
    check("addDevices PC no skipBoot", r[1].ok && pt.devices.PC1.skipped === 0, r);
    check("addDevices reports failure", r[2].ok === false && /Broken/.test(r[2].error), r);
    const dup = ptb.addDevices([{ name: "R1", model: "2911", type: 0, x: 0, y: 0 }]);
    check("addDevices refuses existing name", dup[0].ok === false && /exists/.test(dup[0].error), dup);
}

// addModules powers off/on and reports failures
{
    const pt = makePT(); const ptb = load(pt); pt.makeDevice(0, "2911", "R1");
    const r = ptb.addModules([{ device: "R1", slot: "0/0", model: "HWIC-2T", type: 2 }, { device: "R1", slot: "9/9", model: "HWIC-2T", type: 2 },
        { device: "R9", slot: "0/0", model: "HWIC-2T", type: 2 }]);
    check("addModules ok", r[0].ok && pt.devices.R1.modules[0][2] === "HWIC-2T", r);
    check("addModules power cycled", pt.log.indexOf("R1 power false") >= 0 && pt.devices.R1.power === true, pt.log);
    check("addModules bad slot", r[1].ok === false, r);
    check("addModules unknown device", r[2].ok === false && /R9/.test(r[2].error), r);
}

// addLinks reports real ports
{
    const pt = makePT(); const ptb = load(pt); pt.makeDevice(0, "2911", "R1"); pt.makeDevice(1, "2960", "S1");
    const r = ptb.addLinks([
        { a_dev: "R1", a_port: "g0/0", b_dev: "S1", b_port: "GigabitEthernet0/1", type: 8100 },
        { a_dev: "R1", a_port: "GigabitEthernet0/0", b_dev: "S1", b_port: "GigabitEthernet0/1", type: 8100 },
        { a_dev: "R1", a_port: "GigabitEthernet0/0", b_dev: "S1", b_port: "FastEthernet0/1", type: 8100 }]);
    check("addLinks bad port fails", r[0].ok === false, r);
    check("addLinks lists real ports", /GigabitEthernet0\/0/.test(r[0].error) && /R1/.test(r[0].error), r);
    check("addLinks continues", r[1].ok === true, r);
    check("addLinks already linked", r[2].ok === false && /already/.test(r[2].error), r);
}

// configureIos collects % errors, ignores syslog, continues
{
    const pt = makePT(); const ptb = load(pt); pt.makeDevice(0, "2911", "R1"); pt.makeDevice(0, "2911", "R2");
    const r = ptb.configureIos([{ device: "R1", lines: ["hostname R1", "bad", "shut", "interface Gi0/0"] },
        { device: "R2", lines: ["hostname R2"] }, { device: "R9", lines: ["x"] }]);
    check("ios R1 failed", r[0].ok === false && r[0].detail.errors.length === 1, r);
    check("ios error has line", r[0].detail.errors[0].line === "bad" && /Invalid input/.test(r[0].detail.errors[0].error), r);
    const sent = pt.devices.R1.entered.map((e) => e[0]);
    check("ios continues after error", sent.indexOf("interface Gi0/0") > sent.indexOf("bad"), sent);
    check("ios first line in global mode", JSON.stringify(pt.devices.R1.entered[0]) === JSON.stringify(["hostname R1", "global"]), pt.devices.R1.entered);
    check("ios saves config", sent.indexOf("write memory") >= 0, sent);
    check("ios R2 ok", r[1].ok === true, r);
    check("ios unknown device", r[2].ok === false, r);
}

// configureHosts static and dhcp
{
    const pt = makePT(); const ptb = load(pt); pt.makeDevice(8, "PC-PT", "PC1"); pt.makeDevice(8, "PC-PT", "PC2");
    const r = ptb.configureHosts([
        { device: "PC1", dhcp: false, ip: "10.0.0.5", mask: "255.255.255.0", gateway: "10.0.0.1", dns: "8.8.8.8" },
        { device: "PC2", dhcp: true, ip: null, mask: null, gateway: null, dns: null }]);
    const p = pt.devices.PC1.getPort("FastEthernet0");
    check("hosts static", r[0].ok && p.ip === "10.0.0.5" && p.gw === "10.0.0.1" && p.dns === "8.8.8.8" && pt.devices.PC1.dhcp === false, r);
    check("hosts dhcp", r[1].ok && pt.devices.PC2.dhcp === true, r);
}

// cli, host commands, deviceType, remove
{
    const pt = makePT(); const ptb = load(pt); pt.makeDevice(0, "2911", "R1"); const pc = pt.makeDevice(8, "PC-PT", "PC1");
    const c = ptb.cliIos("R1", ["show x", "bad", "interface", "sh i"], "enable");
    check("cliIos output", /x output/.test(c.output) && c.errors.length === 3, c);
    check("cliIos codes", /Invalid/.test(c.errors[0].error) && /Incomplete/.test(c.errors[1].error) && /Ambiguous/.test(c.errors[2].error), c);
    check("deviceType", ptb.deviceType("PC1") === 8 && ptb.deviceType("nope") === null);
    const s = ptb.hostCmdStart("PC1", "ping 1.1.1.1");
    let rd = ptb.hostCmdRead("PC1", s.offset);
    check("hostCmdRead not done", rd.done === false, rd);
    pc._out.text += "Reply from 1.1.1.1\n\nC:\\>";
    rd = ptb.hostCmdRead("PC1", s.offset);
    check("hostCmdRead done at prompt", rd.done === true && /Reply/.test(rd.text) && !/C:\\>\s*$/.test(rd.text), rd);
    check("removeLink", ptb.removeLink("R1", "GigabitEthernet0/0").ok === true && pt.log.indexOf("deleteLink GigabitEthernet0/0") >= 0);
    check("removeDevice", ptb.removeDevice("R1").ok === true && !pt.devices.R1);
    check("removeDevice unknown", ptb.removeDevice("R1").ok === false);
}

// configureIos climbs out of sub-modes like real IOS (PT's enterCommand does not)
{
    const pt = makePT(); const ptb = load(pt); const r1 = pt.makeDevice(0, "2911", "R1");
    let sub = null;  // null = global config
    r1.enterCommand = function (cmd, mode) {
        this.entered.push([cmd, mode]);
        if (mode === "global") { sub = null; }                 // PT: mode "global" = global config first
        if (cmd === "exit") { sub = null; return { first: 0, second: "\n" }; }
        if (/^interface /.test(cmd) || /^ip dhcp pool /.test(cmd)) {
            if (sub) { return { first: 2, second: "\n" }; }      // PT: not valid inside a sub-mode
            sub = cmd; return { first: 0, second: "\n" };
        }
        if (cmd === "nonsense") { return { first: 2, second: "\n" }; }
        return { first: 0, second: "\n" };
    };
    // real PT: the console prompt is stuck on the setup dialog and says nothing about the mode
    r1.getCommandLine = function () { return { getPrompt() { return "Would you like to enter the initial configuration dialog? [yes/no]: "; } }; };
    const r = ptb.configureIos([{ device: "R1", lines: [
        "interface Gi0/0", "no shutdown", "interface Gi0/0.10", "encapsulation dot1Q 10",
        "ip dhcp pool A", "network 10.0.0.0 255.0.0.0", "ip dhcp pool B", "nonsense"] }]);
    const errs = r[0].detail.errors.map((e) => e.line);
    check("ios sub-mode fallback fixes interface/pool lines", errs.length === 1 && errs[0] === "nonsense", r[0].detail);
    const sent = r1.entered.map((e) => e[0]);
    const retried = r1.entered.filter((e) => e[0] === "interface Gi0/0.10");
    check("ios fallback retries in global mode", retried.length === 2 && retried[1][1] === "global", r1.entered);
}

// a real typo inside a sub-mode: report it and go back into that sub-mode
{
    const pt = makePT(); const ptb = load(pt); const r1 = pt.makeDevice(0, "2911", "R1");
    let sub = null;
    r1.enterCommand = function (cmd, mode) {
        this.entered.push([cmd, mode, sub]);
        if (cmd === "exit") { sub = null; return { first: 0, second: "\n" }; }
        if (/^interface /.test(cmd)) { if (sub) { return { first: 2, second: "\n" }; } sub = cmd; return { first: 0, second: "\n" }; }
        if (cmd === "descripton x") { return { first: 2, second: "\n" }; }
        return { first: 0, second: "\n" };
    };
    const r = ptb.configureIos([{ device: "R1", lines: ["interface Gi0/0", "descripton x", "no shutdown"] }]);
    const errs = r[0].detail.errors.map((e) => e.line);
    check("typo reported once", errs.length === 1 && errs[0] === "descripton x", r[0].detail);
    const ns = r1.entered.find((e) => e[0] === "no shutdown");
    check("typo: back in the interface for the next line", ns && ns[2] === "interface Gi0/0", r1.entered);
}

// review fixes: precise sub-mode openers, failed re-entry, failed opener skips its body
function modalRouter(pt) {
    const r1 = pt.makeDevice(0, "2911", "R1");
    r1.sub = null;
    r1.enterCommand = function (cmd, mode) {
        if (mode === "global") { this.sub = null; }
        this.entered.push([cmd, mode, this.sub]);
        if (/^(interface|router) /.test(cmd)) {
            if (this.sub || /Gi9\/9/.test(cmd)) { return { first: 2, second: "\n" }; }
            this.sub = cmd; return { first: 0, second: "\n" };
        }
        if (/^(typo|descripton)/.test(cmd)) { return { first: 2, second: "\n" }; }
        return { first: 0, second: "\n" };
    };
    return r1;
}
{
    const pt = makePT(); const ptb = load(pt); const r1 = modalRouter(pt);
    const r = ptb.configureIos([{ device: "R1", lines: ["router ospf 1", "router-id 1.1.1.1", "typo here", "network 10.0.0.0 0.0.0.3 area 0"] }]);
    const errs = r[0].detail.errors.map((e) => e.line);
    check("router-id is not a sub-mode opener", errs.length === 1 && errs[0] === "typo here", r[0].detail);
    const net = r1.entered.find((e) => e[0] === "network 10.0.0.0 0.0.0.3 area 0");
    check("after typo, back in router ospf", net && net[2] === "router ospf 1", r1.entered);
}
{
    const pt = makePT(); const ptb = load(pt); const r1 = modalRouter(pt);
    const r = ptb.configureIos([{ device: "R1", lines: ["interface Gi0/0", "no shutdown", "interface Gi9/9", "ip address 10.0.0.1 255.0.0.0", "interface Gi0/1", "no shutdown"] }]);
    const errs = r[0].detail.errors;
    check("failed opener reported", errs[0].line === "interface Gi9/9", errs);
    check("body of failed opener skipped", errs.length === 2 && /skipped/.test(errs[1].error) && errs[1].line === "ip address 10.0.0.1 255.0.0.0", errs);
    check("skipped line never sent", !r1.entered.some((e) => e[0] === "ip address 10.0.0.1 255.0.0.0"), r1.entered);
    const last = r1.entered.filter((e) => e[0] === "no shutdown").pop();
    check("next opener resumes normally", last && last[2] === "interface Gi0/1", r1.entered);
}
{
    const pt = makePT(); const ptb = load(pt); const r1 = modalRouter(pt);
    check("crypto key generate is not an opener", ptb._opensSubmode("crypto key generate rsa general-keys modulus 1024") === false);
    check("crypto isakmp policy is an opener", ptb._opensSubmode("crypto isakmp policy 10") === true);
    check("vlan 10 opener, interface range opener", ptb._opensSubmode("vlan 10") && ptb._opensSubmode("interface range Fa0/1 - 5"));
    check("ip dhcp excluded-address not opener", ptb._opensSubmode("ip dhcp excluded-address 10.0.0.1") === false);
}

// IoT devices (MCU-PT): device.addModule refuses, the root module's addModuleAt(model, index) works (live PT 9)
{
    const pt = makePT(); const ptb = load(pt); const mcu = pt.makeDevice(36, "MCU-PT", "MCU");
    mcu.addModule = function () { return false; };
    const added = [];
    mcu.getRootModule = function () { return { addModuleAt(model, idx) { if (typeof model !== "string") { return false; } added.push([model, idx]); return true; } }; };
    const r = ptb.addModules([{ device: "MCU", slot: "0", model: "PT-IOT-NM-1CGE", type: 22 }]);
    check("addModules falls back to root addModuleAt", r[0].ok && added.length === 1 && added[0][0] === "PT-IOT-NM-1CGE" && added[0][1] === 0, { r, added });
}

// MCU-PT / SBC-PT created through ipc have empty I/O slots: fill them like PT's GUI does
{
    const pt = makePT(); const ptb = load(pt);
    const r = ptb.addDevices([{ name: "MCU", model: "MCU-PT", type: 36, x: 0, y: 0 }, { name: "PC9", model: "PC-PT", type: 8, x: 0, y: 0 }]);
    const mcu = pt.devices.MCU;
    const io = mcu.modules.filter((m) => m[2] === "PT-IOT-CUSTOM-IO").map((m) => m[0]);
    check("MCU gets custom I/O in 1/0..1/9", r[0].ok && io.length === 10 && io[0] === "1/0" && io[9] === "1/9", mcu.modules);
    check("PC gets no custom I/O", pt.devices.PC9.modules.length === 0, pt.devices.PC9.modules);
    const pa = mcu.modules.filter((m) => m[2] === "PT-IOT-POWER-ADAPTER");
    check("MCU gets a power adapter in slot 2", pa.length === 1 && pa[0][0] === "2" && pa[0][1] === 27, mcu.modules);
}

// PT adds a Power Distribution Device (type 45) on its own; it does not make a canvas "used"
{
    const pt = makePT(); const ptb = load(pt);
    pt.makeDevice(45, "Power Distribution Device", "Power Distribution Device0");
    check("labDeviceCount ignores PDD", ptb.labDeviceCount() === 0);
    pt.makeDevice(0, "2911", "R1");
    check("labDeviceCount counts real devices", ptb.labDeviceCount() === 1);
}


// Things (type 39) and boards: a module already in the root slot is removed before the new one goes in
// (swap a thing's Wireless NIC for PT-IOT-NM-1CGE; live PT 9: addModuleAt fails on an occupied slot)
{
    const pt = makePT(); const ptb = load(pt); const t = pt.makeDevice(39, "Solar Panel", "SOL");
    t.addModule = function () { return false; };
    const slots = { 0: "PT-IOT-NM-1W" }; const removed = [];
    t.removeModule = function (s) { if (!slots[s]) { return false; } removed.push(s); delete slots[s]; return true; };
    t.getRootModule = function () { return { getModuleAt(i) { return slots[i] ? {} : null; },
        addModuleAt(model, idx) { if (slots[idx]) { return false; } slots[idx] = model; return true; } }; };
    const r = ptb.addModules([{ device: "SOL", slot: "0", model: "PT-IOT-NM-1CGE", type: 22 }]);
    check("addModules replaces an occupied IoT root slot", r[0].ok && removed[0] === "0" && slots[0] === "PT-IOT-NM-1CGE", { r, removed, slots });
    const pt2 = makePT(); const ptb2 = load(pt2); const r2dev = pt2.makeDevice(0, "2911", "R1");
    r2dev.addModule = function () { return false; }; r2dev.removeModule = function () { throw new Error("must not remove on routers"); };
    const r2 = ptb2.addModules([{ device: "R1", slot: "0", model: "HWIC-2T", type: 2 }]);
    check("addModules never removes modules on non-IoT devices", r2[0].ok === false, r2);
}

// Things created through ipc carry I/O sub-modules without connectors: re-create each one (live PT 9)
{
    const pt = makePT(); const ptb = load(pt); const calls = [];
    pt.hooks.onMake = function (d) {
        if (d.type !== 39) { return; }
        const sub = { 6: "x" };
        const io = { getSlotCount() { return 10; }, getModuleAt(i) { return sub[i] ? {} : null; },
            removeModuleAt(i) { calls.push("rm " + i); delete sub[i]; }, addModuleAt(m, i) { calls.push("add " + m + " " + i); sub[i] = m; return true; } };
        d.getRootModule = function () { return { getModuleAt(i) { return i === 1 ? io : null; } }; };
    };
    const r = ptb.addDevices([{ name: "MS", model: "Metal Sensor", type: 39, x: 0, y: 0 }]);
    check("thing I/O modules re-created", r[0].ok && calls.join(",") === "rm 6,add PT-IOT-CUSTOM-IO 6", calls);
}

// device properties (custom variables, e.g. ALLOY on a car for metal sensors)
{
    const pt = makePT(); const ptb = load(pt); const vars = {};
    pt.hooks.onMake = function (d) {
        d.hasCustomVar = function (k) { return k in vars; };
        d.removeCustomVar = function (k) { delete vars[k]; };
        d.addCustomVar = function (k, v) { if (k in vars) { return false; } vars[k] = v; return true; };
    };
    const r = ptb.addDevices([{ name: "CAR", model: "Old Car", type: 39, x: 0, y: 0, properties: { ALLOY: "80" } }]);
    check("addDevices sets properties", r[0].ok && vars.ALLOY === "80", { r, vars });
}

// End hosts (PC 8, Server 9, Laptop 18): the FastEthernet NIC in slot 0 is replaced by a Gigabit one (live PT 9)
{
    const pt = makePT(); const ptb = load(pt); const pc = pt.makeDevice(9, "Server-PT", "SRV");
    const slots = { 0: "PT-HOST-NM-1CFE" };
    pc.addModule = function (s, t, m) { if (slots[s]) { return false; } slots[s] = m; return true; };
    pc.removeModule = function (s) { if (!slots[s]) { return false; } delete slots[s]; return true; };
    pc.getRootModule = function () { return { getModuleAt(i) { return slots[i] ? {} : null; }, addModuleAt() { return false; } }; };
    const r = ptb.addModules([{ device: "SRV", slot: "0", model: "PT-HOST-NM-1CGE", type: 7 }]);
    check("addModules replaces a host NIC", r[0].ok && slots[0] === "PT-HOST-NM-1CGE", { r, slots });
}

// syslog-style messages with lowercase in the facility (live PT 9: %OSPFv3-4-NORTRID before router-id) are not errors
{
    const pt = makePT(); const ptb = load(pt); pt.makeDevice(0, "2911", "R1");
    const r = ptb.configureIos([{ device: "R1", lines: ["ipv6 router ospf 1", "router-id 1.1.1.1"] }]);
    check("OSPFv3 NORTRID warning is not an error", r[0].ok, r);
}

// a thing's own script attached its interrupts to the old I/O modules: restart running projects after the refit
{
    const pt = makePT(); const ptb = load(pt); const calls = [];
    pt.hooks.onMake = function (d) {
        if (d.type !== 39) { return; }
        const io = { getSlotCount() { return 10; }, getModuleAt(i) { return i === 6 ? {} : null; },
            removeModuleAt() {}, addModuleAt() { return true; } };
        d.getRootModule = function () { return { getModuleAt(i) { return i === 1 ? io : null; } }; };
        const files = ["RGB LED (JavaScript)", "RGB LED (Python)"];
        d.getProcess = function () { return { getFileSystem() { return {
            getFileCount() { return files.length; }, getFileAt(i) { return { getName() { return files[i]; } }; } }; } }; };
        d.isProjectRunning = function (n) { return n === "RGB LED (JavaScript)"; };
        d.stopProject = function (n) { calls.push("stop " + n); };
        d.runProject = function (n) { calls.push("run " + n); return true; };
    };
    ptb.addDevices([{ name: "LED1", model: "RGB LED", type: 39, x: 0, y: 0 }]);
    check("thing script restarted after I/O refit", calls.join(",") === "stop RGB LED (JavaScript),run RGB LED (JavaScript)", calls);
}

// a replacement PT refuses must not leave the host without its NIC: the old module is put back
{
    const pt = makePT(); const ptb = load(pt); const srv = pt.makeDevice(9, "Server-PT", "SRV");
    const slots = { 0: "PT-HOST-NM-1CFE" }; const removed = [];
    srv.addModule = function (s, t, m) { if (slots[s] || m === "PT-NOT-FOR-THIS-SLOT") { return false; } slots[s] = m; return true; };
    srv.removeModule = function (s) { if (!slots[s]) { return false; } removed.push(s); delete slots[s]; return true; };
    srv.getRootModule = function () { return { getModuleAt(i) { return slots[i] ? { getDescriptor() { return { getModel() { return slots[i]; }, getType() { return 7; } }; } } : null; },
        addModuleAt() { return false; } }; };
    const r = ptb.addModules([{ device: "SRV", slot: "0", model: "PT-NOT-FOR-THIS-SLOT", type: 7 }]);
    check("failed replacement restores the old NIC", r[0].ok === false && slots[0] === "PT-HOST-NM-1CFE" && /restored/.test(r[0].error), { r, slots });
    removed.length = 0; slots[0] = "PT-HOST-NM-1CFE";
    const same = ptb.addModules([{ device: "SRV", slot: "0", model: "PT-HOST-NM-1CFE", type: 7 }]);
    check("module already in place is left alone", same[0].ok && removed.length === 0, { same, removed });
}

// refit errors never leave a new thing powered off
{
    const pt = makePT(); const ptb = load(pt); let dev = null;
    pt.hooks.onMake = function (d) {
        if (d.type !== 39) { return; }
        dev = d;
        const io = { getSlotCount() { return 10; }, getModuleAt(i) { return i === 6 ? {} : null; },
            removeModuleAt() { throw new Error("PT refused"); }, addModuleAt() { return true; } };
        d.getRootModule = function () { return { getModuleAt(i) { return i === 1 ? io : null; } }; };
    };
    const r = ptb.addDevices([{ name: "MS", model: "Metal Sensor", type: 39, x: 0, y: 0 }]);
    check("thing powered on after a refit error", r[0].ok && dev.power === true, { r, power: dev && dev.power });
}

if (failures) { process.exit(1); }
console.log("PASS");
