var fs=ipc.network().getDevice('MCU0').getProcess("FileManager").getFileSystem("Dev:");
var r=[];function T(l,fn){try{var v=fn();r.push(l+" -> "+JSON.stringify(v===undefined?"undef":v));}catch(e){r.push(l+" ERR "+e);}}
var dn="Claude Test (Python)";
T("abs of Blink",function(){return fs.getFileAt(0).getAbsPath();});
T("getFile Blink",function(){return fs.getFile("Blink (JavaScript)").getClassName();});
T("abs main.js",function(){return fs.getFile("Blink (JavaScript)").getFileAt(0).getAbsPath();});
var variants=[[ "", dn],["/",dn],["Dev:",dn],["Dev:/",dn],[dn,6],[dn,true],["/"+dn],["Dev:/"+dn]];
for(var i=0;i<variants.length;i++){(function(a){T("addDirectory"+JSON.stringify(a),function(){var v=fs.addDirectory.apply(fs,a);return [v,fs.fileExist(dn)];});})(variants[i]); if(fs.fileExist(dn))break;}
return r;
