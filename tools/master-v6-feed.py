#!/usr/bin/env python3
"""Real-time non-musical 8-channel FIFO fixture for the V6 hardware test."""
import argparse
import array
import errno
import importlib.util
import os
from pathlib import Path
import select
import stat
import sys
import tempfile
import time

spec=importlib.util.spec_from_file_location("mv6",Path(__file__).with_name("master-v6.py"))
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)


def feed(path,seconds):
    if path.is_symlink() or not stat.S_ISFIFO(path.stat().st_mode):
        raise ValueError("Choose an existing named FIFO")
    with tempfile.TemporaryDirectory(prefix="v6-feed-") as directory:
        fixture=Path(directory)/"eight.pcm"
        v.v3.generate(fixture,8,"sequence")
        base=fixture.read_bytes()
    print("Waiting for V6 to open the FIFO (up to 180 seconds)...",flush=True)
    deadline=time.monotonic()+180
    while True:
        try:fd=os.open(path,os.O_WRONLY|os.O_NONBLOCK|os.O_NOFOLLOW);break
        except OSError as e:
            if e.errno!=errno.ENXIO or time.monotonic()>=deadline:raise
            time.sleep(.1)
    try:
        if not stat.S_ISFIFO(os.fstat(fd).st_mode):raise ValueError("Input changed type")
        start=time.monotonic()
        for frame in range(0,seconds*v.RATE,v.BLOCK):
            index=(frame%(8*v.RATE))*16
            block=array.array("h");block.frombytes(base[index:index+v.BLOCK*16])
            if sys.byteorder!="little":block.byteswap()
            # Change amplitude every eight seconds: cannot pass by replaying
            # one ring's worth of content. Never exceed original -26 dBFS.
            gain=1-(frame//(8*v.RATE)%16)/32
            if gain!=1:block=array.array("h",(round(n*gain) for n in block))
            if sys.byteorder!="little":block.byteswap()
            data=memoryview(block.tobytes());deadline=time.monotonic()+10
            while data:
                if time.monotonic()>=deadline:raise TimeoutError("FIFO writer stalled")
                if not select.select([],[fd],[],.1)[1]:continue
                try:data=data[os.write(fd,data):]
                except BlockingIOError:continue
            remaining=start+(frame+v.BLOCK)/v.RATE-time.monotonic()
            if remaining>0:time.sleep(remaining)
        print(f"Finished {seconds} seconds, {seconds*v.RATE} frames.",flush=True)
    finally:os.close(fd)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fifo",type=Path,required=True)
    parser.add_argument("--seconds",type=int,default=120)
    a=parser.parse_args()
    if not 8<=a.seconds<=3600 or a.seconds%8:parser.error("Use 8–3600 s in 8-second multiples")
    try:feed(a.fifo.expanduser(),a.seconds)
    except (OSError,ValueError,KeyboardInterrupt) as e:
        print(f"Feed stopped: {e}",file=sys.stderr);return 1
    return 0

if __name__=="__main__":sys.exit(main())
