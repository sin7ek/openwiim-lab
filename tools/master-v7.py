#!/usr/bin/env python3
"""V7 pilot: measure live source delivery and tune the input lead, retaining V6 PCM."""
import argparse
import array
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time

spec=importlib.util.spec_from_file_location("mv6",Path(__file__).with_name("master-v6.py"))
v6=importlib.util.module_from_spec(spec);spec.loader.exec_module(v6)
v3,v2,v4=v6.v3,v6.v2,v6.v4
RATE,BLOCK=v6.RATE,v6.BLOCK
VERSION="7.4.0-experimental"
PULSE_MULTICHANNEL_AVAILABLE=True
SOAK_VOLUME_LIMIT_AVAILABLE=True
PULSE_8_MAP="front-left,front-right,front-center,lfe,side-left,side-right,aux0,aux1"
ROTATION_AVAILABLE=True
ROTATION_SECONDS=(1,2,4,8)
PAIR_CHANNELS={"front":(0,1),"center-sub":(2,),"surround":(4,5),"height":(6,7)}
ROTATION_GAIN_DB=-18

# Capability marker for the Lab UI (both settings must reach the native build).
LATENCY_SWEEP_AVAILABLE=True
QUEUE_1024_AVAILABLE=True
PREBUFFERS=(1,2,4,8,16,32,64)
BACKENDS=("fifo","fixture","alsa","pipewire","pulse-monitor","pulse-multichannel")
TARGET=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:,+-]{0,127}\Z")


def settings(raw):
    raw=dict(raw)
    backend=raw.pop("live_backend","fifo")
    target=raw.pop("capture_target",None)
    blocks=raw.pop("prebuffer_blocks",32)
    queue=raw.pop("native_queue_frames",8192)
    volume=raw.pop("max_volume",100)
    if type(volume) is not int or not 1<=volume<=100:raise ValueError("Invalid volume limit")
    if type(blocks) is not int or blocks not in PREBUFFERS:
        raise ValueError("Choose 1, 2, 4, 8, 16, 32 or 64 input prebuffer blocks")
    if type(queue) is not int or queue not in v2.QUEUE_CAPACITIES:
        raise ValueError("Choose 1024, 2048, 4096 or 8192 virtual queue frames")
    if backend not in BACKENDS:
        raise ValueError("Invalid live backend")
    mode=raw.pop("rotation_mode","off")
    interval=raw.pop("rotation_seconds",2)
    if mode not in ("off","pairs","channels") or type(interval) is not int or interval not in ROTATION_SECONDS:
        raise ValueError("Invalid listening rotation")
    if mode!="off" and "matrix" not in raw:
        matrix=v4.pcm_matrix.preset()
        matrix["center-sub"]=[[0,0,1,0,0,0,0,0],[0,0,1,0,0,0,0,0]]
        raw["matrix"]=matrix
    cfg=v6.settings(raw)
    if mode!="off":
        if cfg["source"] not in ("live","media") or backend=="fixture":
            raise ValueError("Listening rotation requires local media or stereo live PCM")
        if interval>=cfg["seconds"]:raise ValueError("Rotation interval must be shorter than the run")
        if len(rotation_order(cfg,mode))<2:
            raise ValueError("Listening rotation requires at least two selected slots")
    if backend!="fifo" and cfg["source"]!="live":
        raise ValueError("Capture backend requires live source")
    if backend in ("alsa","pipewire","pulse-monitor","pulse-multichannel"):
        if not isinstance(target,str) or not TARGET.fullmatch(target):
            raise ValueError("Explicit local capture target required")
        if backend=="pulse-monitor" and (mode=="off" or not target.endswith(".monitor")):
            raise ValueError("Pulse capture requires stereo rotation and an explicit .monitor source")
        if backend=="pulse-multichannel" and (mode!="off" or not target.endswith(".monitor")):
            raise ValueError("Eight-channel Pulse capture requires no rotation and an explicit .monitor source")
    elif target is not None:
        raise ValueError("This backend does not take a target")
    return dict(cfg,live_backend=backend,capture_target=target,prebuffer_blocks=blocks,queue_frames=queue,
                rotation_mode=mode,rotation_seconds=interval,max_volume=volume)


def capture_command(cfg):
    """No shell. Never open the default microphone implicitly."""
    backend=cfg["live_backend"]
    if backend=="fixture":
        return [sys.executable,"-u",str(Path(__file__).resolve()),"fixture","--seconds",str(cfg["seconds"]),"--pattern",cfg["pattern"]]
    target=cfg["capture_target"]
    if backend in ("alsa","pipewire","pulse-monitor","pulse-multichannel") and (not isinstance(target,str) or not TARGET.fullmatch(target)):
        raise ValueError("Explicit local capture target required")
    stereo=cfg.get("rotation_mode","off")!="off"
    channels="2" if stereo else "8"
    if backend=="pulse-monitor":
        if not stereo or not target.endswith(".monitor"):raise ValueError("Explicit stereo monitor required")
        return ["parec","--device="+target,"--raw","--format=s16le","--rate=48000","--channels=2"]
    if backend=="pulse-multichannel":
        if stereo or not target.endswith(".monitor"):raise ValueError("Explicit eight-channel monitor required")
        return ["parec","--device="+target,"--raw","--format=s16le","--rate=48000","--channels=8",
                "--channel-map="+PULSE_8_MAP,"--no-remix"]
    if backend=="alsa":
        return ["arecord","-q","--fatal-errors","-D",target,"-t","raw","-f","S16_LE","-r","48000","-c",channels]
    if backend=="pipewire":
        # Raw stdout on the NUC (little-endian); explicitly request the layout.
        # PipeWire may perform format conversion: no claim about hardware order.
        return ["pw-cat","--record","--target",target,"--rate","48000","--channels",channels,
                "--format","s16","--channel-map","FL,FR" if stereo else "FL,FR,FC,LFE,SL,SR,TFL,TFR","-"]
    raise ValueError("FIFO does not start a child process")


def validate_pulse_layout(cfg):
    """Refuse a stereo monitor silently upmixed into an eight-channel input."""
    if cfg["live_backend"]!="pulse-multichannel":return
    probe=subprocess.run(["pactl","-f","json","list","sources"],capture_output=True,check=True,timeout=10)
    rows=json.loads(probe.stdout)
    matches=[row for row in rows if row.get("name")==cfg["capture_target"]]
    if len(matches)!=1 or matches[0].get("channel_map")!=PULSE_8_MAP:
        raise ValueError("Eight-channel monitor must expose the exact FL,FR,C,LFE,SL,SR,aux0,aux1 map")


def rotation_order(cfg,mode):
    chosen={t["pair"] for t in cfg["targets"]}
    pairs=[channels for pair,channels in PAIR_CHANNELS.items() if pair in chosen]
    return pairs if mode=="pairs" else [(ch,) for pair in pairs for ch in pair]


class Rotation:
    """One continuous stereo timeline, hard handoff at exact frame boundaries."""
    def __init__(self,cfg):
        self.mode=cfg["rotation_mode"]
        self.order=rotation_order(cfg,self.mode)
        self.slot_frames=cfg["rotation_seconds"]*RATE
        self.gain=10**(ROTATION_GAIN_DB/20)
        self.digest=hashlib.sha256()
        self.frames=0

    def process(self,raw):
        if len(raw)%4:raise ValueError("Partial stereo frame")
        samples=array.array("h");samples.frombytes(raw)
        if sys.byteorder!="little":samples.byteswap()
        count=len(samples)//2
        out=array.array("h",[0])*(8*count)
        offset=0
        while offset<count:
            frame=self.frames+offset
            channels=self.order[(frame//self.slot_frames)%len(self.order)]
            length=min(count-offset,self.slot_frames-frame%self.slot_frames)
            stop=offset+length
            if len(channels)==2:
                for side,ch in enumerate(channels):
                    out[8*offset+ch:8*stop:8]=array.array("h",
                        (round(v*self.gain) for v in samples[2*offset+side:2*stop:2]))
            else:
                mono=array.array("h",(round((samples[2*i]+samples[2*i+1])*.5*self.gain)
                                      for i in range(offset,stop)))
                out[8*offset+channels[0]:8*stop:8]=mono
            offset=stop
        self.digest.update(raw)
        self.frames+=count
        if sys.byteorder!="little":out.byteswap()
        return out.tobytes()

    def report(self):
        return dict(mode=self.mode,slot_seconds=self.slot_frames/RATE,
                    order=["/".join(v4.CHANNELS[ch] for ch in slot) for slot in self.order],
                    source_frames=self.frames,source_channels=2,source_gain_db=ROTATION_GAIN_DB,
                    stereo_sha256=self.digest.hexdigest(),
                    switches=max(0,(self.frames-1)//self.slot_frames),
                    transition="Hard sample boundary before matrix/gain/delay; no restart or fade.",
                    limitations="No independent LFE signal. Payload continuity is not acoustic sync; DSP delays, levels and speaker placement affect handoff.")


class Delivery:
    """Host monotonic block delivery, not a physical source/DAC clock estimate."""
    def __init__(self):
        self.first=self.last=None;self.blocks=0;self.max_gap_ns=0
        self.min_residual_ns=0;self.max_residual_ns=0;self.last_residual_ns=0
        self.lead_min=None;self.lead_max=None;self.fastest_min=None;self.samples=[]
    def record(self,now_ns,lead_frames=None,fastest_lead=None):
        if self.first is None:self.first=now_ns
        if self.last is not None:
            if now_ns<self.last:raise ValueError("Monotonic delivery clock moved backwards")
            self.max_gap_ns=max(self.max_gap_ns,now_ns-self.last)
        residual=now_ns-self.first-self.blocks*BLOCK*10**9//RATE
        self.blocks+=1;self.last=now_ns;self.last_residual_ns=residual
        self.min_residual_ns=min(self.min_residual_ns,residual)
        self.max_residual_ns=max(self.max_residual_ns,residual)
        if lead_frames is not None:
            self.lead_min=lead_frames if self.lead_min is None else min(self.lead_min,lead_frames)
            self.lead_max=lead_frames if self.lead_max is None else max(self.lead_max,lead_frames)
        if fastest_lead is not None:
            self.fastest_min=fastest_lead if self.fastest_min is None else min(self.fastest_min,fastest_lead)
        if self.blocks==1 or self.blocks%256==0:
            row=dict(frames=self.blocks*BLOCK,elapsed_ms=(now_ns-self.first)/1e6,
                     residual_ms=residual/1e6,slowest_peer_lead_frames=lead_frames,fastest_peer_lead_frames=fastest_lead)
            if len(self.samples)<128:self.samples.append(row)
            else:self.samples[-1]=row
    def report(self):
        elapsed=None if self.first is None else (self.last-self.first)/1e9
        rate=(self.blocks-1)*BLOCK/elapsed if elapsed and self.blocks>1 else None
        return dict(blocks=self.blocks,read_span_s=elapsed,observed_delivery_frames_per_s=rate,
                    delivery_rate_error_ppm=(rate/RATE-1)*1e6 if rate is not None else None,
                    max_read_gap_ms=self.max_gap_ns/1e6,
                    min_delivery_residual_ms=self.min_residual_ns/1e6,
                    max_delivery_residual_ms=self.max_residual_ns/1e6,
                    last_delivery_residual_ms=self.last_residual_ns/1e6,
                    min_slowest_peer_lead_frames=self.lead_min,max_slowest_peer_lead_frames=self.lead_max,
                    min_fastest_peer_lead_frames=self.fastest_min,samples=self.samples,
                    limitations="Host read completions include buffering, backpressure and scheduling. Lead is published PCM minus peer TCP acceptance, not audible latency or physical oscillator drift.")


class Source(v6.Source):
    def __init__(self,cfg,path):
        self.backend=cfg["live_backend"]
        if self.backend!="fifo":
            if path is not None:raise ValueError("Direct capture must not specify a FIFO/file")
            path="-"
        super().__init__(cfg,path)
        self.capture=None;self.capture_status=None;self.delivery=Delivery()
        self.released=threading.Event()
        self.rotation=Rotation(cfg) if cfg["rotation_mode"]!="off" else None
        self.media_anchor=None
        self.media_format=None
        if self.rotation and cfg["source"]=="media":
            fmt=Path(self.path).suffix.lower()[1:]
            probe=subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-f",fmt,
                "-show_entries","stream=channels,sample_rate,channel_layout,duration:format=duration",
                "-select_streams","a:0","-of","json",self.path],capture_output=True,check=True,timeout=10)
            meta=json.loads(probe.stdout)
            streams=meta.get("streams",[])
            if len(streams)!=1:raise ValueError("Expected one selected audio stream")
            info=streams[0]
            channels=info.get("channels",0)
            if not 1<=channels<=8 or (channels>2 and info.get("channel_layout") in (None,"","unknown")):
                raise ValueError("Rotation media needs mono/stereo or a known 3–8 channel layout")
            duration=info.get("duration") or meta.get("format",{}).get("duration")
            if duration not in (None,"N/A") and float(duration)<cfg["seconds"]:
                raise ValueError("Local audio file is shorter than requested duration")
            self.media_format={k:info.get(k) for k in ("channels","sample_rate","channel_layout")}

    def media_pipe(self):
        if not self.rotation:return super().media_pipe()
        return subprocess.Popen(["ffmpeg","-v","error","-nostdin","-protocol_whitelist","file,pipe",
            "-f",Path(self.path).suffix.lower()[1:],"-i",self.path,"-map","0:a:0","-t",str(self.cfg["seconds"]),
            "-ac","2","-ar",str(RATE),"-c:a","pcm_s16le","-f","s16le","pipe:1"],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)

    def read_stereo(self,fd):
        buf=bytearray();deadline=time.monotonic()+10
        while len(buf)<BLOCK*4:
            if self.stop.is_set():raise RuntimeError("Input cancelled")
            if time.monotonic()>deadline:raise TimeoutError("Stereo PCM input stalled or missing writer")
            if not select.select([fd],[],[],.1)[0]:continue
            try:chunk=os.read(fd,BLOCK*4-len(buf))
            except BlockingIOError:continue
            if not chunk:
                if self.live and self.path!="-" and self.frames==0 and not buf:
                    self.stop.wait(.05);continue
                raise EOFError("Stereo PCM ended before requested duration")
            buf.extend(chunk)
        if self.media_format is not None:
            if self.media_anchor is None:self.media_anchor=time.monotonic()
            if self.stop.wait(max(0,self.media_anchor+self.frames/RATE-time.monotonic())):
                raise RuntimeError("Input cancelled")
        return self.rotation.process(buf)
    def read_block(self,fd):
        if self.backend!="fifo":
            if self.capture is None:
                self.capture=subprocess.Popen(capture_command(self.cfg),stdin=subprocess.DEVNULL,
                                               stdout=subprocess.PIPE,stderr=None)
            fd=self.capture.stdout.fileno()
        raw=self.read_stereo(fd) if self.rotation else super().read_block(fd)
        if self.live or self.rotation:
            # Snapshot before this new block is published; the largest pending
            # lead is on the slowest peer, not the receiver's render buffer.
            lead=fastest=None
            if self.released.is_set():
                acks=[os.fstat(a).st_size for a in self.ring.acks]
                lead=(self.ring.end-min(acks))//4
                fastest=(self.ring.end-max(acks))//4
            self.delivery.record(time.monotonic_ns(),lead,fastest)
        return raw
    def produce(self):
        try:
            super().produce()
        finally:
            if self.capture is not None:
                p=self.capture
                try:
                    if self.backend=="fixture" and self.error is None:
                        if p.wait(timeout=3)!=0:self.error="Paced fixture process failed"
                    else:
                        rc=p.poll()
                        if rc not in (None,0) and self.error is None:self.error=f"Capture exited: {rc}"
                except subprocess.TimeoutExpired:
                    self.error="Paced fixture process did not finish"
                finally:
                    if p.poll() is None:
                        p.terminate()
                        try:p.wait(timeout=2)
                        except subprocess.TimeoutExpired:p.kill();p.wait()
                    p.stdout.close()
                    self.capture_status=p.returncode
    def before_release(self):
        self.thread=threading.Thread(target=self.produce,daemon=True);self.thread.start()
        deadline=time.monotonic()+12
        target=min(self.cfg["prebuffer_blocks"]*BLOCK,self.total)
        start=time.monotonic()
        while self.frames<target:
            if self.error:raise RuntimeError(self.error)
            if time.monotonic()>=deadline:raise TimeoutError("V7 input prebuffer not ready")
            time.sleep(.005)
        if self.error:raise RuntimeError(self.error)
        self.result["prebuffer_frames"]=self.frames
        self.result["prebuffer_wait_ms"]=(time.monotonic()-start)*1000
        self.released.set()
        print(f"MV7 INPUT READY frames={self.frames}",flush=True)
    def finalize(self):
        super().finalize()
        if self.rotation:
            self.result["rotation"]=dict(self.rotation.report(),media_input=self.media_format)
        self.result["live_delivery"]=dict(self.delivery.report(),
            backend="media-paced" if self.media_format is not None else self.backend,
            target_prebuffer_frames=self.cfg["prebuffer_blocks"]*BLOCK,
            observed_prebuffer_frames=self.result.get("prebuffer_frames"),
            prebuffer_wait_ms=self.result.get("prebuffer_wait_ms"),capture_exit_code=self.capture_status,
            wire_codec="pcm_s16le",clock_correction="off",native_queue_frames=self.cfg["queue_frames"])


def fixture(seconds,pattern="sequence"):
    """Independent paced process; generates diagnostic signals, not saved music."""
    if type(seconds) is not int or not 8<=seconds<=3600 or seconds%8:
        raise ValueError("Fixture duration must be 8–3600 s in multiples of eight")
    with tempfile.TemporaryDirectory(prefix="v7-fixture-") as directory:
        path=Path(directory)/"eight.pcm"
        v3.generate(path,8,pattern);base=path.read_bytes()
    start=time.monotonic()
    for frame in range(0,seconds*RATE,BLOCK):
        index=(frame%(8*RATE))*16
        block=array.array("h");block.frombytes(base[index:index+BLOCK*16])
        if sys.byteorder!="little":block.byteswap()
        gain=1-(frame//(8*RATE)%16)/32
        if gain!=1:block=array.array("h",(round(n*gain) for n in block))
        if sys.byteorder!="little":block.byteswap()
        sys.stdout.buffer.write(block.tobytes());sys.stdout.buffer.flush()
        remaining=start+(frame+BLOCK)/RATE-time.monotonic()
        if remaining>0:time.sleep(remaining)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("plan","test","fixture"))
    parser.add_argument("--config",type=Path)
    parser.add_argument("--seconds",type=int)
    parser.add_argument("--pattern",choices=("sequence","continuous"),default="sequence")
    parser.add_argument("--input")
    parser.add_argument("--root",type=Path,default=Path.home()/"openwiim-lab/evidence/firmware/arylic-rootfs")
    parser.add_argument("--report",type=Path)
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    if args.action=="fixture":
        if args.seconds is None:parser.error("Fixture requires --seconds")
        fixture(args.seconds,args.pattern);return 0
    if args.config is None or args.config.stat().st_size>32768:parser.error("Required: bounded config JSON")
    cfg=settings(json.loads(args.config.read_text()))
    if args.report and args.report.exists():parser.error("Report already exists")
    result=dict(version=VERSION,settings=cfg,expected_frames=RATE*cfg["seconds"],
        sender_pass=False,receiver_audio_verified=False,receiver_sync_verified=False,join_attempted=False)
    try:
        validate_pulse_layout(cfg)
        source=Source(cfg,args.input)
        if cfg["live_backend"] in ("alsa","pipewire","pulse-monitor","pulse-multichannel") and not shutil.which(capture_command(cfg)[0]):
            raise RuntimeError("Capture tool not installed")
        with tempfile.TemporaryDirectory(prefix="master-v7-") as directory:
            work=Path(directory)
            if args.action=="plan" or not args.run:
                source.prepare(cfg,work,result);result["prepare_pass"]=True
                result["note"]="Plan only; no capture or playback."
            else:
                with open(Path(tempfile.gettempdir())/f"openwiim-master-v2-{os.getuid()}.lock","a") as guard:
                    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    try:v3.run(cfg,work,result,args.root.expanduser().resolve(),
                               prepare_fn=source.prepare,before_release=source.before_release)
                    finally:
                        if hasattr(source,"result"):source.finalize()
    except (Exception,KeyboardInterrupt) as exc:
        result.update(error_type=type(exc).__name__,error=str(exc),sender_pass=False)
        print("Experiment failed:",str(exc),file=sys.stderr)
    v2.report_write(args.report,result)
    print(json.dumps({k:result.get(k) for k in ("version","sender_pass","prepare_pass","error","expected_frames","live_delivery","rotation")},indent=2))
    return 0 if result.get("sender_pass") or result.get("prepare_pass") else 1

if __name__=="__main__":sys.exit(main())
