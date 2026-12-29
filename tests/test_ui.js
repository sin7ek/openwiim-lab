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
// Player control: confirm explicit read, slider release writes exactly once and uses returned state.
let volumeWrites=[],vol=16;
ctx.fetch=async(path,opts)=>({ok:true,json:async()=>{
 if(path.endsWith("/player/state"))return {volume:vol,mute:0};
 if(path.endsWith("/player/control")){let req=JSON.parse(opts.body);volumeWrites.push(req);vol=req.volume;return {verified:true,state:{volume:vol,mute:0}}}
 throw Error("Unexpected player route "+path);
}});
const widget=new Node("div");ctx.widget=widget;
vm.runInContext('volumeControl(widget,devices[0].ip)',ctx);
const box=widget.children[0],slider=box.children[0].children[1],read=box.children[1].children[0];
assert(slider.disabled);read.click();await flush();
assert.equal(slider.value,"16");assert(!slider.disabled);
slider.value="72";slider.oninput();assert.equal(volumeWrites.length,0);
slider.onchange();await flush();
assert.equal(volumeWrites.length,1);assert.equal(volumeWrites[0].volume,72);assert.equal(slider.value,"72");assert(!slider.disabled);
// Diagnostics: mock local API responses and assert summary-only rendering and exports.
let source={size:1234,name:"test.log"}, wireFile={size:2048,name:"test.pcap"}, reportFile={size:1024,name:"test.json"};
let sent=[];
ctx.fetch=async (path,options)=>{
 sent.push({path,body:options?.body});
 if(path.endsWith("/diagnostics/info"))return {ok:true,json:async()=>({local_mask_available:true})};
 if(path.endsWith("/syslog/fetch"))return {ok:true,blob:async()=>source};
 if(path.endsWith("/syslog/analyze"))return {ok:true,json:async()=>({format:"local-reference",session_count:1,sessions:[{start:"12-29 01:02:03.001",packet_rate:44100,renderer_rates:[441000],dmix_rates:[192000],underruns:54,cache_empty:8,cache_resumed:7,renderer_10x:true,closed:true}],limitations:"Receiver diagnostics only"})};
 if(path.endsWith("/diagnostics/wire"))return {ok:true,json:async()=>({capture_packets:500,sessions:[{status:"analyzed",session:"media_1",media_codec:"pcm",sample_rate:44100,media_records:20,encoded_duration_s:0.4,tcp:{gap_bytes:0},media_sample_step_mismatches:0,standalone_timing_metadata:{last_residual_ms:0.012}}],limitations:"Candidate fields"})};
 if(path.endsWith("/diagnostics/master-report"))return {ok:true,json:async()=>({codec:"pcm",sample_rate:44100,sender_pass:true,queue_frames:8192,completion_residual_ms:2,virtual_unserved_ms:0,sender_local_stamp_glitches:0,receiver_audio_verified:false,receiver_sync_verified:false,limitations:"Sender only"})};
 throw Error("Unexpected diagnostic route "+path);
};
await vm.runInContext("diagInfo()",ctx);assert(ids.diagMask.textContent.includes("configured"));
ids.diagDevice.value=device.ip;ids.diagFetch.click();await flush();
assert.equal(sent[1].path,"/api/diagnostics/syslog/fetch");
assert.equal(JSON.parse(sent[1].body).ip,device.ip);
assert.equal(sent[2].body,source);
assert.equal(ids.diagLogRows.children[0].children[6].textContent,"10× renderer rate");
ids.diagLogExport.click();await flush();assert.equal(JSON.parse(blobs.at(-1)).session_count,1);
ids.diagWireFile.files=[wireFile];ids.diagWireRead.click();await flush();
assert.equal(ids.diagWireRows.children[0].children[6].textContent,0.012);
ids.diagReportFiles.files=[reportFile];ids.diagReportsRead.click();await flush();
assert.equal(ids.diagReportRows.children[0].children[2].textContent,"PASS");
ids.diagReportsExport.click();await flush();assert.equal(JSON.parse(blobs.at(-1))[0].queue_frames,8192);
// Audio test form: verify the exact structured settings, explicit consent and evidence link.
let audioRequest=null;
const savedRun={id:"a".repeat(32),status:"completed",stage:"Finished",created:new Date().toISOString(),
 receiver:{name:"Center",ip:device.ip},analysis:{sender:{sender_pass:true,completion_residual_ms:2,virtual_unserved_ms:0},receiver:{last_timestamp:"12-29 01:02:05.000"}},warnings:[],files:["sender.json","evidence.zip"]};
ctx.fetch=async(path,options)=>({ok:true,json:async()=>{
 if(path.endsWith("/audio-tests/info"))return {enabled:true,master_available:true,rootfs_available:true,capture_tool_available:true,decoder_mask_available:true,modern_join_available:true,pcm_header_available:true,pcm_header_extended_available:true,full_volume_available:true,active:null};
 if(path.endsWith("/audio-tests/runs"))return [savedRun];
 if(path.endsWith("/audio-tests/start")){audioRequest=JSON.parse(options.body);return savedRun}
 if(path.endsWith("/audio-tests/runs/"+savedRun.id))return savedRun;
 throw Error("Unexpected audio test route "+path);
}});
await vm.runInContext("audioLoad()",ctx);
for(const [id,value] of Object.entries({audioDevice:device.ip,audioJoinMode:"modern",audioCodec:"pcm",audioRate:"44100",audioBitrate:"320",audioSeconds:"30",audioPair:"front",audioRenderer:"precise",audioPacing:"absolute",audioSink:"discard",audioQueue:"8192",audioLevel:"-26"}))ids[id].value=value;
ids.audioCapture.checked=true;ids.audioProbe.checked=true;ids.audioLog.checked=true;ids.audioFresh.checked=true;
ids.audioForm.onsubmit({preventDefault(){}});await flush();
assert(audioRequest?.confirm);assert.equal(audioRequest.max_volume,100);assert.equal(audioRequest.codec,"pcm");assert.equal(audioRequest.join_mode,"modern");assert.equal(audioRequest.queue_frames,8192);
assert.equal(audioRequest.sample_rate,44100);assert.equal(audioRequest.seconds,30);assert(audioRequest.capture&&audioRequest.receiver_log&&audioRequest.refresh_log);
assert(confirmation.includes("diagnostic tone"));assert(ids.audioRunStatus.textContent.includes("COMPLETED"));
ids.audioBundle.click();await flush();assert(downloads.at(-1).endsWith(".zip"));
ids.audioHeader.value="divide10";ids.audioHeader.onchange();ids.audioForm.onsubmit({preventDefault(){}});await flush();
assert.equal(audioRequest.pcm_header,"divide10");assert.equal(audioRequest.sample_rate,44100);assert(audioRequest.capture);assert(confirmation.includes("4410"));
ids.audioRate.value="48000";ids.audioSeconds.value="120";
ids.audioHeader.onchange();ids.audioForm.onsubmit({preventDefault(){}});await flush();
assert.equal(audioRequest.sample_rate,48000);assert.equal(audioRequest.seconds,120);
assert.equal(audioRequest.pcm_header,"divide10");assert(confirmation.includes("4800"));
ids.audioHeader.value="native";
ids.audioRenderer.value="legacy";ids.audioRenderer.onchange();assert.equal(ids.audioQueue.value,"2048");assert.equal(ids.audioProbe.checked,false);
// V4 input and channel DSP form sends structured options, not shell commands.
let multiRequest=null;
ctx.fetch=async(path,options)=>({ok:true,json:async()=>{
 if(path.endsWith("/audio-tests/info"))return {enabled:true,master_available:true,multi_available:true,v4_available:true,v5_available:true,v6_available:true,v7_available:true,latency_sweep_available:true,rotation_available:true,pulse_monitor_available:true,alsa_capture_available:true,pipewire_capture_available:true,matrix_available:true,input_directory:"/local/audio-inputs",rootfs_available:true,capture_tool_available:true};
 if(path.endsWith("/audio-tests/runs"))return [savedRun];
 if(path.endsWith("/audio-tests/start-multi")){multiRequest=JSON.parse(options.body);return savedRun;}
 if(path.endsWith("/audio-tests/runs/"+savedRun.id))return savedRun;
 throw Error("Unexpected V4 route "+path);
}});
await vm.runInContext("audioLoad()",ctx);
for(const [id,value] of Object.entries({multiEngine:"v4",multiSource:"live",multiInputName:"live.pcm",multiSeconds:"16",multiPattern:"sequence","multi-front":device.ip,"multi-join-front":"modern","multi-header-front":"divide10",multiGain0:"-3",multiDelay0:"2.5"}))ids[id].value=value;
ids.multiSource.onchange();
ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert(multiRequest?.confirm);assert.equal(multiRequest.engine,"v4");assert.equal(multiRequest.source,"live");assert.equal(multiRequest.input_name,"live.pcm");assert.equal(multiRequest.gain_db[0],-3);assert.equal(multiRequest.delay_ms[0],2.5);
assert(confirmation.includes("Current playback can be replaced"));
assert.equal(multiRequest.matrix.front[0][3],.5);
assert.equal(multiRequest.matrix["center-sub"][1][3],0);
assert.equal(multiRequest.matrix["center-sub"][1][2],1);
ids["matrix-front-0-3"].value="0.25";ids["matrix-front-0-3"].oninput();
assert.equal(ids.multiMatrixPreset.value,"custom");
ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.matrix.front[0][3],.25);
ids.multiMatrixPreset.value="reference";ids.multiMatrixPreset.onchange();
ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.matrix.front[0][3],0);
assert.equal(multiRequest.matrix["center-sub"][1][3],1);
ids.multiEngine.value="v5";ids.multiEngine.onchange();
ids.multiSeconds.value="3600";ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.engine,"v5");assert.equal(multiRequest.seconds,3600);assert.equal(multiRequest.source,"test");assert.equal(multiRequest.delay_ms[0],0);
ids.multiEngine.value="v6";ids.multiEngine.onchange();
ids.multiSource.value="live";ids.multiSource.onchange();ids.multiInputName.value="live.pcm";
ids.multiDelay0.value="12";ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.engine,"v6");assert.equal(multiRequest.source,"live");assert.equal(multiRequest.input_name,"live.pcm");assert.equal(multiRequest.seconds,3600);assert.equal(multiRequest.delay_ms[0],12);

ids.multiEngine.value="v7";ids.multiEngine.onchange();
ids.multiSource.value="live";ids.multiSource.onchange();
ids.multiBackend.value="fixture";ids.multiBackend.onchange();
ids.multiPrebuffer.value="4";ids.multiNativeQueue.value="4096";ids.multiSeconds.value="120";
ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.engine,"v7");assert.equal(multiRequest.live_backend,"fixture");assert.equal(multiRequest.prebuffer_blocks,4);assert.equal(multiRequest.native_queue_frames,4096);assert.equal(multiRequest.input_name,undefined);
assert.equal(ids.multiNativeQueueLabel.hidden,false);
vm.runInContext("audioSetup.latency_sweep_available=false;multiOptions()",ctx);
assert.equal(ids.multiPrebuffer.value,"32");assert.equal(ids.multiNativeQueueLabel.hidden,true);
ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.native_queue_frames,undefined);
vm.runInContext("audioSetup.latency_sweep_available=true;multiOptions()",ctx);
ids.multiBackend.value="alsa";ids.multiBackend.onchange();ids.multiCaptureTarget.value="hw:0,0";
ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.capture_target,"hw:0,0");assert.equal(multiRequest.input_name,undefined);
ids.multiSource.value="media";ids.multiSource.onchange();
ids.multiRotation.value="channels";ids.multiRotation.onchange();ids.multiRotationSeconds.value="1";
ids.multiInputName.value="test.flac";ids.multiMatrixPreset.value="rotation";ids.multiMatrixPreset.onchange();
ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.rotation_mode,"channels");assert.equal(multiRequest.rotation_seconds,1);
assert.equal(multiRequest.input_name,"test.flac");assert.equal(multiRequest.matrix.front[0][0],1);
assert.equal(multiRequest.matrix["center-sub"][1][2],1);
ids.multiSource.value="live";ids.multiSource.onchange();
ids.multiBackend.value="pulse-monitor";ids.multiBackend.onchange();ids.multiCaptureTarget.value="radio.monitor";
ids.multiForm.onsubmit({preventDefault(){}});await flush();
assert.equal(multiRequest.live_backend,"pulse-monitor");assert.equal(multiRequest.capture_target,"radio.monitor");
assert.equal(multiRequest.rotation_mode,"channels");assert.equal(multiRequest.input_name,undefined);
vm.runInContext("audioSetup.rotation_available=false;multiOptions()",ctx);
assert.equal(ids.multiRotationLabel.hidden,true);assert.equal(ids.multiRotation.value,"off");assert.equal(ids.multiBackend.value,"fifo");
vm.runInContext("audioRender("+JSON.stringify({...savedRun,files:["summary.zip"],settings:{engine:"v5",targets:[]}})+")",ctx);
ids.audioSummary.click();await flush();assert(downloads.at(-1).startsWith("openwiim-summary-"));
let refetchRequest=null;
const finishedMulti={...savedRun,sender_started:new Date().toISOString(),settings:{targets:[{pair:"center-sub",ip:device.ip}]}};
ctx.fetch=async(path,opts)=>({ok:true,json:async()=>{
 if(path.endsWith("/refetch-log")){
  refetchRequest=JSON.parse(opts.body);
  return {...finishedMulti,files:["receiver-refetch-center-sub-1-decoded.log"],analysis:{refetched_logs:{"center-sub":[{status:"decoded",attempts:[{}]}]}}};
 }
 throw Error("Unexpected refetch route "+path);
}});
vm.runInContext("audioRender("+JSON.stringify(finishedMulti)+")",ctx);
ids.audioRefetch.click();await flush();
assert.equal(refetchRequest.pair,"center-sub");assert(refetchRequest.confirm);
assert(ids.audioLogFile.children.some(o=>o.value==="receiver-refetch-center-sub-1-decoded.log"));
assert(ids.audioRefetchNote.textContent.includes("latest decoded"));
// New maintenance and local text inspection controls.
let masterHead="d".repeat(40),masterRequest=null;
ctx.fetch=async(path,opts)=>({ok:true,json:async()=>{
 if(path.endsWith("/system/status"))return {enabled:true,head:"b".repeat(40),branch:"main",version:"0.8.2",instance:"old",service_log_available:true,master:{enabled:true,available:true,head:masterHead,branch:"experiment/master-v2"}};
 if(path.endsWith("/system/check"))return {state:"available",can_update:true,head:"b".repeat(40),candidate:"c".repeat(40),changed_files:4};
 if(path.endsWith("/system/master/check"))return {state:"available",can_update:true,head:masterHead,candidate:"e".repeat(40),changed_files:2};
 if(path.endsWith("/system/master/update")){masterRequest=JSON.parse(opts.body);masterHead=masterRequest.revision;return {state:"updated",head:masterHead};}
 if(path.includes("/system/log?"))return {lines:["ERROR local"],matches:1,scanned_bytes:30};
 if(path.includes("/logs/sender.log?"))return {lines:["PCM WRITE OK"],matches:1,scanned_bytes:40};
 throw Error("Unexpected maintenance route "+path);
}});
await vm.runInContext("systemLoad()",ctx);ids.systemCheck.click();await flush();assert.equal(ids.systemUpdate.disabled,false);assert(ids.systemUpdateStatus.textContent.includes("Update available"));
assert(ids.masterUpdate.disabled);
ids.masterCheck.click();await flush();assert(!ids.masterUpdate.disabled);
ids.masterUpdate.click();await flush();assert.equal(masterRequest.revision,"e".repeat(40));assert(masterRequest.confirm);
assert(ids.masterUpdateStatus.textContent.includes("Updated and verified"));assert(ids.masterUpdate.disabled);
ids.systemLogQuery.value="ERROR";ids.systemLogView.click();await flush();assert(ids.systemLogText.textContent.includes("ERROR local"));
vm.runInContext("audioRender("+JSON.stringify({...savedRun,files:["sender.log","evidence.zip"]})+")",ctx);
ids.audioLogFile.value="sender.log";ids.audioLogQuery.value="PCM";ids.audioLogView.click();await flush();assert(ids.audioLogText.textContent.includes("PCM WRITE OK"));
console.log("JS mock-DOM monitor, activation, diagnostics, audio tests and maintenance passed");})().catch(e=>{console.error(e);process.exit(1)});
