#!/usr/bin/env python3
"""V6: bounded live/file eight-channel PCM with a single native WMRM clock."""
import argparse
import fcntl
import hashlib
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time
from contextlib import ExitStack

spec=importlib.util.spec_from_file_location("mv5",Path(__file__).with_name("master-v5.py"))
v5=importlib.util.module_from_spec(spec);spec.loader.exec_module(v5)
v4,v3,v2=v5.v4,v5.v3,v5.v2
RATE=v4.RATE
BLOCK=v4.BLOCK
BYTES=BLOCK*4
RING_BYTES=v5.PERIOD_BYTES
VERSION="6.0.0-experimental"


def settings(raw):
    seconds=raw.get("seconds",120)
    if type(seconds) is not int or not 8<=seconds<=3600 or seconds%8:
        raise ValueError("V6: choose 8–3600 s in multiples of eight")
    return dict(v4.settings(dict(raw,seconds=8)),seconds=seconds)


class Ring:
    """Single writer; atomic sparse-size watermarks, one ACK per sink.

    ACKs count only complete media records accepted by TCP. A stalled
    peer holds all writers back; no oldest-frame overwrite or zero fill.
    """
    def __init__(self,ready,acks,total,capacity=RING_BYTES):
        self.ready=ready;self.acks=acks;self.total=total;self.capacity=capacity
        self.end=0;self.previous=[0]*len(acks)
        self.high_water=0;self.waits=0;self.max_wait_ms=0
    def reserve(self,stop):
        start=time.monotonic();waited=False
        while True:
            if stop.is_set():raise RuntimeError("Input cancelled")
            values=[os.fstat(fd).st_size for fd in self.acks]
            if any(a<b or a>self.end or a%BYTES for a,b in zip(values,self.previous)):
                raise RuntimeError("Invalid ring consumer watermark")
            self.previous=values
            if self.end+BYTES-min(values)<=self.capacity:
                if waited:self.max_wait_ms=max(self.max_wait_ms,(time.monotonic()-start)*1000)
                return self.end%self.capacity
            if not waited:self.waits+=1;waited=True
            if time.monotonic()-start>10:raise TimeoutError("Ring consumer stalled")
            stop.wait(.005)
    def publish(self):
        if self.end+BYTES>self.total:raise ValueError("Ring length exceeded")
        self.end+=BYTES
        os.ftruncate(self.ready,self.end)
        self.high_water=max(self.high_water,self.end-min(self.previous))


class Source(v4.Source):
    def prepare(self,cfg,work,result):
        self.work=work;self.bridge=work/"bridge";self.bridge.mkdir()
        self.result=result;self.acks=work/"acks";self.acks.mkdir()
        for i,t in enumerate(cfg["targets"]):
            with (self.bridge/(t["pair"]+".pcm")).open("xb") as f:f.truncate(RING_BYTES)
            (self.acks/str(i)).touch()
        (self.bridge/"ready").touch()
        v2.make_tone(self.bridge/"carrier.pcm",RATE,8,-26,"front")
        shutil.copyfile(self.bridge/"carrier.pcm",work/"test.pcm")
        carrier=(work/"test.pcm").read_bytes()
        if len(carrier)!=v5.PERIOD_BYTES:raise ValueError("Invalid periodic carrier")
        result["carrier"]={"type":"continuous-front-diagnostic","sha256":v5.repeated_digest(carrier,cfg["seconds"]//8),
                           "bytes":self.total*4,"fixture_bytes":len(carrier)}
        result["routes"]=[dict(t,role=v3.ROLES[t["pair"]],channels=[v4.pcm_matrix.label(row) for row in cfg["matrix"][t["pair"]]],
            matrix=cfg["matrix"][t["pair"]],expected_sha256=None,expected_bytes=self.total*4,
            wire_rate=RATE//10 if t["header"]=="divide10" else RATE) for t in cfg["targets"]]
        header=[f"#define MV3_COUNT {len(cfg['targets'])}",f"#define MV3_BYTES {self.total*4}",
                f"#define MV5_PERIOD_BYTES {v5.PERIOD_BYTES}u",f"#define MV6_RING_BYTES {RING_BYTES}u",
                "static const struct { unsigned ip; const char *path; unsigned marker; } mv3_config[] = {"]
        for t in result["routes"]:
            ip=int.from_bytes(ipaddress.IPv4Address(t["ip"]).packed,"little")
            header.append('{%du,"/pcm-bridge/%s.pcm",%du},'%(ip,t["pair"],t["wire_rate"]))
        (work/"mv3_config.h").write_text("\n".join(header+["};",""]))
        if cfg["source"]=="test":
            self.path=str(work/"generated.pcm")
            v3.generate(Path(self.path),8,cfg["pattern"])
        result.update(periodic_bytes=v5.PERIOD_BYTES,ring_bytes=RING_BYTES,
                      ring_capacity_frames=RING_BYTES//4,note="Bounded input; exact per-peer SHA-256 after complete source. No reconnect, silent fill or acoustic verification.")
        return self.bridge

    def produce(self):
        decoder=None;self.started=time.monotonic()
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
                outs={p:stack.enter_context((self.bridge/(p+".pcm")).open("r+b",buffering=0)).fileno() for p in self.hashes}
                ready=stack.enter_context((self.bridge/"ready").open("r+b",buffering=0)).fileno()
                acks=[stack.enter_context((self.acks/str(i)).open("rb",buffering=0)).fileno() for i in range(len(outs))]
                self.ring=Ring(ready,acks,self.total*4)
                while self.frames<self.total:
                    slot=self.ring.reserve(self.stop)
                    if self.cfg["source"]=="test" and self.frames%(RATE*8)==0:os.lseek(fd,0,os.SEEK_SET)
                    raw=self.read_block(fd)
                    self.input_hash.update(raw)
                    pairs=self.dsp.process(raw)
                    for p,out in outs.items():
                        data=pairs[p]
                        if os.pwrite(out,data,slot)!=BYTES:raise IOError("Short ring write")
                        self.hashes[p].update(data)
                    self.ring.publish()
                    self.frames+=BLOCK
                if decoder and decoder.wait(timeout=10)!=0:raise RuntimeError("Media decoder failed")
        except Exception as exc:self.error=f"{type(exc).__name__}: {exc}"
        finally:
            if decoder:
                if decoder.poll() is None:decoder.kill()
                decoder.wait();decoder.stdout.close()
            self.ended=time.monotonic()

    def before_release(self):
        # Even disk input is incremental, only after all peers joined.
        import threading
        self.thread=threading.Thread(target=self.produce,daemon=True);self.thread.start()
        deadline=time.monotonic()+12
        while self.frames<min(v4.PREBUFFER,self.total):
            if self.error:raise RuntimeError(self.error)
            if time.monotonic()>=deadline:raise TimeoutError("V6 input prebuffer not ready")
            time.sleep(.025)
        if self.error:raise RuntimeError(self.error)
        self.result["prebuffer_frames"]=self.frames
        print(f"MV6 INPUT READY frames={self.frames}",flush=True)

    def finalize(self):
        super().finalize()
        if hasattr(self,"ring"):
            self.result["ring"]={"capacity_bytes_per_peer":RING_BYTES,"max_outstanding_bytes":self.ring.high_water,
                "producer_backpressure_events":self.ring.waits,"max_backpressure_wait_ms":self.ring.max_wait_ms,
                "committed_bytes_per_peer":[p.stat().st_size for p in sorted(self.acks.iterdir())]}
            if any(n!=self.total*4 for n in self.result["ring"]["committed_bytes_per_peer"]):
                self.result["sender_pass"]=False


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
        with tempfile.TemporaryDirectory(prefix="master-v6-") as directory:
            work=Path(directory)
            if args.action=="plan" or not args.run:
                source.prepare(cfg,work,result);result["prepare_pass"]=True
                result["note"]="Plan only; no external input read or playback."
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
    print(json.dumps({k:result.get(k) for k in ("version","sender_pass","prepare_pass","error","expected_frames","ring")},indent=2))
    return 0 if result.get("sender_pass") or result.get("prepare_pass") else 1

if __name__=="__main__":sys.exit(main())
