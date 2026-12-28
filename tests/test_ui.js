const fs=require("fs"),vm=require("vm"),assert=require("assert");
class Node {
 constructor(tag){this.tagName=tag;this.children=[];this.value="";this.textContent="";this.dataset={};this.hidden=false;this.checked=false;this.disabled=false;this.classList={toggle(){}}}
 append(...c){this.children.push(...c)} replaceChildren(...c){this.children=c;if(this.tagName==="select")this.value=c[0]?.value||""} querySelectorAll(){return this.children.filter(c=>c.checked)} click(){if(this.tagName==="a")downloads.push(this.download);else this.onclick?.()} remove(){}
}
const html=fs.readFileSync("openwiim_lab/static/index.html","utf8");
const ids={};for(const m of html.matchAll(/<([a-z]+)[^>]*\bid="([^"]+)"/g))ids[m[2]]=new Node(m[1]);
const device={ip:"192.168.10.10",name:"Ultra",model:"Ultra",scheme:"https"};
let active=false,controlEnabled=true,activationCalls=0,downloads=[],blobs=[],calls=0,timers=[],listeners={},deferRead=false,releaseRead=null,lastActivation=null,lastCreate=null,lastDelete=null,confirmation="";
ids.groupInterval.value="2000";ids.groupSaved.checked=true;
const document={getElementById:id=>ids[id],createElement:t=>new Node(t),createTextNode:t=>t,body:new Node("body"),querySelectorAll:s=>s===".device-select"?[ids.groupDevice,ids.scanDevice,ids.consoleDevice,ids.upnpDevice,ids.researchDevice,ids.heightDevice]:[],addEventListener:(name,fn)=>listeners[name]=fn};
function payload(){return {device,topology:{mode:active?"home_theater":"ungrouped",group_type:active?3:-1,surround:active?1:0,member_count:active?2:0,warnings:[],members:active?[{role:"Center",name:"Center",ip:"192.168.10.11",channel:3,group_channel:3},{role:"Surround pair",name:"Surround",ip:"192.168.10.12",channel:0,group_channel:10}]:[]},saved:{outcome:"json",profiles:[{group_id:"profile",group_name:"Theater",group_type:3,slavelist:[{name:"Center",channel:3},{name:"Surround",channel:10}]},{group_id:"height-profile",group_name:"OpenWiiM 5.1.2 - Experimental",group_type:3,slavelist:[{name:"Center",channel:3},{name:"Surround",channel:10},{name:"Height",channel:13}]}],current_group_id:active?"profile":""},signature:{mode:active?"home_theater":"ungrouped"},raw:{},captured:new Date().toISOString()}}
const ctx={document,window:{addEventListener(){}},console,Date,JSON,Set,Map,Math,confirm:message=>(confirmation=message,true),Blob:class{constructor(parts){blobs.push(parts.join(""))}},URL:{createObjectURL:()=>"blob:test",revokeObjectURL(){}},setTimeout:(fn)=>{timers.push(fn);return timers.length-1},clearTimeout:id=>{timers[id]=null},fetch:async (path,options)=>({ok:true,json:async()=>path.endsWith("/research/capabilities")?{project:"WiiM_Ultra",model_gate_note:"Not listed",profiles:[{group_id:"profile",group_type:3,group_name:"Theater"}],probes:[{purpose:"Probe",command:"getStatusEx",outcome:"json"}]}:path.endsWith("/research/height-preview")?{proposed_profile:{slavelist:[{channel:13}]},height_candidate:{name:"Spare"},revision:"a".repeat(64),writes_sent:0}:path.endsWith("/research/height-create")?(lastCreate=JSON.parse(options.body),{verified:true,activation_sent:false,writes_sent:1}):path.endsWith("/research/height-delete-preview")?{profile:{group_name:"OpenWiiM 5.1.2 - Experimental"},remaining_count:1,revision:"b".repeat(64)}:path.endsWith("/research/height-delete")?(lastDelete=JSON.parse(options.body),{verified:true,topology_unchanged:true,after:payload()}):path.endsWith("/groups/activate")?(activationCalls++,lastActivation=JSON.parse(options.body),assert.equal(lastActivation.confirm,true),active=true,{verified:true,after:payload()}):path.endsWith("/info")?{version:"0.4.2",catalog:[],experimental:false,group_control:controlEnabled,height_control:true,profile_write:true}:path.endsWith("/devices")?[device]:path.endsWith("/groups")?(calls++,deferRead?(deferRead=false,await new Promise(r=>releaseRead=r)):payload()):[]})};
vm.createContext(ctx);vm.runInContext(fs.readFileSync("openwiim_lab/static/app.js","utf8"),ctx);
const flush=()=>new Promise(r=>setImmediate(r));
(async()=>{await flush();assert.equal(ids.groupDevice.value,device.ip);ids.groupRefresh.click();await flush();assert.equal(calls,1);ids.groupToggle.click();await flush();active=true;const next=timers.findLast(t=>t);next();await flush();assert.equal(calls,3);ids.groupToggle.click();ids.groupMarker.value="Changed role";ids.groupMark.click();ids.downloadMonitor.click();await flush();let log=JSON.parse(blobs.at(-1));assert(log.events.some(e=>e.kind==="Change"));assert(log.events.some(e=>e.kind==="Marker"));ids.downloadGroup.click();await flush();assert.equal(JSON.parse(blobs.at(-1)).topology.mode,"home_theater");assert(downloads.every(n=>n.endsWith(".json")));ids.groupToggle.click();await flush();document.hidden=true;listeners.visibilitychange();assert.equal(ids.groupToggle.textContent,"Start live monitor");active=false;ids.groupRefresh.click();await flush();const activate=ids.groupProfiles.children[0].children[1].children.find(b=>b.textContent==="Activate");assert(activate);activate.click();await flush();assert.equal(activationCalls,1);assert(ids.activationOutput.textContent.includes("verified"));ids.downloadActivation.click();await flush();assert.equal(JSON.parse(blobs.at(-1)).verified,true);ids.researchDevice.value=device.ip;ids.researchScan.click();await flush();assert(ids.researchSummary.textContent.includes("unknown"));assert.equal(ids.researchProfile.value,"profile");ids.heightDevice.value="192.168.10.13";ids.heightPreview.click();await flush();assert(ids.heightSummary.textContent.includes("zero writes"));ids.downloadHeight.click();await flush();assert.equal(JSON.parse(blobs.at(-1)).writes_sent,0);assert.equal(ids.heightCreatePanel.hidden,false);assert(ids.heightProfileName.value.includes("Spare"));
ids.heightCreate.click();await flush();assert.equal(lastCreate.name,"OpenWiiM 5.1.2 - Spare");assert.equal(lastCreate.revision,"a".repeat(64));assert.equal(lastCreate.confirm,true);assert(ids.heightCreateSummary.textContent.includes("verified"));
ids.downloadHeightCreate.click();await flush();assert.equal(JSON.parse(blobs.at(-1)).activation_sent,false);
vm.runInContext("heightControl=false;renderGroup(groupMonitor.last)",ctx);
assert(!ids.groupProfiles.children[1].children[1].children.some(b=>b.textContent==="Activate"));
vm.runInContext("heightControl=true;renderGroup(groupMonitor.last)",ctx);
const heightButton=ids.groupProfiles.children[1].children[1].children.find(b=>b.textContent==="Activate");
assert(heightButton);
const deleteButton=ids.groupProfiles.children[1].children[1].children.find(b=>b.textContent==="Delete test profile");
assert(deleteButton);deleteButton.click();await flush();
assert.equal(lastDelete.group_id,"height-profile");assert.equal(lastDelete.revision,"b".repeat(64));assert.equal(lastDelete.confirm,true);
assert(confirmation.includes("full backup"));
deferRead=true;ids.groupToggle.click();await flush();
assert(releaseRead);
heightButton.click();await flush();
assert.equal(activationCalls,1);assert(ids.groupStatus.textContent.includes("Waiting"));
heightButton.click();await flush();assert.equal(activationCalls,1);
releaseRead(payload());await flush();
assert.equal(activationCalls,2);assert.equal(lastActivation.group_id,"height-profile");
assert(confirmation.includes("independent height audio not verified"));
assert.equal(ids.groupToggle.textContent,"Start live monitor");
assert(ids.groupStatus.textContent.includes("verified"));
console.log("JS mock-DOM monitor, activation, deferred read, height opt-in and preview passed");})().catch(e=>{console.error(e);process.exit(1)});
