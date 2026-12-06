// ptb wireless functions against fake WirelessServer/WirelessClient processes. Exit 0 = pass.
const fs = require("fs"), path = require("path"), vm = require("vm");
const SRC = fs.readFileSync(path.join(__dirname, "..", "..", "src", "ptbridge", "runtime", "ptb.js"), "utf8");
let failures = 0;
function check(name, cond, info) { if (!cond) { failures++; console.error("FAIL: " + name + (info ? " :: " + JSON.stringify(info).slice(0, 300) : "")); } }

function keyProc(log, kind) { return { setKey(k) { log.push(kind + "=" + k); }, getKey() { return ""; } }; }
function server(log) {
    return {
        setSsid(s) { log.push("ssid=" + s); this.ssid = s; }, getSsid() { return this.ssid || "Default"; },
        setAuthenType(n) { log.push("auth=" + n); }, setEncryptType(n) { log.push("enc=" + n); },
        setStandardChannel(n) { log.push("chan=" + n); },
        getWpaProcess() { return keyProc(log, "wpa"); }, getWepProcess() { return keyProc(log, "wep"); },
    };
}
function dev(name, procs, ports) {
    return {
        getName() { return name; }, getProcess(p) { return procs[p] || null; },
        getPortCount() { return ports.length; },
        getPortAt(i) { const p = ports[i]; return { getName() { return p[0]; }, getMacAddress() { return p[1]; } }; },
    };
}
function makePT() {
    const logs = { AP: [], HGW: [] };
    const devs = {
        AP: dev("AP", { WirelessServer: server(logs.AP) }, [["Port 0", "0004.9ADE.9747"], ["Port 1", "0060.47AD.2A8C"]]),
        HGW: dev("HGW", { WirelessServer: server(logs.HGW) }, [["Wireless", "0001.C794.2D06"]]),
        PC: dev("PC", {}, []),
        PHONE: dev("PHONE", { WirelessClient: { getSsid() { return "Home"; }, getCurrentApMac() { return "0060.47AD.2A8C"; } } }, []),
        LAMP: dev("LAMP", { WirelessClient: { getSsid() { return "Guest"; }, getCurrentApMac() { return undefined; } } }, []),
    };
    const ipc = { network() { return { getDevice(n) { return devs[n] || null; } }; } };
    return { ipc, logs };
}
function load(pt) {
    const ctx = { ipc: pt.ipc, JSON }; vm.createContext(ctx);
    return vm.runInContext("(function(){ var ptb = {}; new Function('ptb', " + JSON.stringify(SRC) + ")(ptb); return ptb; })()", ctx);
}

{
    const pt = makePT(); const ptb = load(pt);
    const r = ptb.configureWireless([
        { device: "AP", ssid: "Home", auth: 4, encrypt: 4, key: "labkey123", channel: 6 },
        { device: "HGW", ssid: "Wep", auth: 1, encrypt: 1, key: "0123456789", channel: null },
        { device: "PC", ssid: "X", auth: 0, encrypt: 0, key: null, channel: null },
    ]);
    check("wireless ap wpa2", r[0].ok && pt.logs.AP.join(",") === "wpa=labkey123,enc=4,auth=4,ssid=Home,chan=6", pt.logs.AP);
    check("wireless ap wep uses the WEP process", r[1].ok && pt.logs.HGW[0] === "wep=0123456789", pt.logs.HGW);
    check("device without WirelessServer fails alone", r[2].ok === false && /PC has no wireless access point/.test(r[2].error), r[2]);
    check("wireless results carry no key", !/labkey123|0123456789/.test(JSON.stringify(r)), r);
}
{
    const pt = makePT(); const ptb = load(pt);
    ptb.configureWireless([{ device: "AP", ssid: "Open", auth: 0, encrypt: 0, key: null, channel: null }]);
    check("wireless ap open sets no key", pt.logs.AP.join(",") === "enc=0,auth=0,ssid=Open", pt.logs.AP);
}
{
    const pt = makePT(); const ptb = load(pt);
    const s = ptb.wirelessStatus(["AP", "PHONE", "LAMP", "PC", "NOPE"]);
    check("wirelessStatus reports ap macs", s.aps.length === 1 && s.aps[0].device === "AP" && s.aps[0].macs.indexOf("0060.47AD.2A8C") >= 0, s);
    check("wirelessStatus client ap_mac", s.clients.length === 2 && s.clients[0].ap_mac === "0060.47AD.2A8C" && s.clients[1].ap_mac === null, s);
}
{
    // live PT 9: a smartphone's ipconfig pauses at " --More-- " and prints the prompt only after a key
    let out = "ipconfig\n\nWireless0 ...\n --More-- \nBluetooth ...\n"; const keys = [];
    const cl = { getOutput() { return out; }, getPrompt() { return "C:\\>"; }, enterCommand() {},
        enterChar(c, m) { keys.push(c); out += "\nC:\\>"; } };
    const ipc = { network() { return { getDevice() { return { getCommandLine() { return cl; } }; } }; } };
    const ptb = load({ ipc });
    const r1 = ptb.hostCmdRead("PH", 0);
    check("pager answered and the command ends", r1.done && keys.length === 1 && keys[0] === 32 && !/--More--/.test(r1.text), { r1, keys });
    const r2 = ptb.hostCmdRead("PH", 0);
    check("pager answered once", r2.done && keys.length === 1, { r2, keys });
}

if (failures) { process.exit(1); }
console.log("PASS");
