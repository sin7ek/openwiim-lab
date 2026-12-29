#!/usr/bin/env python3
"""Bounded live/file 8-channel PCM on the validated V3 one-clock transport."""
import argparse
import array
import fcntl
import hashlib
import importlib.util
import ipaddress
import json
import math
import os
from pathlib import Path
import select
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack

spec=importlib.util.spec_from_file_location("mv3",Path(__file__).with_name("master-v3.py"))
v3=importlib.util.module_from_spec(spec);spec.loader.exec_module(v3)
v2=v3.v2
matrix_spec=importlib.util.spec_from_file_location("pcm_matrix",Path(__file__).with_name("pcm_matrix.py"))
pcm_matrix=importlib.util.module_from_spec(matrix_spec);matrix_spec.loader.exec_module(pcm_matrix)
RATE=48000
CHANNELS=("FL","FR","C","LFE","SL","SR","HL","HR")
BLOCK=1024
PREBUFFER=32*BLOCK
VERSION="4.1.0-experimental"
MATRIX_AVAILABLE=True


def settings(raw):
    raw=dict(raw)
    source=raw.pop("source","test")
    if source not in ("test","raw","media","live"):
        raise ValueError("Invalid input source")
    def numbers(key,lo,hi):
        values=raw.pop(key,[0]*8)
        if not isinstance(values,list) or len(values)!=8 or any(
            type(x) not in (int,float) or not math.isfinite(x) or not lo<=x<=hi for x in values):
            raise ValueError(f"{key} requires eight values in {lo}..{hi}")
        return values
    gains=numbers("gain_db",-60,12)
    delays=numbers("delay_ms",0,250)
    matrix=pcm_matrix.validate(raw.pop("matrix",pcm_matrix.preset()))
    return dict(v3.config(raw),source=source,gain_db=gains,delay_ms=delays,matrix=matrix)


class DSP:
    """Sample-domain gain/delay followed by an explicit stereo routing matrix."""
    def __init__(self,cfg):
        self.gains=[10**(x/20) for x in cfg["gain_db"]]
        self.delays=[round(x*RATE/1000) for x in cfg["delay_ms"]]
        self.history=[array.array("h",[0])*n for n in self.delays]
        self.clipped=[0]*8
        self.peaks=[0]*8
        self.matrix=cfg["matrix"]
        self.mixers={p:[[(i,w) for i,w in enumerate(row) if w] for row in rows]
                     for p,rows in self.matrix.items()}
        self.output_clipped={p:[0,0] for p in self.matrix}
        self.output_peaks={p:[0,0] for p in self.matrix}
    def process(self,raw):
        if len(raw)!=BLOCK*16: raise ValueError("Expected complete 1024-frame block")
        samples=array.array("h");samples.frombytes(raw)
        if sys.byteorder!="little":samples.byteswap()
        channels=[]
        for i in range(8):
            values=samples[i::8]
            if self.delays[i]:
                values=self.history[i]+values
                self.history[i]=values[BLOCK:]
                values=values[:BLOCK]
            gain=self.gains[i]
            if gain!=1:
                out=array.array("h")
                for v in values:
                    scaled=round(v*gain)
                    if scaled<-32768 or scaled>32767:self.clipped[i]+=1
                    out.append(max(-32768,min(32767,scaled)))
                values=out
            self.peaks[i]=max(self.peaks[i],max(map(abs,values)))
            channels.append(values)
        pairs={}
        for pair,mixers in self.mixers.items():
            a=array.array("h",[0])*(BLOCK*2)
            for c,terms in enumerate(mixers):
                if len(terms)==1 and terms[0][1]==1:
                    out=channels[terms[0][0]]
                elif not terms:
                    out=array.array("h",[0])*BLOCK
                else:
                    active=[(channels[i],w) for i,w in terms]
                    out=array.array("h")
                    clipped=0
                    if len(active)==1:
                        x,a1=active[0]
                        mixed=(round(v*a1) for v in x)
                    elif len(active)==2:
                        (x,a1),(y,a2)=active
                        mixed=(round(v*a1+w*a2) for v,w in zip(x,y))
                    else:
                        weights=[w for _,w in active]
                        mixed=(round(sum(v*w for v,w in zip(frame,weights)))
                               for frame in zip(*(values for values,_ in active)))
                    for scaled in mixed:
                        clipped+=not -32768<=scaled<=32767
                        out.append(max(-32768,min(32767,scaled)))
                    self.output_clipped[pair][c]+=clipped
                self.output_peaks[pair][c]=max(self.output_peaks[pair][c],max(map(abs,out)))
                a[c::2]=out
            if sys.byteorder!="little":a.byteswap()
            pairs[pair]=a.tobytes()
        return pairs


class Source:
    def __init__(self,cfg,path):
        self.cfg=cfg;self.path=path;self.live=cfg["source"]=="live"
        self.total=cfg["seconds"]*RATE
        self.frames=0;self.error=None;self.thread=None;self.stop=threading.Event()
        self.dsp=DSP(cfg);self.input_hash=hashlib.sha256()
        self.hashes={t["pair"]:hashlib.sha256() for t in cfg["targets"]}
        self.started=None;self.ended=None
        if cfg["source"]=="test":
            if path is not None:raise ValueError("Test source takes no input path")
        elif self.live and path=="-":pass
        else:
            if not path or path=="-":raise ValueError("This source requires a local file or FIFO")
            p=Path(path).expanduser()
            if p.is_symlink():raise ValueError("Input symlinks are not allowed")
            mode=p.stat().st_mode
            if (self.live and not stat.S_ISFIFO(mode)) or (not self.live and not stat.S_ISREG(mode)):
                raise ValueError("Live input requires FIFO; file input requires a regular file")
            self.path=str(p.resolve())
            if cfg["source"]=="media" and p.suffix.lower() not in (".wav",".flac"):
                raise ValueError("Only local WAV/FLAC media is supported")
            if cfg["source"]=="raw" and p.stat().st_size<self.total*16:
                raise ValueError("Raw PCM file is shorter than requested duration")

    def prepare(self,cfg,work,result):
        self.work=work;self.bridge=work/"bridge";self.bridge.mkdir()
        self.result=result
        for t in cfg["targets"]:(self.bridge/(t["pair"]+".pcm")).touch()
        (self.bridge/"ready").touch()
        # The native master always sees the validated continuous carrier.
        v2.make_tone(self.bridge/"carrier.pcm",RATE,cfg["seconds"],-26,"front")
        shutil.copyfile(self.bridge/"carrier.pcm",work/"test.pcm")
        with (self.bridge/"carrier.pcm").open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        result["carrier"]={"type":"continuous-front-diagnostic","sha256":digest,"bytes":self.total*4}
        result["routes"]=[dict(t,role=v3.ROLES[t["pair"]],channels=[pcm_matrix.label(row) for row in cfg["matrix"][t["pair"]]],
            matrix=cfg["matrix"][t["pair"]],
            expected_sha256=None,expected_bytes=self.total*4,
            wire_rate=RATE//10 if t["header"]=="divide10" else RATE) for t in cfg["targets"]]
        header=(["#define MV4_LIVE 1"] if self.live else [])+[
            "#define MV3_COUNT "+str(len(cfg["targets"])),"#define MV3_BYTES "+str(self.total*4),
            "static const struct { unsigned ip; const char *path; unsigned marker; } mv3_config[] = {"]
        for t in result["routes"]:
            ip=int.from_bytes(ipaddress.IPv4Address(t["ip"]).packed,"little")
            header.append('{%du,"/pcm-bridge/%s.pcm",%du},'%(ip,t["pair"],t["wire_rate"]))
        (work/"mv3_config.h").write_text("\n".join(header+["};",""]))
        if cfg["source"]=="test":
            self.path=str(work/"generated.pcm")
            v3.generate(Path(self.path),cfg["seconds"],cfg["pattern"])
        if not self.live:
            self.produce()
            self.finalize()
            if not self.result["input"]["complete"]:raise RuntimeError(self.error or "Incomplete input")
        return self.bridge

    def media_pipe(self):
        fmt=Path(self.path).suffix.lower()[1:]
        probe=subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-f",fmt,
              "-show_entries","stream=channels,sample_rate,codec_type","-select_streams","a:0",
              "-of","json",self.path],capture_output=True,check=True,timeout=10)
        streams=json.loads(probe.stdout)["streams"]
        if len(streams)!=1 or streams[0].get("channels")!=8 or str(streams[0].get("sample_rate"))!="48000":
            raise ValueError("Media must have exactly eight channels at 48 kHz; no automatic remapping")
        return subprocess.Popen(["ffmpeg","-v","error","-nostdin","-protocol_whitelist","file,pipe",
           "-f",fmt,"-i",self.path,"-map","0:a:0","-t",str(self.cfg["seconds"]),
           "-c:a","pcm_s16le","-f","s16le","pipe:1"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)

    def read_block(self,fd):
        buf=bytearray();deadline=time.monotonic()+10
        while len(buf)<BLOCK*16:
            if self.stop.is_set():raise RuntimeError("Input cancelled")
            if time.monotonic()>deadline:raise TimeoutError("PCM input stalled or missing writer")
            if not select.select([fd],[],[],.1)[0]:continue
            try:chunk=os.read(fd,BLOCK*16-len(buf))
            except BlockingIOError:continue
            if not chunk:
                if self.live and self.path!="-" and self.frames==0 and not buf:
                    time.sleep(.05);continue
                raise EOFError("PCM source ended before requested duration")
            buf.extend(chunk)
        return bytes(buf)

    def produce(self):
        decoder=None
        self.started=time.monotonic()
        try:
            with ExitStack() as stack:
                if self.cfg["source"]=="media":
                    decoder=self.media_pipe();fd=decoder.stdout.fileno()
                elif self.live and self.path=="-":fd=sys.stdin.fileno()
                else:
                    flags=os.O_RDONLY|os.O_NOFOLLOW|(os.O_NONBLOCK if self.live else 0)
                    fd=os.open(self.path,flags);stack.callback(os.close,fd)
                    if (self.live and not stat.S_ISFIFO(os.fstat(fd).st_mode)) or (
                            not self.live and not stat.S_ISREG(os.fstat(fd).st_mode)):
                        raise ValueError("Input changed type")
                outs={p:stack.enter_context((self.bridge/(p+".pcm")).open("ab",buffering=0)) for p in self.hashes}
                ready=stack.enter_context((self.bridge/"ready").open("r+b",buffering=0))
                while self.frames<self.total:
                    raw=self.read_block(fd)
                    self.input_hash.update(raw)
                    pairs=self.dsp.process(raw)
                    for p,out in outs.items():
                        data=pairs[p]
                        if out.write(data)!=len(data):raise IOError("Short PCM spool write")
                        self.hashes[p].update(data)
                    # All pair bytes reach the kernel before advancing common watermark.
                    ready.truncate((self.frames+BLOCK)*4)
                    self.frames+=BLOCK
                if decoder and decoder.wait(timeout=10)!=0:raise RuntimeError("Media decoder failed")
        except Exception as exc:self.error=f"{type(exc).__name__}: {exc}"
        finally:
            if decoder:
                if decoder.poll() is None:decoder.kill()
                decoder.wait();decoder.stdout.close()
            self.ended=time.monotonic()

    def before_release(self):
        if not self.live:return
        self.thread=threading.Thread(target=self.produce,daemon=True);self.thread.start()
        deadline=time.monotonic()+12
        while self.frames<min(PREBUFFER,self.total):
            if self.error:raise RuntimeError(self.error)
            if time.monotonic()>=deadline:raise TimeoutError("Live prebuffer not ready")
            time.sleep(.025)
        if self.error:raise RuntimeError(self.error)
        self.result["prebuffer_frames"]=self.frames
        print(f"MV4 INPUT READY frames={self.frames}",flush=True)

    def finalize(self):
        if self.thread:
            if self.thread.is_alive():self.stop.set()
            self.thread.join(timeout=12)
        complete=self.frames==self.total and self.error is None and not (self.thread and self.thread.is_alive())
        self.result["input"]={"source":self.cfg["source"],"frames":self.frames,"expected_frames":self.total,
              "complete":complete,"sha256":self.input_hash.hexdigest(),"clipped_samples":self.dsp.clipped,
              "peak_abs":self.dsp.peaks,"delay_frames":self.dsp.delays,"gain_db":self.cfg["gain_db"],
              "matrix":self.cfg["matrix"],"output_clipped_samples":self.dsp.output_clipped,
              "output_peak_abs":self.dsp.output_peaks,
              "full_scale_peak_bound":pcm_matrix.headroom(self.cfg["matrix"],self.cfg["gain_db"]),
              "error":self.error,"elapsed_s":round(self.ended-self.started,3) if self.ended and self.started else None}
        for t in self.result.get("routes",[])+self.result.get("peer_results",[]):
            t["expected_sha256"]=self.hashes[t["pair"]].hexdigest() if complete else None
        if not complete:self.result["sender_pass"]=False


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("plan","test"))
    parser.add_argument("--config",type=Path,required=True)
    parser.add_argument("--input",help="Local raw/WAV/FLAC file, FIFO or - for live stdin")
    parser.add_argument("--root",type=Path,default=Path.home()/"openwiim-lab/evidence/firmware/arylic-rootfs")
    parser.add_argument("--report",type=Path)
    parser.add_argument("--run",action="store_true")
    args=parser.parse_args()
    if args.config.stat().st_size>32768:parser.error("Configuration too large")
    cfg=settings(json.loads(args.config.read_text()))
    if args.report and args.report.exists():parser.error("Report already exists")
    result=dict(version=VERSION,settings=cfg,expected_frames=RATE*cfg["seconds"],
        sender_pass=False,receiver_audio_verified=False,receiver_sync_verified=False,join_attempted=False)
    try:
        source=Source(cfg,args.input)
        with tempfile.TemporaryDirectory(prefix="master-v4-") as directory:
            work=Path(directory)
            if args.action=="plan" or not args.run:
                source.prepare(cfg,work,result)
                result["prepare_pass"]=True
                if source.live:result["note"]="Live plan only; no input read or playback"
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
    print(json.dumps(result,indent=2))
    return 0 if result.get("sender_pass") or result.get("prepare_pass") else 1

if __name__=="__main__":sys.exit(main())
