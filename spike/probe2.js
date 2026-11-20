function M(o){var a=[];try{for(var k in o)a.push(k);}catch(e){a.push("ERR "+e);}return a;}
var d=ipc.network().getDevice('MCU0');var fm=d.getProcess("FileManager");
var r={};
var tries=[["getFileSystem",["Dev:"]],["getFileSystem",[0]],["getDirectory",["Dev:"]],["getDirectory",["/"]],["getDirectory",[""]],["getFile",["Dev:/Blink (JavaScript)/main.js"]],["getFile",["/Blink (JavaScript)/main.js"]],["getFile",["Blink (JavaScript)/main.js"]]];
for(var i=0;i<tries.length;i++){var t=tries[i];var key=t[0]+"("+JSON.stringify(t[1])+")";try{var o=fm[t[0]].apply(fm,t[1]);r[key]=o?{cls:(o.getClassName?o.getClassName():"?"),m:M(o)}:null;}catch(e){r[key]="ERR "+e;}}
return r;
