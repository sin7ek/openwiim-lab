import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("mv3",ROOT/"tools/master-v3.py")
mv3=importlib.util.module_from_spec(spec);spec.loader.exec_module(mv3)

def target(pair,ip):
    return dict(pair=pair,ip=ip,name=pair,join_mode="modern",scheme="https",header="divide10")

class MultiTests(unittest.TestCase):
    def test_channel_routes(self):
        cfg=mv3.config(dict(master="192.168.1.140",seconds=8,targets=[
            target(p,f"192.168.1.{130+i}") for i,p in enumerate(mv3.ROLES)]))
        with tempfile.TemporaryDirectory() as d:
            result={};root=Path(d);bridge=mv3.prepare(cfg,root,result)
            self.assertEqual(len(result["routes"]),4)
            self.assertEqual(result["routes"][-1]["role"],13)
            self.assertEqual(len({t["expected_sha256"] for t in result["routes"]}),4)
            for i,t in enumerate(result["routes"]):
                pcm=(bridge/(t["pair"]+".pcm")).read_bytes()
                self.assertEqual(len(pcm),48000*8*4)
                for j in range(8):
                    slot=pcm[j*48000*4:(j+1)*48000*4]
                    if j not in (2*i,2*i+1):self.assertFalse(any(slot))
                    else:
                        self.assertTrue(any(slot))
                        self.assertFalse(any(slot[(1-j%2)*2::4]))
            carrier=(bridge/"carrier.pcm").read_bytes()
            self.assertEqual((root/"test.pcm").read_bytes(),carrier)
            self.assertNotEqual(carrier,(bridge/"front.pcm").read_bytes())
            self.assertEqual(len(carrier),48000*8*4)
            self.assertTrue(all(any(carrier[i:i+4096]) for i in range(0,len(carrier),4096)))
            self.assertEqual(result["carrier"]["bytes"],len(carrier))
            # Regression: old carrier goes silent at two seconds, first
            # completely silent record 94. New carrier is nonzero there.
            offset=94*4096
            self.assertFalse(any((bridge/"front.pcm").read_bytes()[offset:offset+4096]))
            self.assertTrue(any(carrier[offset:offset+4096]))
    def test_duplicate_receiver_rejected(self):
        with self.assertRaises(ValueError):
            mv3.config(dict(master="192.168.1.140",targets=[
                target("front","192.168.1.130"),target("height","192.168.1.130")]))
    @unittest.skipUnless(shutil.which("gcc"),"host compiler required")
    def test_router_fragment_retry_and_header_modes(self):
        source=r'''
#include <assert.h>
#include <string.h>
#include "pcm_router_core.h"
int main(void) {
    unsigned char frame[4152]={0x98,0xba,0xdc,0xfe,0x38,0x10,0,0,0x22,0x80,0xbb,0};
    unsigned char src[8192],a[8192],b[8192],out[4152],other[4152];
    memset(src,123,sizeof(src)); memset(a,17,sizeof(a)); memset(b,31,sizeof(b));
    memcpy(frame+56,src,4096);
    struct mv3_state x={0},y={0},candidate=x;
    assert(!mv3_transform(&candidate,frame,out,4152,src,a,sizeof(src),4800));
    assert(candidate.h.pcm==1 && x.h.pcm==0);
    assert(!mv3_transform(&x,frame,0,17,src,a,sizeof(src),4800));
    assert(!mv3_transform(&x,frame+17,out+17,4135,src,a,sizeof(src),4800));
    assert(!mv3_transform(&y,frame,other,4152,src,b,sizeof(src),48000));
    assert(out[9]==0xc0 && out[10]==0x12 && other[9]==0x80 && other[10]==0xbb);
    for(int i=56;i<4152;i++) assert(out[i]==17 && other[i]==31);
    assert(x.h.pcm==1 && y.h.pcm==1);
    frame[12]=1;frame[17]=4;
    assert(!mv3_transform(&x,frame,out,4152,src,a,sizeof(src),4800));
    assert(x.h.pcm==2);
    frame[12]=2;assert(mv3_transform(&x,frame,out,4152,src,a,sizeof(src),4800)==MV3_BAD_POSITION);
    struct mv3_state z={0};frame[12]=frame[17]=0;frame[56]=9;
    assert(mv3_transform(&z,frame,out,4152,src,a,sizeof(src),4800)==MV3_BAD_CARRIER);
    assert(z.h.pos==56 && z.bad_byte==9 && z.expected_byte==123);
    struct mv3_state silence={0}; unsigned char zeros[8192]={0};
    frame[56]=123;
    assert(!mv3_transform(&silence,frame,out,4152,src,zeros,sizeof(src),4800));
    for(int i=56;i<4152;i++) assert(out[i]==0);
    assert(silence.h.pcm==1);
    return 0;
}'''
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/"test.c").write_text(source)
            subprocess.run(["gcc","-O2","-Wall","-Werror","-DMV2_PCM_RATE=48000","-I",str(ROOT/"research/master-v2"),str(p/"test.c"),"-o",str(p/"test")],check=True)
            subprocess.run([str(p/"test")],check=True)
