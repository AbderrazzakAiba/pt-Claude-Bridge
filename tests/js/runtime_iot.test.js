// ptb program functions against a fake MCU file system. Exit 0 = pass.
const fs = require("fs"), path = require("path"), vm = require("vm");
const SRC = fs.readFileSync(path.join(__dirname, "..", "..", "src", "ptbridge", "runtime", "ptb.js"), "utf8");
let failures = 0;
function check(name, cond, info) { if (!cond) { failures++; console.error("FAIL: " + name + (info ? " :: " + JSON.stringify(info).slice(0, 300) : "")); } }

function makeFS() {
    function dir(name) {
        return {
            name, files: {}, isDir: true,
            getName() { return this.name; },
            fileExist(n) { return n in this.files; },
            getFile(n) { if (!(n in this.files)) { throw new Error("File not exist: " + n); } return this.files[n]; },
            getFileCount() { return Object.keys(this.files).length; },
            getFileAt(i) { return this.files[Object.keys(this.files)[i]]; },
            addDirectory(n, flag) { if (flag !== true) { throw new Error("Invalid arguments"); } this.files[n] = dir(n); return true; },
            addTextFile(n, text, flag) { if (flag !== true) { throw new Error("Invalid arguments"); } this.files[n] = { name: n, text, getName() { return this.name; } }; return true; },
            removeFile(n, flag) { if (flag !== true) { throw new Error("Invalid arguments"); } delete this.files[n]; return true; },
        };
    }
    return dir("Dev:");
}

function makePT() {
    const devfs = makeFS(); const ran = [];
    const mcu = {
        getName() { return "MCU"; }, getType() { return 36; },
        getProcess(p) { if (p === "FileManager") { return { getFileSystem(n) { return n === "Dev:" ? devfs : null; } }; } return null; },
        runProject(name, flag) { if (flag !== true) { throw new Error("Invalid arguments"); } ran.push(name); return true; },
        stopProject(name, flag) { ran.push("stop " + name); return true; },
        getProgrammingSerialOutputs() { return "hello from MCU\n"; },
    };
    const ipc = { network() { return { getDevice(n) { return n === "MCU" ? mcu : null; } }; } };
    return { ipc, devfs, ran };
}

function load(pt) {
    const ctx = { ipc: pt.ipc, JSON }; vm.createContext(ctx);
    return vm.runInContext("(function(){ var ptb = {}; new Function('ptb', " + JSON.stringify(SRC) + ")(ptb); return ptb; })()", ctx);
}

{
    const pt = makePT(); const ptb = load(pt);
    const big = "# تعليق عربي\n" + "x = 1\n".repeat(20000);
    const r = ptb.writePrograms([{ device: "MCU", project: "Parking", language: "python", files: { "main.py": big, "util.py": "y=2" }, run: true },
        { device: "NOPE", project: "P", language: "python", files: { "main.py": "" }, run: false }]);
    const dir = pt.devfs.files["Parking (Python)"];
    check("programs create run", r[0].ok && dir && pt.ran[0] === "Parking (Python)", r);
    check("program text round-trip", dir.files["main.py"].text === big);
    check("unknown device fails alone", r[1].ok === false && /NOPE/.test(r[1].error), r);
    ptb.writePrograms([{ device: "MCU", project: "Parking", language: "python", files: { "main.py": "new" }, run: false }]);
    check("programs overwrite", Object.keys(dir.files).length === 2 && dir.files["main.py"].text === "new" && pt.ran.length === 1, dir.files);
    const js = ptb.writePrograms([{ device: "MCU", project: "Lamp", language: "javascript", files: { "main.js": "x" }, run: false }]);
    check("javascript folder name", js[0].ok && pt.devfs.files["Lamp (JavaScript)"], Object.keys(pt.devfs.files));
    const list = ptb.listPrograms("MCU");
    check("listPrograms", list.length === 2 && list.some((p) => p.project === "Parking (Python)" && p.files.indexOf("util.py") >= 0), list);
    check("programOutput", ptb.programOutput("MCU") === "hello from MCU\n");
}

if (failures) { process.exit(1); }
console.log("PASS");
