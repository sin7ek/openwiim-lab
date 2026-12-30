import asyncio
from datetime import datetime
import gzip
import io
import json
import os
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
import zipfile

from fastapi.testclient import TestClient
from pydantic import ValidationError

from openwiim_lab import audio_tests as a, syslog, network
from openwiim_lab.app import create_app
from test_diagnostics import LOG, archive

D={"ip":"192.168.10.11","name":"Center","scheme":"https","uuid":"test"}

class SettingsTests(unittest.TestCase):
    def test_validate_and_build_commands(self):
        for opts in ({"ip":"8.8.8.8"},{"seconds":121},{"max_volume":101},{"renderer":"legacy"},{"codec":"bogus"},{"command":"id"}):
            with self.assertRaises(ValidationError):
                a.Settings(**({"ip":D["ip"]}|opts))
        s=a.Settings(ip=D["ip"],codec="pcm",confirm=True)
        args=a.make_command(s,D,"192.168.10.5",Path("/tmp/master.py"),Path("/tmp/root"),Path("/tmp/run"))
        self.assertIn("--run",args)
        self.assertNotIn("--join-mode",args)
        modern=a.make_command(s.model_copy(update={"join_mode":"modern"}),D,"192.168.10.5",Path("/tmp/master.py"),Path("/tmp/root"),Path("/tmp/run"))
        self.assertEqual(modern[modern.index("--join-mode")+1],"modern")
        with self.assertRaises(ValueError):a.make_command(s.model_copy(update={"join_mode":"modern"}),{**D,"scheme":"http"},"192.168.10.5",Path("/tmp/master.py"),Path("/tmp/root"),Path("/tmp/run"))
        self.assertIn("--receiver-name=Center",args)
        self.assertNotIn("--bitrate",args)
        self.assertEqual(args[args.index("--queue-frames")+1],"8192")
        cap=a.capture_command("/usr/bin/dumpcap","eth0","192.168.10.5",D["ip"],30,Path("/tmp/test.pcap"))
        self.assertIn("pcap",cap)
        self.assertIn("filesize:60000",cap)
        self.assertIn("host 192.168.10.5 and host 192.168.10.11",cap[cap.index("-f")+1])
        self.assertNotIn("sudo",cap)
        with self.assertRaises(ValueError):a.capture_command("dumpcap","any;id","192.168.10.5",D["ip"],30,Path("/tmp/cap"))

    def test_header_mode_validation_and_wire_proof(self):
        base=dict(ip=D["ip"],codec="pcm",sample_rate=44100,pcm_header="divide10")
        for bad in ({"capture":False},{"sample_rate":32000},{"codec":"mp3"},{"seconds":121},{"tone_dbfs":-18},{"max_volume":101},{"pacing":"relative"}):
            with self.assertRaises(ValidationError):a.Settings(**(base|bad))
        settings=a.Settings(**base)
        self.assertEqual(settings.max_volume,100)
        self.assertEqual(a.Settings(**(base|{"max_volume":75})).max_volume,75)
        args=a.make_command(settings,D,"192.168.10.5",Path("/tmp/master.py"),Path("/tmp/root"),Path("/tmp/run"))
        self.assertEqual(args[args.index("--pcm-header")+1],"divide10")
        row=dict(status="analyzed",media_codec="pcm",sample_rate=44100,wire_header_rate=4410,
                 media_records=43,metadata_records=43,media_sample_step_mismatches=0,
                 media_seq_steps={1:42},candidate_codec_sample_frames={"pcm":44032},tcp={"gap_bytes":0})
        sender=dict(pcm_header="divide10",sender_pass=True,sample_rate=44100,accepted_frames=44100,
                    pcm_header_result={"pcm_records":43,"metadata_records":43,"pending_bytes":0})
        self.assertTrue(a.verify_pcm_header({"sessions":[row]},sender)["verified"])
        for bad in ({"wire_header_rate":44100},{"media_records":42},{"media_sample_step_mismatches":1},{"media_seq_steps":{2:1}},{"candidate_codec_sample_frames":{"pcm":1024}}):
            self.assertFalse(a.verify_pcm_header({"sessions":[row|bad]},sender)["verified"])
        self.assertFalse(a.verify_pcm_header({"sessions":[row,row]},sender)["verified"])
        for rate in (44100,48000):
            long=a.Settings(**(base|{"sample_rate":rate,"seconds":120}))
            cmd=a.make_command(long,D,"192.168.10.5",Path("/tmp/master.py"),Path("/tmp/root"),Path("/tmp/run"))
            self.assertEqual(cmd[cmd.index("--sample-rate")+1],str(rate))
            self.assertEqual(cmd[cmd.index("--seconds")+1],"120")
            n=rate*120//1024
            r=row|{"sample_rate":rate,"wire_header_rate":rate//10,
                   "media_records":n,"media_seq_steps":{1:n-1},"candidate_codec_sample_frames":{"pcm":n*1024}}
            report=sender|{"sample_rate":rate,"accepted_frames":rate*120,
                           "pcm_header_result":{"pcm_records":n,"metadata_records":43,"pending_bytes":0}}
            self.assertTrue(a.verify_pcm_header({"sessions":[r]},report)["verified"])
            self.assertFalse(a.verify_pcm_header({"sessions":[r|{"wire_header_rate":44100}]},report)["verified"])

    def test_header_extended_capability(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);(p/"tools").mkdir();(p/"research/master-v2").mkdir(parents=True)
            (p/"research/master-v2/pcm_header_shim.c").touch()
            runner=a.Runner(p/"runs",p/"mask",True,p,p/"root")
            runner.script.write_text('"--pcm-header"')
            self.assertTrue(runner.pcm_header_available())
            self.assertFalse(runner.pcm_header_extended_available())
            runner.script.write_text('"--pcm-header"\nPCM_HEADER_RATES = (44100, 48000)\nPCM_HEADER_MAX_SECONDS = 120')
            self.assertTrue(runner.pcm_header_extended_available())
            self.assertFalse(runner.full_volume_available())
            with runner.script.open("a") as f:f.write("\nPCM_HEADER_VOLUME_CAP_OPTIONAL = True")
            self.assertTrue(runner.full_volume_available())

    def test_volume_preflight_report(self):
        from openwiim_lab import master_report
        data={"version":"2.0.0-experimental","settings":{"sample_rate":48000,"codec":"pcm","pcm_header":"divide10"},
              "join_attempted":False,"preflight_failure":{"code":"volume_limit","volume":36,"limit":35}}
        summary=master_report.analyze(json.dumps(data).encode())
        self.assertEqual(summary["expected_wire_rate"],4800)
        self.assertEqual(summary["preflight_failure"],data["preflight_failure"])
        self.assertFalse(summary["join_attempted"])

    def test_freshness_and_correlation(self):
        r=syslog.analyze(LOG,"plain")
        start=datetime(2026,12,29,1,2,3).astimezone()
        fresh=a.freshness(r,start.isoformat(),False)
        self.assertEqual(fresh["status"],"timestamp_plausible_not_session_verified")
        self.assertEqual(a.freshness(r,start.isoformat(),True)["status"],"unchanged_archive")
        self.assertEqual(a.freshness({"day_last_timestamps":["12-27 20:22:06.894"]},start.isoformat(),False)["status"],"timestamps_before_run")
        wire={"sessions":[{"status":"analyzed","sample_rate":44100,"_local_first_media_ns":int(start.timestamp()*1e9)}]}
        matched=a.correlate(wire,r,fresh)
        self.assertEqual(matched["status"],"matched log session")
        self.assertEqual(matched["underruns"],1)
        self.assertTrue(matched["renderer_rate_mismatch"])
        self.assertEqual(a.correlate(wire,r,{"archive_unchanged":True})["status"],"unverified")
        edited=syslog.analyze(LOG.replace(b"samplerate=44100, channel=2",b"samplerate=4410, channel=2").replace(b"samplerate=441000 ok",b"samplerate=44100 ok").replace(b"sample rate 441000",b"sample rate 44100"),"plain")
        wire["sessions"][0]["wire_header_rate"]=4410
        matched=a.correlate(wire,edited,fresh)
        self.assertEqual(matched["status"],"matched log session")
        self.assertTrue(matched["renderer_matches_input"])
        self.assertTrue(matched["format_matches_input"])

    def test_application_log_archive(self):
        f=io.BytesIO()
        with tarfile.open(fileobj=f,mode="w") as tar:
            info=tarfile.TarInfo("./application.log")
            info.size=len(LOG);tar.addfile(info,io.BytesIO(LOG))
        log,kind=syslog.decode(gzip.compress(f.getvalue()))
        self.assertEqual(log,LOG);self.assertEqual(kind,"gzip/application.log")

class RunnerTests(unittest.IsolatedAsyncioTestCase):
    def setup_runner(self,tmp):
        p=Path(tmp);master=p/"master";root=p/"root";(master/"tools").mkdir(parents=True)
        (root/"system/workdir/lib").mkdir(parents=True)
        (root/"system/workdir/lib/libwmrm.so").touch()
        return a.Runner(p/"runs",p/"mask",True,master,root)

    async def test_complete_run_and_private_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=self.setup_runner(tmp)
            # Controlled local fake sender, no hardware or network.
            r.script.write_text('''import json,sys
from pathlib import Path
args=sys.argv
def get(k):return args[args.index(k)+1]
rate=int(get("--sample-rate"))
n=rate*int(get("--seconds"))
Path(get("--report")).write_text(json.dumps({"version":"2.0.0-experimental","settings":{"sample_rate":rate,"codec":"mp3","seconds":1,"queue_frames":8192},"sender_pass":True,"input_timing":[{"kind":"final","frames":n,"elapsed_ns":1000000000}],"virtual_queue_samples":[]}))
''')
            capture=Path(tmp)/"dumpcap";capture.write_text('''#!/usr/bin/env python3
import sys,struct,time,signal
def stop(*args):sys.exit(0)
signal.signal(signal.SIGINT,stop)
with open(sys.argv[sys.argv.index("-w")+1],"wb") as f:
 f.write(struct.pack("<IHHIIII",0xa1b2c3d4,2,4,0,0,65535,1))
while True:time.sleep(.05)
''');capture.chmod(0o700)
            which=a.shutil.which
            with patch.object(a.shutil,"which",side_effect=lambda name:str(capture) if name=="dumpcap" else which(name)),patch.object(a,"get_route",AsyncMock(return_value=("192.168.10.5","eth0"))),patch.object(syslog,"fetch_archive",AsyncMock(side_effect=[LOG,LOG+b"\n[12-29 01:04:00.001][wmrmplayer] extra\n"])),patch.object(network,"identify",AsyncMock(return_value=D)):
                s=a.Settings(ip=D["ip"],seconds=1,confirm=True,refresh_log=False)
                first=await r.start(s,D)
                with self.assertRaises(ValueError):await r.start(s,D)
                await asyncio.wait_for(r.task,15)
            final=r.read(first["id"])
            self.assertEqual(final["status"],"completed",final)
            self.assertTrue(final["analysis"]["sender"]["sender_pass"])
            self.assertEqual(final["analysis"]["wire"]["capture_packets"],0)
            self.assertFalse(final["analysis"]["freshness"]["archive_unchanged"])
            self.assertIn("evidence.zip",final["files"])
            with zipfile.ZipFile(r.file(first["id"],"evidence.zip")) as z:
                self.assertIn("receiver-decoded.log",z.namelist())
                self.assertIn("sender.json",z.namelist())
                self.assertNotIn("mask",z.namelist())
            with self.assertRaises(FileNotFoundError):r.file(first["id"],"../mask")
            self.assertEqual((r.base/first["id"]).stat().st_mode & 0o777,0o700)

    async def test_capture_failure_prevents_playback(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=self.setup_runner(tmp)
            r.script.write_text('raise RuntimeError("MUST NOT RUN")')
            s=a.Settings(ip=D["ip"],seconds=1,confirm=True,receiver_log=False)
            with patch.object(a,"get_route",AsyncMock(return_value=("192.168.10.5","eth0"))),patch.object(a.shutil,"which",return_value="/bin/false"):
                row=await r.start(s,D)
                await asyncio.wait_for(r.task,10)
            final=r.read(row["id"])
            self.assertEqual(final["status"],"failed")
            self.assertNotIn("sender.log",final["files"])
            self.assertTrue(any("no audio sent" in v for v in final["warnings"]))

    async def test_cancel_before_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=self.setup_runner(tmp);r.script.write_text('raise RuntimeError("MUST NOT RUN")')
            with patch.object(a,"get_route",AsyncMock(return_value=("192.168.10.5","eth0"))):
                row=await r.start(a.Settings(ip=D["ip"],seconds=1,confirm=True,capture=False,receiver_log=False),D)
                await r.stop(row["id"])
                await asyncio.wait_for(r.task,5)
            self.assertEqual(r.read(row["id"])["status"],"cancelled")
            self.assertNotIn("sender.log",r.read(row["id"])["files"])

class ApiTests(unittest.TestCase):
    def test_disabled_default(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"OPENWIIM_AUDIO_TESTS":"0","OPENWIIM_PASSWORD":""}):
            with TestClient(create_app(d+"/db.sqlite3"),base_url="http://localhost") as client:
                self.assertFalse(client.get("/api/audio-tests/info").json()["enabled"])
                self.assertEqual(client.post("/api/audio-tests/start",json={"ip":D["ip"],"confirm":True}).status_code,403)
                self.assertEqual(client.post("/api/audio-tests/start",json={"ip":D["ip"],"seconds":999}).status_code,422)
                self.assertEqual(client.get("/api/audio-tests/runs").json(),[])
                self.assertEqual(client.get("/api/audio-tests/runs/nope").status_code,404)

class MultiSettingsTests(unittest.TestCase):
    def test_multi_configuration(self):
        target=dict(ip=D["ip"],pair="height",join_mode="modern",header="divide10")
        self.assertEqual(a.MultiSettings(targets=[target],seconds=16).targets[0].pair,"height")
        for targets in ([target,target],[target,{**target,"pair":"front"}],
                        [target,{**target,"ip":"192.168.10.12"}],[{**target,"ip":"8.8.8.8"}]):
            with self.assertRaises(ValidationError):a.MultiSettings(targets=targets)
        with self.assertRaises(ValidationError):a.MultiSettings(targets=[target],seconds=30)
    def test_v4_sources_and_bounds(self):
        target=dict(ip=D["ip"],pair="height")
        base=dict(targets=[target],engine="v4",source="live",input_name="live.pcm")
        for extra in (dict(engine="v3"),dict(input_name="../bad"),dict(delay_ms=[0]*7+[251]),dict(gain_db=[float("nan")]*8)):
            with self.assertRaises(ValidationError):a.MultiSettings(**(base|extra))
        with tempfile.TemporaryDirectory() as td:
            path=Path(td);fifo=path/"live.pcm";os.mkfifo(fifo)
            self.assertEqual(a.local_input(path,a.MultiSettings(**base)),fifo)
            (path/"alias").symlink_to(fifo)
            with self.assertRaises(ValueError):a.local_input(path,a.MultiSettings(**(base|dict(input_name="alias"))))

    def test_payload_hash_and_common_sample_timing(self):
        import hashlib
        from openwiim_lab import multi_wire
        pair=dict(ip=D["ip"],pair="height",channels=["HL","HR"],role=13,
                  wire_rate=4800,expected_sha256=hashlib.sha256(bytes([42])*4096).hexdigest())
        header=bytearray(56);header[:4]=bytes.fromhex("98badcfe")
        struct.pack_into("<H",header,4,4152);header[8:12]=bytes.fromhex("22c01200")
        raw=bytes(header)+bytes([42])*4096
        f=dict(port=26001,key=(D["ip"],12345,"192.168.10.5",26001),server=[],client=[])
        with patch.object(multi_wire.master_wire,"session_flows",return_value=([f],2,1)),patch.object(
                multi_wire.master_wire,"reassemble",return_value=(raw,[len(raw)],[10_000_000],{"gap_bytes":0})):
            row,ts,md=multi_wire.inspect(b"",pair,"192.168.10.5",1024)
            self.assertTrue(row["verified"]);self.assertEqual(row["role"],13)
            row,_,_=multi_wire.inspect(b"",{**pair,"expected_sha256":"0"*64},"192.168.10.5",1024)
            self.assertFalse(row["verified"])
        rows=multi_wire.compare({"front":ts,"height":{0:12_000_000}},{"front":{},"height":{}})
        self.assertEqual(rows[0]["capture_delta_ms"]["median"],2.0)

class MatrixAndRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_disconnect_corrupt_then_valid(self):
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as td,patch.object(a,"retry_wait",AsyncMock()) as waits,patch.object(
                a,"fresh_request",AsyncMock(return_value={"outcome":"acknowledged"})) as refresh,patch.object(
                network,"identify",AsyncMock(return_value=D)),patch.object(
                syslog,"fetch_archive",AsyncMock(side_effect=[ConnectionError("disconnected"),b"\x1f\x8bcorrupt",LOG])):
            r,raw,decoded=await a.collect_log(D,Path(td)/"mask","2026-12-29T01:02:03+01:00",sha256(b"old").hexdigest())
            self.assertEqual(r["status"],"decoded")
            self.assertEqual([x["outcome"] for x in r["attempts"]],["error","error","decoded"])
            self.assertEqual([x.args[0] for x in waits.await_args_list],[5,10,20])
            self.assertEqual(refresh.await_count,1)
            self.assertEqual(raw,LOG);self.assertEqual(decoded,LOG)

    async def test_retry_stale_preserves_valid_archive(self):
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as td,patch.object(a,"retry_wait",AsyncMock()),patch.object(
                a,"fresh_request",AsyncMock(return_value={"outcome":"acknowledged"})),patch.object(
                network,"identify",AsyncMock(return_value=D)),patch.object(
                syslog,"fetch_archive",AsyncMock(side_effect=[LOG,ConnectionError(),b"\x1f\x8bcorrupt"])):
            r,raw,decoded=await a.collect_log(D,Path(td)/"mask","2026-12-29T01:02:03+01:00",sha256(LOG).hexdigest())
            self.assertEqual(r["freshness"]["status"],"unchanged_archive")
            self.assertEqual(len(r["attempts"]),3)
            self.assertEqual(raw,LOG);self.assertEqual(decoded,LOG)

    async def test_identity_change_prevents_download(self):
        with patch.object(a,"retry_wait",AsyncMock()),patch.object(a,"fresh_request",AsyncMock()),patch.object(
                network,"identify",AsyncMock(side_effect=[D,{**D,"uuid":"different"}])),patch.object(
                syslog,"fetch_archive",AsyncMock()) as fetch:
            r,raw,decoded=await a.collect_log(D,None,"2026-12-29T01:02:03+01:00")
            self.assertEqual(r["status"],"unavailable")
            self.assertEqual(r["attempts"][0]["outcome"],"identity_changed")
            fetch.assert_not_awaited()
            self.assertIsNone(raw);self.assertIsNone(decoded)

    async def test_temporary_identity_unavailable_retries_safely(self):
        with patch.object(a,"retry_wait",AsyncMock()),patch.object(a,"fresh_request",AsyncMock()),patch.object(
                network,"identify",AsyncMock(side_effect=[D,None,D])),patch.object(
                syslog,"fetch_archive",AsyncMock(return_value=LOG)) as fetch:
            r,raw,_=await a.collect_log(D,Path("/unused"),"2026-12-29T01:02:03+01:00")
            self.assertEqual([x["outcome"] for x in r["attempts"]],["identity_unavailable","decoded"])
            self.assertEqual(raw,LOG)
            fetch.assert_awaited_once()

    async def test_multichannel_log_session_association(self):
        from datetime import datetime
        start=datetime.now().astimezone().replace(month=12,day=30,hour=1,minute=0,second=0,microsecond=0)
        d={"status":"decoded","freshness":{"archive_unchanged":False},"receiver":{"sessions":[
            {"start":"12-30 01:00:18.000","end":"12-30 02:00:20.000","closed":True,"packet_rate":4800,"underruns":0}]}}
        result=a.associate_multi_session(d,start.isoformat(),3600,4800)
        self.assertEqual(result["status"],"timestamp_duration_plausible")
        self.assertEqual(result["duration_seconds"],3602)
        self.assertEqual(a.associate_multi_session(d,start.isoformat(),120,4800)["status"],"unverified")

    async def test_refetch_keeps_original_and_updates_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);runner=a.Runner(p/"runs",p/"mask",True,p,p)
            rid="a"*32;d=runner.base/rid;d.mkdir(parents=True)
            a.write_private(d/"receiver-center-sub.log",b"original")
            a.write_json(d/"state.json",dict(id=rid,status="completed",sender_started="2026-12-29T01:02:03+01:00",
                settings={"targets":[{"pair":"center-sub","ip":D["ip"]}]},
                receiver_identities={"center-sub":D},warnings=[],analysis={"receiver_logs":{"center-sub":{"status":"unavailable"}}}))
            with patch.object(a,"collect_log",AsyncMock(return_value=({"status":"decoded","attempts":[{}]},LOG,LOG))):
                result=await runner.refetch(rid,"center-sub",D)
                with self.assertRaises(ValueError):await runner.refetch(rid,"center-sub",{**D,"uuid":"other"})
                await runner.refetch(rid,"center-sub",D)
                await runner.refetch(rid,"center-sub",D)
                with self.assertRaises(ValueError):await runner.refetch(rid,"center-sub",D)
            self.assertEqual(result["analysis"]["receiver_logs"]["center-sub"]["status"],"unavailable")
            self.assertEqual((d/"receiver-center-sub.log").read_bytes(),b"original")
            self.assertEqual((d/"receiver-refetch-center-sub-1-decoded.log").read_bytes(),LOG)
            self.assertEqual(len(runner.read(rid)["analysis"]["refetched_logs"]["center-sub"]),3)
            with zipfile.ZipFile(d/"evidence.zip") as z:
                self.assertEqual(z.read("receiver-center-sub.log"),b"original")
                self.assertIn("receiver-refetch-center-sub-3-decoded.log",z.namelist())

    def test_matrix_validation_and_independent_signal_check(self):
        import math
        from openwiim_lab import multi_wire,pcm_matrix
        target=dict(ip=D["ip"],pair="front")
        matrix=pcm_matrix.preset("theater")
        self.assertEqual(a.MultiSettings(targets=[target],engine="v4",matrix=matrix).matrix,matrix)
        with self.assertRaises(ValidationError):a.MultiSettings(targets=[target],engine="v3",matrix=matrix)
        with self.assertRaises(ValidationError):a.MultiSettings(targets=[target],engine="v4",matrix={})
        # Generate the expected LFE+front continuous signals separately from the analyzer.
        out=bytearray()
        for i in range(48000):
            v=[round(1642*math.sin(2*math.pi*f*i/48000)) for f in (440,660,80)]
            out+=struct.pack("<hh",round((v[0]+v[2])/2),round((v[1]+v[2])/2))
        prefix=bytes(out)*8
        self.assertTrue(multi_wire.check_diagnostic(prefix,"front",{"pattern":"continuous","matrix":matrix})["verified"])
        self.assertFalse(multi_wire.check_diagnostic(prefix,"center-sub",{"pattern":"continuous","matrix":matrix})["verified"])
        # Silence or swapped payload must fail independent verification.
        self.assertFalse(multi_wire.check_diagnostic(bytes(len(prefix)),"front",{"pattern":"continuous","matrix":matrix})["verified"])
