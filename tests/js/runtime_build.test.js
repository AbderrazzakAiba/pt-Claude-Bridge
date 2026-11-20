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
        network() { return { getDevice(n) { return devices[n] || null; }, getDeviceCount() { return Object.keys(devices).length; } }; },
        appWindow() { return { getActiveWorkspace() { return { getLogicalWorkspace() { return lw; } }; } }; },
    };
    return { ipc, devices, log, makeDevice };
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

if (failures) { process.exit(1); }
console.log("PASS");
