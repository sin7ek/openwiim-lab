import importlib.util
import hashlib
from pathlib import Path
import tempfile
import subprocess
import shutil
import threading
import time
import unittest
import os

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("mv6",ROOT/"tools/master-v6.py")
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)

def cfg(seconds=16,**kw):
    return v.settings(dict(master="192.168.1.140",seconds=seconds,targets=[
        dict(pair="front",ip="192.168.1.130",name="front",join_mode="modern",scheme="https",header="divide10"),
        dict(pair="height",ip="192.168.1.134",name="height",join_mode="modern",scheme="https",header="divide10")],**kw))

class V6Tests(unittest.TestCase):
    def test_bounds_and_external_source(self):
        self.assertEqual(cfg(3600,source="live",delay_ms=[1]*8)["seconds"],3600)
        for t in (0,7,30,3608):
            with self.assertRaises(ValueError):cfg(t)
    def test_ring_backpressure_and_invalid_ack(self):
        with tempfile.TemporaryFile() as watermark,tempfile.TemporaryFile() as a,tempfile.TemporaryFile() as b:
            r=v.Ring(watermark.fileno(),[a.fileno(),b.fileno()],v.BYTES*4,v.BYTES*2)
            stop=threading.Event()
            for n in range(2):
                self.assertEqual(r.reserve(stop),n*v.BYTES);r.publish()
            os.ftruncate(a.fileno(),v.BYTES)
            done=[]
            worker=threading.Thread(target=lambda:done.append(r.reserve(stop)))
            worker.start();time.sleep(.03);self.assertEqual(done,[])
            os.ftruncate(b.fileno(),v.BYTES)
            worker.join(1);self.assertEqual(done,[0]);self.assertEqual(r.waits,1)
            r.publish();os.ftruncate(a.fileno(),0)
            with self.assertRaisesRegex(RuntimeError,"watermark"):r.reserve(stop)
    def test_two_peer_wrap_hashes(self):
        # Offline fake consumers read committed blocks, one deliberately slower.
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);result={}
            raw=p/"external.pcm"
            with raw.open("wb") as stream:
                for n in range(16*48000//v.BLOCK):
                    stream.write((n%30000).to_bytes(2,"little")*(v.BLOCK*8))
            s=v.Source(cfg(source="raw"),str(raw));bridge=s.prepare(s.cfg,p,result)
            self.assertEqual((bridge/"front.pcm").stat().st_size,v.RING_BYTES)
            s.before_release()
            received={k:hashlib.sha256() for k in s.hashes}
            positions={k:0 for k in received}
            with (bridge/"front.pcm").open("rb") as front,(bridge/"height.pcm").open("rb") as height:
                files={"front":front,"height":height};deadline=time.monotonic()+15
                while min(positions.values())<s.total*4 and time.monotonic()<deadline:
                    if s.error:self.fail(s.error)
                    ready=(bridge/"ready").stat().st_size
                    for i,k in enumerate(files):
                        n=positions[k]
                        if k=="height" and positions["front"]-n<v.BYTES*8 and ready<s.total*4:continue
                        if n<ready:
                            chunk=os.pread(files[k].fileno(),v.BYTES,n%v.RING_BYTES)
                            received[k].update(chunk);positions[k]+=v.BYTES
                            os.truncate(p/"acks"/str(i),positions[k])
                    if min(positions.values())==ready:time.sleep(.002)
            s.thread.join(3);s.finalize()
            self.assertTrue(result["input"]["complete"],s.error)
            for route in result["routes"]:self.assertEqual(received[route["pair"]].hexdigest(),route["expected_sha256"])
            self.assertLessEqual(result["ring"]["max_outstanding_bytes"],v.RING_BYTES)
            self.assertEqual(result["ring"]["committed_bytes_per_peer"],[16*48000*4]*2)
    @unittest.skipUnless(shutil.which("gcc"),"host compiler required")
    def test_ring_core_and_compile(self):
        c=r'''
#include <assert.h>
#include <string.h>
#define MV5_PERIOD_BYTES 8192u
#define MV6_RING_BYTES 4096u
#include "pcm_router_core.h"
int main(void) {
    unsigned char frame[4152]={0x98,0xba,0xdc,0xfe,0x38,0x10,0,0,0x22,0x80,0xbb,0};
    unsigned char carrier[8192],pair[4096],out[4152];
    memset(carrier,123,4096);memset(carrier+4096,42,4096);
    struct mv3_state x={0};
    for(unsigned n=0;n<4;n++){
        frame[12]=n;frame[17]=n*4;
        memcpy(frame+56,carrier+(n%2)*4096,4096);memset(pair,17+n,4096);
        struct mv3_state preview=x;
        assert(mv3_transform(&preview,frame,out,4152,carrier,pair,n*4096,4800)==MV3_OUT_OF_RANGE);
        preview=x;
        assert(!mv3_transform(&preview,frame,out,4152,carrier,pair,(n+1)*4096,4800));
        for(int i=56;i<4152;i++)assert(out[i]==17+n);
        assert(!mv3_transform(&x,frame,0,100,carrier,pair,(n+1)*4096,4800));
        assert(x.h.pcm==n);
        assert(!mv3_transform(&x,frame+100,0,4052,carrier,pair,(n+1)*4096,4800));
        assert(x.h.pcm==n+1);
    }
    return 0;
}'''
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/"test.c").write_text(c)
            subprocess.run(["gcc","-O2","-Wall","-Werror","-DMV2_PCM_RATE=48000","-I",str(ROOT/"research/master-v2"),str(p/"test.c"),"-o",str(p/"test")],check=True)
            subprocess.run([str(p/"test")],check=True)
            (p/"mv3_config.h").write_text('#define MV3_COUNT 1\n#define MV3_BYTES 16384\n#define MV5_PERIOD_BYTES 8192u\n#define MV6_RING_BYTES 4096u\nstatic const struct { unsigned ip; const char *path; unsigned marker; } mv3_config[]={{1,"a",4800}};')
            subprocess.run(["gcc","-fsyntax-only","-Wall","-Werror","-DMV2_PCM_RATE=48000","-DLAB_MASTER_IP_LE=1","-I",td,str(ROOT/"research/master-v2/pcm_router_shim.c")],check=True)
