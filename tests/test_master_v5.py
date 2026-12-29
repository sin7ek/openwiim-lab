import importlib.util
import hashlib
from pathlib import Path
import tempfile
import subprocess
import shutil
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("mv5",ROOT/"tools/master-v5.py")
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)

def cfg(seconds=16,**kw):
    return v.settings(dict(master="192.168.1.140",seconds=seconds,targets=[
        dict(pair="front",ip="192.168.1.130",name="front",join_mode="modern",scheme="https",header="divide10")],**kw))

class V5Tests(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(cfg(3600)["seconds"],3600)
        for t in (0,7,30,3608):
            with self.assertRaises(ValueError):cfg(t)
        for opts in (dict(source="live"),dict(delay_ms=[1]+[0]*7)):
            with self.assertRaises(ValueError):cfg(**opts)

    def test_fixture_repeat(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);result={};b=v.prepare(cfg(),p,result)
            self.assertEqual((p/"test.pcm").stat().st_size,v.PERIOD_BYTES)
            self.assertEqual((b/"front.pcm").stat().st_size,v.PERIOD_BYTES)
            self.assertEqual(result["routes"][0]["expected_bytes"],v.PERIOD_BYTES*2)
            self.assertEqual(result["routes"][0]["expected_sha256"],hashlib.sha256((b/"front.pcm").read_bytes()*2).hexdigest())
            self.assertEqual(result["input"]["frames"],16*48000)
            self.assertIn("MV5_PERIOD_BYTES",(p/"mv3_config.h").read_text())

    @unittest.skipUnless(shutil.which("gcc"),"host compiler required")
    def test_router_period_wrap(self):
        source=r'''
#include <assert.h>
#include <string.h>
#define MV5_PERIOD_BYTES 8192u
#include "pcm_router_core.h"
int main(void) {
    unsigned char frame[4152]={0x98,0xba,0xdc,0xfe,0x38,0x10,0,0,0x22,0x80,0xbb,0};
    unsigned char src[8192],a[8192],out[4152];
    memset(src,123,4096);memset(src+4096,42,4096);
    memset(a,17,4096);memset(a+4096,31,4096);
    struct mv3_state x={0};
    for(unsigned n=0;n<4;n++){
        frame[12]=n;frame[17]=n*4;
        memcpy(frame+56,src+(n%2)*4096,4096);
        assert(!mv3_transform(&x,frame,out,4152,src,a,16384,4800));
        for(int i=56;i<4152;i++)assert(out[i]==(n%2?31:17));
    }
    assert(x.h.pcm==4);
    frame[12]=4;frame[17]=16;
    assert(mv3_transform(&x,frame,out,4152,src,a,16384,4800)==MV3_OUT_OF_RANGE);
    return 0;
}'''
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/"test.c").write_text(source)
            subprocess.run(["gcc","-O2","-Wall","-Werror","-DMV2_PCM_RATE=48000","-I",str(ROOT/"research/master-v2"),str(p/"test.c"),"-o",str(p/"test")],check=True)
            subprocess.run([str(p/"test")],check=True)
            (p/"mv3_config.h").write_text('#define MV3_COUNT 1\n#define MV3_BYTES 16384\n#define MV5_PERIOD_BYTES 8192u\nstatic const struct { unsigned ip; const char *path; unsigned marker; } mv3_config[]={{1,"a",4800}};')
            subprocess.run(["gcc","-fsyntax-only","-Wall","-Werror","-DMV2_PCM_RATE=48000","-DLAB_MASTER_IP_LE=1","-I",td,str(ROOT/"research/master-v2/pcm_router_shim.c")],check=True)
