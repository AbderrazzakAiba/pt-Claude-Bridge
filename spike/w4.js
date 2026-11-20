var d=ipc.network().getDevice('MCU0');var dn="Claude Test (Python)";
var r=[];function T(l,fn){try{var v=fn();r.push(l+" -> "+JSON.stringify(v===undefined?"undef":v));}catch(e){r.push(l+" ERR "+e);}}
var x=d.serializeToXml();var i=x.indexOf("Claude Test (Python)");r.push("xml: "+x.substr(i,700));
var v=[[dn],["Dev:/"+dn],[dn,true]];var ok=false;
for(var k=0;k<v.length&&!ok;k++){(function(a){T("runProject"+JSON.stringify(a),function(){var res=d.runProject.apply(d,a);ok=true;return res;});})(v[k]);}
T("running?",function(){return d.isProjectRunning(dn);});
return r;
