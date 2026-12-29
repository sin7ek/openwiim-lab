#!/usr/bin/env python3
"""V5 bounded-memory continuous diagnostic soak (no live input yet)."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

spec=importlib.util.spec_from_file_location("mv4",Path(__file__).with_name("master-v4.py"))
v4=importlib.util.module_from_spec(spec);spec.loader.exec_module(v4)
v3,v2=v4.v3,v4.v2
RATE=48000
PERIOD=8
PERIOD_BYTES=PERIOD*RATE*4
VERSION="5.0.0-experimental"


def settings(raw):
    raw=dict(raw)
    seconds=raw.get("seconds",120)
    if type(seconds) is not int or not PERIOD<=seconds<=3600 or seconds%PERIOD:
        raise ValueError("V5: choose 8–3600 s in multiples of eight")
    cfg=v4.settings(dict(raw,seconds=PERIOD))
    if cfg["source"]!="test" or any(cfg["delay_ms"]):
        raise ValueError("V5 currently supports periodic diagnostics with zero delay only")
    return dict(cfg,seconds=seconds)


def repeated_digest(data,repeats):
    h=hashlib.sha256()
    for _ in range(repeats):h.update(data)
    return h.hexdigest()


def prepare(cfg,work,result):
    short=dict(cfg,seconds=PERIOD)
    source=v4.Source(short,None)
    bridge=source.prepare(short,work,result)
    repeats=cfg["seconds"]//PERIOD
    total=cfg["seconds"]*RATE*4
    for route in result["routes"]:
        data=(bridge/(route["pair"]+".pcm")).read_bytes()
        if len(data)!=PERIOD_BYTES:raise ValueError("Incomplete period")
        route.update(expected_sha256=repeated_digest(data,repeats),expected_bytes=total)
    carrier=(bridge/"carrier.pcm").read_bytes()
    if len(carrier)!=PERIOD_BYTES:raise ValueError("Incomplete carrier")
    result["carrier"].update(sha256=repeated_digest(carrier,repeats),bytes=total,fixture_bytes=PERIOD_BYTES)
    # Report logical input and scale clipping counts; peak measurements are per period.
    result["input"].update(frames=cfg["seconds"]*RATE,expected_frames=cfg["seconds"]*RATE,
        sha256=repeated_digest(Path(source.path).read_bytes(),repeats),
        period_frames=PERIOD*RATE,repeats=repeats,
        clipped_samples=[n*repeats for n in result["input"]["clipped_samples"]],
        output_clipped_samples={p:[n*repeats for n in counts] for p,counts in result["input"]["output_clipped_samples"].items()})
    header=work/"mv3_config.h"
    text=header.read_text()
    old=f"#define MV3_BYTES {PERIOD_BYTES}\n"
    if text.count(old)!=1:raise ValueError("Unexpected router configuration")
    header.write_text(text.replace(old,f"#define MV3_BYTES {total}\n#define MV5_PERIOD_BYTES {PERIOD_BYTES}u\n"))
    result["periodic_bytes"]=PERIOD_BYTES
    result["period_seconds"]=PERIOD
    result["note"]="One uninterrupted native session, repeating an eight-second diagnostic fixture. Not a real-time external source."
    return bridge


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("plan","test"))
    parser.add_argument("--config",type=Path,required=True)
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
        with tempfile.TemporaryDirectory(prefix="master-v5-") as directory:
            work=Path(directory)
            if args.action=="plan" or not args.run:
                prepare(cfg,work,result);result["prepare_pass"]=True
            else:
                with open(Path(tempfile.gettempdir())/f"openwiim-master-v2-{os.getuid()}.lock","a") as guard:
                    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    v3.run(cfg,work,result,args.root.expanduser().resolve(),prepare_fn=prepare)
    except (Exception,KeyboardInterrupt) as exc:
        result.update(error_type=type(exc).__name__,error=str(exc),sender_pass=False)
        print("Experiment failed:",str(exc),file=sys.stderr)
    v2.report_write(args.report,result)
    # Do not duplicate the large report in sender.log.
    print(json.dumps({k:result.get(k) for k in ("version","sender_pass","prepare_pass","error","expected_frames","period_seconds")},indent=2))
    return 0 if result.get("sender_pass") or result.get("prepare_pass") else 1

if __name__=="__main__":sys.exit(main())
