"""Opt-in, single owned-receiver orchestration of the existing Master V2 CLI.

No arbitrary shell command, root web server, automatic volume increase,
firmware write or speculative cleanup command. Evidence is local and private.
"""
import asyncio
from datetime import datetime, timezone
import hashlib
import math
import stat
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sys
import time
from typing import Literal
import uuid
import zipfile

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import network, syslog, master_wire, master_report, multi_wire, pcm_matrix, long_wire

FILES = {"state.json","sender.json","sender.log","capture.pcap",
         "capture.log","receiver.log","receiver-decoded.log","analysis.json","evidence.zip","summary.zip"}
PAIRS=("front","center-sub","surround","height")
FILES |= {"config.json"} | {f"{kind}-{pair}{ext}" for pair in PAIRS
    for kind,ext in (("capture",".pcap"),("capture",".log"),("receiver",".log"),("receiver-decoded",".log"))}
REFETCH_LIMIT=3
FILES |= {f"receiver-refetch-{pair}-{n}{suffix}.log" for pair in (*PAIRS,"single")
          for n in range(1,REFETCH_LIMIT+1) for suffix in ("","-decoded")}
ID = re.compile(r"[a-f0-9]{32}")
CAPTURE_MAX_KB = 60000
OUTPUT_LIMIT = 2_000_000

def iso():
    return datetime.now(timezone.utc).isoformat()

class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ip: str
    codec: Literal["pcm","mp3"] = "mp3"
    join_mode: Literal["legacy","modern"] = "legacy"
    pcm_header: Literal["native","divide10"] = "native"
    sample_rate: Literal[44100,48000] = 48000
    bitrate: Literal[128,320] = 320
    seconds: int = Field(default=30,ge=1,le=120,strict=True)
    pair: Literal["front","center-sub","surround","height"] = "front"
    renderer: Literal["precise","legacy"] = "precise"
    pacing: Literal["absolute","relative"] = "absolute"
    sink: Literal["discard","fifo"] = "discard"
    queue_frames: Literal[2048,4096,8192] = 8192
    queue_probe: bool = True
    tone_dbfs: Literal[-26,-18,-12] = -26
    max_volume: int = Field(default=100,ge=1,le=100,strict=True)
    capture: bool = True
    receiver_log: bool = True
    refresh_log: bool = True
    confirm: bool = False

    @model_validator(mode="after")
    def check_options(self):
        network.local_ip(self.ip)
        if self.renderer == "legacy" and (self.queue_frames != 2048 or self.queue_probe):
            raise ValueError("Legacy renderer requires 2048 frames and no queue probe.")
        if self.pcm_header=="divide10" and (self.codec!="pcm" or self.tone_dbfs!=-26
                or self.renderer!="precise" or self.pacing!="absolute" or not self.capture):
            raise ValueError("Divide-by-10 marker requires PCM 44100/48000, precise/absolute, at most 120 s, -26 dBFS and PCAP.")
        return self

class MultiTarget(BaseModel):
    model_config=ConfigDict(extra="forbid")
    ip: str
    pair: Literal["front","center-sub","surround","height"]
    join_mode: Literal["legacy","modern"]="modern"
    header: Literal["native","divide10"]="divide10"

class MultiSettings(BaseModel):
    model_config=ConfigDict(extra="forbid")
    targets: list[MultiTarget]=Field(min_length=1,max_length=4)
    seconds: int=Field(default=16,ge=8,le=3600,strict=True)
    pattern: Literal["sequence","continuous"]="sequence"
    receiver_log: bool=True
    confirm: bool=False
    engine: Literal["v3","v4","v5","v6","v7"]="v3"
    source: Literal["test","raw","media","live"]="test"
    input_name: str|None=None
    gain_db: list[float]=Field(default_factory=lambda:[0.0]*8,min_length=8,max_length=8)
    delay_ms: list[float]=Field(default_factory=lambda:[0.0]*8,min_length=8,max_length=8)

    matrix: dict | None = None
    prebuffer_blocks: Literal[1,2,4,8,16,32,64]=32
    native_queue_frames: Literal[1024,2048,4096,8192]=8192
    max_volume: int=Field(default=100,ge=1,le=100,strict=True)
    live_backend: Literal["fifo","fixture","alsa","pipewire","pulse-monitor","pulse-multichannel"]="fifo"
    rotation_mode: Literal["off","pairs","channels"]="off"
    rotation_seconds: Literal[1,2,4,8]=2
    capture_target: str|None=None

    @field_validator("prebuffer_blocks","native_queue_frames","rotation_seconds",mode="before")
    @classmethod
    def strict_buffer_int(cls,value):
        if type(value) is not int:raise ValueError("Buffer setting must be an integer.")
        return value

    @model_validator(mode="after")
    def unique_targets(self):
        if self.seconds%8 or (self.engine not in ("v5","v6","v7") and self.seconds>120):
            raise ValueError("Duration must be a multiple of 8 s, max 120 s for V3/V4 or 3600 s for V5/V6/V7.")
        if self.engine=="v5" and (self.source!="test" or any(self.delay_ms)):
            raise ValueError("V5 long diagnostic uses generated periodic tones and zero delay only.")
        for t in self.targets: network.local_ip(t.ip)
        if len({t.ip for t in self.targets})!=len(self.targets) or len({t.pair for t in self.targets})!=len(self.targets):
            raise ValueError("Choose distinct IP addresses and pairs.")
        if any(not math.isfinite(x) or not -60<=x<=12 for x in self.gain_db) or any(
                not math.isfinite(x) or not 0<=x<=250 for x in self.delay_ms):
            raise ValueError("Gain -60..12 dB and delay 0..250 ms per channel.")
        if self.matrix is not None:
            self.matrix=pcm_matrix.validate(self.matrix)
        if self.engine=="v3" and (self.source!="test" or any(self.gain_db) or any(self.delay_ms) or self.matrix is not None):
            raise ValueError("External input, DSP and custom routing require Master V4.")
        if self.engine!="v7" and self.max_volume!=100:raise ValueError("Volume limit requires V7.")
        if self.engine!="v7" and (self.live_backend!="fifo" or self.capture_target is not None or self.prebuffer_blocks!=32 or self.native_queue_frames!=8192):
            raise ValueError("Live capture backend and adjustable buffers require V7.")
        if self.rotation_mode!="off":
            if self.engine!="v7" or self.source not in ("media","live") or self.live_backend=="fixture":
                raise ValueError("Listening rotation requires V7 local media or stereo live PCM.")
            slots=len(self.targets) if self.rotation_mode=="pairs" else sum(1 if t.pair=="center-sub" else 2 for t in self.targets)
            if slots<2 or self.rotation_seconds>=self.seconds:
                raise ValueError("Choose at least two rotation slots and an interval shorter than the run.")
        if self.live_backend=="pulse-monitor" and (self.rotation_mode=="off" or not (self.capture_target or "").endswith(".monitor")):
            raise ValueError("Choose listening rotation and an explicit local .monitor source.")
        if self.live_backend=="pulse-multichannel" and (self.rotation_mode!="off" or not (self.capture_target or "").endswith(".monitor")):
            raise ValueError("Choose an explicit eight-channel monitor without rotation.")
        if self.live_backend!="fifo":
            if self.source!="live" or self.input_name is not None:
                raise ValueError("Direct capture requires live source without filename.")
            if self.live_backend in ("alsa","pipewire","pulse-monitor","pulse-multichannel"):
                if not self.capture_target or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:,+-]{0,127}",self.capture_target):
                    raise ValueError("Explicit local capture target required.")
            elif self.capture_target is not None:
                raise ValueError("Fixture does not take a target.")
            return self
        if self.capture_target is not None:raise ValueError("FIFO does not take a capture target.")
        if self.source=="test":
            if self.input_name is not None:raise ValueError("Test source takes no filename.")
        elif not self.input_name or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_. -]{0,127}",self.input_name):
            raise ValueError("Choose a basename inside the local audio-inputs directory.")
        return self

def local_input(directory,s):
    if s.source=="test" or s.live_backend!="fifo":return None
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    if directory.is_symlink():raise ValueError("Invalid input directory.")
    path=directory/s.input_name
    if path.is_symlink():raise ValueError("Input symlinks are not allowed.")
    mode=path.stat().st_mode
    if s.source=="live":
        if not stat.S_ISFIFO(mode):raise ValueError("Create a named FIFO (mkfifo) in audio-inputs first.")
    elif not stat.S_ISREG(mode):raise ValueError("Expected a regular audio file.")
    if s.source=="media" and (path.suffix.lower() not in (".wav",".flac") or not shutil.which("ffmpeg") or not shutil.which("ffprobe")):
        raise ValueError("WAV/FLAC requires local ffmpeg and ffprobe.")
    if s.source=="raw" and path.stat().st_size<s.seconds*48000*16:raise ValueError("Raw PCM file is too short.")
    return path

def write_private(path, data):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd,"wb") as file:
        file.write(data)

def write_json(path, obj):
    tmp = path.with_name(path.name+".tmp")
    # Replace only our own run state; no arbitrary paths exposed.
    if tmp.exists():
        tmp.unlink()
    write_private(tmp,(json.dumps(obj,indent=2,allow_nan=False)+"\n").encode())
    os.replace(tmp,path)

def make_command(settings,device,master,script,root,directory):
    if device["ip"] != settings.ip:
        raise ValueError("Registered receiver changed.")
    network.local_ip(master)
    name = device["name"]
    scheme = device["scheme"]
    if not isinstance(name,str) or not name or len(name)>128 or scheme not in ("http","https"):
        raise ValueError("Unexpected receiver identity.")
    args = [sys.executable,"-u",str(script),"test","--run",
            "--root",str(root),"--master",master,"--receiver",settings.ip,
            "--receiver-name="+name,"--api-scheme",scheme]
    values = settings.model_dump()
    for key in ("codec","sample_rate","seconds","pair","renderer","pacing","sink","queue_frames","tone_dbfs","max_volume"):
        args += ["--"+key.replace("_","-"),str(values[key])]
    if settings.join_mode=="modern":
        if scheme!="https":raise ValueError("Modern group join requires HTTPS.")
        args += ["--join-mode","modern"]
    if settings.pcm_header=="divide10":
        args += ["--pcm-header","divide10"]
    if settings.codec=="mp3":
        args += ["--bitrate",str(settings.bitrate)]
    if settings.queue_probe:
        args += ["--queue-probe"]
    args += ["--report",str(directory/"sender.json")]
    return args

async def get_route(receiver):
    exe=shutil.which("ip")
    if not exe:
        raise ValueError("iproute2 is required.")
    p=await asyncio.create_subprocess_exec(exe,"-j","-4","route","get",network.local_ip(receiver),
                                          stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
    try:
        out,_=await asyncio.wait_for(p.communicate(),5)
    except asyncio.TimeoutError:
        p.kill()
        await p.wait()
        raise ValueError("Route lookup timed out.")
    if p.returncode != 0:
        raise ValueError("No route to the selected receiver.")
    rows=json.loads(out)
    master=network.local_ip(rows[0].get("prefsrc") or rows[0].get("src"))
    interface=rows[0].get("dev","")
    if master==receiver or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}",interface):
        raise ValueError("No distinct private source or local route interface.")
    return master,interface

def long_capture_kb(seconds):
    return max(CAPTURE_MAX_KB,seconds*300+50000)

def capture_command(exe,interface,master,receiver,seconds,path,*,long=False):
    # Only route-derived interface, literal private address and native test ports.
    network.local_ip(master); network.local_ip(receiver)
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}",interface):
        raise ValueError("Invalid local interface.")
    return [exe,"-i",interface,"-p","-F","pcap","-s","0","-q",
            "-f",f"host {master} and host {receiver} and (port 24012 or port 25012 or port 26001 or port 27002)",
            "-a",f"duration:{seconds+240}","-a",f"filesize:{long_capture_kb(seconds) if long else CAPTURE_MAX_KB}","-w",str(path)]

async def drain(proc,path):
    # Keep bounded logs while still draining pipes to avoid deadlock.
    total=0
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,"wb") as f:
        while chunk:=await proc.stdout.read(65536):
            if total<OUTPUT_LIMIT:
                f.write(chunk[:OUTPUT_LIMIT-total])
                total+=min(len(chunk),OUTPUT_LIMIT-total)

async def interrupt(proc,wait=15):
    if proc is None or proc.returncode is not None:
        return
    try:
        # Master V2 catches KeyboardInterrupt and cleans its own child sessions.
        # dumpcap flushes on interrupt. No broad pkill or arbitrary process target.
        proc.send_signal(signal.SIGINT)
        await asyncio.wait_for(proc.wait(),wait)
    except ProcessLookupError:
        pass
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()

async def fresh_request(device):
    # Experimental fixed local command: report acknowledgement but never assume
    # a new archive was generated. Some firmware rejects this command.
    r=await network.command(device["ip"],device["scheme"],"getsyslog")
    return {"outcome":r.get("outcome"),"http_status":r.get("http_status")}

LOG_RETRY_DELAYS=(5,10,20)

def same_identity(expected, fresh):
    return bool(fresh and expected.get("uuid") and
        str(fresh.get("uuid","")).lower()==str(expected["uuid"]).lower()
        and fresh.get("scheme")==expected.get("scheme") and fresh.get("ip")==expected.get("ip"))

async def retry_wait(seconds,check):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        check()
        await asyncio.sleep(min(.25,max(0,deadline-time.monotonic())))

async def collect_log(device, mask, start, baseline=None, refresh=True, check=lambda:None):
    """One generation request; bounded retries for missing, corrupt or unchanged archives.
    Return attempt metadata separately from private bytes; don't imply session matching.
    """
    diagnostic={"status":"unavailable","attempts":[],"refresh_request":{"outcome":"not_requested"}}
    # Distinguish an unavailable identity from a positively different UUID.
    # No archive request/download without the original identity.
    async def identify_again():
        try:return await network.identify(device["ip"])
        except Exception:return None
    fresh=await identify_again()
    if fresh and fresh.get("uuid") and not same_identity(device,fresh):
        diagnostic["error"]="identity_changed"
        return diagnostic,None,None
    refreshed=False
    async def refresh_once(identity):
        nonlocal refreshed
        if not refresh or refreshed:return
        check();refreshed=True
        try:diagnostic["refresh_request"]=await fresh_request(identity)
        except Exception as exc:diagnostic["refresh_request"]={"outcome":"error","error":type(exc).__name__}
    if same_identity(device,fresh):await refresh_once(fresh)
    best=None;last_raw=None
    for wait in LOG_RETRY_DELAYS if refresh else (0,):
        await retry_wait(wait,check)
        check()
        attempt={"at":iso(),"wait_seconds":wait}
        diagnostic["attempts"].append(attempt)
        try:
            # Recheck identity before each delayed download.
            fresh=await identify_again()
            if not fresh or not fresh.get("uuid"):
                attempt["outcome"]="identity_unavailable"
                continue
            if not same_identity(device,fresh):
                attempt["outcome"]="identity_changed"
                best=None;last_raw=None
                break
            if refresh and not refreshed:
                await refresh_once(fresh)
                # Re-verify after the generation command, in the next bounded attempt.
                attempt["outcome"]="refresh_requested_after_recovery"
                continue
            raw=await syslog.fetch_archive(device["ip"],device["scheme"])
            check()
            last_raw=raw
            digest=hashlib.sha256(raw).hexdigest()
            attempt.update(bytes=len(raw),sha256=digest)
            unchanged=digest==baseline if baseline else None
            log,kind=await asyncio.to_thread(syslog.decode,raw,mask)
            receiver=await asyncio.to_thread(syslog.analyze,log,kind)
            fresh_info=freshness(receiver,start,unchanged)
            attempt["outcome"]="decoded";attempt["freshness"]=fresh_info["status"]
            best=(raw,log,receiver,fresh_info)
            if fresh_info["status"] not in ("unchanged_archive","timestamps_before_run"):
                break
        except Exception as exc:
            attempt.update(outcome="error",error=str(exc)[:180] or type(exc).__name__)
    if best:
        raw,log,receiver,fresh_info=best
        diagnostic.update(status="decoded",receiver=receiver,freshness=fresh_info)
        return diagnostic,raw,log
    diagnostic["error"]=diagnostic["attempts"][-1].get("error",diagnostic["attempts"][-1]["outcome"]) if diagnostic["attempts"] else "No download"
    return diagnostic,last_raw,None

def save_log(d,raw,log,raw_name,decoded_name):
    if raw is not None:write_private(d/raw_name,raw)
    if log is not None:write_private(d/decoded_name,log)

def bundle(d):
    # Compact shareable diagnostic: no raw PCM, PCAP, diagnostic archives,
    # decoded receiver lines, MAC/UUID identity inventory or duplicated raw logs.
    state=json.loads((d/"state.json").read_text())
    tmp=d/"summary.zip.tmp"
    try:
        with tmp.open("xb") as f:
            os.fchmod(f.fileno(),0o600)
            with zipfile.ZipFile(f,"w",compression=zipfile.ZIP_DEFLATED) as z:
                clean={k:v for k,v in state.items() if k not in ("receiver_identities","archive_baselines","analysis","files")}
                z.writestr("state.json",json.dumps(clean,indent=2))
                for name in ("analysis.json","sender.json","config.json"):
                    path=d/name
                    if path.is_file() and not path.is_symlink():z.write(path,name)
                z.writestr("README.txt","Aggregate experiment results. Contains private local IPs and device names. Raw captures/logs remain on the NUC; no acoustic output verification.\n")
        os.replace(tmp,d/"summary.zip")
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    # Long captures can be gigabytes; never make a second giant archive.
    if state.get("settings",{}).get("engine") in ("v5","v6","v7"):return
    tmp=d/"evidence.zip.tmp"
    try:
        with tmp.open("xb") as f:
            os.fchmod(f.fileno(),0o600)
            with zipfile.ZipFile(f,"w",compression=zipfile.ZIP_STORED) as z:
                for name in sorted(FILES-{"evidence.zip","summary.zip"}):
                    path=d/name
                    if path.is_file() and not path.is_symlink():z.write(path,name)
        os.replace(tmp,d/"evidence.zip")
    except OSError:
        tmp.unlink(missing_ok=True)
        raise

def saved_identity(device):
    return {k:device.get(k) for k in ("ip","name","scheme","uuid")}


def nearby_time(value, reference):
    try:
        date=datetime.strptime("2000-"+value,"%Y-%m-%d %H:%M:%S.%f")
    except (ValueError,TypeError):
        return None
    options=[]
    for year in (reference.year-1,reference.year,reference.year+1):
        try:
            dt=date.replace(year=year,tzinfo=reference.tzinfo)
            options.append((abs((dt-reference).total_seconds()),dt))
        except ValueError:
            continue
    return min(options,key=lambda x:x[0])[1] if options else None


def freshness(receiver,start,baseline_same):
    """Compare local clock labels without inventing log year/timezone."""
    start_local=datetime.fromisoformat(start).astimezone()
    candidates=[d for value in receiver.get("day_last_timestamps",[]) if (d:=nearby_time(value,start_local))]
    latest=max(candidates) if candidates else None
    diff=(latest-start_local).total_seconds() if latest else None
    return {"archive_unchanged":baseline_same,
            "latest_log_minus_run_start_seconds":round(diff,3) if diff is not None else None,
            "status":"unchanged_archive" if baseline_same is True else
              "timestamps_before_run" if diff is not None and diff < -5 else
              "timestamp_plausible_not_session_verified" if diff is not None else "unknown",
            "note":"Timestamp labels use the receiver's clock; year/timezone inferred from this NUC. A plausible timestamp does not prove a matching WMRM session."}


def associate_multi_session(diagnostic,start,seconds,header_rate):
    """Match one closed session by local-clock start, duration and header marker."""
    if diagnostic.get("status")!="decoded":
        return {"status":"unavailable"}
    if (diagnostic.get("freshness") or {}).get("archive_unchanged") is not False:
        return {"status":"unverified","reason":"No changed archive baseline"}
    reference=datetime.fromisoformat(start).astimezone()
    candidates=[]
    for row in diagnostic["receiver"].get("sessions",[]):
        begin=nearby_time(row.get("start"),reference)
        end=nearby_time(row.get("end"),reference)
        if not begin or not end or not row.get("closed"):continue
        offset=(begin-reference).total_seconds()
        duration=(end-begin).total_seconds()
        if -5<=offset<=90 and abs(duration-seconds)<=10 and row.get("packet_rate") in (header_rate,48000):
            candidates.append((row,offset,duration))
    if len(candidates)!=1:
        return {"status":"unverified","reason":"No unique matching closed session"}
    row,offset,duration=candidates[0]
    return {"status":"timestamp_duration_plausible","start_offset_seconds":round(offset,3),
            "duration_seconds":round(duration,3),"packet_rate":row.get("packet_rate"),
            **{k:row.get(k) for k in ("renderer_rates","format_rates","underruns","alsa_xrun_lines",
                                     "sync_lost_lines","cache_empty","cache_resumed")},
            "note":"Receiver clock labels and duration only, not acoustic or DAC synchronization."}


def correlate(wire,receiver,fresh):
    # The first packet timestamp is used locally, never exported by the wire API.
    sessions=[r for r in wire.get("sessions",[]) if r.get("status")=="analyzed" and "_local_first_media_ns" in r]
    if len(sessions)!=1 or fresh.get("archive_unchanged") is True:
        return {"status":"unverified", "reason":"Need one analyzed media stream and a changed receiver archive."}
    media=sessions[0]
    reference=datetime.fromtimestamp(media["_local_first_media_ns"]/1e9).astimezone()
    declared=media.get("wire_header_rate",media["sample_rate"])
    matched=[]
    for row in receiver.get("sessions",[]):
        stamp=nearby_time(row["start"],reference)
        if stamp is None:continue
        delta=(stamp-reference).total_seconds()
        if abs(delta)<=5 and row["packet_rate"] in (declared,media["sample_rate"]):
            matched.append((row,delta))
    if len(matched)!=1:
        return {"status":"unverified", "reason":"No unique matching timestamp/rate in receiver log (device clock may differ)."}
    r,delta=matched[0]
    return {"status":"matched log session", "log_minus_first_packet_ms":round(delta*1000,3),
            "packet_rate":r["packet_rate"],"renderer_rates":r["renderer_rates"],
            "actual_input_rate":media["sample_rate"],"wire_header_rate":declared,
            "renderer_rate_mismatch":any(x!=media["sample_rate"] for x in r["renderer_rates"]),
            "renderer_matches_input":all(x==media["sample_rate"] for x in r["renderer_rates"]) if r["renderer_rates"] else None,
            "format_matches_input":all(x==media["sample_rate"] for x in r.get("format_rates",[])) if r.get("format_rates") else None,
            "underruns":r["underruns"],"alsa_xrun_lines":r.get("alsa_xrun_lines"),
            "sync_lost_lines":r.get("sync_lost_lines"),"format_rates":r.get("format_rates",[]),
            "cache_empty":r["cache_empty"],
            "cache_resumed":r["cache_resumed"],"session_closed":r["closed"],
            "note":"Timestamp and rate association only; not a physical audio or sync verification."}

def verify_pcm_header(wire,sender):
    """Require one complete captured PCM stream, all header records and shim counts."""
    rows=wire.get("sessions",[])
    if len(rows)!=1 or rows[0].get("status")!="analyzed":
        return {"verified":False,"reason":"Need one analyzed TCP media session."}
    r=rows[0]; hdr=sender.get("pcm_header_result") or {}
    frames=r.get("candidate_codec_sample_frames",{}).get("pcm",0)
    accepted=sender.get("accepted_frames")
    rate=sender.get("sample_rate")
    marker=rate//10 if rate in (44100,48000) else None
    good=(isinstance(accepted,(int,float)) and 0<=accepted-frames<1024
          and bool(frames) and all(str(k)=="1" for k in r.get("media_seq_steps",{}))
          and sender.get("pcm_header")=="divide10" and sender.get("sender_pass") is True
          and marker is not None and r.get("media_codec")=="pcm" and r.get("sample_rate")==rate and r.get("wire_header_rate")==marker
          and r.get("media_records",0)>0 and r.get("media_records")==hdr.get("pcm_records")
          and r.get("metadata_records")==hdr.get("metadata_records") and hdr.get("pending_bytes")==0
          and r.get("media_sample_step_mismatches")==0 and r.get("tcp",{}).get("gap_bytes")==0)
    return {"verified":bool(good),"reason":f"Captured {marker} marker on every PCM record, counts match shim." if good
            else "Header marker, counts, sender result or media continuity did not match."}

class Runner:
    def __init__(self, base, mask, enabled=False, master_dir=None, root=None):
        self.base=Path(base).resolve()
        self.mask=Path(mask)
        self.input_dir=self.base.parent/"audio-inputs"
        self.enabled=enabled
        self.master_dir=Path(master_dir or os.environ.get("OPENWIIM_MASTER_V2_DIR",str(Path.home()/"openwiim-master-v2"))).expanduser().resolve()
        self.root=Path(root or os.environ.get("OPENWIIM_A31_ROOTFS",str(Path.home()/"openwiim-lab/evidence/firmware/arylic-rootfs"))).expanduser().resolve()
        self.script=self.master_dir/"tools/master-v2.py"
        self.task=None
        self.active_id=None
        self.sender=None
        self.cap_proc=None
        self.multi_caps=[]
        self.cancel_requested=False

    def modern_join_available(self):
        try:
            with self.script.open("rb") as f:
                return b'"--join-mode"' in f.read(262144)
        except OSError:
            return False

    def pcm_header_available(self):
        try:
            with self.script.open("rb") as f:
                return b'"--pcm-header"' in f.read(262144) and (self.master_dir/"research/master-v2/pcm_header_shim.c").is_file()
        except OSError:
            return False

    def pcm_header_extended_available(self):
        try:
            with self.script.open("rb") as f:
                script=f.read(262144)
            return (self.pcm_header_available() and b"PCM_HEADER_RATES = (44100, 48000)" in script
                    and b"PCM_HEADER_MAX_SECONDS = 120" in script)
        except OSError:
            return False

    def full_volume_available(self):
        try:
            with self.script.open("rb") as f:
                return b"PCM_HEADER_VOLUME_CAP_OPTIONAL = True" in f.read(262144)
        except OSError:
            return False

    def matrix_available(self):
        try:return (self.master_dir/"tools/pcm_matrix.py").is_file() and b"MATRIX_AVAILABLE=True" in (self.master_dir/"tools/master-v4.py").read_bytes()
        except OSError:return False

    def latency_sweep_available(self):
        try:
            with (self.master_dir/"tools/master-v7.py").open("rb") as f:
                return b"LATENCY_SWEEP_AVAILABLE=True" in f.read(262144)
        except OSError:return False

    def rotation_available(self):
        try:
            with (self.master_dir/"tools/master-v7.py").open("rb") as f:
                return b"ROTATION_AVAILABLE=True" in f.read(262144)
        except OSError:return False

    def master_marker(self,marker):
        try:return marker in (self.master_dir/"tools/master-v7.py").read_bytes()
        except OSError:return False

    def info(self):
        return {"enabled":self.enabled,"master_available":self.script.is_file(),
                "multi_available":(self.master_dir/"tools/master-v3.py").is_file() and (self.master_dir/"research/master-v2/pcm_router_shim.c").is_file(),
                "v4_available":(self.master_dir/"tools/master-v4.py").is_file(),
                "matrix_available":self.matrix_available(),
                "v5_available":(self.master_dir/"tools/master-v5.py").is_file() and self.matrix_available(),
                "v6_available":(self.master_dir/"tools/master-v6.py").is_file() and self.matrix_available(),
                "v7_available":(self.master_dir/"tools/master-v7.py").is_file() and (self.master_dir/"tools/master-v6.py").is_file() and self.matrix_available(),
                "latency_sweep_available":self.latency_sweep_available(),
                "queue_1024_available":self.master_marker(b"QUEUE_1024_AVAILABLE=True"),
                "rotation_available":self.rotation_available(),
                "pulse_multichannel_available":self.master_marker(b"PULSE_MULTICHANNEL_AVAILABLE=True") and bool(shutil.which("parec")) and bool(shutil.which("pactl")),
                "soak_volume_limit_available":self.master_marker(b"SOAK_VOLUME_LIMIT_AVAILABLE=True"),
                "pulse_monitor_available":bool(shutil.which("parec")),
                "alsa_capture_available":bool(shutil.which("arecord")),
                "pipewire_capture_available":bool(shutil.which("pw-cat")),
                "input_directory":str(self.input_dir),
                "rootfs_available":(self.root/"system/workdir/lib/libwmrm.so").is_file(),
                "capture_tool_available":bool(shutil.which("dumpcap")),
                "decoder_mask_available":self.mask.is_file(),
                "modern_join_available":self.modern_join_available(),
                "pcm_header_available":self.pcm_header_available(),
                "pcm_header_extended_available":self.pcm_header_extended_available(),
                "full_volume_available":self.full_volume_available(),
                "active":self.active_id if self.task and not self.task.done() else None}

    def directory(self,rid):
        if not ID.fullmatch(rid):raise ValueError("Invalid run ID.")
        p=self.base/rid
        if not p.is_dir() or p.is_symlink():raise FileNotFoundError("Run not found.")
        return p

    def read(self,rid):
        path=self.directory(rid)/"state.json"
        if path.is_symlink():raise ValueError("Invalid state file.")
        row=json.loads(path.read_text())
        if row.get("status") in ("queued","running") and (self.active_id!=rid or not self.task or self.task.done()):
            row["status"]="interrupted"
            row["stage"]="Previous app process stopped; partial evidence may remain."
        row["files"]=[] if row.get("status") in ("queued","running") else [name for name in sorted(FILES) if (path.parent/name).is_file() and not (path.parent/name).is_symlink()]
        return row

    def history(self):
        if not self.base.is_dir():return []
        rows=[]
        for p in sorted(self.base.iterdir(),key=lambda p:p.stat().st_mtime,reverse=True):
            if len(rows)>=50:break
            if ID.fullmatch(p.name):
                try:rows.append(self.read(p.name))
                except (ValueError,OSError):pass
        return rows

    def file(self,rid,name):
        if name not in FILES or self.read(rid).get("status") in ("queued","running"):raise FileNotFoundError("Evidence file is unknown or still being acquired.")
        path=self.directory(rid)/name
        if not path.is_file() or path.is_symlink():raise FileNotFoundError("Evidence file not available.")
        return path

    async def start(self,s,device):
        if not self.enabled or not s.confirm:raise ValueError("Audio tests require explicit local opt-in and confirmation.")
        if self.task and not self.task.done():raise ValueError("An audio test is already running.")
        if not self.script.is_file() or not (self.root/"system/workdir/lib/libwmrm.so").is_file():raise ValueError("Master V2 checkout or A31 rootfs is missing.")
        if s.join_mode=="modern" and (device["scheme"]!="https" or not self.modern_join_available()):
            raise ValueError("Modern join requires HTTPS and the updated Master V2 checkout (git pull experiment/master-v2).")
        if s.pcm_header=="divide10" and not self.pcm_header_available():
            raise ValueError("Update Master V2 before the PCM marker experiment.")
        if s.pcm_header=="divide10" and (s.sample_rate==48000 or s.seconds>30) and not self.pcm_header_extended_available():
            raise ValueError("Update Master V2 for 48 kHz or marker tests longer than 30 seconds.")
        if s.pcm_header=="divide10" and s.max_volume>35 and not self.full_volume_available():
            raise ValueError("Update Master V2 to remove the old PCM marker volume ceiling.")
        if s.capture and not shutil.which("dumpcap"):raise ValueError("Install and configure non-root dumpcap first.")
        self.base.mkdir(mode=0o700,parents=True,exist_ok=True)
        if self.base.is_symlink():raise ValueError("Invalid run directory.")
        if shutil.disk_usage(self.base).free<512*1024*1024:raise ValueError("At least 512 MiB free is required.")
        rid=uuid.uuid4().hex;directory=self.base/rid;directory.mkdir(mode=0o700)
        state={"id":rid,"status":"queued","stage":"Queued","created":iso(),"started":None,"finished":None,
               "receiver":{"name":device["name"],"ip":s.ip,"scheme":device["scheme"]},
               "settings":s.model_dump(exclude={"confirm"}),"warnings":[],"analysis":{},
               "receiver_identities":{"single":saved_identity(device)}}
        write_json(directory/"state.json",state)
        self.active_id=rid;self.cancel_requested=False
        self.task=asyncio.create_task(self.run(s,device,directory,state))
        return state

    async def start_multi(self,s,devices):
        if not self.enabled or not s.confirm: raise ValueError("Explicit local playback confirmation required.")
        if self.task and not self.task.done(): raise ValueError("An audio test is already running.")
        if not self.info()["multi_available"] or not self.info()["rootfs_available"]:
            raise ValueError("Update the experiment/master-v2 checkout and configure A31 rootfs.")
        if not shutil.which("dumpcap"): raise ValueError("Non-root dumpcap required.")
        if s.engine=="v4" and not self.info()["v4_available"]: raise ValueError("Update Master for V4.")
        if s.engine=="v5" and not self.info()["v5_available"]: raise ValueError("Update Master for V5.")
        if s.engine=="v6" and not self.info()["v6_available"]: raise ValueError("Update Master for V6.")
        if s.engine=="v7" and not self.info()["v7_available"]: raise ValueError("Update Master for V7.")
        if s.engine=="v7" and (s.prebuffer_blocks<8 or s.native_queue_frames!=8192) and not self.latency_sweep_available():
            raise ValueError("Update Master for V7.1 latency sweep.")
        if s.engine=="v7" and s.native_queue_frames==1024 and not self.info()["queue_1024_available"]:
            raise ValueError("Update Master for the experimental 1024-frame virtual renderer.")
        if s.rotation_mode!="off" and not self.rotation_available():
            raise ValueError("Update Master for V7.2 listening rotation.")
        if s.max_volume<100 and not self.info()["soak_volume_limit_available"]:
            raise ValueError("Update Master for the explicit low-volume soak limit.")
        if s.live_backend=="pulse-multichannel" and not self.info()["pulse_multichannel_available"]:
            raise ValueError("Update Master and install PulseAudio tools for eight-channel capture.")
        if s.live_backend in ("alsa","pipewire","pulse-monitor","pulse-multichannel") and not shutil.which({"alsa":"arecord","pipewire":"pw-cat","pulse-monitor":"parec","pulse-multichannel":"parec"}[s.live_backend]):
            raise ValueError("Install the selected local capture tool first.")
        if s.matrix is not None and not self.matrix_available():raise ValueError("Update Master for channel matrix support.")
        input_path=local_input(self.input_dir,s)
        targets=[]
        for t,device in zip(s.targets,devices):
            if device["ip"]!=t.ip or not device.get("name") or device["scheme"] not in ("http","https"):
                raise ValueError("Unexpected receiver identity.")
            if t.join_mode=="modern" and device["scheme"]!="https": raise ValueError("Modern join needs HTTPS.")
            targets.append(dict(t.model_dump(), name=device["name"], scheme=device["scheme"]))
        self.base.mkdir(mode=0o700,parents=True,exist_ok=True)
        needed=1024**3+(len(targets)*long_capture_kb(s.seconds)*1024 if s.engine in ("v5","v6","v7") else 0)
        if shutil.disk_usage(self.base).free<needed: raise ValueError(f"At least {needed/1024**3:.1f} GiB free is required.")
        rid=uuid.uuid4().hex;d=self.base/rid;d.mkdir(mode=0o700)
        state={"id":rid,"status":"queued","stage":"Queued","created":iso(),"started":None,"finished":None,
               "receiver":{"name":"Multichannel · "+", ".join(t["name"] for t in targets)},
               "settings":s.model_dump(exclude={"confirm"}),"warnings":[],"analysis":{},
               "receiver_identities":{t["pair"]:saved_identity(device) for t,device in zip(targets,devices)}}
        write_json(d/"state.json",state)
        self.active_id=rid;self.cancel_requested=False
        self.task=asyncio.create_task(self.run_multi(s,targets,devices,d,state,input_path))
        return state

    async def run_multi(self,s,targets,devices,d,state,input_path=None):
        state.update(status="running",started=iso())
        caps=[];tasks=[];sender_started=False;before={};poller=None
        def stage(label):
            state["stage"]=label;write_json(d/"state.json",state)
        def warn(msg):
            state["warnings"].append(msg);write_json(d/"state.json",state)
        def check():
            if self.cancel_requested:raise asyncio.CancelledError
        async def spawn(args,name):
            proc=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,start_new_session=True)
            tasks.append(asyncio.create_task(drain(proc,d/name)))
            return proc
        try:
            stage("Resolving all local routes")
            routes=await asyncio.gather(*(get_route(t["ip"]) for t in targets))
            if len({r[0] for r in routes})!=1: raise ValueError("All receivers must use the same local master IP.")
            master=routes[0][0]
            config=dict(master=master,seconds=s.seconds,pattern=s.pattern,targets=targets)
            if s.engine in ("v4","v5","v6","v7"):config.update(source=s.source,gain_db=s.gain_db,delay_ms=s.delay_ms)
            if s.engine=="v7":
                config.update(live_backend=s.live_backend,capture_target=s.capture_target,prebuffer_blocks=s.prebuffer_blocks)
                # Preserve compatibility with V7.0 (implicit 8192).
                if self.latency_sweep_available():config["native_queue_frames"]=s.native_queue_frames
                if s.max_volume<100:config["max_volume"]=s.max_volume
                if s.rotation_mode!="off":
                    config.update(rotation_mode=s.rotation_mode,rotation_seconds=s.rotation_seconds)
            if s.matrix is not None:config["matrix"]=s.matrix
            write_json(d/"config.json",config)
            if s.receiver_log:
                stage("Reading pre-test archive fingerprints")
                for t in targets:
                    check()
                    try:before[t["pair"]]=hashlib.sha256(await syslog.fetch_archive(t["ip"],t["scheme"])).hexdigest()
                    except Exception:warn(t["pair"]+": pre-test archive unavailable.")
            state["archive_baselines"]=before
            stage("Starting per-receiver captures")
            for t,(_,interface) in zip(targets,routes):
                check();pair=t["pair"]
                path=d/f"capture-{pair}.pcap"
                p=await spawn(capture_command(shutil.which("dumpcap"),interface,master,t["ip"],s.seconds,path,long=s.engine in ("v5","v6","v7")),f"capture-{pair}.log")
                caps.append(p);self.multi_caps=caps
                for _ in range(60):
                    check()
                    if p.returncode is not None:break
                    if path.is_file() and path.stat().st_size>=24: break
                    await asyncio.sleep(.1)
                if p.returncode is not None or not path.is_file() or path.stat().st_size<24:
                    raise RuntimeError(pair+": capture did not start; no audio sent.")
            check()
            if any(p.returncode is not None for p in caps):raise RuntimeError("Capture stopped before playback.")
            stage("Running shared-clock multichannel PCM · "+str(s.seconds)+" s")
            state["sender_started"]=iso();write_json(d/"state.json",state)
            command=[sys.executable,"-u",str(self.master_dir/f"tools/master-{s.engine}.py"),"test","--run",
              "--root",str(self.root),"--config",str(d/"config.json"),"--report",str(d/"sender.json")]
            if input_path is not None:command += ["--input",str(input_path)]
            self.sender=await spawn(command,"sender.log")
            sender_started=True
            if self.cancel_requested:await interrupt(self.sender)
            if s.engine in ("v5","v6","v7"):
                # Read-only status/size samples. Never infer loss of grouping
                # from play/idle/stop, and never issue recovery commands.
                async def observe():
                    observations=state["analysis"].setdefault("soak_observations",[])
                    async def peer(t):
                        result=await network.command(t["ip"],t["scheme"],"getStatusEx")
                        data=result.get("data")
                        if not isinstance(data,dict):data={}
                        out={"pair":t["pair"],"outcome":result["outcome"],
                             "group":str(data.get("group",""))[:32]}
                        player=await network.command(t["ip"],t["scheme"],"getPlayerStatusEx" if t["scheme"]=="https" else "getPlayerStatus")
                        pd=player.get("data")
                        if isinstance(pd,dict):
                            out["play_state"]=str(pd.get("status",""))[:32]
                            try:out["volume"]=int(pd["vol"])
                            except (KeyError,ValueError,TypeError):pass
                        path=d/f'capture-{t["pair"]}.pcap'
                        out["capture_bytes"]=path.stat().st_size if path.is_file() else 0
                        return out
                    interval=15 if s.max_volume<100 else 60
                    for _ in range(s.seconds//interval+10):
                        await asyncio.sleep(interval)
                        if self.sender.returncode is not None:return
                        try:
                            result=await asyncio.gather(*(peer(t) for t in targets),return_exceptions=True)
                            observations.append({"at":iso(),"receivers":[r if isinstance(r,dict) else {"pair":t["pair"],"error":type(r).__name__} for t,r in zip(targets,result)]})
                            write_json(d/"state.json",state)
                            if s.max_volume<100 and any(not isinstance(r,dict) or not isinstance(r.get("volume"),int) or not 0<=r["volume"]<=s.max_volume for r in result):
                                warn("Overnight volume guard: over limit or unavailable; stopping playback.")
                                await interrupt(self.sender)
                                return
                        except Exception:
                            return
                poller=asyncio.create_task(observe())
            try:await asyncio.wait_for(self.sender.wait(),s.seconds+260)
            except asyncio.TimeoutError:
                await interrupt(self.sender);warn("Master test timed out.")
            if poller:
                poller.cancel()
                await asyncio.gather(poller,return_exceptions=True)
            state["sender_exit_code"]=self.sender.returncode
            stage("Finishing captures")
            if not self.cancel_requested:await asyncio.sleep(2)
            await asyncio.gather(*(interrupt(p) for p in caps))
            check()
            stage("Verifying PCM routing and shared clock")
            report=json.loads(syslog.read_bounded(d/"sender.json",master_report.MAX_INPUT))
            state["analysis"]["sender"]=report
            rows=[];timings={};metadata={}
            for t in report.get("routes",[]):
                check();pair=t["pair"]
                try:
                    if s.engine in ("v5","v6","v7"):
                        row,ts,md=await asyncio.to_thread(long_wire.inspect,d/f"capture-{pair}.pcap",t,master,report["expected_frames"],report)
                    else:
                        blob=syslog.read_bounded(d/f"capture-{pair}.pcap",master_wire.MAX_CAPTURE)
                        row,ts,md=await asyncio.to_thread(multi_wire.inspect,blob,t,master,report["expected_frames"],report)
                        del blob
                    timings[pair]=ts;metadata[pair]=md;rows.append(row)
                except (ValueError,OSError) as exc:rows.append(dict(pair=pair,verified=False,error=str(exc)))
            matrix_matches=(s.matrix is None or (
                report.get("settings",{}).get("matrix")==s.matrix and
                all(t.get("matrix")==s.matrix.get(t["pair"]) for t in report.get("routes",[]))))
            state["analysis"]["routing"]={"receivers":rows,"cross_receiver_timing":multi_wire.compare(timings,metadata),
                "matrix_matches_request":matrix_matches,
                "timing_sampling_stride":long_wire.STRIDE if s.engine in ("v5","v6","v7") else 1,
                "verified":matrix_matches and len(rows)==len(targets) and all(r["verified"] for r in rows),
                "limitations":"Exact transmitted PCM bytes; not acoustic output or DAC sync."}
            if s.receiver_log:
                stage("Collecting and decoding receiver syslogs")
                async def collect(t,device):
                    check();pair=t["pair"]
                    diagnostic,raw,log=await collect_log(device,self.mask,state["sender_started"],before.get(pair),check=check)
                    diagnostic["session_match"]=associate_multi_session(diagnostic,state["sender_started"],s.seconds,
                        4800 if t.get("header")=="divide10" else 48000)
                    save_log(d,raw,log,f"receiver-{pair}.log",f"receiver-decoded-{pair}.log")
                    return pair,diagnostic
                results=await asyncio.gather(*(collect(t,device) for t,device in zip(targets,devices)),return_exceptions=True)
                check()
                diagnostics={}
                for t,result in zip(targets,results):
                    if isinstance(result,BaseException):
                        diagnostics[t["pair"]]={"status":"unavailable","error":str(result)[:180] or type(result).__name__,"attempts":[]}
                    else:
                        pair,diagnostic=result;diagnostics[pair]=diagnostic
                for pair,diagnostic in diagnostics.items():
                    if diagnostic["status"]!="decoded":warn(pair+": receiver diagnostics unavailable: "+diagnostic.get("error","unknown"))
                state["analysis"]["receiver_logs"]=diagnostics
            state["status"]="completed" if report.get("sender_pass") and state["sender_exit_code"]==0 and state["analysis"]["routing"]["verified"] else "failed"
        except asyncio.CancelledError:state["status"]="cancelled"
        except Exception as exc:
            state["status"]="failed";warn(str(exc)[:300] or type(exc).__name__)
        finally:
            if poller:
                poller.cancel()
                await asyncio.gather(poller,return_exceptions=True)
            await interrupt(self.sender)
            await asyncio.gather(*(interrupt(p) for p in caps))
            for task in tasks:
                try:await asyncio.wait_for(task,5)
                except (Exception,asyncio.CancelledError):task.cancel()
            self.sender=None;self.multi_caps=[]
            if self.cancel_requested:state["status"]="cancelled"
            if sender_started:state["warnings"].append("Check every receiver group in WiiM Home; ungroup manually if needed.")
            state.update(finished=iso(),stage="Finished")
            write_json(d/"analysis.json",state["analysis"]);write_json(d/"state.json",state)
            try:
                bundle(d)
            except OSError:
                (d/"evidence.zip.tmp").unlink(missing_ok=True)
                warn("Evidence ZIP failed; individual files remain.")

    def refetch_target(self,rid,pair):
        state=self.read(rid)
        if state["status"] not in ("completed","failed","cancelled","interrupted") or not state.get("sender_started"):
            raise ValueError("Choose a finished run that started playback.")
        if pair not in (*PAIRS,"single"):raise ValueError("Unknown receiver slot.")
        if pair in state.get("receiver_identities",{}):
            return state["receiver_identities"][pair]
        # Historical runs lack a stored UUID: require matching original IP/name/scheme
        # and a fresh registry UUID match in the endpoint. Mark historical identity unproven.
        if pair=="single" and not state["settings"].get("targets"):
            return state["receiver"]
        if pair!="single" and state["settings"].get("targets"):
            config=json.loads(syslog.read_bounded(self.file(rid,"config.json"),32768))
            for t in config["targets"]:
                if t["pair"]==pair:return t
        raise ValueError("Receiver slot is not in this run.")

    async def refetch(self,rid,pair,device):
        if not self.enabled or self.task and not self.task.done():raise ValueError("Audio tests disabled or busy.")
        expected=self.refetch_target(rid,pair)
        if any(device.get(k)!=expected.get(k) for k in ("ip","name","scheme")) or (
                expected.get("uuid") and not same_identity(expected,device)):
            raise ValueError("Receiver identity no longer matches the run.")
        d=self.directory(rid);state=self.read(rid)
        state.pop("files",None)
        history=state["analysis"].setdefault("refetched_logs",{}).setdefault(pair,[])
        slot=len(history)+1
        if slot>REFETCH_LIMIT:raise ValueError("Refetch limit reached for this receiver/run.")
        if shutil.disk_usage(d).free<512*1024*1024:raise ValueError("At least 512 MiB free is required.")
        # Baseline from original pre-test snapshot, never a later archive.
        diagnostic,raw,log=await collect_log(device,self.mask,state["sender_started"],state.get("archive_baselines",{}).get(pair))
        stem=f"receiver-refetch-{pair}-{slot}"
        save_log(d,raw,log,stem+".log",stem+"-decoded.log")
        diagnostic.update(refetched_at=iso(),historical_uuid_verified=bool(expected.get("uuid")),
            note="Later diagnostic archive; may include unrelated sessions or rotation. Original run evidence preserved.",
            raw_file=stem+".log" if raw is not None else None,
            decoded_file=stem+"-decoded.log" if log is not None else None)
        history.append(diagnostic)
        write_json(d/"analysis.json",state["analysis"]);write_json(d/"state.json",state)
        try:await asyncio.to_thread(bundle,d)
        except OSError:
            state["warnings"].append("Updated evidence ZIP failed; refetched files remain separately available.")
            write_json(d/"state.json",state)
        return self.read(rid)

    async def stop(self,rid=None):
        if rid and rid!=self.active_id:raise ValueError("Run is not active.")
        if not self.task or self.task.done():return
        self.cancel_requested=True
        await interrupt(self.sender)
        # If still in preflight/capture initialization, the run checks this flag.
        if self.cap_proc and self.sender is None:
            await interrupt(self.cap_proc)
        if self.sender is None:
            await asyncio.gather(*(interrupt(p) for p in self.multi_caps))

    async def close(self):
        await self.stop()
        if self.task and not self.task.done():
            try:await asyncio.wait_for(asyncio.shield(self.task),20)
            except asyncio.TimeoutError:
                self.task.cancel()
                await asyncio.gather(self.task,return_exceptions=True)

    async def run(self,s,device,d,state):
        start=iso()
        state.update(status="running",started=start)
        cap_task=sender_task=None
        before=None;capture_started=False;sender_started=False
        def stage(label):
            state["stage"]=label
            write_json(d/"state.json",state)
        def warn(msg):
            state["warnings"].append(msg)
            write_json(d/"state.json",state)
        def check_cancel():
            if self.cancel_requested:raise asyncio.CancelledError
        async def spawn(args,name):
            proc=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.PIPE,
                      stderr=asyncio.subprocess.STDOUT,start_new_session=True)
            return proc,asyncio.create_task(drain(proc,d/name))
        try:
            stage("Resolving local test route")
            master,interface=await get_route(s.ip)
            check_cancel()
            if s.receiver_log:
                stage("Reading pre-test archive fingerprint")
                try:before=hashlib.sha256(await syslog.fetch_archive(s.ip,device["scheme"])).hexdigest()
                except Exception:warn("Pre-test archive unavailable; freshness comparison limited.")
            state["archive_baselines"]={"single":before} if before else {}
            check_cancel()
            if s.capture:
                stage("Starting filtered non-root packet capture")
                args=capture_command(shutil.which("dumpcap"),interface,master,s.ip,s.seconds,d/"capture.pcap")
                self.cap_proc,cap_task=await spawn(args,"capture.log")
                # Require pcap global header on disk and a live capture before sending audio.
                for _ in range(60):
                    check_cancel()
                    if self.cap_proc.returncode is not None:break
                    if (d/"capture.pcap").is_file() and (d/"capture.pcap").stat().st_size>=24:
                        capture_started=True;break
                    await asyncio.sleep(.1)
                if not capture_started or self.cap_proc.returncode is not None:
                    raise RuntimeError("Capture did not start; no audio sent. Check dumpcap permissions and capture.log.")
            check_cancel()
            stage("Running Master V2 diagnostic tone")
            state["sender_started"]=iso();write_json(d/"state.json",state)
            self.sender,sender_task=await spawn(make_command(s,device,master,self.script,self.root,d),"sender.log")
            sender_started=True
            if self.cancel_requested:await interrupt(self.sender)
            try:
                await asyncio.wait_for(self.sender.wait(),s.seconds+210)
            except asyncio.TimeoutError:
                await interrupt(self.sender)
                warn("Master test timed out; inspect receiver group manually.")
            state["sender_exit_code"]=self.sender.returncode
            if sender_task:
                try:await asyncio.wait_for(sender_task,10)
                except asyncio.TimeoutError:warn("Sender diagnostic pipe did not close in time.")
            if self.cap_proc and self.cap_proc.returncode is not None:
                warn("Packet capture stopped before the test completed; evidence may be incomplete.")
            stage("Finishing capture")
            if not self.cancel_requested:await asyncio.sleep(2)
            await interrupt(self.cap_proc)
            if cap_task:
                try:await asyncio.wait_for(cap_task,10)
                except asyncio.TimeoutError:warn("Capture diagnostic pipe did not close in time.")
            if s.receiver_log and not self.cancel_requested:
                stage("Collecting post-test diagnostics")
                diagnostic,raw,log=await collect_log(device,self.mask,state["sender_started"],before,s.refresh_log,check_cancel)
                state["analysis"]["receiver_collection"]=diagnostic
                state["refresh_request"]=diagnostic["refresh_request"]
                save_log(d,raw,log,"receiver.log","receiver-decoded.log")
                if diagnostic["status"]=="decoded":
                    state["analysis"]["receiver"]=diagnostic["receiver"]
                    state["analysis"]["freshness"]=diagnostic["freshness"]
                else:warn("Receiver diagnostics unavailable: "+diagnostic.get("error","unknown"))
            stage("Analyzing sender and wire evidence")
            if (d/"sender.json").is_file():
                try:state["analysis"]["sender"]=master_report.analyze(syslog.read_bounded(d/"sender.json",master_report.MAX_INPUT))
                except (ValueError,OSError,OverflowError) as exc:warn("Sender report invalid: "+str(exc))
            if capture_started and (d/"capture.pcap").is_file():
                try:
                    wire=await asyncio.to_thread(master_wire.analyze,syslog.read_bounded(d/"capture.pcap",master_wire.MAX_CAPTURE),local_timing=True,actual_rate=s.sample_rate if s.pcm_header=="divide10" else None)
                    state["analysis"]["correlation"]=correlate(wire,state["analysis"].get("receiver",{}),state["analysis"].get("freshness",{}))
                    for row in wire["sessions"]:row.pop("_local_first_media_ns",None)
                    state["analysis"]["wire"]=wire
                except (ValueError,OSError) as exc:warn("PCAP analysis failed: "+str(exc))
            if s.pcm_header=="divide10":
                proof=verify_pcm_header(state["analysis"].get("wire",{}),state["analysis"].get("sender",{}))
                state["analysis"]["pcm_header_verification"]=proof
                if not proof["verified"]:warn(proof["reason"])
            state["status"]="cancelled" if self.cancel_requested else "completed" if state["analysis"].get("sender",{}).get("sender_pass") and state.get("sender_exit_code")==0 and (s.pcm_header=="native" or state["analysis"]["pcm_header_verification"]["verified"]) else "failed"
        except asyncio.CancelledError:
            state["status"]="cancelled"
        except Exception as exc:
            state["status"]="failed"
            warn(str(exc)[:300] or type(exc).__name__)
        finally:
            await interrupt(self.sender)
            await interrupt(self.cap_proc)
            for task in (sender_task,cap_task):
                if task:
                    try:await asyncio.wait_for(task,5)
                    except (Exception,asyncio.CancelledError):task.cancel()
            self.sender=self.cap_proc=None
            if sender_started:
                state["warnings"].append("Check the receiver is standalone again in WiiM Home. No automatic ungroup or volume write is sent.")
            state["finished"]=iso()
            state["stage"]="Finished"
            write_json(d/"analysis.json",state["analysis"])
            write_json(d/"state.json",state)
            # Private evidence bundle, fixed filenames, no scripts/keys or unrelated traffic.
            try:
                bundle(d)
            except OSError:
                (d/"evidence.zip.tmp").unlink(missing_ok=True)
                warn("Evidence ZIP creation failed. Individual files remain available.")
