import gzip
import io
import json
import os
from pathlib import Path
import random
import struct
import tarfile
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from openwiim_lab import syslog, master_wire, master_report, network
from openwiim_lab.app import create_app

LOG = b"""[12-29 01:02:03.001][wmrmplayer]DBG:  First Packet0 recved, samplerate=44100, channel=2
[12-29 01:02:03.100][I][wmrmplayer] updateDmixConf_feedback_ex: sample rate=192000
[12-29 01:02:03.101][I][wmrmplayer] alsa audio init channel=2, samplerate=441000 ok
[12-29 01:02:03.102][wmrmplayer] Audio Format changed, bytes-persample 4, sample rate 441000
ALSA lib pcm.c:9298:(snd_pcm_recover) underrun occurred
[12-29 01:02:04.000][wmrmplayer] Cache empty,
[12-29 01:02:04.100][wmrmplayer] Cache resumed from empty
[12-29 01:02:05.000][I][wmrmplayer] alsa audio deinit ++++.
[12-29 01:03:00.001][wmrmplayer]DBG:  First Packet0 recved, samplerate=48000, channel=2
[12-29 01:03:00.100][I][wmrmplayer] alsa audio init channel=2, samplerate=48000 ok
[12-29 01:03:01.000][wmrmplayer] private-token-fixture
"""

def archive(log=LOG, link=False):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        info = tarfile.TarInfo("./sys.log")
        if link:
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            tar.addfile(info)
        else:
            info.size = len(log)
            tar.addfile(info, io.BytesIO(log))
        payload = random.Random(42).randbytes(30000)
        info = tarfile.TarInfo("irrelevant")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    return gzip.compress(data.getvalue(), mtime=0)

class SyslogTests(unittest.TestCase):
    def test_decode_and_summarize(self):
        for raw in (LOG, archive(), gzip.compress(LOG), gzip.decompress(archive())):
            log, kind = syslog.decode(raw)
            self.assertEqual(log, LOG)
            r = syslog.analyze(log, kind)
            self.assertEqual(r["session_count"], 2)
            a,b = r["sessions"]
            self.assertTrue(a["renderer_10x"])
            self.assertEqual(a["underruns"], 1)
            self.assertEqual(a["cache_empty"], 1)
            self.assertEqual(a["cache_resumed"], 1)
            self.assertTrue(a["closed"])
            self.assertFalse(b["closed"])
            self.assertFalse(b["renderer_rate_mismatch"])
            self.assertNotIn("private-token", json.dumps(r))

    def test_ultra_reconfiguration_does_not_close_session(self):
        # Synthetic log using observed marker shapes, not a private device log.
        log = b"""[12-29 01:02:03.001][wmrmplayer] First Packet0 recved, samplerate=44100, channel=2
[12-29 01:02:03.001][I][wmrmplayer] alsa audio deinit ++++.
[12-29 01:02:03.100][I][wmrmplayer] updateDmixConf_feedback_ex2: sample rate=192000
[12-29 01:02:03.101][I][wmrmplayer] alsa audio init channel=2, samplerate=192000 ok
[12-29 01:02:03.102][wmrmplayer] Audio Format changed, bytes-persample 4, sample rate 441000
[12-29 01:02:04.000][I][wmrmplayer] ALSA state = SND_PCM_STATE_XRUN
[12-29 01:02:04.100][wmrmplayer] WMRMSyncLost offset=-10000
[12-29 01:02:05.000][wmrmplayer] WMRMRender::Stop enter++
[12-29 01:02:06.000][I][wmrmplayer] ALSA state = SND_PCM_STATE_XRUN
"""
        session, = syslog.analyze(log, 'plain')['sessions']
        self.assertEqual(session['format_rates'],[441000])
        self.assertEqual(session['renderer_rates'],[192000])
        self.assertEqual(session['dmix_rates'],[192000])
        self.assertEqual(session['alsa_xrun_lines'],1)
        self.assertEqual(session['sync_lost_lines'],1)
        self.assertTrue(session['closed'])
        self.assertEqual(session['end'],'12-29 01:02:05.000')

    def test_local_reference(self):
        mask = random.Random(19).randbytes(syslog.MASK_LENGTH)
        data = archive()
        encoded = syslog.xor_bytes(data, mask)
        self.assertEqual(syslog.derive_mask(encoded, data), mask)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"mask"
            p.write_bytes(mask)
            self.assertEqual(syslog.decode(encoded,p), (LOG,"local-reference"))
            p.write_bytes(bytes(syslog.MASK_LENGTH))
            with self.assertRaises(ValueError):
                syslog.decode(encoded,p)
        for bad in (encoded[:-1],encoded[:-1]+bytes([encoded[-1]^1])):
            with self.assertRaises(ValueError):
                syslog.derive_mask(bad,data)

    def test_invalid_archive(self):
        for raw in (b"<html>not a log</html>", archive(link=True),
                    gzip.compress(b"not tar"), archive()[:-10]):
            with self.assertRaises(ValueError):
                syslog.decode(raw)
        with patch.object(syslog, "MAX_PLAIN", 64):
            with self.assertRaises(ValueError):
                syslog.decode(gzip.compress(LOG))

class FetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_get_and_redirect_refused(self):
        calls = []
        def handler(req):
            calls.append((req.method, str(req.url)))
            return httpx.Response(200,content=LOG)
        real = httpx.AsyncClient
        def client(**kw):
            self.assertFalse(kw["follow_redirects"])
            self.assertFalse(kw["trust_env"])
            return real(transport=httpx.MockTransport(handler), **kw)
        with patch.object(syslog.httpx,"AsyncClient",side_effect=client):
            self.assertEqual(await syslog.fetch_archive("192.168.10.11","https"),LOG)
            self.assertEqual(calls,[("GET","https://192.168.10.11/data/sys.log")])
            with self.assertRaises(ValueError):
                await syslog.fetch_archive("8.8.8.8","https")
        with patch.object(syslog.httpx,"AsyncClient",side_effect=lambda **kw: real(
                transport=httpx.MockTransport(lambda req: httpx.Response(302,headers={"location":"https://example.com"})), **kw)):
            with self.assertRaises(ValueError):
                await syslog.fetch_archive("192.168.10.11","https")

class DiagnosticApiTests(unittest.TestCase):
    def test_api(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"OPENWIIM_PASSWORD":"","OPENWIIM_SYSLOG_MASK_FILE":d+"/mask"}):
            with TestClient(create_app(d+"/db.sqlite3"), base_url="http://localhost") as client:
                device={"ip":"192.168.10.11","scheme":"https","uuid":"test","name":"Test","firmware":"1"}
                path="/api/diagnostics/syslog/fetch"
                self.assertEqual(client.post(path,json={"ip":device["ip"]}).status_code,404)
                with patch.object(network,"identify",AsyncMock(return_value=device)), patch.object(syslog,"fetch_archive",AsyncMock(return_value=LOG)) as fetch:
                    client.post("/api/devices",json={"ip":device["ip"]})
                    r=client.post(path,json={"ip":device["ip"]})
                    self.assertEqual(r.content,LOG)
                    fetch.assert_awaited_once_with(device["ip"],"https")
                with patch.object(network,"identify",AsyncMock(return_value={**device,"uuid":"different"})):
                    self.assertEqual(client.post(path,json={"ip":device["ip"]}).status_code,409)
                headers={"Content-Type":"application/octet-stream"}
                r=client.post("/api/diagnostics/syslog/analyze",content=LOG,headers=headers)
                self.assertEqual(r.json()["session_count"],2)
                self.assertNotIn("private-token",r.text)
                self.assertEqual(client.post("/api/diagnostics/syslog/decode",content=archive(),headers=headers).content,LOG)
                self.assertEqual(client.post("/api/diagnostics/syslog/analyze",content=b"bad",headers=headers).status_code,400)
                self.assertEqual(client.post("/api/diagnostics/wire",content=b"bad",headers=headers).status_code,400)
                self.assertEqual(client.post("/api/diagnostics/master-report",content=b"bad",headers=headers).status_code,400)
                self.assertFalse(client.get("/api/diagnostics/info").json()["local_mask_available"])
                with patch.object(syslog,"MAX_INPUT",4):
                    self.assertEqual(client.post("/api/diagnostics/syslog/analyze",content=LOG,headers=headers).status_code,413)

class ReportTests(unittest.TestCase):
    def test_summary(self):
        data={"version":"2.0.0-experimental","settings":{"sample_rate":48000,"codec":"pcm","queue_frames":8192,"private":"test-token"},"sender_pass":True,
              "input_timing":[{"kind":"sample","input_residual_ms":2},{"kind":"final","frames":48000,"elapsed_ns":1003000000}],
              "virtual_queue_samples":[{"unserved_frames":48,"max_poll_ns":8000000,"empty_events":2}]}
        r=master_report.analyze(json.dumps(data).encode())
        self.assertTrue(r["sender_pass"])
        self.assertEqual(r["completion_residual_ms"],3)
        self.assertEqual(r["virtual_unserved_ms"],1)
        self.assertEqual(r["virtual_max_poll_ms"],8)
        self.assertEqual(r["virtual_empty_events"],2)
        self.assertFalse(r["receiver_sync_verified"])
        self.assertNotIn("test-token",json.dumps(r))
        for bad in (b"[]", b"{}", b"Invalid JSON", b'{"version":"2.0.0-experimental","settings":{"sample_rate":[]}}'):
            with self.assertRaises(ValueError):
                master_report.analyze(bad)

class WireTests(unittest.TestCase):
    def test_reassembly_refuses_gap_and_conflict(self):
        syn = (0,100,2,1000,b"")
        data = (1,101,24,1000,b"abc")
        self.assertEqual(master_wire.reassemble([syn,data,(2,102,24,1000,b"bcde")])[0],b"abcde")
        with self.assertRaises(ValueError):
            master_wire.reassemble([syn,data,(2,105,24,1000,b"e")])
        with self.assertRaises(ValueError):
            master_wire.reassemble([syn,data,(2,102,24,1000,b"xx")])

    def test_synthetic_pcap_timing(self):
        # No encoded audio: dummy body bytes under observed header layout.
        def record(meta,seq,sample,pos,tick,codec="mp3"):
            n = 56 if meta else (4152 if codec=="pcm" else 60)
            h = bytearray(n)
            h[:4] = b"\x98\xba\xdc\xfe"
            struct.pack_into("<H",h,4,n)
            if not meta:
                h[8:12] = bytes.fromhex("2280bb00" if codec=="pcm" else "2280bb01")
            struct.pack_into("<II",h,12,seq,sample)
            struct.pack_into("<QQ",h,24,pos,tick)
            return bytes(h)
        def packet(server,seq,flags,body=b""):
            ip = bytearray(20)
            ip[0]=0x45
            struct.pack_into("!H",ip,2,40+len(body))
            ip[9]=6
            ip[12:16] = bytes((10,0,0,1 if server else 2))
            ip[16:20] = bytes((10,0,0,2 if server else 1))
            tcp = bytearray(20)
            struct.pack_into("!HHI",tcp,0,26001 if server else 35000,35000 if server else 26001,seq)
            tcp[12]=0x50
            tcp[13]=flags
            struct.pack_into("!H",tcp,14,1000)
            return bytes(12)+b"\x08\x00"+ip+tcp+body
        def capture(raw,actual_rate=None):
            frames = [packet(False,100,2),packet(True,500,18)]
            for offset in range(0,len(raw),1400):
                frames.append(packet(True,501+offset,24,raw[offset:offset+1400]))
            pcap=bytes.fromhex("d4c3b2a1")+struct.pack("<HHIIII",2,4,0,0,65535,1)
            for i,b in enumerate(frames):
                pcap+=struct.pack("<IIII",1,i*1000,len(b),len(b))+b
            return master_wire.analyze(pcap,actual_rate=actual_rate)["sessions"][0]
        raw = record(False,0,0,0,0)+record(True,0,0,0,1000000000)+record(False,1,1152,1152,1030000000)+record(True,0,0,1152,1030000000)
        row=capture(raw)
        self.assertEqual(row["status"],"analyzed")
        self.assertEqual(row["media_records"],2)
        self.assertEqual(row["metadata_records"],2)
        self.assertEqual(row["media_codec"],"mp3")
        self.assertEqual(row["candidate_codec_sample_frames"],{"mp3":2304})
        self.assertEqual(row["media_seq_steps"],{1:1})
        self.assertEqual(row["standalone_timing_metadata"]["last_residual_ms"],6.0)
        self.assertNotIn("key",row)

        raw_pcm=record(False,0,0,0,0,"pcm")+record(True,0,0,0,1000000000)+record(False,1,1024,1024,1021333333,"pcm")+record(True,0,0,1024,1021333333)
        row=capture(raw_pcm)
        self.assertEqual(row["status"],"analyzed")
        self.assertEqual(row["media_codec"],"pcm")
        self.assertEqual(row["codec_records"],{"pcm":2})
        self.assertEqual(row["candidate_codec_sample_frames"],{"pcm":2048})
        self.assertAlmostEqual(row["encoded_duration_s"],2048/48000,places=6)
        self.assertEqual(row["media_sample_steps"],{1024:1})
        self.assertEqual(row["media_sample_step_mismatches"],0)
        self.assertAlmostEqual(row["standalone_timing_metadata"]["last_residual_ms"],0,places=5)
        # Exact two-byte change, actual timing still calculated at 44.1 kHz.
        tick=1000000000+round(1024*1e9/44100)
        raw4410=bytearray(record(False,0,0,0,0,"pcm")+record(True,0,0,0,1000000000)+record(False,1,1024,1024,tick,"pcm")+record(True,0,0,1024,tick))
        for off in (0,4152+56):
            raw4410[off+9:off+11]=(4410).to_bytes(2,"little")
        self.assertEqual(capture(raw4410)["status"],"not_analyzed")
        row=capture(raw4410,44100)
        self.assertEqual((row["sample_rate"],row["wire_header_rate"]),(44100,4410))
        self.assertAlmostEqual(row["encoded_duration_s"],2048/44100,places=6)
        self.assertAlmostEqual(row["standalone_timing_metadata"]["last_residual_ms"],0,places=5)
        self.assertEqual(capture(raw4410,48000)["status"],"not_analyzed")
        raw4800=bytearray(raw_pcm)
        for off in (0,4152+56):
            raw4800[off+9:off+11]=(4800).to_bytes(2,"little")
        self.assertEqual(capture(raw4800)["status"],"not_analyzed")
        self.assertEqual(capture(raw4800,44100)["status"],"not_analyzed")
        r48=capture(raw4800,48000)
        self.assertEqual((r48["sample_rate"],r48["wire_header_rate"]),(48000,4800))
        self.assertAlmostEqual(r48["encoded_duration_s"],2048/48000,places=6)
        self.assertAlmostEqual(r48["standalone_timing_metadata"]["last_residual_ms"],0,places=5)
        raw4800[11]=1
        self.assertEqual(capture(raw4800,48000)["status"],"not_analyzed")
        mixed=record(False,0,0,0,0,"pcm")+record(False,1,1024,1024,1021333333)
        row=capture(mixed)
        self.assertEqual(row["media_codec"],"mixed")
        self.assertEqual(row["candidate_codec_sample_frames"],{"pcm":1024,"mp3":1152})
        # PCM payload byte count must align to a stereo S16 sample frame.
        malformed=bytearray(record(False,0,0,0,0,"pcm"))[:-1]
        struct.pack_into("<H",malformed,4,len(malformed))
        self.assertEqual(capture(malformed)["status"],"not_analyzed")


