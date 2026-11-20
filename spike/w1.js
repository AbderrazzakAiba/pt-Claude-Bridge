var d=ipc.network().getDevice('MCU0');var fs=d.getProcess("FileManager").getFileSystem("Dev:");
var r={steps:[]};
var dir="Claude Test (Python)";
function T(label,fn){try{var v=fn();r.steps.push(label+" -> "+(v===undefined?"undefined":JSON.stringify(v)));}catch(e){r.steps.push(label+" ERR "+e);}}
T("exists before",function(){return fs.fileExist(dir);});
T("addDirectory(name)",function(){return fs.addDirectory(dir);});
T("exists after",function(){return fs.fileExist(dir);});
var code='from time import *\n\ndef main():\n    for i in range(5):\n        print("hello from Claude " + str(i))\n        delay(1000)\n\nif __name__ == "__main__":\n    main()\n';
T("getFile(dir)",function(){var f=fs.getFile(dir);return f?f.getClassName():null;});
T("dir.addTextFile(main.py, code)",function(){return fs.getFile(dir).addTextFile("main.py",code);});
T("fs.addTextFile(dir/main.py, code)",function(){return fs.getFile(dir).fileExist("main.py")?"skip":fs.addTextFile(dir+"/main.py",code);});
T("read back",function(){return fs.getFile(dir).getFile("main.py").getContent();});
return r;
