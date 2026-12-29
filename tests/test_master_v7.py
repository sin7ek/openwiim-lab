import importlib.util
import hashlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("mv7",ROOT/"tools/master-v7.py")
v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)

def cfg(**kw):
    return v.settings(dict(master="192.168.1.140",seconds=8,targets=[
        dict(pair="front",ip="192.168.1.130",name="front",join_mode="modern",scheme="https",header="divide10"),
        dict(pair="height",ip="192.168.1.134",name="height",join_mode="modern",scheme="https",header="divide10")],**kw))

class V7Tests(unittest.TestCase):
    def test_validation_commands(self):
        for b in (1,2,4,8,16,32,64):
            self.assertEqual(cfg(prebuffer_blocks=b)["prebuffer_blocks"],b)
        for q in (2048,4096,8192):
            self.assertEqual(cfg(native_queue_frames=q)["queue_frames"],q)
        self.assertEqual(cfg()["queue_frames"],8192)
        for opts in (dict(prebuffer_blocks=3),dict(prebuffer_blocks=True),dict(prebuffer_blocks=1.0),
                     dict(native_queue_frames=1024),dict(native_queue_frames=4096.0),dict(native_queue_frames=True),
                     dict(source="live",live_backend="alsa"),dict(source="live",live_backend="pipewire",capture_target="--help"),
                     dict(source="test",live_backend="fixture"),dict(source="live",capture_target="hw:0,0"),
                     dict(source="live",live_backend="alsa",capture_target="a;echo x")):
            with self.assertRaises(ValueError):cfg(**opts)
        a=cfg(source="live",live_backend="alsa",capture_target="hw:0,0")
        self.assertIn("hw:0,0",v.capture_command(a))
        self.assertIn("--fatal-errors",v.capture_command(a))
        p=cfg(source="live",live_backend="pipewire",capture_target="audio.node")
        self.assertEqual(v.capture_command(p)[-1],"-")
        self.assertIn("FL,FR,FC,LFE,SL,SR,TFL,TFR",v.capture_command(p))
        with self.assertRaises(ValueError):v.Source(a,"/tmp/local.pcm")

    def test_native_builder_receives_queue(self):
        # Stop just before native execution; confirm actual build args, not merely report metadata.
        for q in (2048,4096,8192):
            c=cfg(native_queue_frames=q)
            with (patch.object(v.v3.socket,"socket"),patch.object(v.v3,"preflight",return_value=10),
                  patch.object(v.v2,"baseline"),patch.object(v.v2,"build",side_effect=RuntimeError("stop after args")) as build):
                with self.assertRaisesRegex(RuntimeError,"stop after args"):
                    v.v3.run(c,Path("/unused"),{},Path("/unused"),prepare_fn=lambda *a:Path("/unused"))
                self.assertEqual(build.call_args.args[1].queue_frames,q)
                self.assertTrue(build.call_args.args[1].queue_probe)

    def test_delivery_clock(self):
        d=v.Delivery()
        self.assertIsNone(d.report()["observed_delivery_frames_per_s"])
        for n in range(1000):
            d.record(1_000_000_000+n*v.BLOCK*10**9//v.RATE,3000,2000)
        r=d.report()
        self.assertAlmostEqual(r["observed_delivery_frames_per_s"],48000,places=3)
        self.assertLess(r["max_read_gap_ms"],22)
        self.assertEqual(r["min_fastest_peer_lead_frames"],2000)
        self.assertEqual(r["max_slowest_peer_lead_frames"],3000)
        self.assertEqual(r["last_delivery_residual_ms"],0)
        with self.assertRaises(ValueError):d.record(0)

    def test_plan_no_capture(self):
        with tempfile.TemporaryDirectory() as td:
            c=cfg(source="live",live_backend="fixture",prebuffer_blocks=8)
            s=v.Source(c,None)
            with patch.object(v.subprocess,"Popen",side_effect=AssertionError("plan must not capture")):
                s.prepare(c,Path(td),{})
            self.assertIsNone(s.capture)

    def test_paced_fixture_ring_end_to_end(self):
        # Actual paced child (8s), fake TCP consumers and real V6 ring/ACKs.
        # Neither the firmware nor speakers are executed.
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);result={}
            c=cfg(source="live",live_backend="fixture",prebuffer_blocks=1,native_queue_frames=4096)
            s=v.Source(c,None);bridge=s.prepare(c,root,result)
            s.before_release()
            self.assertGreaterEqual(result["prebuffer_frames"],v.BLOCK)
            got={p:hashlib.sha256() for p in s.hashes}
            positions={p:0 for p in got}
            deadline=time.monotonic()+15
            try:
                while min(positions.values())<s.total*4 and time.monotonic()<deadline:
                    if s.error:self.fail(s.error)
                    ready=(bridge/"ready").stat().st_size
                    for i,p in enumerate(got):
                        pos=positions[p]
                        if pos<ready:
                            with (bridge/(p+".pcm")).open("rb") as f:
                                data=os.pread(f.fileno(),v.v6.BYTES,pos%v.v6.RING_BYTES)
                            self.assertEqual(len(data),v.v6.BYTES)
                            got[p].update(data)
                            positions[p]+=len(data)
                            os.truncate(root/"acks"/str(i),positions[p])
                    if min(positions.values())==ready:time.sleep(.002)
                s.thread.join(4)
            finally:s.finalize()
            self.assertTrue(result["input"]["complete"],s.error)
            self.assertEqual(result["live_delivery"]["capture_exit_code"],0)
            self.assertEqual(result["live_delivery"]["target_prebuffer_frames"],v.BLOCK)
            self.assertEqual(result["live_delivery"]["native_queue_frames"],4096)
            self.assertEqual(result["live_delivery"]["blocks"],s.total//v.BLOCK)
            self.assertEqual(result["ring"]["committed_bytes_per_peer"],[s.total*4]*2)
            for route in result["routes"]:self.assertEqual(got[route["pair"]].hexdigest(),route["expected_sha256"])
