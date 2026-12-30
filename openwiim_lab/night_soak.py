"""Bounded V7 buffer sweeps through the local Lab API; dry-run unless --run."""
import argparse
import csv
from datetime import datetime
import getpass
import json
import os
from pathlib import Path
import re
import shutil
import signal
import time
import zipfile

import httpx

from . import audio_tests, pcm_matrix

# One factor at a time, with an end-of-night reference rerun.
STEPS = (("reference",4,8192),("multi-reference",4,8192),
         ("input-2",2,8192),("input-1",1,8192),
         ("renderer-4096",4,4096),("reference-repeat",4,8192))
LOW_LATENCY_A=(("a-input1-q4096",1,4096),("b-input2-q2048",2,2048),
               ("c-input1-q2048",1,2048),("d-input1-q1024",1,1024))
PROFILES=("night","low-latency-a","low-latency-b")
ROLES=("front","center-sub","surround","height")
TERMINAL={"completed","failed","cancelled","interrupted"}
MAX_VOLUME=5


def plan(ips,seconds=3600,radio_monitor=None,multichannel_monitor=None,steps=None,
         profile="night",candidate_input=1,candidate_queue=4096):
    if profile not in PROFILES:raise ValueError("Unknown soak profile")
    if candidate_input not in (1,2,4) or candidate_queue not in (1024,2048,4096,8192):
        raise ValueError("Invalid candidate buffers")
    schedule=STEPS if profile=="night" else LOW_LATENCY_A if profile=="low-latency-a" else (
        ("e-reference",4,8192),("f-candidate",candidate_input,candidate_queue))
    if steps is None:steps=len(schedule)
    if not 1<=steps<=len(schedule):raise ValueError(f"Choose 1–{len(schedule)} steps for {profile}")
    if radio_monitor and profile!="night":raise ValueError("Use multichannel monitor for comparable low-latency phases")
    matrix=pcm_matrix.preset("theater")
    # Keep C only on L, as in the successful individual-rotation reference.
    matrix["center-sub"][1]=[0]*8
    targets=[dict(ip=ip,pair=pair,join_mode="modern",header="divide10") for ip,pair in zip(ips,ROLES)]
    if len(ips)!=4:raise ValueError("Four distinct receivers required")
    result=[]
    for i,(label,blocks,queue) in enumerate(schedule[:steps]):
        # A known stereo reference is optional. Same eight-channel source for all other comparisons.
        rotate=i==0 and radio_monitor is not None
        m=pcm_matrix.validate(matrix)
        if rotate:
            m["front"]=pcm_matrix.preset()["front"]  # no LFE in stereo rotation
        monitor=radio_monitor if rotate else multichannel_monitor
        backend="pulse-monitor" if rotate else "pulse-multichannel" if monitor else "fixture"
        # Fixture is generated at -26 dBFS; +8 dB reaches -18 dBFS maximum.
        # Stereo rotation already applies -18 dB internally; do not apply it twice.
        gain=0 if rotate else -18 if monitor else 8
        cfg=audio_tests.MultiSettings(targets=targets,seconds=seconds,pattern="continuous",
            engine="v7",source="live",receiver_log=True,confirm=True,max_volume=MAX_VOLUME,
            live_backend=backend,capture_target=monitor,rotation_mode="channels" if rotate else "off",
            rotation_seconds=1,prebuffer_blocks=blocks,native_queue_frames=queue,
            matrix=m,gain_db=[gain]*8,delay_ms=[0]*8)
        item=dict(label=label,request=cfg.model_dump(),source_level_note=
            "-18 dB source trim" if monitor else "diagnostic peak <= -18 dBFS before matrix")
        if profile!="night" and seconds>120:
            # Small preliminary run: keep all evidence, but only proceed to
            # the hour if sender, wire and virtual queues pass the smoke.
            smoke=label+"-smoke"
            result.append(dict(item,label=smoke,request=dict(item["request"],seconds=120),kind="smoke"))
            item.update(kind="soak",requires=smoke)
        result.append(item)
    return result


class Lab:
    def __init__(self,password):
        self.client=httpx.Client(base_url="http://127.0.0.1:23913/api/",auth=("lab",password),
            trust_env=False,follow_redirects=False,timeout=90)
    def call(self,path,payload=None):
        response=self.client.get(path) if payload is None else self.client.post(path,json=payload)
        if not response.is_success:
            raise RuntimeError(f"Lab {path}: HTTP {response.status_code}: {response.text[:400]}")
        return response.json()
    def close(self):self.client.close()


def write_json(path,value):
    tmp=path.with_suffix(".tmp")
    with tmp.open("w") as f:json.dump(value,f,indent=2);f.write("\n")
    os.replace(tmp,path)


def summarize(row,label):
    a=row.get("analysis") or {};s=a.get("sender") or {};r=a.get("routing") or {}
    samples=s.get("virtual_queue_samples") or []
    q=(samples or [{}])[-1];d=s.get("live_delivery") or {}
    queued=[x["queued"] for x in samples if type(x.get("queued")) is int]
    peers=r.get("receivers") or []
    return dict(label=label,id=row["id"],status=row["status"],settings=row.get("settings"),
        sender_pass=s.get("sender_pass"),wire_verified=r.get("verified"),
        peers=[dict(pair=p.get("pair"),verified=p.get("verified"),frames=p.get("frames"),
                    interval_ms=p.get("record_interval_ms"),minute_intervals=p.get("minute_record_interval_ms"),
                    tcp=p.get("tcp"),zero_receive_window_packets=p.get("zero_receive_window_packets")) for p in peers],
        virtual_empty_events=q.get("empty_events"),virtual_unserved_frames=q.get("unserved_frames"),
        sampled_queue_min_frames=min(queued) if queued else None,sampled_queue_max_frames=max(queued) if queued else None,
        max_peer_record_interval_ms=max((p.get("record_interval_ms",{}).get("max",0) or 0
            for p in peers if p.get("record_interval_ms")),default=None),
        live_delivery={k:v for k,v in d.items() if k!="samples"},
        local_clock_glitches=s.get("sender_local_stamp_glitches"),max_read_gap_ms=d.get("max_read_gap_ms"),
        max_poll_ns=q.get("max_poll_ns"),ring=s.get("ring"),cross_receiver_timing=r.get("cross_receiver_timing"),
        receiver_logs=a.get("receiver_logs"),warnings=row.get("warnings",[]),
        limitations="Wire and log evidence only; not acoustic output or DAC timing.")


def write_comparison(out,results):
    fields=("phase","attempt","label","kind","id","status","prebuffer_blocks","native_queue_frames","live_backend",
            "sender_pass","wire_verified","virtual_empty_events","virtual_unserved_frames",
            "local_clock_glitches","max_read_gap_ms","max_poll_ns","sampled_queue_min_frames","sampled_queue_max_frames",
            "max_peer_record_interval_ms","ring_backpressure_events",
            "all_peers_verified","zero_virtual_starvation","smoke_pass")
    tmp=out/"comparison.tmp"
    with tmp.open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for result in results:
            cfg=result.get("settings") or {}
            row={k:result.get(k) for k in fields}
            row.update({k:cfg.get(k) for k in ("prebuffer_blocks","native_queue_frames","live_backend")})
            row["ring_backpressure_events"]=(result.get("ring") or {}).get("producer_backpressure_events")
            row["all_peers_verified"]=len(result["peers"])==4 and all(p["verified"] is True for p in result["peers"])
            row["zero_virtual_starvation"]=result["virtual_unserved_frames"]==0 and result["virtual_empty_events"]==0
            writer.writerow(row)
    os.replace(tmp,out/"comparison.csv")


def ready(lab,targets,lower=False,wait_seconds=120):
    # No playback-state gate: a standalone player may report play/idle/stop.
    # Never ungroup an unrelated group or guess a recovery command.
    deadline=time.monotonic()+wait_seconds
    while True:
        info=lab.call("audio-tests/info")
        modes=[lab.call("groups",{"ip":t["ip"],"include_saved":False}).get("control_mode") for t in targets]
        if not info.get("active") and all(m=="ungrouped" for m in modes):break
        if time.monotonic()>=deadline:raise RuntimeError(f"Not all receivers became standalone: {modes}. Check WiiM Home.")
        time.sleep(5)
    for t in targets:
        p=lab.call("player/state",{"ip":t["ip"]})
        if p.get("mute")!=0 or type(p.get("volume")) is not int:
            raise RuntimeError(f'{t["pair"]}: muted or unreadable volume')
        if p["volume"]>MAX_VOLUME and lower:
            answer=lab.call("player/control",{"ip":t["ip"],"volume":MAX_VOLUME,"confirm":True})
            if not answer.get("verified"):raise RuntimeError(f'{t["pair"]}: volume write not verified')
            p=answer["state"]
        if not 0<=p["volume"]<=MAX_VOLUME or p.get("mute")!=0:
            raise RuntimeError(f'{t["pair"]}: set volume <= {MAX_VOLUME}% and unmute first')


def capture_budget(phase):
    return 4*audio_tests.long_capture_kb(phase["request"]["seconds"])*1024


def safety_stop(row):
    """Do not retry a stop, volume alarm or unsafe identity/topology preflight."""
    if row["status"] in ("cancelled","interrupted"):
        return True
    sender=(row.get("analysis") or {}).get("sender") or {}
    messages=" ".join(str(x) for x in [*row.get("warnings",[]),sender.get("error","")]).lower()
    return any(s in messages for s in (
        "volume guard","volume exceeds","volume limit","exceeds test limit",
        "volume changed","invalid volume","unreadable volume","muted",
        "unexpected devicename","unexpected receiver identity","receiver identity",
        "must be standalone","active followers","ungroup first"))


def smoke_pass(summary):
    return (summary["status"]=="completed" and summary["sender_pass"] is True
            and summary["wire_verified"] is True and len(summary["peers"])==4
            and all(p["verified"] is True for p in summary["peers"])
            and summary["virtual_empty_events"]==0 and summary["virtual_unserved_frames"]==0)


def finish_timestamp(value):
    """Same-day local wall time; do not silently schedule for tomorrow."""
    try:hour,minute=map(int,value.split(":"))
    except (ValueError,TypeError):raise argparse.ArgumentTypeError("Use HH:MM (local time)")
    if not 0<=hour<24 or not 0<=minute<60:raise argparse.ArgumentTypeError("Use HH:MM (local time)")
    now=datetime.now().astimezone()
    when=now.replace(hour=hour,minute=minute,second=0,microsecond=0).timestamp()
    if when<=time.time():raise argparse.ArgumentTypeError("Finish time must still be ahead today.")
    return when


def run(lab,phases,out,lower=False,retries=2,finish_by=None):
    if not phases or type(retries) is not int or not 0<=retries<=2:
        raise ValueError("Choose at least one phase and 0–2 retries.")
    info=lab.call("audio-tests/info")
    for capability in ("enabled","v7_available","latency_sweep_available","soak_volume_limit_available","capture_tool_available","rootfs_available"):
        if not info.get(capability):raise RuntimeError(f"Lab capability missing: {capability}")
    if any(p["request"]["native_queue_frames"]==1024 for p in phases) and not info.get("queue_1024_available"):
        raise RuntimeError("Update the Master checkout for 1024-frame queues.")
    if any(p["request"]["live_backend"]=="pulse-multichannel" for p in phases) and not info.get("pulse_multichannel_available"):
        raise RuntimeError("Update Master and Lab for eight-channel Pulse capture.")
    if any(p["request"]["live_backend"]=="pulse-monitor" for p in phases) and not info.get("pulse_monitor_available"):
        raise RuntimeError("Pulse capture unavailable.")
    dest=Path(info["input_directory"]).parent
    headroom=2*1024**3
    budgets=[capture_budget(p) for p in phases]
    need=headroom+sum(budgets)
    if shutil.disk_usage(dest).free<need:raise RuntimeError(f"Need {need/1024**3:.1f} GiB free for bounded full captures.")
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    results=[];active=None
    outcomes=[dict(phase=i,label=p["label"],status="pending",attempts=0) for i,p in enumerate(phases,1)]
    write_json(out/"plan.json",phases)
    write_json(out/"retry-policy.json",{"retries":retries,"reserve_future_phases":True,"headroom_bytes":headroom,"finish_by":finish_by})
    write_json(out/"phase-results.json",outcomes)
    try:
        for i,p in enumerate(phases,1):
            req=p["request"];outcome=outcomes[i-1]
            if p.get("requires") and not any(o["label"]==p["requires"] and o["status"]=="completed" for o in outcomes):
                outcome.update(status="skipped",reason="smoke_not_passed")
                write_json(out/"phase-results.json",outcomes)
                continue
            for attempt in range(1,retries+2):
                # Allow roughly 8 minutes for observed join/analysis/cleanup overhead.
                # This is a conservative planning estimate, not a hard real-time guarantee.
                if finish_by is not None and time.time()+req["seconds"]+480>finish_by:
                    outcome.update(status="skipped" if attempt==1 else "failed",reason="finish_by_budget")
                    print(f"Step {i}: not enough time before requested finish; leaving receivers free.",flush=True)
                    break
                # Reserve enough capture space for every remaining first attempt.
                required=headroom+sum(budgets[i-1:])
                if shutil.disk_usage(dest).free<required:
                    if attempt==1:raise RuntimeError("Insufficient capture space for remaining phases.")
                    outcome.update(status="failed",reason="retry_budget_exhausted")
                    print(f"Step {i}: retry skipped to preserve capture space for later phases.",flush=True)
                    break
                ready(lab,req["targets"],lower=lower and i==1 and attempt==1)
                if finish_by is not None and time.time()+req["seconds"]+480>finish_by:
                    outcome.update(status="skipped" if attempt==1 else "failed",reason="finish_by_budget")
                    print(f"Step {i}: finish budget exhausted during preflight.",flush=True)
                    break
                outcome.update(status="running",attempts=attempt)
                write_json(out/"phase-results.json",outcomes)
                print(f"Step {i}/{len(phases)} attempt {attempt}/{retries+1}: {p['label']} · {req['prebuffer_blocks']} blocks · {req['native_queue_frames']} frames",flush=True)
                row=lab.call("audio-tests/start-multi",req)
                rid=row["id"]
                if not re.fullmatch(r"[a-f0-9]{32}",rid):raise RuntimeError("Invalid run ID")
                active=rid
                write_json(out/"active.json",{"id":active,"step":i,"attempt":attempt})
                deadline=time.monotonic()+req["seconds"]+1200
                while True:
                    row=lab.call("audio-tests/runs/"+active)
                    if row["status"] in TERMINAL and "summary.zip" in row.get("files",[]):break
                    if finish_by is not None and time.time()>=finish_by:
                        raise RuntimeError("Requested wall-clock finish reached; stopping active run.")
                    if row["status"]=="interrupted" or time.monotonic()>deadline:
                        raise RuntimeError("Run interrupted, timed out, or summary missing")
                    time.sleep(10)
                summary=summarize(row,p["label"])
                summary.update(phase=i,attempt=attempt,kind=p.get("kind","soak"))
                if p.get("kind")=="smoke":summary["smoke_pass"]=smoke_pass(summary)
                results.append(summary);write_json(out/"results.json",results);write_comparison(out,results)
                # Retain every attempt. Raw evidence always stays in the Lab.
                source=dest/"audio-tests"/active/"summary.zip"
                if source.is_file() and not source.is_symlink():
                    shutil.copyfile(source,out/f"{i:02d}-{p['label']}-attempt-{attempt:02d}.zip")
                print(json.dumps({k:summary[k] for k in ("status","wire_verified","virtual_unserved_frames","local_clock_glitches")}),flush=True)
                active=None;(out/"active.json").unlink(missing_ok=True)
                if safety_stop(row):
                    outcome.update(status="aborted",reason="safety_or_manual_stop")
                    raise RuntimeError("Safety stop or interrupted/cancelled run; stopping sweep. Inspect evidence.")
                if row["status"]=="completed" and (p.get("kind")!="smoke" or summary["smoke_pass"]):
                    outcome.update(status="completed")
                    break
                outcome.update(status="failed",reason="attempts_exhausted" if attempt==retries+1 else "retry_pending")
                write_json(out/"phase-results.json",outcomes)
                if attempt<=retries:print("Phase failed; checking standalone topology and volume before retry.",flush=True)
            if outcome["status"]=="completed":outcome.pop("reason",None)
            write_json(out/"phase-results.json",outcomes)
            if outcome["status"]=="failed":print(f"Step {i} failed; moving to next phase after safety checks.",flush=True)
        # Allow group expiry after last phase as well; do not change any profile.
        ready(lab,phases[-1]["request"]["targets"])
        return all(o["status"]=="completed" for o in outcomes)
    finally:
        if active:
            try:lab.call("audio-tests/runs/"+active+"/stop",{})
            except Exception as exc:print(f"Stop request failed: {exc}; check UI",flush=True)
        for o in outcomes:
            if o["status"]=="running" or o.get("reason")=="retry_pending":
                o.update(status="aborted",reason="sweep_interrupted_or_preflight_failed")
        write_json(out/"phase-results.json",outcomes)
        with zipfile.ZipFile(out/"night-summary.zip","w",zipfile.ZIP_DEFLATED) as z:
            for p in sorted(out.glob("*.json")):z.write(p,p.name)
            if (out/"comparison.csv").is_file():z.write(out/"comparison.csv","comparison.csv")
            for p in sorted(out.glob("[0-9][0-9]-*.zip")):z.write(p,p.name)
        print(f"Results: {out} (raw PCAPs remain in Lab)",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for role in ROLES:parser.add_argument("--"+("center" if role=="center-sub" else role),required=True)
    parser.add_argument("--seconds",type=int,default=3600,help="Seconds per step; 120 for smoke test")
    parser.add_argument("--profile",choices=PROFILES,default="night")
    parser.add_argument("--steps",type=int,choices=range(1,7),help="Configurations in selected profile (default all)")
    parser.add_argument("--candidate-input",type=int,choices=(1,2,4),default=1,help="Part B candidate input blocks")
    parser.add_argument("--candidate-queue",type=int,choices=(1024,2048,4096,8192),default=4096,help="Part B candidate virtual queue frames")
    parser.add_argument("--finish-by",type=finish_timestamp,help="Same-day local HH:MM: reserve 8 minutes overhead before starting a run; stop active run at deadline")
    parser.add_argument("--retries",type=int,choices=range(3),default=2,help="Retries after failed phase (default 2; safety stops are not retried)")
    parser.add_argument("--radio-monitor",help="Optional stereo monitor for first step")
    parser.add_argument("--multichannel-monitor",help="Optional explicit eight-channel monitor for other steps")
    parser.add_argument("--run",action="store_true",help="Actually play test audio")
    parser.add_argument("--lower-volume",action="store_true",help="Lower receivers above 5%% before first attempt only; never raise or restore")
    parser.add_argument("--output",type=Path,default=Path.home()/"night-soak-results"/time.strftime("%Y%m%d-%H%M%S"))
    args=parser.parse_args()
    phases=plan([args.front,args.center,args.surround,args.height],args.seconds,args.radio_monitor,args.multichannel_monitor,args.steps,args.profile,args.candidate_input,args.candidate_queue)
    if not args.run:
        print(json.dumps(phases,indent=2));return
    os.umask(0o077)
    def stop(signum,frame):raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    lab=Lab(os.environ.get("OPENWIIM_PASSWORD") or getpass.getpass("OpenWiiM Lab password: "))
    try:
        if not run(lab,phases,args.output,args.lower_volume,args.retries,args.finish_by):raise SystemExit(1)
    finally:lab.close()


if __name__=="__main__":main()
