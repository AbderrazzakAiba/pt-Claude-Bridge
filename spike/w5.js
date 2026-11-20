var r=[];function T(l,fn){try{var v=fn();r.push(l+" -> "+JSON.stringify(v===undefined?"undef":v));}catch(e){r.push(l+" ERR "+e);}}
var wc=ipc.network().getDevice('IoT12').getProcess("WirelessClient");
var ap=ipc.network().getDevice('Access Point0').getProcess("WirelessServer");
var orig;
T("AP ssid",function(){return ap.getSsid();});
T("thing ssid before",function(){orig=wc.getSsid();return orig;});
T("thing auth/enc",function(){return [wc.getAuthenType(),wc.getEncryptType()];});
T("setSsid ClaudeTest",function(){return wc.setSsid("ClaudeTest");});
T("thing ssid now",function(){return wc.getSsid();});
T("restore",function(){return wc.setSsid(orig);});
T("thing ssid restored",function(){return wc.getSsid();});
return r;
