#!/usr/bin/env python3
"""Experimental one-clock, independent stereo pair PCM transmission to owned devices."""
import argparse
import array
import concurrent.futures
import fcntl
import hashlib
import importlib.util
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("mv2", HERE/"master-v2.py")
v2=importlib.util.module_from_spec(spec)
spec.loader.exec_module(v2)
ROLES={"front":None,"center-sub":3,"surround":10,"height":13}
RATE=48000
FINAL=re.compile(r"MV3_ROUTE_FINAL index=(\d+) pcm=(\d+) meta=(\d+) pending=(\d+)")
QUEUE=re.compile(r"VPCM write=(\d+) frames=(\d+) queued=(\d+) empty_events=(\d+) unserved_frames=(\d+) max_poll_ns=(\d+)")


def config(raw):
    if not isinstance(raw,dict) or set(raw)-{"master","seconds","pattern","targets"}:
        raise ValueError("Invalid multichannel configuration")
    master=v2.is_local_private(raw["master"])
    seconds=raw.get("seconds",16)
    if type(seconds) is not int or seconds not in range(8,121,8):
        raise ValueError("Duration must be a multiple of 8 seconds, 8–120")
    pattern=raw.get("pattern","sequence")
    if pattern not in ("sequence","continuous"):
        raise ValueError("Invalid test pattern")
    targets=raw["targets"]
    if not isinstance(targets,list) or not 1<=len(targets)<=4:
        raise ValueError("Choose 1–4 distinct pairs and receivers")
    seen=set(); pairs=set(); output=[]
    for t in targets:
        if not isinstance(t,dict) or set(t)!={"pair","ip","name","join_mode","scheme","header"}:
            raise ValueError("Invalid target fields")
        ip=v2.is_local_private(t["ip"]); pair=t["pair"]
        if ip==master or ip in seen or pair not in ROLES or pair in pairs:
            raise ValueError("Duplicate receiver/pair, invalid pair or master IP")
        if not isinstance(t["name"],str) or not 1<=len(t["name"])<=128:
            raise ValueError("Invalid device name")
        if t["scheme"] not in ("http","https") or t["join_mode"] not in ("legacy","modern"):
            raise ValueError("Invalid API/join mode")
        if t["join_mode"]=="modern" and t["scheme"]!="https":
            raise ValueError("Modern join requires HTTPS")
        if t["header"] not in ("native","divide10"):
            raise ValueError("Invalid PCM header")
        output.append(dict(t,ip=ip)); seen.add(ip); pairs.add(pair)
    return dict(master=master,sample_rate=RATE,seconds=seconds,pattern=pattern,
                targets=output,tone_dbfs=-26,queue_frames=8192)


def generate(path,seconds,pattern):
    """Eight-channel interleaved S16LE. One channel per second, repeated every 8 s.
    Continuous mode plays separate single-frequency diagnostic signals."""
    hz=[f for r in v2.ROUTES.values() for f in r[4:]]
    peak=round(32767*10**(-26/20))
    # Tile one exact second, frequencies are integer-Hz. Fade sequence slots.
    single=[array.array("h",(round(peak*min(1,i/1440,(RATE-i-1)/1440)*
             math.sin(2*math.pi*f*i/RATE)) for i in range(RATE))) for f in hz]
    continuous=[array.array("h",(round(peak*math.sin(2*math.pi*f*i/RATE))
                for i in range(RATE))) for f in hz] if pattern=="continuous" else None
    blocks=[]
    for ch in range(8 if pattern=="sequence" else 1):
        a=array.array("h")
        for i in range(RATE):
            a.extend((single[j][i] if j==ch else 0 for j in range(8))
                     if pattern=="sequence" else (b[i] for b in continuous))
        if sys.byteorder!="little": a.byteswap()
        blocks.append(a.tobytes())
    with path.open("xb") as f:
        for i in range(seconds): f.write(blocks[i%len(blocks)])


def prepare(cfg,work,result):
    source=work/"eight.pcm"
    generate(source,cfg["seconds"],cfg["pattern"])
    bridge=work/"bridge"
    route=v2.route_pcm(source,bridge,RATE)
    source.unlink()
    # Native A31 must see a continuous diagnostic carrier, independent of
    # channel selection. Evidence (13): all four exact prefixes stopped
    # at record 94, the first wholly silent record of the old front carrier.
    # A31's exact reaction to silence was not captured; avoid that condition
    # while keeping strict validation and the real routed output unchanged.
    v2.make_tone(bridge/"carrier.pcm",RATE,cfg["seconds"],-26,"front")
    shutil.copyfile(bridge/"carrier.pcm",work/"test.pcm")
    def digest(p):
        with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
    result["carrier"]={"type":"continuous-front-diagnostic","sha256":digest(bridge/"carrier.pcm"),
                       "bytes":route["bytes_per_pair"]}
    result["routes"]=[dict(t,role=ROLES[t["pair"]],channels=list(v2.ROUTES[t["pair"]][:2]),
                           expected_sha256=digest(bridge/(t["pair"]+".pcm")),
                           expected_bytes=route["bytes_per_pair"],wire_rate=RATE//10 if t["header"]=="divide10" else RATE)
                      for t in cfg["targets"]]
    header=['#define MV3_COUNT '+str(len(cfg["targets"])),
            '#define MV3_BYTES '+str(route["bytes_per_pair"]),
            'static const struct { unsigned ip; const char *path; unsigned marker; } mv3_config[] = {']
    for t in result["routes"]:
        ip=int.from_bytes(ipaddress.IPv4Address(t["ip"]).packed,"little")
        header.append('{%du,"/pcm-bridge/%s.pcm",%du},'%(ip,t["pair"],t["wire_rate"]))
    (work/"mv3_config.h").write_text("\n".join(header+["};",""]))
    return bridge


def receiver_base(t):
    b=v2.baseline()
    if t["scheme"]=="http": b.api=v2.legacy_api
    return b


def preflight(t):
    b=receiver_base(t)
    return v2.preflight(b,t["ip"],t["name"],"getPlayerStatusEx" if t["scheme"]=="https" else "getPlayerStatus")


def acquire_group(t,master):
    b=receiver_base(t)
    answer=b.api(t["ip"],v2.join_command(master,t["join_mode"]))
    return v2.join_result(answer)


def run(cfg,work,result,root,prepare_fn=prepare,before_release=None):
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as local:
        local.bind((cfg["master"],0))
    targets=cfg["targets"]
    volumes=[preflight(t) for t in targets]
    if any(v>cfg.get("max_volume",100) for v in volumes):
        raise RuntimeError("Receiver volume exceeds the explicitly requested test limit")
    result["initial_volumes"]=volumes
    result["advertised_master_volume"]=min(volumes)
    bridge=prepare_fn(cfg,work,result)
    b=v2.baseline()
    args=SimpleNamespace(codec="pcm",sample_rate=RATE,bitrate=None,pacing="absolute",
          pcm_header="divide10",renderer="precise",sink="discard",queue_probe=True,
          queue_frames=cfg["queue_frames"],seconds=cfg["seconds"],tone_dbfs=-26,pair="front",master=cfg["master"])
    if "periodic_bytes" in result:args.periodic_bytes=result["periodic_bytes"]
    tools,exe=v2.build(b,args,work,root,min(volumes),router=True)
    proc=None; thread=None; ready=threading.Event()
    lines=set(); finals={}; points=[]; queues=[]; glitches=0; router_failures=[]
    telemetry={"input_samples":0,"queue_samples":0,"max_abs_input_residual_ms":0,"max_abs_accepted_sample_residual_ms":0}
    try:
        # Same fixed ports, native instance and clock as V2; one independent socket per receiver.
        cmd=[tools["timeout"],"--foreground",f'{cfg["seconds"]+95}s',
             tools["bwrap"],"--unshare-all","--share-net","--die-with-parent","--new-session",
             "--ro-bind",str(root),"/guest","--ro-bind",str(Path(tools["qemu-mipsel"]).resolve()),"/qemu-mipsel",
             "--ro-bind",str(exe),"/probe","--ro-bind",str(work/"overlay"),"/overlay",
             "--ro-bind",str(bridge),"/pcm-bridge","--proc","/proc","--dev","/dev",
             "--tmpfs","/tmp","--dir","/var/run","--","/qemu-mipsel","-L","/guest",
             "-E","LD_LIBRARY_PATH=/overlay:/guest/system/workdir/lib:/guest/lib","/probe"]
        if result.get("ring_bytes"):
            # Only the ACK directory is writable within the guest. The
            # firmware, carrier, ring and producer watermark remain read-only.
            i=cmd.index("--proc")
            cmd[i:i]=["--bind",str(work/"acks"),"/pcm-acks"]
        proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace",
                              bufsize=1,start_new_session=True)
        def relay():
            nonlocal glitches
            for line in proc.stdout:
                print(line,end="",flush=True)
                for marker in ("WMRM INIT OK","MV2_HEADER_INIT OK","PCM WRITE OK",
                               "ENCODER MODE 0","ENCODER MODE NOT ZERO","MV3_FAIL","MV2_HEADER_FAIL"):
                    if marker in line: lines.add(marker)
                if "MV3_FAIL" in line and len(router_failures)<16:
                    router_failures.append(line.strip()[:400])
                if "WMRM INIT OK" in line: ready.set()
                if "Stamp Glitch Detect" in line: glitches+=1
                m=FINAL.search(line)
                if m:
                    i,p,meta,pending=map(int,m.groups())
                    finals[i]=dict(pcm_records=p,metadata_records=meta,pending_bytes=pending)
                pt=v2.parse_input(line,RATE)
                if pt:
                    telemetry["input_samples"]+=1
                    telemetry["max_abs_input_residual_ms"]=max(telemetry["max_abs_input_residual_ms"],abs(pt["input_residual_ms"]))
                    if pt["kind"]!="final":
                        telemetry["max_abs_accepted_sample_residual_ms"]=max(telemetry["max_abs_accepted_sample_residual_ms"],abs(pt["input_residual_ms"]))
                    if len(points)<1000: points.append(pt)
                    else: points[-1]=pt
                q=QUEUE.search(line)
                if q:
                    item=dict(zip(("write","frames","queued","empty_events","unserved_frames","max_poll_ns"),map(int,q.groups())))
                    telemetry["queue_samples"]+=1
                    if len(queues)<1000: queues.append(item)
                    else: queues[-1]=item
        thread=threading.Thread(target=relay,daemon=True);thread.start()
        if not ready.wait(8) or "MV2_HEADER_INIT OK" not in lines:
            raise RuntimeError("Master init failed; no join")
        time.sleep(2)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            if list(pool.map(preflight,targets))!=volumes:
                raise RuntimeError("Receiver volume changed during build")
            result["join_attempted"]=True
            def join(t):
                try: return acquire_group(t,cfg["master"])
                except Exception as e: return {"join_ack_ok":False,"error_type":type(e).__name__}
            # Join sequentially to avoid competing simultaneous native registration.
            acks=[join(t) for t in targets]
        result["joins"]=acks
        if not all(a["join_ack_ok"] for a in acks):
            raise RuntimeError("Not every receiver acknowledged join; playback not released")
        # A successful ACK alone is not proof of group membership. Require each
        # named receiver to report a slave state before starting the timeline.
        deadline=time.monotonic()+12
        def grouped(t):
            try:
                status=json.loads(receiver_base(t).api(t["ip"],"getStatusEx"))
                if str(status.get("group"))!="1": return False
                # Check the master where firmware exposes meaningful identity fields.
                ip=status.get("master_ip")
                uid=status.get("master_uuid")
                return (ip in (None,"","0.0.0.0",cfg["master"]) and
                        (not uid or str(uid).upper()==v2.MASTER_UUID))
            except Exception:
                return False
        while True:
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                confirmed=list(pool.map(grouped,targets))
            result["group_readback"]=confirmed
            if all(confirmed): break
            if time.monotonic()>=deadline or proc.poll() is not None:
                raise RuntimeError("Not every receiver reported a slave state; playback not released")
            time.sleep(.5)
        if before_release is not None: before_release()
        (bridge/"start").touch()
        result["playback_released"]=True
        rc=proc.wait(timeout=cfg["seconds"]+50)
        thread.join(timeout=3)
        result["exit_code"]=rc
        final=next((x for x in reversed(points) if x["kind"]=="final"),{})
        expected=RATE*cfg["seconds"]//1024
        result["sender_pass"]=bool(rc==0 and not thread.is_alive() and
            {"PCM WRITE OK","ENCODER MODE 0"}<=lines and
            not ({"MV3_FAIL","MV2_HEADER_FAIL","ENCODER MODE NOT ZERO"}&lines) and
            final.get("frames")==RATE*cfg["seconds"] and final.get("clock_errors")==0 and
            set(finals)==set(range(len(targets))) and
            all(r["pcm_records"]==expected and r["pending_bytes"]==0 for r in finals.values()))
        if not result["sender_pass"]:
            raise RuntimeError("Incomplete per-peer PCM transmission or sender lifecycle")
    finally:
        v2.stop_process(proc)
        if thread: thread.join(timeout=3)
        result.update(markers=sorted(lines),router_failures=router_failures,sender_local_stamp_glitches=glitches,input_timing=points,
                      virtual_queue_samples=queues,telemetry_summary=telemetry,peer_results=[dict(result["routes"][i],**finals.get(i,{}))
                      for i in range(len(targets))])
        if proc: result.setdefault("exit_code",proc.poll())
        if result.get("join_attempted"): print("Check groups in WiiM Home; ungroup manually if needed.",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("plan","test"))
    parser.add_argument("--config",type=Path,required=True)
    parser.add_argument("--root",type=Path,default=Path.home()/"openwiim-lab/evidence/firmware/arylic-rootfs")
    parser.add_argument("--report",type=Path)
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    if args.config.stat().st_size>32768: parser.error("Configuration too large")
    cfg=config(json.loads(args.config.read_text()))
    if args.report and args.report.exists(): parser.error("Report already exists")
    result=dict(version="3.0.2-experimental",settings=cfg,expected_frames=RATE*cfg["seconds"],
        sender_pass=False,receiver_audio_verified=False,receiver_sync_verified=False,join_attempted=False)
    try:
        with tempfile.TemporaryDirectory(prefix="master-v3-") as directory:
            work=Path(directory)
            if args.action=="plan" or not args.run:
                prepare(cfg,work,result);result["prepare_pass"]=True
            else:
                with open(Path(tempfile.gettempdir())/f"openwiim-master-v2-{os.getuid()}.lock","a") as guard:
                    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    run(cfg,work,result,args.root.expanduser().resolve())
    except (Exception,KeyboardInterrupt) as exc:
        result.update(error_type=type(exc).__name__,error=str(exc))
        print("Experiment failed:",str(exc),file=sys.stderr)
    v2.report_write(args.report,result)
    print(json.dumps(result,indent=2))
    return 0 if result.get("sender_pass") or result.get("prepare_pass") else 1

if __name__=="__main__": sys.exit(main())
