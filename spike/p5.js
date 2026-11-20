function M(o){var a=[];try{for(var k in o)a.push(k);}catch(e){a.push("ERR "+e);}return a.filter(function(k){return !/^(_parser|getObjectUuid|registerObjectEvent|unregisterObjectEvent|registerEvent|registerDelegate|unregisterEvent|unregisterDelegate)$/.test(k);});}
var d=ipc.network().getDevice('Router2');var cl=d.getCommandLine();var r={cl:M(cl)};
try{r.prompt=cl.getPrompt();}catch(e){r.promptErr=String(e);}
try{r.mode=cl.getMode();}catch(e){}
var pc=ipc.network().getDevice('PC0');try{r.pcCl=M(pc.getCommandLine());}catch(e){r.pcClErr=String(e);}
r.pcMethods=M(pc).filter(function(k){return /command|ping|desktop|app/i.test(k);});
r.lw=M(ipc.appWindow().getActiveWorkspace().getLogicalWorkspace()).filter(function(k){return /add|remove|delete|create|link|note|cluster|clear/i.test(k);});
r.sim=M(ipc.simulation()).slice(0,60);
return r;
