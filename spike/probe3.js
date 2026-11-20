function M(o){var a=[];try{for(var k in o)a.push(k);}catch(e){a.push("ERR "+e);}return a;}
function P(dev,names){var d=ipc.network().getDevice(dev);var o={};for(var i=0;i<names.length;i++){try{var p=d.getProcess(names[i]);if(p)o[names[i]]=M(p).filter(function(k){return !/^(_parser|getClassName|getObjectUuid|getOwnerDevice|registerObjectEvent|unregisterObjectEvent|registerEvent|registerDelegate|unregisterEvent|unregisterDelegate)$/.test(k);});}catch(e){}}return o;}
var r={};
var fs=ipc.network().getDevice('MCU0').getProcess("FileManager").getFileSystem("Dev:");
r.mcuFiles=[];for(var i=0;i<fs.getFileCount();i++){var f=fs.getFileAt(i);var sub=[];try{for(var j=0;j<f.getFileCount();j++)sub.push(f.getFileAt(j).getName());}catch(e){}r.mcuFiles.push(f.getName()+" -> "+sub.join(","));}
var common=["IoeClient","IoeServer","IoEServer","IoeServerProcess","RegistrationServer","WirelessClient","WirelessServer","WirelessCommon","HttpServer","DnsServer","DhcpServer","CellTowerProcess","CellularProcess","CoServer","CentralOfficeServer","DhcpClient","FileManager"];
r.thingSmoke=P('IoT6',common);
r.thingDoor=P('IoT1',common);
r.server=P('Server0',common);
r.ap=P('Access Point0',common);
r.cell=P('Cell Tower0',common);
r.co=P('Central Office Server0',common);
r.thingMethods=M(ipc.network().getDevice('IoT6')).filter(function(k){return /custom|state|program|project|connect|server|ioe|wireless|ssid|setting|property/i.test(k);});
return r;
