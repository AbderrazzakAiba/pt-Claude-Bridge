var d=ipc.network().getDevice('MCU0');var fs=d.getProcess("FileManager").getFileSystem("Dev:");
var r=[];function T(l,fn){try{var v=fn();r.push(l+" -> "+JSON.stringify(v===undefined?"undef":v));}catch(e){r.push(l+" ERR "+e);}}
var dn="Claude Test (Python)";var dir=fs.getFile(dn);
var code='from time import *\n\ndef main():\n    for i in range(5):\n        print("hello from Claude " + str(i))\n        delay(1000)\n\nif __name__ == "__main__":\n    main()\n';
var v=[["main.py",code],["main.py",code,true],["main.py",code,6]];
for(var i=0;i<v.length;i++){(function(a){T("dir.addTextFile"+i,function(){return [dir.addTextFile.apply(dir,a),dir.fileExist("main.py")];});})(v[i]);if(dir.fileExist("main.py"))break;}
if(!dir.fileExist("main.py")){var v2=[[dn+"/main.py",code],["Dev:/"+dn+"/main.py",code],[dn+"/main.py",code,true]];for(var j=0;j<v2.length;j++){(function(a){T("fs.addTextFile"+j,function(){return [fs.addTextFile.apply(fs,a),dir.fileExist("main.py")];});})(v2[j]);if(dir.fileExist("main.py"))break;}}
T("content",function(){return dir.getFile("main.py").getContent();});
return r;
