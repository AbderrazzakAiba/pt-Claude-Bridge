function M(o){var a=[];try{for(var k in o)a.push(k);}catch(e){a.push("ERR "+e);}return a;}
var r={};var s=ipc.network().getDevice('Server0');
["IoeServer","IoeServerProcess"].forEach(function(n){try{var p=s.getProcess(n);r[n]={cls:p.getClassName(),m:M(p)};}catch(e){r[n]="ERR "+e;}});
var x=s.serializeToXml();var i=x.search(/IOE|REGISTRATION|CONDITION/i);r.serverXml=x.substr(Math.max(0,i-100),1500);
var t=ipc.network().getDevice('IoT6').serializeToXml();var j=t.search(/IOE|SERVER_ADDRESS|REMOTE/i);r.thingXml=t.substr(Math.max(0,j-100),1200);
return r;
