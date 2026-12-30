"use strict";
const $=id=>document.getElementById(id);
const tabs={devices:["Devices","Discover WiiM and Linkplay players on your local network."],groups:["Group explorer","Inspect active grouping, speaker roles and saved profiles in real time."],research:["5.1.2 research","Inspect height-channel capabilities and prepare an offline profile proposal."],firmware:["Firmware explorer","Compare reported firmware images and OTA metadata."],transport:["Transport analyzer","Inspect and compare captured Linkplay UDP streams without replay."],diagnostics:["Diagnostics","Compare receiver logs, captured TCP media and Master V2 experiments."],audioTests:["Audio tests","Run a bounded Master V2 experiment and collect receiver, sender and wire evidence."],scanner:["API scanner","Probe known read-only commands and inspect their responses."],console:["API console","Send a single command and review the exact result."],upnp:["UPnP explorer","Inspect advertised services, actions and arguments."],snapshots:["State diff","Compare device state before and after a configuration change."],observations:["Observations","Review command responses across device and firmware versions."],system:["System & updates","Manage the local lab service, installed revision and log files."]};
let devices=[],catalog=[],experimental=false,groupControl=false,playerControl=false,heightControl=false,profileWrite=false,busy=false;
const el=(tag,text,cls)=>{let n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
const pretty=v=>JSON.stringify(v,null,2);
const downloads={scan:null,console:null,upnp:null,diff:null,observations:null,activation:null,research:null,height:null};
function downloadJSON(name,data){if(data===null||data===undefined)throw Error("No result yet. Run the corresponding operation first.");const blob=new Blob([pretty(data)+"\n"],{type:"application/json"}),url=URL.createObjectURL(blob),a=el("a");a.href=url;a.download="openwiim-"+name+"-"+new Date().toISOString().replace(/[:.]/g,"-")+".json";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function downloadButton(id,name,fn){$(id).onclick=()=>run("Preparing download…",async()=>downloadJSON(name,await fn()))}

function status(message,error=false){$("status").textContent=message;$("status").classList.toggle("error",error)}
async function api(path,body){let response=await fetch("/api/"+path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});let data=await response.json();if(!response.ok)throw Error(typeof data.detail==="string"?data.detail:pretty(data.detail));return data}
async function run(label,fn){if(busy)return;busy=true;status(label);document.querySelectorAll("main button").forEach(b=>b.disabled=true);try{await fn();status("Ready")}catch(e){status(e.message,true)}finally{busy=false;document.querySelectorAll("main button").forEach(b=>b.disabled=false);syncUpdateButtons()}}
function tab(name){if(name!=="groups")stopGroupMonitor();if(name!=="audioTests")stopAudioPoll();document.querySelectorAll(".page").forEach(p=>p.hidden=p.id!==name);document.querySelectorAll(".nav").forEach(b=>b.classList.toggle("active",b.dataset.tab===name));$("heading").textContent=tabs[name][0];$("subtitle").textContent=tabs[name][1];if(name==="observations")run("Loading observations…",loadObs);if(name==="diagnostics")run("Checking diagnostics…",diagInfo);if(name==="audioTests")run("Checking local audio tests…",()=>audioLoad());if(name==="system")run("Reading system status…",systemLoad)}
document.querySelectorAll(".nav").forEach(b=>b.onclick=()=>tab(b.dataset.tab));
function fill(select,items){const old=select.value;select.replaceChildren(...items.map(([value,label])=>{let o=el("option",label);o.value=value;return o}));if(items.some(i=>String(i[0])===old))select.value=old}
async function loadDevices(){devices=await api("devices");$("count").textContent=devices.length+" registered";$("deviceList").replaceChildren();if(!devices.length)$("deviceList").append(el("div","No players registered. Discover your network or add a device by IP.","empty"));for(let d of devices){const box=el("article",undefined,"device");box.append(el("small",d.model||"Linkplay"),el("h3",d.name),el("small",d.ip+" · "+d.scheme.toUpperCase(),"ip"),el("small","Firmware: "+(d.firmware||"unknown")));let btn=el("button","Explore API");btn.onclick=()=>{tab("scanner");$("scanDevice").value=d.ip;$("scanDevice").onchange()};box.append(btn);volumeControl(box,d.ip);$("deviceList").append(box)}document.querySelectorAll(".device-select").forEach(s=>fill(s,devices.map(d=>[d.ip,d.name+" · "+d.ip])));let selected=new Set([...$("snapshotDevices").querySelectorAll(":checked")].map(x=>x.value));$("snapshotDevices").replaceChildren(...devices.map(d=>{let l=el("label",undefined,"check"),i=el("input");i.type="checkbox";i.value=d.ip;i.checked=!selected.size||selected.has(d.ip);l.append(i,document.createTextNode(d.name+" ("+d.ip+")"));return l}))}
// Explicit device reads, write once on release, then display verified hardware readback.
function volumeControl(root,ip,leaderIp=null){
 const wrap=el("div",undefined,"volume-control"),label=el("label"),caption=el("span","Volume"),slider=el("input"),note=el("small","Read current volume first."),actions=el("div",undefined,"inline wrap-actions");
 const read=el("button","Read volume"),mute=el("button","Mute");for(const b of [read,mute])b.type="button";
 slider.type="range";slider.min="0";slider.max="100";slider.step="1";slider.value="0";slider.disabled=true;mute.hidden=true;
 const req={ip,...(leaderIp?{leader_ip:leaderIp}:{})};let last=null;
 function show(state){
  last=state;const valid=Number.isInteger(state?.volume);slider.disabled=!valid||!playerControl;
  if(valid){slider.value=String(state.volume);caption.textContent="Volume · "+state.volume+"%";note.textContent=playerControl?(leaderIp?"Individual follower":"Device volume (leader may affect group)"):"Read-only · player control disabled";}
  else{caption.textContent="Volume · unknown";note.textContent="No verified device volume.";}
  mute.hidden=!playerControl||![0,1].includes(state?.mute);mute.textContent=state?.mute===1?"Unmute":"Mute";
 }
 read.onclick=()=>run("Reading player volume…",async()=>{try{show(await api("player/state",req))}catch(e){show(null);throw e}});
 async function update(change){
  if(!playerControl||!last||busy){show(last);return}
  slider.disabled=true;mute.disabled=true;
  await run("Setting player volume / mute…",async()=>{
   try{const r=await api("player/control",{...req,...change,confirm:true});show(r.state);if(!r.verified){note.textContent="Change not verified; showing last readback.";throw Error("Player change not verified.")}}
   catch(e){if(!note.textContent.startsWith("Change not verified")){show(null);note.textContent="Read volume again; change not verified.";}throw e}
   finally{mute.disabled=false}
  });
 }
 slider.oninput=()=>{caption.textContent="Volume · "+slider.value+"% (release to apply)"};
 slider.onchange=()=>update({volume:Number(slider.value)});
 mute.onclick=()=>update({mute:last?.mute!==1});
 label.append(caption,slider);actions.append(read,mute);wrap.append(label,actions,note);root.append(wrap);
 return wrap;
}
function choose(id){let ip=$(id).value;if(!ip)throw Error("Register a player first.");return ip}
$("discover").onclick=()=>run("Searching LAN…",async()=>{let found=await api("discover",{});await loadDevices();if(!found.length)throw Error("No validated players found via SSDP. Try adding by IP.")});
$("add").onsubmit=e=>{e.preventDefault();run("Validating player…",async()=>{await api("devices",{ip:$("ip").value.trim()});$("ip").value="";await loadDevices()})};
function resetHeightPreview(){
 downloads.height=null;$("heightRaw").textContent="No preview yet.";$("heightSummary").textContent="No preview generated.";
}
function resetResearch(){
 downloads.research=null;resetHeightPreview();fill($("researchProfile"),[]);
 $("researchSummary").textContent="No device sampled.";$("researchRows").replaceChildren();$("researchRaw").textContent="No results yet.";
}
$("researchDevice").onchange=resetResearch;
$("researchProfile").onchange=resetHeightPreview;
$("heightDevice").onchange=resetHeightPreview;
$("researchScan").onclick=()=>run("Reading capability probes…",async()=>{
 const ip=choose("researchDevice");resetResearch();
 const result=await api("research/capabilities",{ip});
 if($("researchDevice").value!==ip)return;
 downloads.research=result;
 $("researchSummary").textContent=(result.project||"Unknown project")+" · "+result.model_gate_note+" Firmware height support: unknown.";
 $("researchRows").replaceChildren(...result.probes.map(r=>{let tr=el("tr"),td=el("td");td.append(el("span",r.outcome,"tag "+r.outcome));tr.append(el("td",r.purpose+" · "+r.command,"code"),td);return tr}));
 fill($("researchProfile"),result.profiles.filter(p=>p.group_type===3&&p.group_id).map(p=>[p.group_id,p.group_name||p.group_id]));
 $("researchRaw").textContent=pretty(result);
});
$("heightPreview").onclick=()=>run("Building offline profile preview…",async()=>{
 const ip=choose("researchDevice"),height_ip=choose("heightDevice"),group_id=$("researchProfile").value;
 if(!downloads.research||!group_id)throw Error("Read capabilities and select a Home Theater profile first.");
 if(ip===height_ip)throw Error("Select a different height player.");
 resetHeightPreview();
 const result=await api("research/height-preview",{ip,height_ip,group_id});
 if($("researchDevice").value!==ip||$("heightDevice").value!==height_ip||$("researchProfile").value!==group_id)return;
 downloads.height=result;
 $("heightProfileName").value=("OpenWiiM 5.1.2 - "+(result.height_candidate?.name||devices.find(d=>d.ip===height_ip)?.name||"Height")).slice(0,64);
 $("heightSummary").textContent="Dry run only · "+result.proposed_profile.slavelist.length+" proposed followers · zero writes sent.";
 $("heightRaw").textContent=pretty(result);
});
$("heightCreate").onclick=()=>run("Creating saved height profile…",async()=>{
 if(!profileWrite)throw Error("Enable profile-write control first.");
 const preview=downloads.height,ip=choose("researchDevice"),height_ip=choose("heightDevice"),group_id=$("researchProfile").value,name=$("heightProfileName").value.trim();
 if(!preview?.revision||!name)throw Error("Build a fresh dry run and enter a profile name.");
 if(!confirm("Append '"+name+"' to the saved profiles on the selected leader? The full list will be backed up and saved once. Playback and group membership should remain unchanged; the profile will not be activated."))return;
 const result=await api("research/height-create",{ip,height_ip,group_id,name,revision:preview.revision,confirm:true});
 downloads.heightCreate=result;downloads.height=null;
 $("heightCreateRaw").textContent=pretty(result);
 $("heightCreateSummary").textContent=result.verified?"Profile saved and verified. Existing profiles preserved. Open Group explorer to activate it.":"Save not verified. Do not retry; inspect readback and backup.";
 if(!result.verified)throw Error("Profile save not verified. No automatic retry or restore was sent.");
});
downloadButton("downloadHeightCreate","height-create",()=>downloads.heightCreate);
downloadButton("downloadResearch","height-research",()=>downloads.research);
downloadButton("downloadHeight","height-preview",()=>downloads.height);
function resultRows(results=[]){let by=new Map(results.map(r=>[r.command,r]));$("scanRows").replaceChildren(...catalog.map(c=>{let r=by.get(c.command),tr=el("tr"),cmd=el("td"),button=el("button",c.command,"table-btn");button.onclick=()=>{$("scanOutput").textContent=pretty(r||c)};cmd.append(button);let tag=el("span",r?r.outcome:"Not tested","tag "+(r?.outcome||"")),td=el("td");td.append(tag);tr.append(cmd,el("td",c.category),el("td",c.description),td,el("td",r?r.elapsed_ms+" ms":"—"));return tr}))}
$("otaCaptureRead").onclick=()=>run("Analyzing OTA hosts…",async()=>{
 const file=$("otaCaptureFile").files?.[0];
 if(!file||file.size>16*1024*1024)throw Error("Choose a classic PCAP up to 16 MiB.");
 const response=await fetch("/api/firmware/ota-capture",{method:"POST",headers:{"Content-Type":"application/octet-stream"},body:file});
 const result=await response.json();if(!response.ok)throw Error(result.detail||"Capture analysis failed");
 downloads.otaCapture=result;
 $("otaCaptureRows").replaceChildren(...result.hosts.map(x=>{const tr=el("tr");tr.append(el("td",x.host,"code"),el("td",x.dns_queries),el("td",x.tls_client_hellos),el("td",x.classification));return tr}));
 $("otaCaptureNote").textContent=result.packet_count+" packets · "+result.limitations;
});
downloadButton("otaCaptureExport","ota-hosts",()=>downloads.otaCapture);
const firmwareResults=new Map();
function renderFirmware(){
 const items=[...firmwareResults.entries()];
 $("firmwareRows").replaceChildren(...items.map(([ip,r])=>{let tr=el("tr");tr.append(el("td",devices.find(d=>d.ip===ip)?.name||ip),el("td",r.ota_firmware||r.reported_firmware||"Unknown"),el("td",[r.capabilities?.hardware,r.capabilities?.Release].filter(Boolean).join(" · ")||"—"),el("td",[r.capabilities?.wmrm_version,r.capabilities?.wmrm_sub_ver].filter(Boolean).join(" / ")||"—"),el("td",r.capabilities?.wmrm_capability??"—"),el("td",[r.capabilities?.ota_api_ver,r.capabilities?.ota_interface_ver].filter(Boolean).join(" / ")||"—"),el("td",r.images?.map(i=>i.name+": "+i.version).join(", ")||"None reported"),el("td",r.status_code??r.status_outcome??r.error??"Unknown"));return tr}));
 downloads.firmware=items.map(([,r],i)=>({player:"Player "+(i+1),...r}));
 $("firmwareRaw").textContent=pretty(downloads.firmware);
}
async function readFirmware(ips){
 for(const ip of ips){try{firmwareResults.set(ip,await api("firmware",{ip}))}catch(e){firmwareResults.set(ip,{error:"Read failed"})}renderFirmware()}
}
$("firmwareRead").onclick=()=>run("Reading OTA metadata…",()=>readFirmware([choose("firmwareDevice")]));
$("firmwareAll").onclick=()=>run("Reading firmware metadata…",async()=>{if(!devices.length)throw Error("Register a player first.");firmwareResults.clear();await readFirmware(devices.map(d=>d.ip))});
downloadButton("firmwareDownload","firmware",()=>downloads.firmware);
$("transportAnalyze").onclick=()=>run("Analyzing capture…",async()=>{
 const file=$("transportFile").files?.[0];if(!file)throw Error("Choose a PCAP file first.");if(file.size>16*1024*1024)throw Error("Capture exceeds 16 MiB.");
 const response=await fetch("/api/transport/analyze",{method:"POST",headers:{"Content-Type":"application/octet-stream"},body:file});
 const data=await response.json();if(!response.ok)throw Error(data.detail||"Analysis failed.");
 const r=data.report;downloads.transport=r;
 $("transportRows").replaceChildren(...r.streams.map(s=>{let tr=el("tr"),local=data.local_streams.find(x=>x.stream===s.stream);tr.append(el("td",s.stream+" · "+local.destination+":"+local.destination_port),el("td",s.first_capture_s.toFixed(2)+"–"+s.last_capture_s.toFixed(2)+" s"),el("td",s.candidate_data_frames),el("td",s.frames_per_second??"—"),el("td",s.candidate_body_bitrate_bps==null?"—":Math.round(s.candidate_body_bitrate_bps/1000)+" kbps"));return tr}));
 $("transportComparisons").replaceChildren(...(r.comparisons.length?r.comparisons.map(c=>el("p",c.streams.join(" / ")+": "+c.identical_candidate_bodies+" / "+c.matched_sequence_and_tick+" matching candidate bodies; "+c.identical_full_udp_payloads+" fully identical UDP payloads.")):[el("p","No comparable simultaneous streams to distinct receivers found.")]));
 const session=r.session;
 $("transportSession").replaceChildren(...[
  el("p",session.wmrm_announcements.length+" WMRM SearchGroup announcements · "+session.tcp_flows.length+" candidate TCP control connections"),
  ...session.wmrm_announcements.map(m=>el("p",m.capture_s.toFixed(3)+" s · "+m.transport+" "+m.port+" · WMRM "+m.version+" · roles "+m.channel_roles.join(", "))),
  ...session.candidate_clock_exchanges.map(c=>el("p",c.matched_sequence_echo+" matched clock candidates · median capture response "+(c.capture_response_minus_request_ms?.median??"—")+" ms"))
 ]);
 $("transportSessionRaw").textContent=pretty(session);
 $("transportRaw").textContent=pretty(r);
});
downloadButton("transportDownload","transport",()=>downloads.transport);

$("scan").onclick=()=>run("Scanning device…",async()=>{let results=await api("scan",{ip:choose("scanDevice")});downloads.scan=results;resultRows(results);$("scanOutput").textContent=pretty(results)});
$("scanDevice").onchange=()=>{downloads.scan=null;resultRows();$("scanOutput").textContent="Select a result to inspect its raw response."};
$("consoleForm").onsubmit=e=>{e.preventDefault();run("Sending command…",async()=>{let custom=experimental?$("customCommand").value.trim():"";let command=custom||$("knownCommand").value;let report=await api("console",{ip:choose("consoleDevice"),command,confirm:!!custom&&$("confirm").checked});downloads.console=report;$("consoleOutput").textContent=pretty(report);$("confirm").checked=false})};
$("copyResponse").onclick=()=>run("Copying…",async()=>{if(navigator.clipboard&&window.isSecureContext)await navigator.clipboard.writeText($("consoleOutput").textContent);else{let range=document.createRange();range.selectNodeContents($("consoleOutput"));let s=window.getSelection();s.removeAllRanges();s.addRange(range);if(!document.execCommand("copy"))throw Error("Copy manually from the selected response.");s.removeAllRanges()}});
$("inspect").onclick=()=>run("Reading UPnP schemas…",async()=>{let ip=choose("upnpDevice"),services=await api("upnp",{ip});downloads.upnp={ip,services};$("services").replaceChildren();if(!services.length)$("services").append(el("div","No service definitions returned.","empty"));for(let s of services){let d=el("details",undefined,"panel"),summary=el("summary",s.type+" · "+(s.actions?.length||0)+" actions");d.append(summary,el("p",s.id),el("pre",pretty(s)));$("services").append(d)}});
async function loadSnapshots(){let all=await api("snapshots"),items=all.map(s=>[s.id,"#"+s.id+" · "+s.label+" · "+new Date(s.captured).toLocaleString()]);fill($("before"),items);fill($("after"),items);if(all.length>1&&$("before").value===$("after").value)$("before").value=all[1].id}
$("captureForm").onsubmit=e=>{e.preventDefault();run("Capturing selected devices…",async()=>{let ips=[...$("snapshotDevices").querySelectorAll(":checked")].map(x=>x.value);if(!ips.length)throw Error("Select at least one device.");let s=await api("snapshots",{label:$("snapshotLabel").value,ips});$("snapshotLabel").value="";await loadSnapshots();$("after").value=s.id})};
$("compareForm").onsubmit=e=>{e.preventDefault();run("Comparing snapshots…",async()=>{if(!$("before").value||!$("after").value)throw Error("Capture two snapshots first.");let options={before:Number($("before").value),after:Number($("after").value),ignore_volatile:$("ignore").checked};let changes=await api("compare",options);downloads.diff={...options,changes};$("diffCount").textContent=changes.length+" changes";$("diffEmpty").textContent=changes.length?"":"No differences found.";$("diffRows").replaceChildren(...changes.map(c=>{let tr=el("tr"),td=el("td");td.append(el("span",c.kind,"tag "+c.kind));tr.append(el("td",c.path,"code"),td,el("td",pretty(c.before),"value"),el("td",pretty(c.after),"value"));return tr}))})};
async function loadObs(){let observations=await api("observations");downloads.observations=observations;$("obsRows").replaceChildren(...observations.map(o=>{let tr=el("tr"),b=el("button",o.result.command,"table-btn"),td=el("td"),tag=el("td");b.onclick=()=>{$("obsOutput").textContent=pretty(o)};td.append(b);tag.append(el("span",o.result.outcome,"tag "+o.result.outcome));tr.append(el("td",o.ip),el("td",o.firmware||"unknown"),td,tag,el("td",new Date(o.captured).toLocaleString()));return tr}))}
$("refreshObservations").onclick=()=>run("Loading observations…",loadObs);
downloadButton("downloadScan","scan",()=>downloads.scan);
downloadButton("downloadConsole","console",()=>downloads.console);
downloadButton("downloadUpnp","upnp",()=>downloads.upnp);
downloadButton("downloadDiff","state-diff",()=>downloads.diff);
downloadButton("downloadObs","observations",()=>downloads.observations);
function snapshotDownload(id){if(!$(id).value)throw Error("Select a saved snapshot.");return api("snapshots/"+$(id).value)}
downloadButton("downloadBefore","snapshot-before",()=>snapshotDownload("before"));
downloadButton("downloadAfter","snapshot-after",()=>snapshotDownload("after"));
// Group monitor: a single client-side poll loop, never a background service.
const groupMonitor={live:false,timer:null,inFlight:false,pending:null,activating:false,generation:0,last:null,signature:null,events:[],samples:0,dropped:0};
const groupNames={ungrouped:"Ungrouped",multiroom:"Multiroom",home_theater:"Home Theater",follower:"Follower",unknown:"Unknown"};
function groupMode(m){return groupNames[m]||"Unknown"}
function groupStatus(message,error=false){$("groupStatus").textContent=message;$("groupStatus").classList.toggle("group-live",groupMonitor.live&&!error)}
function groupControls(){ $("groupToggle").textContent=groupMonitor.live?"Stop live monitor":"Start live monitor"; $("groupDevice").disabled=groupMonitor.live||groupMonitor.activating; $("groupInterval").disabled=groupMonitor.live||groupMonitor.activating; $("groupSaved").disabled=groupMonitor.live||groupMonitor.activating; }
function stopGroupMonitor(){if(!groupMonitor.live)return;groupMonitor.live=false;groupMonitor.generation++;clearTimeout(groupMonitor.timer);groupMonitor.timer=null;groupControls();if(groupMonitor.last)renderGroup(groupMonitor.last);groupStatus("Monitoring stopped. Log retained.")}
function renderGroup(sample){
 const t=sample.topology,root=$("groupTopology");root.replaceChildren();
 let leader=el("article",undefined,"device topology-leader");
 leader.append(el("small",t.mode==="follower"?"SELECTED FOLLOWER":"SELECTED PLAYER"),el("h3",sample.device.name||sample.device.ip),el("small",sample.device.ip+" · "+(sample.device.model||"Linkplay"),"ip"),el("h3",groupMode(t.mode),"mode-title"),el("small","group_type: "+(t.group_type??"—")+" · surround: "+(t.surround??"—")+" · followers: "+(t.member_count??"—")));
 if(t.mode==="follower"&&t.leader_ip){leader.append(el("small","Reported leader: "+t.leader_ip));if(devices.some(d=>d.ip===t.leader_ip)){let b=el("button","Select reported leader");b.onclick=()=>{stopGroupMonitor();$("groupDevice").value=t.leader_ip;groupSelectionChanged();sampleGroup(false)};leader.append(b)}}
 if(!groupMonitor.live)volumeControl(leader,sample.device.ip);
 root.append(leader);
 if(t.members.length){root.append(el("div","Reported followers","topology-link"));const grid=el("div",undefined,"topology-members");for(let m of t.members){let card=el("article",undefined,"device topology-member");card.append(el("small",m.role),el("h3",m.name||m.ip||"Unknown member"),el("small",m.ip||"Address unknown","ip"),el("div","group_channel: "+(m.group_channel??"—"),"channel"),el("small","channel: "+(m.channel??"—")+" · volume: "+(m.volume??"—")+" · mute: "+(m.mute??"—")));if(!groupMonitor.live&&devices.some(d=>d.ip===m.ip))volumeControl(card,m.ip,sample.device.ip);grid.append(card)}root.append(grid)}
 else if(t.member_count===0&&t.mode==="ungrouped")root.append(el("div","No active followers reported.","empty"));
 if(groupControl&&!groupMonitor.live&&["ungrouped","multiroom"].includes(sample.control_mode||t.mode))renderGroupEdit(root,sample);
 $("groupWarnings").replaceChildren(...t.warnings.map(x=>el("div",x,"group-warning")));
 const profiles=sample.saved.profiles,profileRoot=$("groupProfiles");profileRoot.replaceChildren();$("profileStatus").textContent=sample.saved.outcome;
 if(profiles===null)profileRoot.append(el("p","No readable saved-profile list returned."));
 else if(!profiles.length)profileRoot.append(el("p","No saved profiles reported."));
 else for(let p of profiles){if(!p||typeof p!=="object")continue;let row=el("div",undefined,"profile"),left=el("div");left.append(el("strong",p.group_name||"Unnamed profile"),el("p","group_type: "+(p.group_type??"—")+" · members: "+(Array.isArray(p.slavelist)?p.slavelist.length:"—")));let current=sample.saved.current_group_id!=null&&sample.saved.current_group_id!==""&&p.group_id===sample.saved.current_group_id;const roles={3:"Center",10:"Surround pair",11:"Height left (APK)",12:"Height right (APK)",13:"Height pair (topology verified)"};
 if(Number(p.group_type)===3&&Array.isArray(p.slavelist))left.append(el("small",p.slavelist.map(m=>(m.name||m.uuid||"Unknown")+": "+(roles[m.channel]||"Role "+m.channel)).join(" · ")));
 let actions=el("div",undefined,"inline wrap-actions");actions.append(el("span",current?"Reported current":"Saved","tag "+(current?"json":"")));
 const hasHeight=Number(p.group_type)===3&&Array.isArray(p.slavelist)&&p.slavelist.some(m=>m&&Number(m.channel)===13);
 if(hasHeight)actions.append(el("small",heightControl?"Experimental role 13":"Role 13 requires height opt-in","subtle"));
 if(groupControl&&!current&&["ungrouped","multiroom","home_theater"].includes(t.mode)&&p.group_id&&[0,3].includes(Number(p.group_type))&&Array.isArray(p.slavelist)&&p.slavelist.length&&p.slavelist.every(m=>m&& (Number(p.group_type)===3?(heightControl?[3,10,13]:[3,10]).includes(Number(m.channel)):Number(m.channel)===-1))){
  let b=el("button","Activate");b.onclick=()=>activateProfile(sample,p);actions.append(b);
 }
 if(profileWrite&&!current&&hasHeight&&/^OpenWiiM 5\.1\.2/i.test(p.group_name||"")&&["ungrouped","multiroom","home_theater"].includes(t.mode)&&p.group_id){
  let b=el("button","Delete test profile");b.onclick=()=>deleteProfile(sample,p);actions.append(b);
 }
 row.append(left,actions);profileRoot.append(row)}
 $("groupRaw").textContent=pretty(sample.raw);
}
function renderGroupEdit(root,sample){
 const members=sample.topology.members,card=el("div",undefined,"panel group-edit");
 card.append(el("h2","Multiroom controls"),el("small","Ordinary multiroom only · theatre and saved profiles stay separate."));
 const choices=devices.filter(d=>d.ip!==sample.device.ip), add=el("select"),kick=el("select"),mode=el("select");
 fill(add,choices.filter(d=>!members.some(m=>m.ip===d.ip)).map(d=>[d.ip,d.name+" · "+d.ip]));
 fill(kick,members.filter(m=>choices.some(d=>d.ip===m.ip)).map(m=>[m.ip,m.name||m.ip]));
 fill(mode,[["modern","Modern (HTTPS)"],["legacy","Legacy (ConnectMasterAp)"]]);
 const addBtn=el("button","Add player"),kickBtn=el("button","Remove player"),allBtn=el("button","Ungroup all");
 const label=(title,node)=>{const l=el("label",title);l.append(node);return l};
 const actions=el("div",undefined,"toolbar");actions.append(label("Add standalone player",add),label("Join API",mode),addBtn);
 const removals=el("div",undefined,"toolbar");removals.append(label("Remove current member",kick),kickBtn,allBtn);
 async function edit(action){
  if(busy||groupMonitor.activating||groupMonitor.live||$("groupDevice").value!==sample.device.ip)return;
  const ip=action==="join"?add.value:action==="kick"?kick.value:null;
  if(action!=="ungroup"&&!ip){groupStatus("Select a player first.",true);return}
  if(!confirm((action==="join"?"Join "+ip:action==="kick"?"Remove "+ip:"Ungroup all followers")+" on "+sample.device.name+"? Active multiroom playback may change."))return;
  groupMonitor.activating=true;groupMonitor.generation++;groupControls();
  try{await run("Updating multiroom group…",async()=>{
   if(groupMonitor.pending){try{await groupMonitor.pending}catch(_){}}
   const r=await api("groups/edit",{ip:sample.device.ip,member_ip:ip,action,join_mode:mode.value,confirm:true});
   downloads.activation=r;$("activationOutput").textContent=pretty(r);
   groupMonitor.last=r.after;groupMonitor.signature=JSON.stringify(r.after.signature);renderGroup(r.after);
   groupStatus(r.verified?"Group change verified.":"Group change not verified; inspect current topology.",!r.verified);
   if(!r.verified)throw Error("Group change unverified. No retry sent.");
  })}finally{groupMonitor.activating=false;groupControls()}
 }
 addBtn.onclick=()=>edit("join");kickBtn.onclick=()=>edit("kick");allBtn.onclick=()=>edit("ungroup");
 if(!add.value)actions.hidden=true;if(!kick.value){kick.hidden=true;kickBtn.hidden=true}if(!members.length)removals.hidden=true;
 card.append(actions,removals);root.append(card);
}
async function deleteProfile(sample,profile){
 if(busy||groupMonitor.activating||$("groupDevice").value!==sample.device.ip)return;
 groupMonitor.activating=true;stopGroupMonitor();groupMonitor.generation++;groupControls();
 try{await run("Previewing profile deletion…",async()=>{
   if(groupMonitor.pending){try{await groupMonitor.pending}catch(_){}}
   const req={ip:sample.device.ip,group_id:profile.group_id};
   const preview=await api("research/height-delete-preview",req);
   if(!confirm("Delete saved test profile '"+preview.profile.group_name+"' from "+sample.device.name+"? "+preview.remaining_count+" profiles remain. A full backup will be saved. No activation or ungroup command will be sent."))return;
   const result=await api("research/height-delete",{...req,revision:preview.revision,confirm:true});
   downloads.activation=result;$("activationOutput").textContent=pretty(result);
   if($("groupDevice").value===sample.device.ip){
     groupMonitor.last=result.after;groupMonitor.signature=JSON.stringify(result.after.signature);renderGroup(result.after);
     groupStatus(result.verified&&result.topology_unchanged?"Deletion verified; other profiles retained.":"Readback not fully verified; inspect backup/result.",!(result.verified&&result.topology_unchanged));
   }
   if(!result.verified||!result.topology_unchanged)throw Error("Deletion or topology not verified. No retry or restore was sent.");
 });}finally{groupMonitor.activating=false;groupControls();}
}
async function activateProfile(sample,profile){
 if(busy||groupMonitor.activating){groupStatus("Another operation is in progress. Try again when ready.",true);return;}
 if($("groupDevice").value!==sample.device.ip){groupStatus("Selected player changed. Read topology again.",true);return;}
 const experimentalHeight=Number(profile.group_type)===3&&profile.slavelist.some(m=>Number(m.channel)===13);
 if(!confirm("Activate "+(profile.group_name||profile.group_id)+" on "+sample.device.name+"? Playback or group membership may change."+(experimentalHeight?" Experimental height role 13: topology verified, independent height audio not verified.":"")))return;
 groupMonitor.activating=true;
 stopGroupMonitor();
 // Invalidate an outstanding manual or live sample before it can repaint the old topology.
 groupMonitor.generation++;
 groupControls();
 try{await run("Activating saved profile…",async()=>{
   if(groupMonitor.pending){groupStatus("Waiting for the current topology read…");try{await groupMonitor.pending;}catch(_){/* activation revalidates the devices */}}
   groupStatus("Activating saved profile…");
   let result=await api("groups/activate",{ip:sample.device.ip,group_id:profile.group_id,confirm:true});
   downloads.activation=result;
   $("activationOutput").textContent=pretty(result);
   if($("groupDevice").value===sample.device.ip){
    groupMonitor.last=result.after;groupMonitor.signature=JSON.stringify(result.after.signature);renderGroup(result.after);
    appendGroupEvent({kind:result.verified?"Activation verified":"Activation unverified",captured:result.after.captured,sample:result.after});
    groupStatus(result.verified?"Activation verified by readback.":"Activation not verified; inspect raw responses.",!result.verified);
   }
   if(!result.verified)throw Error("Activation not verified. No automatic retry was sent.");
 });}finally{groupMonitor.activating=false;groupControls();}
}
function appendGroupEvent(event){groupMonitor.events.push(event);if(groupMonitor.events.length>200){groupMonitor.events.shift();groupMonitor.dropped++}renderGroupEvents()}
function renderGroupEvents(){const m=groupMonitor;$("groupEventCount").textContent=m.events.length+" events · "+m.samples+" samples"+(m.dropped?" · "+m.dropped+" older dropped":"");$("groupEvents").replaceChildren(...[...m.events].reverse().map(e=>{let tr=el("tr"),td=el("td"),b=el("button",e.kind,"table-btn");b.onclick=()=>{$("groupEventRaw").textContent=pretty(e)};td.append(b);tr.append(el("td",new Date(e.captured).toLocaleTimeString(),"code"),td,el("td",e.note||groupMode(e.sample?.topology.mode)),el("td",e.sample?.topology.member_count??"—"));return tr}))}
function scheduleGroup(){if(groupMonitor.live){clearTimeout(groupMonitor.timer);groupMonitor.timer=setTimeout(()=>sampleGroup(true),Number($("groupInterval").value))}}
async function sampleGroup(loop){
 if(groupMonitor.inFlight||busy){if(loop)scheduleGroup();return}
 let ip=$("groupDevice").value;if(!ip){stopGroupMonitor();groupStatus("Register or select a player first.",true);return}
 let generation=groupMonitor.generation;groupMonitor.inFlight=true;groupStatus("Reading "+ip+"…");
 try{
   groupMonitor.pending=api("groups",{ip,include_saved:$("groupSaved").checked});
   const sample=await groupMonitor.pending;
   if(generation!==groupMonitor.generation)return;
   groupMonitor.samples++;groupMonitor.last=sample;renderGroup(sample);
   const sig=JSON.stringify(sample.signature),previous=groupMonitor.signature;
   if(previous!==sig){appendGroupEvent({kind:previous===null?"Baseline":"Change",captured:sample.captured,sample});groupMonitor.signature=sig}else renderGroupEvents();
   groupStatus((groupMonitor.live?"Live · ":"Read at ")+new Date(sample.captured).toLocaleTimeString());
 }catch(e){if(generation===groupMonitor.generation){groupStatus(e.message,true);let prev=groupMonitor.events.at(-1);if(prev?.kind!=="Error"||prev.note!==e.message)appendGroupEvent({kind:"Error",captured:new Date().toISOString(),note:e.message,ip});groupMonitor.signature=null}}
 finally{groupMonitor.inFlight=false;groupMonitor.pending=null;if(groupMonitor.live)scheduleGroup()}
}
function groupSelectionChanged(){groupMonitor.generation++;groupMonitor.signature=null;groupMonitor.last=null;$("groupTopology").replaceChildren(el("div","Read the selected player to inspect its current state.","empty"));$("groupWarnings").replaceChildren();$("groupProfiles").replaceChildren(el("p","Not sampled."));$("profileStatus").textContent="";$("groupRaw").textContent="No response yet.";groupStatus("Not sampled")}
$("groupDevice").onchange=groupSelectionChanged;
$("groupRefresh").onclick=()=>sampleGroup(false);
$("groupToggle").onclick=()=>{if(groupMonitor.live){stopGroupMonitor();return}if(!$("groupDevice").value){groupStatus("Register a player first.",true);return}groupMonitor.live=true;groupMonitor.generation++;groupMonitor.signature=null;groupControls();sampleGroup(true)};
$("groupMark").onclick=()=>{let note=$("groupMarker").value.trim();if(!note){groupStatus("Enter a marker description first.",true);return}appendGroupEvent({kind:"Marker",captured:new Date().toISOString(),note,ip:$("groupDevice").value});$("groupMarker").value=""};
$("clearMonitor").onclick=()=>{if(groupMonitor.events.length&&!confirm("Clear monitor history? Download it first if needed."))return;groupMonitor.events=[];groupMonitor.samples=0;groupMonitor.dropped=0;groupMonitor.signature=null;renderGroupEvents();$("groupEventRaw").textContent="Select an event to inspect it."};
document.addEventListener("visibilitychange",()=>{if(document.hidden){stopGroupMonitor();stopAudioPoll()}else if(!$("audioTests").hidden)audioLoad().catch(e=>status(e.message,true))});
window.addEventListener("pagehide",()=>{stopGroupMonitor();stopAudioPoll()});
downloadButton("downloadActivation","group-activation",()=>downloads.activation);
downloadButton("downloadGroup","topology",()=>groupMonitor.last);
downloadButton("downloadMonitor","group-monitor",()=>({events:groupMonitor.events,samples:groupMonitor.samples,dropped:groupMonitor.dropped,latest:groupMonitor.last}));

let diagArchive=null,diagArchiveName="wiim-sys.log",diagDecoded=null;
const diagNumber=v=>typeof v==="number"&&Number.isFinite(v)?Number(v.toFixed(3)):(v??"—");
async function diagUpload(path,blob,binary=false){
 const response=await fetch("/api/diagnostics/"+path,{method:"POST",headers:{"Content-Type":"application/octet-stream"},body:blob});
 if(!response.ok){let detail=await response.json();throw Error(detail.detail||"Diagnostic request failed");}
 return binary?response.blob():response.json();
}
function diagDownloadBlob(name,blob){
 const url=URL.createObjectURL(blob),a=el("a");a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function diagSelectArchive(blob,name){
 diagArchive=blob;diagArchiveName=name;downloads.diagLog=null;diagDecoded=null;$("diagLogText").textContent="No log opened.";
 $("diagLogRows").replaceChildren();$("diagLogNote").textContent=name+" · "+blob.size+" bytes. Ready to analyze.";
 $("diagLogLimit").textContent="No summary yet.";
}
async function diagAnalyzeLog(){
 const r=await diagUpload("syslog/analyze",diagArchive);
 downloads.diagLog=r;
 $("diagLogRows").replaceChildren(...[...r.sessions].reverse().map(x=>{
  const tr=el("tr");let finding=x.format_rates?.includes(x.packet_rate*10)?"10× reported format rate":x.renderer_10x?"10× renderer rate":x.renderer_rate_mismatch?"Rate mismatch":(x.underruns||x.alsa_xrun_lines||x.sync_lost_lines)?"Receiver error lines":x.renderer_rates.length?"No underrun lines":"Renderer rate unobserved";
  if(!x.closed)finding+=" · incomplete session";
  tr.append(...[x.start,x.packet_rate,x.renderer_rates.join(", ")||"—",x.dmix_rates.join(", ")||"—",x.underruns+" / "+(x.alsa_xrun_lines??"—"),x.cache_empty+" / "+x.cache_resumed,finding,x.format_rates?.join(", ")||"—"].map(v=>el("td",v)));return tr;
 }));
 $("diagLogNote").textContent=diagArchiveName+" · "+r.format+" · "+r.session_count+" sessions"+(r.session_count>r.sessions.length?" (last 100 in log order)":"")+" · log timestamp range "+(r.first_timestamp||"unknown")+" – "+(r.last_timestamp||"unknown");
 $("diagLogLimit").textContent=r.limitations;
}
$("diagFetch").onclick=()=>run("Downloading receiver syslog…",async()=>{
 const ip=choose("diagDevice");diagArchive=null;diagDecoded=null;$("diagLogText").textContent="No log opened.";downloads.diagLog=null;$("diagLogRows").replaceChildren();$("diagLogNote").textContent="Fetching current archive…";
 const response=await fetch("/api/diagnostics/syslog/fetch",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ip,refresh:$("diagRefresh").checked})});
 if(!response.ok){const detail=await response.json();throw Error(detail.detail||"Could not fetch syslog");}
 const blob=await response.blob();diagSelectArchive(blob,"wiim-sys-"+new Date().toISOString().replace(/[:.]/g,"-")+".log");
 await diagAnalyzeLog();
});
$("diagImport").onclick=()=>run("Analyzing receiver log…",async()=>{
 const file=$("diagFile").files?.[0];if(!file)throw Error("Choose a diagnostic file.");
 if(file.size>16*1024*1024)throw Error("Diagnostic file exceeds 16 MiB.");
 diagSelectArchive(file,file.name);await diagAnalyzeLog();
});
$("diagRawDownload").onclick=()=>run("Preparing original log…",async()=>{
 if(!diagArchive)throw Error("Fetch or import a log first.");
 if(confirm("Original diagnostic archives may include private data. Download locally?"))diagDownloadBlob(diagArchiveName,diagArchive);
});
$("diagDecodeDownload").onclick=()=>run("Decoding receiver log…",async()=>{
 if(!diagArchive)throw Error("Fetch or import a log first.");
 if(confirm("Decoded logs may contain private information. Download locally?"))diagDownloadBlob("wiim-sys-decoded-"+new Date().toISOString().replace(/[:.]/g,"-")+".log",await diagUpload("syslog/decode",diagArchive,true));
});
$("diagLogView").onclick=()=>run("Decoding and filtering receiver log…",async()=>{
 if(!diagArchive)throw Error("Fetch or import a log first.");
 const archive=diagArchive;
 if(diagDecoded===null){const decoded=await (await diagUpload("syslog/decode",archive,true)).text();if(archive!==diagArchive)return;diagDecoded=decoded;}
 const q=$("diagLogQuery").value.toLowerCase(),lines=diagDecoded.split(/\r?\n/).filter(x=>x.toLowerCase().includes(q));
 $("diagLogText").textContent=lines.slice(-500).map(x=>x.length>2000?x.slice(0,2000)+" … [line truncated]":x).join("\n")||"No matching lines.";
 $("diagViewNote").textContent="Showing "+Math.min(lines.length,500)+" of "+lines.length+" matching lines. Full decoded log available as a download.";
});
downloadButton("diagLogExport","receiver-diagnostics",()=>downloads.diagLog);
$("diagWireRead").onclick=()=>run("Analyzing Master V2 capture…",async()=>{
 const file=$("diagWireFile").files?.[0];if(!file)throw Error("Choose a PCAP first.");if(file.size>64*1024*1024)throw Error("PCAP exceeds 64 MiB.");
 downloads.diagWire=null;$("diagWireRows").replaceChildren();$("diagWireRaw").textContent="No results yet.";
 const ar=$("diagWireActualRate").value;const r=await diagUpload("wire"+(ar?"?actual_rate="+encodeURIComponent(ar):""),file);downloads.diagWire=r;
 $("diagWireRows").replaceChildren(...r.sessions.map(x=>{
  const tr=el("tr");const result=x.status==="analyzed"?[x.session,x.media_codec+" / "+x.sample_rate+(x.wire_header_rate&&x.wire_header_rate!==x.sample_rate?" (header "+x.wire_header_rate+")":""),x.media_records,x.encoded_duration_s,x.tcp.gap_bytes,x.media_sample_step_mismatches,diagNumber(x.standalone_timing_metadata?.last_residual_ms)]:[x.session,x.error,"—","—","—","—","—"];
  tr.append(...result.map(v=>el("td",v)));return tr;
 }));
 $("diagWireRaw").textContent=pretty(r);$("diagWireNote").textContent=r.capture_packets+" packets · "+r.sessions.length+" TCP media sessions. "+r.limitations;
});
downloadButton("diagWireExport","master-v2-wire",()=>downloads.diagWire);
$("diagReportsRead").onclick=()=>run("Comparing Master V2 reports…",async()=>{
 const files=[...($("diagReportFiles").files||[])];if(!files.length||files.length>12)throw Error("Choose 1–12 reports.");
 if(files.some(f=>f.size>2000000))throw Error("Each report must be below 2 MB.");
 downloads.diagReports=null;$("diagReportRows").replaceChildren();const results=[];
 for(const file of files)results.push(await diagUpload("master-report",file));
 downloads.diagReports=results;
 $("diagReportRows").replaceChildren(...results.map((r,i)=>{
  const tr=el("tr");tr.append(...[files[i].name,r.codec+" / "+r.sample_rate,r.sender_pass?"PASS":"FAIL",r.queue_frames,diagNumber(r.completion_residual_ms),diagNumber(r.virtual_unserved_ms),diagNumber(r.sender_local_stamp_glitches),(r.receiver_audio_verified?"audio reported":"audio unverified")+" · "+(r.receiver_sync_verified?"sync reported":"sync unverified")].map(v=>el("td",v)));return tr;
 }));
 $("diagReportNote").textContent=results.length+" runs · "+results[0].limitations;
});
downloadButton("diagReportsExport","master-v2-reports",()=>downloads.diagReports);
async function diagInfo(){
 const info=await api("diagnostics/info");
 $("diagMask").textContent=info.local_mask_available?"Local reference mask configured; archive integrity checked during decoding.":"No local reference mask. Plain/gzip/TAR logs work; see README to configure encoded-log decoding.";
}

const multiPairs=["front","center-sub","surround","height"];
const matrixChannels=["FL","FR","C","LFE","SL","SR","HL","HR"];
function matrixPreset(name){
 const m=Object.fromEntries(multiPairs.map((p,n)=>[p,[0,1].map(side=>matrixChannels.map((c,i)=>Number(i===n*2+side)))]));
 if(name==="theater"){
  m.front=[[.5,0,0,.5,0,0,0,0],[0,.5,0,.5,0,0,0,0]];
 }
 if(name==="theater"||name==="rotation")m["center-sub"]=[[0,0,1,0,0,0,0,0],[0,0,1,0,0,0,0,0]];
 return m;
}
function matrixInput(){
 return Object.fromEntries(multiPairs.map(p=>[p,[0,1].map(side=>matrixChannels.map((c,i)=>{
  const raw=$("matrix-"+p+"-"+side+"-"+i).value;
  return raw.trim()===""?NaN:Number(raw);
 }))]));
}
function applyMatrixPreset(name){
 if(name==="custom")return;
 const m=matrixPreset(name);
 for(const p of multiPairs)for(let side=0;side<2;side++)for(let i=0;i<8;i++)$("matrix-"+p+"-"+side+"-"+i).value=String(m[p][side][i]);
}
function matrixPreview(){
 const enabled=["v4","v5","v6","v7"].includes($("multiEngine").value)&&audioSetup?.matrix_available;
 const m=enabled?matrixInput():matrixPreset("reference");
 let clipped=false,invalid=false;
 for(const p of multiPairs){
  const labels=m[p].map(row=>row.map((w,i)=>w?matrixChannels[i]+(w===1?"":"×"+w):"").filter(Boolean).join(" + ")||"Silence");
  $("routeLabel-"+p).textContent=labels.join(" / ")+(p==="front"?"":" · "+({"center-sub":3,surround:10,height:13}[p]));
  for(let side=0;side<2;side++){
   const row=m[p][side];
   const peak=row.reduce((sum,w,i)=>sum+Math.abs(w)*10**(Number($("multiGain"+i).value)/20),0);
   invalid ||= row.some(w=>!Number.isFinite(w)||Math.abs(w)>1);
   clipped ||= peak>1.000001;
   $("matrixBound-"+p+"-"+side).textContent=!Number.isFinite(peak)?"Invalid":peak===0?"Muted":(20*Math.log10(peak)).toFixed(1)+" dBFS";
  }
 }
 $("matrixWarning").textContent=invalid?"Invalid coefficient: enter a value from −1 to 1.":clipped?"Full-scale sum may clip with the current gain settings. Reduce input gains or coefficients.":"Worst-case full-scale sum at or below 0 dBFS (before receiver processing).";
}
$("multiMatrixPreset").value="theater";applyMatrixPreset("theater");
$("multiMatrixPreset").onchange=()=>{applyMatrixPreset($("multiMatrixPreset").value);matrixPreview()};
for(const p of multiPairs)for(let side=0;side<2;side++)for(let i=0;i<8;i++)$("matrix-"+p+"-"+side+"-"+i).oninput=()=>{$("multiMatrixPreset").value="custom";matrixPreview()};
for(let i=0;i<8;i++)$("multiGain"+i).oninput=matrixPreview;
let audioSetup=null,audioCurrent=null,audioTimer=null,audioPolling=false;
function stopAudioPoll(){if(audioTimer!==null){clearTimeout(audioTimer);audioTimer=null}}
function audioOptions(){
 const legacy=$("audioRenderer").value==="legacy";
 if(legacy){$("audioQueue").value="2048";$("audioProbe").checked=false}
 $("audioQueue").disabled=legacy;$("audioProbe").disabled=legacy;
 const pcm=$("audioCodec").value==="pcm";
 $("audioBitrateWrap").hidden=pcm;
 $("audioHeaderWrap").hidden=!pcm;
 $("audioHeader").disabled=!pcm||!audioSetup?.pcm_header_available;
 if(!pcm||!audioSetup?.pcm_header_available)$("audioHeader").value="native";
 if(!$("audioLog").checked)$("audioFresh").checked=false;
 $("audioFresh").disabled=!$("audioLog").checked;
}
$("audioHeader").onchange=()=>{
 if($("audioHeader").value==="divide10"){
  if(!audioSetup?.pcm_header_extended_available)$("audioRate").value="44100";
  $("audioRenderer").value="precise";$("audioPacing").value="absolute";
  $("audioQueue").value="8192";$("audioProbe").checked=true;$("audioLevel").value="-26";
  if(!audioSetup?.pcm_header_extended_available)$("audioSeconds").value=String(Math.min(Number($("audioSeconds").value)||30,30));
  $("audioCapture").checked=true;$("audioLog").checked=true;$("audioFresh").checked=true;
 }
 audioOptions();
};
$("audioRenderer").onchange=audioOptions;$("audioCodec").onchange=audioOptions;$("audioLog").onchange=audioOptions;
let audioVolumeIP=null;
function audioVolumeSelected(){
 const ip=$("audioDevice").value;
 if(ip===audioVolumeIP)return;
 audioVolumeIP=ip;$("audioVolumeControl").replaceChildren();
 if(ip)volumeControl($("audioVolumeControl"),ip);
}
$("audioDevice").onchange=audioVolumeSelected;
async function audioLoad(prefer=null){
 audioVolumeSelected();
 audioSetup=await api("audio-tests/info");
 const r=audioSetup;audioOptions();
 $("multiReady").textContent=r.v7_available?(r.latency_sweep_available?"Master V7.1 · buffer sweep":"Master V7 · live input latency pilot"):r.v6_available?"Master V6 · bounded live PCM up to 60 min":r.v5_available?"Master V5 · up to 60 min diagnostics":r.matrix_available?"Master V4.1 · channel matrix available":r.v4_available?"Master V4 available · update for channel matrix":r.multi_available?"Master V3 available · update Master for V4":"Update Master via System & updates";
 if(!r.v7_available&&$("multiEngine").value==="v7")$("multiEngine").value=r.v6_available?"v6":"v4";
 if(!r.v6_available&&$("multiEngine").value==="v6")$("multiEngine").value=r.v5_available?"v5":"v4";
 if(!r.v5_available&&$("multiEngine").value==="v5")$("multiEngine").value="v4";
 if(!r.v4_available)$("multiEngine").value="v3";
 else if(!$("multiEngine").value)$("multiEngine").value="v4";
 multiOptions();
 for(const pair of multiPairs)fill($("multi-"+pair),[["","Not used"],...devices.map(d=>[d.ip,d.name+" · "+d.ip])]);

 $("audioJoinNote").textContent=r.modern_join_available?"Modern join available for experimental HTTPS devices. No automatic fallback.":"Modern join requires the updated experiment/master-v2 checkout.";
 $("audioReady").textContent=(!r.enabled?"Disabled — set OPENWIIM_AUDIO_TESTS=1 for the non-root lab process":!r.master_available?"Master V2 checkout not found":!r.rootfs_available?"A31 rootfs not found":!r.capture_tool_available?"Master ready · dumpcap not installed": "Master and capture tool found · permissions checked at start")+(r.decoder_mask_available?" · decoder mask ready":" · no decoder mask");
 const rows=await api("audio-tests/runs");
 fill($("audioRunSelect"),rows.map(x=>[x.id,new Date(x.created).toLocaleString()+" · "+x.receiver.name+" · "+x.status]));
 if(prefer||r.active)$("audioRunSelect").value=prefer||r.active;
 if($("audioRunSelect").value)await audioReadRun();
 else audioRender(null);
}
function audioRender(r){
 const previousId=audioCurrent?.id;
 audioCurrent=r;
 const logNames=(r?.files||[]).filter(n=>["receiver-decoded.log","sender.log","capture.log"].includes(n)||/^(capture|receiver-decoded)-(front|center-sub|surround|height)\.log$/.test(n)||/^receiver-refetch-(single|front|center-sub|surround|height)-[1-3]-decoded\.log$/.test(n));
 const selector=$("audioLogFile"),previousFile=selector.value;
 fill(selector,logNames.map(n=>[n,n]));
 if(logNames.includes(previousFile)&&previousId===r?.id)selector.value=previousFile;
 $("audioLogView").disabled=!logNames.length;
 if(previousId!==r?.id){$("audioLogText").textContent="No log opened.";$("audioLogViewNote").textContent="Choose a text log to inspect.";}
 $("audioRunStatus").textContent=r?r.status.toUpperCase()+" · "+r.stage+(r.status==="running"&&r.sender_started?" · "+Math.max(0,Math.floor((Date.now()-Date.parse(r.sender_started))/1000))+" s elapsed including setup":""):"No run selected.";
 $("audioSummary").disabled=!r?.files?.includes("summary.zip");
 $("audioBundle").disabled=!r?.files?.includes("evidence.zip");
 $("audioResult").textContent=r?pretty(r.analysis):"No run selected.";
 const slots=r?.settings?.targets?.map(t=>[t.pair, t.pair+" · "+t.ip])||(r? [["single",r.receiver?.name||"Receiver"]]:[]);
 const refetchHistory=r?.analysis?.refetched_logs||{};
 fill($("audioRefetchPair"),slots.filter(([pair])=>(refetchHistory[pair]?.length||0)<3));
 $("audioRefetch").disabled=!audioSetup?.enabled||!r?.sender_started||["queued","running"].includes(r?.status)||!$("audioRefetchPair").value;
 $("audioRefetchNote").textContent="Later archive, separate evidence. Up to three requests per receiver; no playback. "+Object.entries(refetchHistory).map(([pair,items])=>pair+": "+items.length+"/3, latest "+items.at(-1)?.status).join(" · ");
 $("audioWarnings").replaceChildren(...(r?.warnings||[]).map(x=>el("p",x)));
 $("audioMetrics").replaceChildren();
 if(r?.settings?.targets){
  const table=el("table"),body=el("tbody"),routing=r.analysis?.routing;
  const rows=[["Sender",r.analysis?.sender?r.analysis.sender.sender_pass?"PASS":"FAIL":"Not analyzed"],
    ["PCM routing",routing?.verified?"All selected payloads verified":"Not verified"]];
  const input=r.analysis?.sender?.input;
  if(input){
    rows.push(["Input",input.source+" · "+(input.complete?"complete":"incomplete")+" · "+input.frames+" frames"]);
    rows.push(["Input clipping (FL FR C LFE SL SR HL HR)",(input.clipped_samples||[]).join(" / ")]);
    for(const [pair,counts] of Object.entries(input.output_clipped_samples||{}))
      rows.push([pair+" output clipping (L / R)",counts.join(" / ")]);
    if(input.error)rows.push(["Input error",input.error]);
  }
  const rotation=r.analysis?.sender?.rotation;
  if(rotation){
    rows.push(["Listening rotation",rotation.mode+" · "+rotation.slot_seconds+" s · "+(rotation.order||[]).join(" → ")]);
    rows.push(["Stereo source / handoffs",rotation.source_frames+" frames · "+rotation.switches+" switches · "+rotation.source_gain_db+" dB"]);
    rows.push(["Rotation evidence",rotation.transition+" Not measured acoustic sync."]);
  }
  const ring=r.analysis?.sender?.ring;
  if(ring){
    rows.push(["Ring capacity per pair",Math.round(ring.capacity_bytes_per_peer/1024)+" KiB"]);
    rows.push(["Maximum outstanding PCM",diagNumber(100*ring.max_outstanding_bytes/ring.capacity_bytes_per_peer)+"%"]);
    rows.push(["Producer backpressure (events / max ms)",ring.producer_backpressure_events+" / "+diagNumber(ring.max_backpressure_wait_ms)]);
    rows.push(["Bytes accepted by TCP per pair",(ring.committed_bytes_per_peer||[]).join(" / ")]);
  }
  const delivery=r.analysis?.sender?.live_delivery;
  if(delivery){
    rows.push(["V7 source / codec",delivery.backend+" / "+delivery.wire_codec]);
    rows.push(["Observed input prebuffer (ms)",delivery.observed_prebuffer_frames==null?"—":diagNumber(delivery.observed_prebuffer_frames*1000/48000)]);
    rows.push(["Virtual renderer queue (frames / ms)",delivery.native_queue_frames==null?"—":delivery.native_queue_frames+" / "+diagNumber(delivery.native_queue_frames*1000/48000)]);
    const queue=r.analysis?.sender?.virtual_queue_samples||[];
    if(queue.length){
      rows.push(["Minimum sampled virtual queue (frames)",Math.min(...queue.map(q=>q.queued))]);
      rows.push(["Virtual queue (empty events / unserved ms, last sample)",queue.at(-1).empty_events+" / "+diagNumber(queue.at(-1).unserved_frames*1000/48000)]);
    }
    rows.push(["Sender stamp glitches",r.analysis?.sender?.sender_local_stamp_glitches??"—"]);
    rows.push(["Read-completion gap max (ms)",diagNumber(delivery.max_read_gap_ms)]);
    rows.push(["Source delivery rate (frames/s; host only)",diagNumber(delivery.observed_delivery_frames_per_s)]);
    rows.push(["Least published lead, fastest peer (ms)",delivery.min_fastest_peer_lead_frames==null?"—":diagNumber(delivery.min_fastest_peer_lead_frames*1000/48000)]);
    rows.push(["Source drift correction",delivery.clock_correction+" · not a physical clock measurement"]);
  }
  for(const x of routing?.receivers||[]){
    rows.push([x.pair+" · "+(x.channels||[]).join("/"),x.verified?"PASS · "+x.frames+" frames":"FAIL · "+(x.error||"payload mismatch")]);
    if(x.diagnostic_routing)rows.push([x.pair+" independent PCM sample check",x.diagnostic_routing.verified?"PASS · "+x.diagnostic_routing.samples_per_output+" samples/output":"FAIL"]);
    if(x.record_interval_ms)rows.push([x.pair+" record interval (median / max ms)",diagNumber(x.record_interval_ms.median)+" / "+diagNumber(x.record_interval_ms.max)]);
  }
  for(const x of routing?.cross_receiver_timing||[])
    rows.push([x.first+" → "+x.second+" capture offset (median / max ms)",diagNumber(x.capture_delta_ms?.median)+" / "+diagNumber(x.capture_delta_ms?.max)]);
  for(const [pair,log] of Object.entries(r.analysis?.receiver_logs||{}))
   rows.push([pair+" syslog",log.receiver?"Decoded · "+(log.attempts?.length||1)+" attempt(s) · "+(log.freshness?.status||"unknown"):"Unavailable · "+(log.attempts?.length||0)+" attempts · "+(log.error||"unknown")]);
  for(const [pair,logs] of Object.entries(refetchHistory))for(const [i,log] of logs.entries())
   rows.push([pair+" later syslog "+(i+1),log.status+" · "+(log.attempts?.length||0)+" attempt(s) (not original evidence)"]);
  rows.push(["Acoustic synchronization","Not measured"]);
  for(const [key,value] of rows){const tr=el("tr");tr.append(el("th",key),el("td",value));body.append(tr)}
  table.append(body);$("audioMetrics").append(table);
 }else if(r){
  const sender=r.analysis?.sender,wire=r.analysis?.wire?.sessions?.[0],rx=r.analysis?.receiver,fresh=r.analysis?.freshness,matched=r.analysis?.correlation;
  const session=matched?.status==="matched log session"?rx?.sessions?.find(x=>x.packet_rate===matched.packet_rate):null;
  const table=el("table"),body=el("tbody");
  for(const [key,value] of [
   ["Sender",sender?sender.sender_pass?"PASS":"FAIL":"Not analyzed"],
   ["Group join API",r.settings?.join_mode||sender?.join_mode||"legacy"],
   ["Group join acknowledgement",sender?.join_ack_ok===true?"OK":sender?.join_ack_ok===false?"Not acknowledged":sender?.join_attempted===false?"Not attempted":"Not recorded"],
   ["Preflight",sender?.preflight_failure?.code==="volume_limit"?"Volume "+sender.preflight_failure.volume+"% exceeds "+sender.preflight_failure.limit+"% — lower manually":"—"],
   ["Completion residual (ms)",diagNumber(sender?.completion_residual_ms)],
   ["Virtual unserved (ms)",diagNumber(sender?.virtual_unserved_ms)],
   ["Sender stamp glitches",diagNumber(sender?.sender_local_stamp_glitches)],
   ["Wire codec / actual input rate",wire?.media_codec?wire.media_codec+" / "+wire.sample_rate:"Not analyzed"],
   ["Declared PCM wire rate",wire?.wire_header_rate??"—"],
   ["Header-only verification",r.settings?.pcm_header==="divide10"?(r.analysis?.pcm_header_verification?.verified?"Verified from PCAP":"Not verified"):"Native"],
   ["Shim rewritten PCM records",sender?.pcm_header_result?.pcm_records??"—"],
   ["Wire frames",diagNumber(wire?.media_records)],
   ["Wire last timing residual (ms)",diagNumber(wire?.standalone_timing_metadata?.last_residual_ms)],
   ["Receiver archive",fresh?.status||"Not analyzed"],
   ["Latest receiver log timestamp",rx?.last_timestamp||"—"],
   ["Matched receiver session",matched?.status||"Not verified"],
   ["Reported receiver format rate",matched?.format_rates?.join(", ")|| (rx?.sessions?.length===1&&session?(session.format_rates?.join(", ")||"—"):"—")],
   ["Receiver renderer rate",matched?.renderer_rates?.join(", ")||"—"],
   ["Renderer matches actual PCM input",matched?.renderer_matches_input==null?"—":matched.renderer_matches_input?"Yes":"No"],
   ["Receiver ALSA XRUN / sync-lost lines",matched?.alsa_xrun_lines!=null?matched.alsa_xrun_lines+" / "+matched.sync_lost_lines:"—"],
   ["Receiver cache empty / resumed",matched?.cache_empty!=null?matched.cache_empty+" / "+matched.cache_resumed:"—"],
   ["Acoustic synchronization","Not measured"]
  ]){const tr=el("tr");tr.append(el("th",key),el("td",value));body.append(tr)}
  table.append(body);$("audioMetrics").append(table);
 }
 $("audioFiles").replaceChildren(...(r?.files||[]).filter(n=>!["evidence.zip","summary.zip"].includes(n)).map(n=>{
   const a=el("a",n);a.href="/api/audio-tests/runs/"+r.id+"/files/"+n;a.download=n;
   a.onclick=e=>{if(!confirm("Download private local experiment evidence?"))e.preventDefault()};
   return a;
 }));
}
async function audioReadRun(){
 const id=$("audioRunSelect").value;if(!id)return;
 const r=await api("audio-tests/runs/"+id);
 if($("audioRunSelect").value!==id)return;
 audioRender(r);
 // Refresh completed ZIP or an active run without replaying anything.
 if(!$("audioTests").hidden&&!document.hidden&&(["queued","running"].includes(r.status)||(!r.files.includes(["v5","v6","v7"].includes(r.settings?.engine)?"summary.zip":"evidence.zip")&&["completed","failed","cancelled"].includes(r.status)&&Date.now()-Date.parse(r.finished||r.created)<15000))){
  stopAudioPoll();audioTimer=setTimeout(()=>{if(audioPolling)return;audioPolling=true;audioReadRun().catch(e=>status(e.message,true)).finally(()=>audioPolling=false)},1500);
 }
}
$("audioRunSelect").onchange=()=>run("Reading test run…",audioReadRun);
$("audioRefresh").onclick=()=>run("Refreshing audio tests…",()=>audioLoad());
$("audioForm").onsubmit=e=>{e.preventDefault();run("Starting diagnostic test…",async()=>{
 const ip=choose("audioDevice");
 const name=devices.find(d=>d.ip===ip)?.name||ip;
 if(!audioSetup?.enabled)throw Error("Audio test runner is disabled on this server.");
 const req={ip,join_mode:$("audioJoinMode").value||"legacy",codec:$("audioCodec").value,pcm_header:$("audioHeader").value||"native",sample_rate:Number($("audioRate").value),bitrate:Number($("audioBitrate").value),
 seconds:Number($("audioSeconds").value),pair:$("audioPair").value,renderer:$("audioRenderer").value,pacing:$("audioPacing").value,sink:$("audioSink").value,
 queue_frames:Number($("audioQueue").value),queue_probe:$("audioProbe").checked,tone_dbfs:Number($("audioLevel").value),
 max_volume:100,capture:$("audioCapture").checked,receiver_log:$("audioLog").checked,refresh_log:$("audioFresh").checked,confirm:true};
 if(req.join_mode==="modern"&&!audioSetup?.modern_join_available)throw Error("Update the Master V2 checkout first.");
 if(req.pcm_header==="divide10"){
  if(!audioSetup?.pcm_header_available||!audioSetup?.full_volume_available)throw Error("Update Master V2 first to remove the old volume ceiling.");
  if((req.sample_rate===48000||req.seconds>30)&&!audioSetup?.pcm_header_extended_available)throw Error("Update Master V2 for 48 kHz or marker tests longer than 30 seconds.");
  if(req.codec!=="pcm"||![44100,48000].includes(req.sample_rate)||req.seconds>120||req.tone_dbfs!==-26||req.renderer!=="precise"||req.pacing!=="absolute"||!req.capture)throw Error("Divide-by-10 marker requires 44.1/48 kHz PCM, precise/absolute, at most 120 seconds, -26 dBFS and PCAP.");
 }
 const headerNote=req.pcm_header==="divide10"?" Experimental wire marker "+(req.sample_rate/10)+"; actual PCM stays "+req.sample_rate+".":"";
 if(!confirm("Play a "+req.seconds+" second diagnostic tone on "+name+"? Confirm the player is standalone and at a comfortable volume. The test changes temporary group membership."+headerNote))return;
 const r=await api("audio-tests/start",req);
 await audioLoad(r.id);
})};
function multiOptions(){
 const v5=$("multiEngine").value==="v5"&&audioSetup?.v5_available;
 const v4=$("multiEngine").value==="v4"&&audioSetup?.v4_available;
 const v6=$("multiEngine").value==="v6"&&audioSetup?.v6_available;
 const v7=$("multiEngine").value==="v7"&&audioSetup?.v7_available;
 const input=v4||v6||v7;
 const dsp=input||v5;
 for(const o of $("multiSeconds").options||[])o.disabled=Number(o.value)>120&&!v5&&!v6&&!v7;
 if(Number($("multiSeconds").value)>120&&!v5&&!v6&&!v7)$("multiSeconds").value="120";
 for(let i=0;i<8;i++){$("multiDelay"+i).disabled=!!v5;if(v5)$("multiDelay"+i).value="0";}
 if(!input)$("multiSource").value="test";
 $("multiSource").disabled=!input;
 $("multiDSP").hidden=!dsp;
 $("multiMatrixPanel").hidden=!dsp||!audioSetup?.matrix_available;
 for(const p of multiPairs)for(let side=0;side<2;side++)for(let i=0;i<8;i++)$("matrix-"+p+"-"+side+"-"+i).disabled=!dsp||!audioSetup?.matrix_available;
 matrixPreview();
 const external=input&&$("multiSource").value!=="test";
 const live=v7&&$("multiSource").value==="live";
 $("multiV7").hidden=!v7;
 const sweep=v7&&audioSetup?.latency_sweep_available;
 $("multiNativeQueueLabel").hidden=!sweep;
 $("multiNativeQueue").disabled=!sweep;
 for(const o of $("multiNativeQueue").options||[])if(o.value==="1024")o.disabled=!sweep||!audioSetup?.queue_1024_available;
 if($("multiNativeQueue").value==="1024"&&!audioSetup?.queue_1024_available)$("multiNativeQueue").value="8192";
 for(const o of $("multiPrebuffer").options||[])o.disabled=Number(o.value)<8&&!sweep;
 if(!sweep){
  if(Number($("multiPrebuffer").value)<8)$("multiPrebuffer").value="32";
  $("multiNativeQueue").value="8192";
 }
 $("multiBackendLabel").hidden=!live;
 for(const o of $("multiBackend").options||[])o.disabled=(o.value==="alsa"&&!audioSetup?.alsa_capture_available)||(o.value==="pipewire"&&!audioSetup?.pipewire_capture_available);
 if(!["fifo","fixture","alsa","pipewire","pulse-monitor","pulse-multichannel"].includes($("multiBackend").value))$("multiBackend").value="fifo";
 if(( $("multiBackend").value==="alsa"&&!audioSetup?.alsa_capture_available)||( $("multiBackend").value==="pipewire"&&!audioSetup?.pipewire_capture_available))$("multiBackend").value="fifo";
 const canRotate=v7&&audioSetup?.rotation_available&&($("multiSource").value==="media"||live);
 $("multiRotationLabel").hidden=!canRotate;
 if(!canRotate|| (live&&["fixture","pulse-multichannel"].includes($("multiBackend").value)))$("multiRotation").value="off";
 const rotating=canRotate&&["pairs","channels"].includes($("multiRotation").value);
 $("multiRotationSecondsLabel").hidden=!rotating;
 for(const o of $("multiBackend").options||[])if(o.value==="pulse-monitor")o.disabled=!rotating||!audioSetup?.pulse_monitor_available;else if(o.value==="pulse-multichannel")o.disabled=!audioSetup?.pulse_multichannel_available;
 if(live&&$("multiBackend").value==="pulse-multichannel"&&!audioSetup?.pulse_multichannel_available)$("multiBackend").value="fifo";
 if(live&&$("multiBackend").value==="pulse-monitor"&&(!rotating||!audioSetup?.pulse_monitor_available))$("multiBackend").value="fifo";
 const direct=live&&$("multiBackend").value!=="fifo";
 const capture=direct&&$("multiBackend").value!=="fixture";
 $("multiCaptureLabel").hidden=!capture;
 $("multiCaptureTarget").required=!!capture;
 $("multiInputLabel").hidden=!external||direct;
 $("multiPattern").disabled=external&&!(live&&$("multiBackend").value==="fixture");
 $("multiInputName").required=!!external&&!direct;
 $("multiInputNote").textContent=rotating?(
   ($("multiSource").value==="media"?"Local WAV/FLAC in "+audioSetup.input_directory+"; decoded to 48 kHz stereo. Choose a duration within the file.":direct?($("multiBackend").value==="pulse-monitor"?"Play radio/music in a local player and enter its explicit .monitor source (pactl list sources short).":"Explicit stereo local capture target."):"Stereo 48 kHz S16LE FIFO in "+audioSetup.input_directory+"; start writer before join.")+
   " · −18 dB source trim, no LFE test, no fade or group changes during handoffs. Select the Listening rotation matrix; zero gains/delays for a baseline."):direct?(capture?"Explicit eight-channel local capture target; verify FL FR C LFE SL SR HL HR order and level. The audio graph may convert formats. No automatic drift correction.":"Independent realtime diagnostic process, no terminal or FIFO needed. Compare input lead and delivery timing; change one buffer at a time. Neither input prebuffer nor virtual renderer queue measures acoustic latency."):external?("Local input directory: "+audioSetup.input_directory+" · 48 kHz, eight channels in FL FR C LFE SL SR HL HR order. FIFO: start writer before the join barrier; no resampling or automatic remapping. External audio may be full scale."):v5?"V5: repeated 8 s diagnostic, uninterrupted clock; zero delay, local large PCAPs, compact ZIP.":v7?"V7: bounded shared-clock run; selectable input prebuffer, no seamless reconnect.":v6?"V6: bounded ring, live/fixed file or test signal; compact ZIP and exact byte verification.":"Test tones; gain and delay are optional in V4.";
}
$("multiEngine").onchange=multiOptions;
$("multiSource").onchange=multiOptions;
$("multiBackend").onchange=multiOptions;
$("multiRotation").onchange=multiOptions;
$("multiForm").onsubmit=e=>{e.preventDefault();run("Starting multichannel PCM…",async()=>{
 if(!audioSetup?.multi_available||!audioSetup?.enabled)throw Error("Enable audio tests and update Master first.");
 const targets=multiPairs.map(pair=>({pair,ip:$("multi-"+pair).value,join_mode:$("multi-join-"+pair).value,header:$("multi-header-"+pair).value})).filter(t=>t.ip);
 if(!targets.length||new Set(targets.map(t=>t.ip)).size!==targets.length)throw Error("Select distinct receivers for at least one pair.");
 const engine=$("multiEngine").value;
 if(engine==="v7"&&!audioSetup.v7_available)throw Error("Update Master for V7.");
 if(engine==="v6"&&!audioSetup.v6_available)throw Error("Update Master for V6.");
 if(engine==="v5"&&!audioSetup.v5_available)throw Error("Update Master for V5.");
 if(engine==="v4"&&!audioSetup.v4_available)throw Error("Update Master for V4.");
 const source=["v4","v6","v7"].includes(engine)?$("multiSource").value:"test";
 const req={targets,seconds:Number($("multiSeconds").value),pattern:$("multiPattern").value,receiver_log:$("multiLogs").checked,confirm:true,engine,source};
 if(["v4","v5","v6","v7"].includes(engine)){
  req.gain_db=Array.from({length:8},(_,i)=>Number($("multiGain"+i).value));
  req.delay_ms=Array.from({length:8},(_,i)=>Number($("multiDelay"+i).value));
  if(audioSetup.matrix_available){
   req.matrix=matrixInput();
   if(Object.values(req.matrix).flat(2).some(w=>!Number.isFinite(w)||Math.abs(w)>1))throw Error("Matrix coefficients must be finite values from −1 to 1.");
  }
  if(engine==="v7"){
   req.prebuffer_blocks=Number($("multiPrebuffer").value||32);
   if(audioSetup.latency_sweep_available)req.native_queue_frames=Number($("multiNativeQueue").value||8192);
   req.live_backend=source==="live"?$("multiBackend").value:"fifo";
   if(audioSetup.rotation_available&&["pairs","channels"].includes($("multiRotation").value)&&["live","media"].includes(source)){
    req.rotation_mode=$("multiRotation").value;
    req.rotation_seconds=Number($("multiRotationSeconds").value||2);
    const slots=req.rotation_mode==="pairs"?targets.length:targets.reduce((n,t)=>n+(t.pair==="center-sub"?1:2),0);
    if(slots<2||req.rotation_seconds>=req.seconds)throw Error("Choose at least two slots and an interval shorter than the run.");
   }
   if(["alsa","pipewire","pulse-monitor","pulse-multichannel"].includes(req.live_backend))req.capture_target=$("multiCaptureTarget").value.trim();
  }
  if(source!=="test"&&(!req.live_backend||req.live_backend==="fifo"))req.input_name=$("multiInputName").value.trim();
 }
 if(!confirm("Start "+engine.toUpperCase()+" shared-clock PCM on "+targets.length+" standalone owned receiver(s)? Current playback can be replaced. Check volume first; "+(req.rotation_mode?"rotation source is attenuated by 18 dB before DSP.":"external input may be full scale.")))return;
 const r=await api("audio-tests/start-multi",req);
 await audioLoad(r.id);
})};
$("audioRefetch").onclick=()=>run("Fetching a later receiver syslog (bounded retries)…",async()=>{
 const id=audioCurrent?.id,pair=$("audioRefetchPair").value;
 if(!id||!audioCurrent.sender_started||!pair||["queued","running"].includes(audioCurrent.status))throw Error("Select a finished run and receiver.");
 if(!confirm("Request another diagnostic archive from "+pair+"? Original logs will be kept. The later log may include unrelated sessions."))return;
 const result=await api("audio-tests/runs/"+id+"/refetch-log",{pair,confirm:true});
 if(audioCurrent?.id===id)audioRender(result);
});
$("audioStop").onclick=()=>run("Requesting test stop…",async()=>{
 const info=await api("audio-tests/info");if(!info.active)throw Error("No running audio test.");
 if(!confirm("Stop the active diagnostic tone and finish partial evidence? Check grouping in WiiM Home afterwards."))return;
 await api("audio-tests/runs/"+info.active+"/stop",{});await audioLoad(info.active);
});
$("audioSummary").onclick=()=>run("Preparing compact diagnostic download…",async()=>{
 if(!audioCurrent?.files?.includes("summary.zip"))throw Error("Wait for the compact summary.");
 if(confirm("Download aggregate diagnostics? Includes private local device names and IPs; no raw captures or syslogs.")){
  const a=el("a");a.href="/api/audio-tests/runs/"+audioCurrent.id+"/files/summary.zip";a.download="openwiim-summary-"+audioCurrent.id+".zip";document.body.append(a);a.click();a.remove();
 }
});
$("audioBundle").onclick=()=>run("Preparing evidence download…",async()=>{
 if(!audioCurrent?.files?.includes("evidence.zip"))throw Error("Wait for the evidence bundle to finish.");
 if(confirm("Download ZIP with local packet capture, logs, reports and private network metadata?")){
  const a=el("a");a.href="/api/audio-tests/runs/"+audioCurrent.id+"/files/evidence.zip";a.download="openwiim-test-"+audioCurrent.id+".zip";document.body.append(a);a.click();a.remove();
 }
});

$("export").onclick=e=>{if(!confirm("Export contains raw responses, device addresses and potentially private data. Download locally?"))e.preventDefault()};
run("Loading workspace…",async()=>{let info=await api("info");catalog=info.catalog;experimental=info.experimental;groupControl=!!info.group_control;playerControl=!!info.player_control||groupControl;heightControl=groupControl&&!!info.height_control;profileWrite=heightControl&&!!info.profile_write;$("heightCreatePanel").hidden=!profileWrite;$("heightWriteNotice").hidden=profileWrite;$("controlNotice").textContent=groupControl?(heightControl?"Group Control enabled. Experimental saved height pair (13) activation enabled; independent height audio not verified.":"Group Control enabled. Activate existing verified profiles. For role 13, set OPENWIIM_HEIGHT_CONTROL=1."):"Group Control disabled. Set OPENWIIM_GROUP_CONTROL=1 to enable."; $("version").textContent="v"+info.version;$("mode").textContent=experimental?"Experimental enabled":groupControl?"Group control":"Read-only";$("experiment").hidden=!experimental;fill($("knownCommand"),catalog.map(c=>[c.command,c.command+" — "+c.description]));resultRows();await loadDevices();await loadSnapshots()});

// Local service maintenance. No background fetches or arbitrary commands.
let systemRevision=null,masterRevision=null,systemSnapshot=null;
function syncUpdateButtons(){
 const s=systemSnapshot,m=s?.master;
 $("systemCheck").disabled=!s?.enabled||s.busy||busy;
 $("systemUpdate").disabled=!systemRevision||!s?.enabled||s.busy||busy;
 $("masterCheck").disabled=!m?.enabled||!m?.available||s.busy||busy;
 $("masterUpdate").disabled=!masterRevision||!m?.enabled||!m?.available||s.busy||busy;
}
async function systemLoad(){
 systemSnapshot=await api("system/status");const s=systemSnapshot;
 $("systemVersion").textContent="v"+s.version+(s.head?" · "+s.head.slice(0,12):"")+(s.branch?" · "+s.branch:"");
 systemRevision=null;masterRevision=null;
 $("systemUpdateStatus").textContent=s.enabled?"Ready to check the main branch.":"UI updates disabled. Set OPENWIIM_SELF_UPDATE=1 on the authenticated non-root systemd service (Restart=always).";
 const m=s.master;
 $("masterVersion").textContent=m?.head?m.head.slice(0,12)+(m.branch?" · "+m.branch:""):"Checkout unavailable";
 $("masterUpdateStatus").textContent=!m?.available?"Master V2 checkout not found.":!m.enabled?"UI updates disabled.":s.busy?"Wait for active operation to finish.":"Ready to check experiment/master-v2.";
 $("systemLogView").disabled=!s.service_log_available;
 syncUpdateButtons();
}
function showLog(prefix,data){
 $(prefix+"Text").textContent=data.lines.join("\n")||"No matching lines.";
 $(prefix==="audioLog"?"audioLogViewNote":prefix+"Note").textContent="Showing "+data.lines.length+" of "+data.matches+" matching lines · scanned "+data.scanned_bytes+" bytes"+(data.truncated?" · bounded view":"");
}
$("audioLogView").onclick=()=>run("Reading saved test log…",async()=>{
 const id=audioCurrent?.id,name=$("audioLogFile").value;if(!id||!name)throw Error("Select a completed run and text log.");
 const result=await api("audio-tests/runs/"+id+"/logs/"+encodeURIComponent(name)+"?q="+encodeURIComponent($("audioLogQuery").value)+"&limit="+Number($("audioLogLimit").value||250));
 if(audioCurrent?.id===id&&$("audioLogFile").value===name)showLog("audioLog",result);
});
// Audio log note uses a separate status element from the receiver-log fetch controls.
$("systemLogView").onclick=()=>run("Reading service log…",async()=>{
 showLog("systemLog",await api("system/log?q="+encodeURIComponent($("systemLogQuery").value)+"&limit="+Number($("systemLogLimit").value||250)));
});
$("systemCheck").onclick=()=>run("Checking official main branch…",async()=>{
 systemRevision=null;$("systemUpdate").disabled=true;
 try{
  const r=await api("system/check",{});systemRevision=r.can_update?r.candidate:null;
  $("systemUpdate").disabled=!systemRevision;
  $("systemUpdateStatus").textContent=r.state==="current"?"Already up to date.":r.state==="manual_dependencies"?"Update includes new dependencies. Install manually in the terminal.":"Update available: "+r.head.slice(0,12)+" → "+r.candidate.slice(0,12)+" ("+r.changed_files+" changed files).";
 }catch(e){$("systemUpdateStatus").textContent=e.message;throw e;}
});
$("systemUpdate").onclick=()=>run("Installing confirmed update…",async()=>{
 if(!systemRevision)throw Error("Check for updates first.");
 const revision=systemRevision;
 if(!confirm("Install OpenWiiM Lab revision "+revision.slice(0,12)+" and restart the service?"))return;
 $("systemCheck").disabled=true;$("systemUpdate").disabled=true;
 let r;
 try{r=await api("system/update",{revision,confirm:true});}
 catch(e){$("systemUpdateStatus").textContent=e.message;$("systemCheck").disabled=false;throw e;}
 systemRevision=null;systemSnapshot.busy=true;$("systemUpdateStatus").textContent="Update installed; waiting for the supervised service to restart…";
 for(let i=0;i<30;i++){
  await new Promise(resolve=>setTimeout(resolve,2000));
  try{const current=await api("system/status");if(current.instance!==r.instance&&current.head===revision){$("systemUpdateStatus").textContent="Restart verified. Reloading…";window.location.reload();return;}}catch(e){/* expected during restart */}
 }
 $("systemUpdateStatus").textContent="Restart not verified. Check systemctl status openwiim-lab and the service journal.";
 $("systemCheck").disabled=false;
});


$("masterCheck").onclick=()=>run("Checking Master V2 branch…",async()=>{
 masterRevision=null;
 try{
  const r=await api("system/master/check",{});masterRevision=r.can_update?r.candidate:null;
  $("masterUpdateStatus").textContent=r.state==="current"?"Already up to date.":r.state==="manual_dependencies"?"Dependency changes require a manual update.":"Update available: "+r.head.slice(0,12)+" → "+r.candidate.slice(0,12)+" ("+r.changed_files+" changed files).";
 }catch(e){$("masterUpdateStatus").textContent=e.message;throw e;}
});
$("masterUpdate").onclick=()=>run("Installing Master V2 update…",async()=>{
 if(!masterRevision)throw Error("Check Master V2 first.");
 const revision=masterRevision;
 if(!confirm("Install Master V2 revision "+revision.slice(0,12)+" from experiment/master-v2? No service restart."))return;
 masterRevision=null;
 try{
  const r=await api("system/master/update",{revision,confirm:true});
  if(r.state!=="updated"||r.head!==revision)throw Error("Master V2 revision not verified.");
  await systemLoad();
  if(systemSnapshot.master?.head!==revision)throw Error("Master V2 checkout verification failed.");
  $("masterUpdateStatus").textContent="Updated and verified. Next audio test uses "+revision.slice(0,12)+".";
 }catch(e){$("masterUpdateStatus").textContent=e.message;throw e;}
});
