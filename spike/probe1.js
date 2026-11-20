function M(o){var a=[];try{for(var k in o)a.push(k);}catch(e){a.push("ERR "+e);}return a;}
var d=ipc.network().getDevice('MCU0');
var r={ipc:M(ipc)};
var names=["FileManager","FileSystem","ProgrammingProcess","Programming","IoeClientProcess","IoEClient","IoeClient","ScriptProcess","HostProcess","TcpProcess","DhcpClient","WirelessClient"];
r.procs={};
for(var i=0;i<names.length;i++){try{var p=d.getProcess(names[i]);r.procs[names[i]]=p?M(p).slice(0,80):null;}catch(e){r.procs[names[i]]="ERR "+e;}}
return r;
