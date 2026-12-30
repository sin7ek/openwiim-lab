import hashlib
import ipaddress
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

from openwiim_lab import audio_tests, long_wire, pcm_matrix

class LongTests(unittest.TestCase):
    def test_reorder_overlap_and_gap(self):
        output=bytearray()
        s=long_wire.Stream(lambda b,t:output.extend(b),100)
        s.feed(0xffffffff,2,b"",0)
        s.feed(3,0,b"def",3)
        s.feed(0,0,b"abc",4)
        s.feed(1,0,b"bcde",5)
        self.assertEqual(output,b"abcdef")
        self.assertEqual(s.finish()["overlap_bytes"],4)
        with self.assertRaises(ValueError):s.feed(1,0,b"xx",6)
        g=long_wire.Stream(lambda b,t:None,100)
        g.feed(10,2,b"",0);g.feed(12,0,b"x",1)
        with self.assertRaises(ValueError):g.finish()

    def test_long_capture_full_payload_and_corruption(self):
        # Zero output matrix: known independent reference. Two complete periods,
        # exact sequence positions, with synthesized classic TCP PCAP framing.
        matrix={p:[[0]*8,[0]*8] for p in pcm_matrix.preset()}
        master="192.168.1.140";receiver="192.168.1.130"
        frames=16*48000
        expected=hashlib.sha256(bytes(frames*4)).hexdigest()
        route=dict(pair="front",channels=["Silence","Silence"],role=None,ip=receiver,wire_rate=4800,
            expected_sha256=expected,matrix=matrix["front"])
        report={"settings":{"source":"test","matrix":matrix,"pattern":"sequence"}}
        def packet(seq,flags,data):
            eth=bytes(12)+b"\x08\x00"
            ipv4=struct.pack("!BBHHHBBH4s4s",0x45,0,40+len(data),0,0,64,6,0,
                ipaddress.IPv4Address(master).packed,ipaddress.IPv4Address(receiver).packed)
            tcp=struct.pack("!HHIIBBHHH",26001,30000,seq,0,0x50,flags,65535,0,0)
            return eth+ipv4+tcp+data
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test.pcap"
            with p.open("wb") as f:
                f.write(b"\xd4\xc3\xb2\xa1"+struct.pack("<HHIIII",2,4,0,0,65535,1))
                def write(seq,flags,data,i):
                    b=packet(seq,flags,data);f.write(struct.pack("<IIII",i//1000,i%1000*1000,len(b),len(b))+b)
                write(100,2,b"",0);seq=101
                for n in range(frames//1024):
                    header=bytearray(56);header[:4]=b"\x98\xba\xdc\xfe"
                    struct.pack_into("<H",header,4,4152);header[8:12]=b"\x22\xc0\x12\x00"
                    struct.pack_into("<II",header,12,n,n*1024)
                    struct.pack_into("<QQ",header,24,n*1024,100_000_000+n*21_333_333)
                    data=bytes(header)+bytes(4096)
                    # Defeat record/packet alignment.
                    for start in range(0,len(data),1300):
                        part=data[start:start+1300];write(seq,16,part,n+1);seq+=len(part)
            result,timing,meta=long_wire.inspect(p,route,master,frames,report)
            self.assertTrue(result["verified"]);self.assertEqual(result["frames"],frames)
            self.assertEqual(len(timing),13)
            self.assertGreater(len(meta),1)
            external=dict(report,settings=dict(report["settings"],source="live"),input={"complete":True})
            self.assertTrue(long_wire.inspect(p,route,master,frames,external)[0]["verified"])
            self.assertFalse(long_wire.inspect(p,route,master,frames,dict(external,input={"complete":False}))[0]["verified"])
            bad=long_wire.inspect(p,dict(route,expected_sha256="0"*64),master,frames,report)[0]
            self.assertFalse(bad["verified"])
            with p.open("r+b") as f:f.truncate(p.stat().st_size-1)
            with self.assertRaises(ValueError):long_wire.inspect(p,route,master,frames,report)

    def test_v7_live_capture_validation(self):
        target={"ip":"192.168.1.130","pair":"front"}
        good=dict(engine="v7",source="live",live_backend="fixture",prebuffer_blocks=8,seconds=120)
        settings=audio_tests.MultiSettings(targets=[target],**good)
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(audio_tests.local_input(Path(td),settings))
        alsa=dict(good,live_backend="alsa",capture_target="hw:0,0")
        self.assertEqual(audio_tests.MultiSettings(targets=[target],**alsa).capture_target,"hw:0,0")
        for opts in (dict(good,engine="v6"),dict(good,input_name="a.pcm"),
                     dict(good,source="test"),dict(good,prebuffer_blocks=3),dict(good,prebuffer_blocks=True),
                     dict(good,native_queue_frames=512),dict(good,native_queue_frames=4096.0),
                     dict(alsa,capture_target="--help"),dict(alsa,capture_target=None),
                     dict(alsa,capture_target="hw:0,0;foo")):
            with self.assertRaises(ValueError):audio_tests.MultiSettings(targets=[target],**opts)

    def test_v71_buffer_capabilities(self):
        target={"ip":"192.168.1.130","pair":"front"}
        for b in (1,2,4,8,16,32,64):
            for q in (1024,2048,4096,8192):
                s=audio_tests.MultiSettings(targets=[target],engine="v7",prebuffer_blocks=b,native_queue_frames=q)
                self.assertEqual((s.prebuffer_blocks,s.native_queue_frames),(b,q))
        with self.assertRaises(ValueError):
            audio_tests.MultiSettings(targets=[target],engine="v6",native_queue_frames=4096)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); (p/"tools").mkdir()
            r=audio_tests.Runner(p/"runs",p/"mask",master_dir=p)
            self.assertFalse(r.latency_sweep_available())
            script=p/"tools/master-v7.py"
            script.write_text('VERSION="7.0.0-experimental"')
            self.assertFalse(r.latency_sweep_available())
            script.write_text("LATENCY_SWEEP_AVAILABLE=True")
            self.assertTrue(r.info()["latency_sweep_available"])
            self.assertFalse(r.info()["queue_1024_available"])
            script.write_text("LATENCY_SWEEP_AVAILABLE=True\nQUEUE_1024_AVAILABLE=True")
            self.assertTrue(r.info()["queue_1024_available"])

    def test_v72_listening_rotation(self):
        targets=[{"ip":"192.168.1.130","pair":"front"},{"ip":"192.168.1.131","pair":"center-sub"}]
        good=dict(engine="v7",source="media",input_name="test.flac",rotation_mode="pairs",rotation_seconds=2)
        self.assertEqual(audio_tests.MultiSettings(targets=targets,**good).rotation_mode,"pairs")
        for opts in (dict(good,engine="v6"),dict(good,rotation_seconds=True),dict(good,rotation_seconds=3),
                     dict(good,source="raw"),dict(good,source="live",live_backend="fixture"),
                     dict(good,source="live",live_backend="pulse-monitor",input_name=None,capture_target="mic")):
            with self.assertRaises(ValueError):audio_tests.MultiSettings(targets=targets,**opts)
        with self.assertRaises(ValueError):audio_tests.MultiSettings(targets=targets[:1],**good)
        s=audio_tests.MultiSettings(targets=targets,engine="v7",source="live",rotation_mode="channels",
                                  live_backend="pulse-monitor",capture_target="radio.monitor")
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/"tools").mkdir()
            self.assertIsNone(audio_tests.local_input(p,s))
            r=audio_tests.Runner(p/"runs",p/"mask",master_dir=p)
            self.assertFalse(r.rotation_available())
            (p/"tools/master-v7.py").write_text("ROTATION_AVAILABLE=True")
            self.assertTrue(r.info()["rotation_available"])

    def test_v5_settings_and_bundle(self):
        target={"ip":"192.168.1.130","pair":"front"}
        self.assertEqual(audio_tests.MultiSettings(targets=[target],engine="v5",seconds=3600).seconds,3600)
        self.assertEqual(audio_tests.MultiSettings(targets=[target],engine="v6",source="live",input_name="input.pcm",seconds=3600).seconds,3600)
        for opts in ({"engine":"v4","seconds":3600},{"engine":"v5","seconds":3608},
                     {"engine":"v5","seconds":3600,"delay_ms":[1]+[0]*7}):
            with self.assertRaises(ValueError):audio_tests.MultiSettings(targets=[target],**opts)
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            (d/"state.json").write_text(json.dumps({"settings":{"engine":"v5"},"receiver_identities":{"secret":1},"analysis":{}}))
            (d/"analysis.json").write_text("{}")
            (d/"capture-front.pcap").write_bytes(b"private")
            (d/"receiver-front.log").write_bytes(b"private")
            audio_tests.bundle(d)
            self.assertFalse((d/"evidence.zip").exists())
            with zipfile.ZipFile(d/"summary.zip") as z:
                self.assertEqual(set(z.namelist()),{"state.json","analysis.json","README.txt"})
                self.assertNotIn("receiver_identities",json.loads(z.read("state.json")))
