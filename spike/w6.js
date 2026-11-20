var d=ipc.network().getDevice('MCU0');var fs=d.getProcess("FileManager").getFileSystem("Dev:");var r=[];
function T(l,fn){try{var v=fn();r.push(l+" -> "+JSON.stringify(v===undefined?"undef":v));}catch(e){r.push(l+" ERR "+e);}}
T("stop test",function(){return d.stopProject("Claude Test (Python)",true);});
T("remove test dir",function(){return fs.removeFile("Claude Test (Python)");});
T("exists",function(){return fs.fileExist("Claude Test (Python)");});
T("restart original",function(){return d.runProject("Fire_ControlNew  (Python)",true);});
return r;
