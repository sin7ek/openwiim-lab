import array
import importlib.util
import os
from pathlib import Path
import tempfile
import threading
import unittest
import shutil
import subprocess
import hashlib

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("mv4",ROOT/"tools/master-v4.py")
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)

def config(**extra):
    return v.settings(dict(master="192.168.1.140",seconds=8,targets=[
        dict(pair=p,ip=f"192.168.1.{130+i}",name=p,join_mode="modern",scheme="https",header="divide10")
        for i,p in enumerate(v.v3.ROLES)],**extra))

def block(values):
    return array.array("h",values*v.BLOCK).tobytes()

class V4Tests(unittest.TestCase):
    def test_dsp(self):
        c=config(gain_db=[0,0,6,0,0,0,12,0],delay_ms=[1,0,0,0,0,0,0,25])
        d=v.DSP(c)
        a=d.process(block([1,2,1000,4,5,6,20000,8]))
        front=array.array("h");front.frombytes(a["front"])
        self.assertEqual(list(front[:96:2]),[0]*48)
        self.assertEqual(front[96],1)
        self.assertEqual(front[1],2)
        center=array.array("h");center.frombytes(a["center-sub"])
        self.assertEqual(list(center[:2]),[1995,4])
        height=array.array("h");height.frombytes(a["height"])
        self.assertEqual(list(height[:2]),[32767,0])
        self.assertEqual(d.clipped[6],1024)
        second=array.array("h");second.frombytes(d.process(block([0]*8))["height"])
        self.assertEqual(second[1],0)
        self.assertEqual(second[2*(1200-1024)+1],8)

    def test_theater_matrix_all_single_channel_impulses(self):
        c=config(matrix=v.pcm_matrix.preset("theater"))
        expected=[("front",0,5000),("front",1,5000),("center-sub",0,10000),
                  ("front",0,5000),("surround",0,10000),("surround",1,10000),
                  ("height",0,10000),("height",1,10000)]
        for i,(pair,side,value) in enumerate(expected):
            d=v.DSP(c)
            raw=[0]*8;raw[i]=10000
            outputs=d.process(block(raw))
            for p,payload in outputs.items():
                samples=array.array("h");samples.frombytes(payload)
                expected_pair=[0,0]
                if p==pair:expected_pair[side]=value
                if i==2 and p=="center-sub":expected_pair=[10000,10000]
                if i==3 and p=="front":expected_pair=[5000,5000]
                self.assertEqual(list(samples[:2]),expected_pair,(i,p))
                self.assertEqual(list(samples),expected_pair*v.BLOCK)
        self.assertEqual(v.pcm_matrix.headroom(c["matrix"],c["gain_db"])["front"],[1,1])

    def test_custom_matrix_delay_and_output_clipping(self):
        m=v.pcm_matrix.preset()
        m["front"]=[[1,0,0,1,0,0,0,0],[0,0,-1,0,0,0,0,0]]
        c=config(matrix=m,delay_ms=[0,0,0,1,0,0,0,0])
        d=v.DSP(c)
        samples=array.array("h");samples.frombytes(d.process(block([20000,0,-100,20000,0,0,0,0]))["front"])
        self.assertEqual(list(samples[:2]),[20000,100])
        self.assertEqual(list(samples[96:98]),[32767,100])
        self.assertEqual(d.clipped,[0]*8)
        self.assertEqual(d.output_clipped["front"],[1024-48,0])
        self.assertEqual(d.output_peaks["front"],[32767,100])
        for bad in ({}, {"front":[]}, {**m,"front":[[0]*8,[0]*7+[float("inf")]]},
                    {**m,"front":[[0]*8,[0]*7+[True]]}, {**m,"front":[[0]*8,[0]*7+[1.1]]}):
            with self.assertRaises(ValueError):config(matrix=bad)

    def test_validation(self):
        for kw in (dict(gain_db=[0]*7),dict(delay_ms=[0]*7+[251]),dict(gain_db=[float("nan")]*8),dict(source="url")):
            with self.assertRaises(ValueError):config(**kw)

    def test_live_fifo_and_watermark(self):
        c=config(source="live")
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);fifo=p/"live";os.mkfifo(fifo);work=p/"work";work.mkdir()
            s=v.Source(c,str(fifo));r={};bridge=s.prepare(c,work,r)
            self.assertEqual((bridge/"ready").stat().st_size,0)
            raw=block([1,2,3,4,5,6,7,8])
            def write():
                with fifo.open("wb") as f:
                    for _ in range(s.total//v.BLOCK):f.write(raw)
            t=threading.Thread(target=write,daemon=True);t.start()
            s.before_release();t.join(10);s.thread.join(10);s.finalize()
            self.assertTrue(r["input"]["complete"],r["input"])
            self.assertEqual((bridge/"ready").stat().st_size,s.total*4)
            for i,route in enumerate(r["routes"]):
                expected=array.array("h",[i*2+1,i*2+2]*s.total).tobytes()
                self.assertEqual(hashlib.sha256(expected).hexdigest(),route["expected_sha256"])
                self.assertEqual((bridge/(route["pair"]+".pcm")).read_bytes(),expected)
            self.assertIn("MV4_LIVE",(work/"mv3_config.h").read_text())

    def test_truncated_fifo(self):
        c=config(source="live")
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);fifo=p/"live";os.mkfifo(fifo);work=p/"work";work.mkdir()
            s=v.Source(c,str(fifo));r={};s.prepare(c,work,r)
            def write():
                with fifo.open("wb") as f:f.write(block([1]*8))
            t=threading.Thread(target=write,daemon=True);t.start()
            self.assertRaises(RuntimeError,s.before_release)
            t.join(5);s.finalize()
            self.assertFalse(r["input"]["complete"])
            self.assertIsNone(r["routes"][0]["expected_sha256"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg required")
    def test_raw_and_media(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);raw=p/"eight.pcm";wav=p/"eight.wav";flac=p/"eight.flac"
            raw.write_bytes(block([1,2,3,4,5,6,7,8])*(8*v.RATE//v.BLOCK))
            for path in (wav,flac):
                subprocess.run(["ffmpeg","-v","error","-f","s16le","-ar","48000","-ac","8",
                    "-i",str(raw),str(path)],check=True)
            hashes=[]
            for n,path in enumerate((raw,wav,flac)):
                c=config(source="raw" if path==raw else "media")
                work=p/str(n);work.mkdir();s=v.Source(c,str(path));r={};s.prepare(c,work,r)
                self.assertTrue(r["input"]["complete"])
                hashes.append([x["expected_sha256"] for x in r["routes"]])
            self.assertEqual(hashes[0],hashes[1]);self.assertEqual(hashes[0],hashes[2])

    @unittest.skipUnless(shutil.which("gcc"),"host compiler required")
    def test_live_shim_compiles(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for live in (False,True):
                (root/"mv3_config.h").write_text(("#define MV4_LIVE 1\n" if live else "")+
                    '#define MV3_COUNT 1\n#define MV3_BYTES 8192\nstatic const struct { unsigned ip; const char *path; unsigned marker; } mv3_config[]={{1,"a",4800}};')
                subprocess.run(["gcc","-fsyntax-only","-Wall","-Werror","-DMV2_PCM_RATE=48000","-DLAB_MASTER_IP_LE=1",
                    "-I",d,str(ROOT/"research/master-v2/pcm_router_shim.c")],check=True)
