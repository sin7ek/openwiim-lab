import array
import importlib.util
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("master_v2", REPO / "tools/master-v2.py")
v2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v2)


class MasterV2Tests(unittest.TestCase):
    def test_modern_join_uses_own_uuid_only(self):
        self.assertEqual(v2.join_command("192.168.1.140", "modern"),
                         "multiroom:JoinGroup:IP=192.168.1.140:uuid="+v2.MASTER_UUID)
        self.assertEqual(v2.join_command("192.168.1.140", "legacy"),
                         "ConnectMasterAp:JoinGroupMaster:eth192.168.1.140:wifi0.0.0.0")
        with self.assertRaises(ValueError):v2.join_command("8.8.8.8","modern")
        with self.assertRaises(ValueError):v2.join_command("192.168.1.140","other")

    def test_pcm_marker_no_mandatory_volume_cap(self):
        for rate in (44100, 48000):
            result = subprocess.run(["python3", str(REPO/"tools/master-v2.py"), "test",
                                     "--codec", "pcm", "--pcm-header", "divide10",
                                     "--sample-rate", str(rate), "--seconds", "1",
                                     "--tone-dbfs", "-26", "--renderer", "precise",
                                     "--pacing", "absolute", "--max-volume", "100"],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)["prepare_pass"])
            self.assertEqual(json.loads(result.stdout)["settings"]["max_volume"],100)

    def test_join_response_diagnostics_preserve_strict_ack(self):
        for response, accepted in (("OK", True), (" ok\n", True), ("unknown command", False),
                                   ('{"status":"OK"}', False), ("", False), ("x"*513, False)):
            evidence = v2.join_result(response)
            self.assertEqual(evidence["join_ack_ok"], accepted)
            self.assertEqual(evidence["join_response"], response[:512])
            self.assertEqual(evidence["join_response_truncated"], len(response)>512)
            self.assertEqual(evidence["join_response_chars"], len(response))

    @unittest.skipUnless(shutil.which("gcc"),"host compiler unavailable")
    def test_header_shim_socket_calls_and_rejection(self):
        import socket
        for rate in (44100,48000):
            with tempfile.TemporaryDirectory() as tmp:
                with socket.socket() as reserve:
                    reserve.bind(("127.0.0.1",0));port=reserve.getsockname()[1]
                exe=Path(tmp)/"header-test"
                subprocess.run(["gcc","-Wall","-Wextra","-Werror","-fno-builtin","-Wl,-E","-O2",
                                "-I",str(v2.V2_SOURCE),f"-DMV2_MEDIA_PORT={port}",f"-DMV2_PCM_RATE={rate}",
                                "-DLAB_MASTER_IP_LE=16777343","-DLAB_RECEIVER_IP_LE=16777343",
                                # Simulate the target libc header redirect: this symbol
                                # deliberately has no implementation at link time.
                                "-Dgetsockopt=mv2_unavailable_glibc_getsockopt64",
                                '-DMV2_LIBC="libc.so.6"',str(REPO/"tests/pcm_header_test.c"),
                                str(v2.V2_SOURCE/"pcm_header_shim.c"),"-ldl","-o",str(exe)],
                               check=True,timeout=30)
                ok=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
                self.assertEqual(ok.returncode,0,ok.stderr)
                self.assertIn("MV2_HEADER_FINAL pcm=2 meta=1 pending=0",ok.stdout)
                bad=subprocess.run([str(exe),"bad"],capture_output=True,text=True,timeout=10)
                self.assertEqual(bad.returncode,86)
                self.assertIn("MV2_HEADER_FAIL",bad.stderr)
        base=v2.baseline()
        a=v2.generated_assembly(base,44100,None,35,"absolute","pcm","divide10")
        self.assertIn(".word 1,2,44100,2,0,0",a)
        self.assertIn("%call16(mv2_header_init)",a)
        self.assertIn("%call16(mv2_header_report)",a)
        a48=v2.generated_assembly(base,48000,None,35,"absolute","pcm","divide10")
        self.assertIn(".word 1,2,48000,2,0,0",a48)
        self.assertIn("%call16(mv2_header_init)",a48)
        with self.assertRaises(ValueError):v2.generated_assembly(base,32000,None,35,"absolute","pcm","divide10")
        self.assertNotIn("mv2_header_init",v2.generated_assembly(base,44100,None,35,"absolute","pcm"))

    def test_exact_router_and_channels(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.pcm"
            frames = [(1,2,3,4,5,6,7,8), (-1,-2,-3,-4,-5,-6,-7,-8)]
            src.write_bytes(b"".join(struct.pack("<8h", *f) for f in frames))
            out = Path(tmp) / "pairs"
            result = v2.route_pcm(src, out, 48000)
            self.assertEqual(result["frames"],2)
            for name, cfg in v2.ROUTES.items():
                lo = cfg[2]
                expected = b"".join(struct.pack("<2h", *f[lo:lo+2]) for f in frames)
                self.assertEqual((out / (name + ".pcm")).read_bytes(), expected)
            with self.assertRaises(FileExistsError):
                v2.route_pcm(src,out,48000)

    def test_router_rejects_bad_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"bad.pcm"
            p.write_bytes(b"x"*15)
            with self.assertRaises(ValueError):
                v2.route_pcm(p,Path(tmp)/"pairs",48000)

    def test_tones_both_rates_all_pairs(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"tone.pcm"
            for rate in v2.RATES:
                for pair in v2.ROUTES:
                    v2.make_tone(p,rate,1,-18,pair)
                    self.assertEqual(p.stat().st_size,rate*4)
                    frames = list(struct.iter_unpack("<2h", p.read_bytes()))
                    self.assertEqual(frames[0],(0,0))
                    self.assertEqual(frames[-1],(0,0))
                    self.assertLessEqual(max(abs(i) for f in frames for i in f),4126)
                    self.assertTrue(any(l != r for l,r in frames))

    def test_generation_all_combinations(self):
        base = v2.baseline()
        for rate in v2.RATES:
            for pacing in ("relative","absolute"):
                asm = v2.generated_assembly(base,rate,320,50,pacing)
                self.assertEqual(asm.count("%call16(mv2_note)"),1)
                self.assertIn("sw $v0,20($sp)",asm)
                self.assertIn("lw $v0,20($sp)",asm)
                self.assertEqual(asm.count("%call16(mv2_report)"),1)
                self.assertIn(f".word 1,2,{rate},2,0,0",asm)
                for renderer in ("legacy","precise"):
                    c = v2.generated_renderer(base,rate,renderer,pacing)
                    self.assertIn(f"#define RATE {rate}U",c)
                    self.assertEqual("mv2_consume(" in c, renderer=="precise")
                    self.assertEqual("int lab_pace(" in c,pacing=="absolute")
                    self.assertIn("void mv2_report(void)",c)

    def test_pcm_mode_generation_and_original_library(self):
        base = v2.baseline()
        for rate in v2.RATES:
            for pacing in ("relative","absolute"):
                a = v2.generated_assembly(base,rate,None,35,pacing,"pcm")
                self.assertIn('codec_value:\n    .asciz "pcm"',a)
                self.assertNotIn("max_bitrate",a)
                self.assertIn("ENCODER MODE 0",a)
                self.assertIn("ENCODER MODE NOT ZERO",a)
                self.assertIn("li $t2,0\n    beq $t1,$t2,encoder_one",a)
                self.assertIn(f".word 1,2,{rate},2,0,0",a)
                self.assertEqual(a.count("%call16(mv2_note)"),1)
                self.assertEqual("call16(lab_pace)" in a,pacing=="absolute")
                m = v2.generated_assembly(base,rate,320,35,pacing)
                self.assertIn('codec_value:\n    .asciz "mp3"',m)
                self.assertIn("max_bitrate",m)
                self.assertIn("ENCODER MODE 1",m)
        original=b"local-test-elf-fixture"
        fixture = SimpleNamespace(sha=base.sha,EXPECTED=base.sha(original),
                                  patch=lambda _: b"patched-fixture")
        self.assertIs(v2.library_for_codec(fixture,original,"pcm"),original)
        with self.assertRaises(ValueError):
            v2.library_for_codec(fixture,b"other","pcm")
        self.assertEqual(v2.library_for_codec(fixture,original,"mp3"),b"patched-fixture")

    def test_legacy_api_explicit_local(self):
        with patch.object(v2.http.client,"HTTPConnection") as ctor:
            conn=ctor.return_value
            response=conn.getresponse.return_value
            response.status=200
            response.read.return_value=b'{"ok":1}'
            self.assertEqual(v2.legacy_api("192.168.1.50","getStatusEx"),'{"ok":1}')
            ctor.assert_called_once_with("192.168.1.50",80,timeout=5)
            conn.request.assert_called_once_with("GET","/httpapi.asp?command=getStatusEx")
            conn.close.assert_called_once()
            response.status=302
            with self.assertRaises(RuntimeError):
                v2.legacy_api("192.168.1.50","getStatusEx")
            with self.assertRaises(ValueError):
                v2.legacy_api("8.8.8.8","getStatusEx")
        calls=[]
        def api(ip,cmd):
            calls.append(cmd)
            return json.dumps({"DeviceName":"Legacy","group":"0"} if cmd=="getStatusEx"
                              else {"status":"stop","vol":"20","mute":"0"})
        self.assertEqual(v2.preflight(SimpleNamespace(api=api),"192.168.1.50",
                                      "Legacy","getPlayerStatus"),20)
        self.assertEqual(calls,["getStatusEx","getPlayerStatus","multiroom:getSlaveList"])

    def test_parse_and_compare(self):
        line = "MV2_INPUT final writes=100 frames=45124 first_frames=1024 elapsed_ns=1002000000 clock_errors=0"
        p = v2.parse_input(line,44100)
        self.assertEqual(p["expected_ns"],1e9)
        self.assertAlmostEqual(p["input_residual_ms"],2)
        self.assertAlmostEqual(p["completion_residual_ms"],-21.219954)
        self.assertEqual(v2.parse_input("[concurrent log prefix]"+line,44100),p)
        sample = v2.parse_input(line.replace("final","sample"),44100)
        self.assertIsNone(v2.parse_input(line.replace("45124","4"),44100))
        self.assertIsNone(v2.parse_input("garbage",44100))
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"report.json"
            v2.report_write(file, {"version":"2.0.0-experimental","settings":{"sample_rate":44100},
                                   "sender_pass":True,"input_timing":[sample,p],
                                   "virtual_queue_samples":[{"unserved_frames":441,"max_poll_ns":123000}]})
            report = v2.compare_reports([file])
            self.assertEqual(report["runs"][0]["final_input_residual_ms"],2)
            self.assertEqual(report["runs"][0]["max_abs_accepted_sample_residual_ms"],2)
            self.assertAlmostEqual(report["runs"][0]["completion_residual_ms"],-21.219954)
            self.assertFalse(report["runs"][0]["receiver_sync_verified"])
            self.assertAlmostEqual(report["runs"][0]["virtual_unserved_ms"],10)
            self.assertEqual(report["runs"][0]["virtual_queue_capacity_frames"],2048)
            self.assertAlmostEqual(report["runs"][0]["virtual_max_poll_ms"],0.123)
            with self.assertRaises(FileExistsError):
                v2.report_write(file, {})

    def test_idle_none_preflight(self):
        status = {"DeviceName":"TestReceiver","group":"0"}
        player = {"status":"none","vol":"35","mute":"0","curpos":"0","totlen":"0"}
        base = SimpleNamespace(api=lambda ip, cmd: json.dumps(
            status if cmd == "getStatusEx" else player))
        self.assertEqual(v2.preflight(base,"192.168.1.50","TestReceiver"),35)
        for key, value in (("status","play"), ("status","pause"), ("status","loading"),
                           ("status","unknown"), ("curpos","1"), ("totlen","5"),
                           ("mute","1")):
            before = player[key]
            player[key] = value
            with self.assertRaises(RuntimeError):
                v2.preflight(base,"192.168.1.50","TestReceiver",allow_playing=False)
            if key!="mute":self.assertEqual(v2.preflight(base,"192.168.1.50","TestReceiver"),35)
            player[key] = before
        status["group"] = "1"
        with self.assertRaises(RuntimeError):
            v2.preflight(base,"192.168.1.50","TestReceiver")
        status["group"] = "0"
        player["status"] = "stop"
        self.assertEqual(v2.preflight(base,"192.168.1.50","TestReceiver"),35)
        with self.assertRaises(RuntimeError):
            v2.preflight(base,"192.168.1.50","WrongName")

    def test_scope_and_plan(self):
        self.assertEqual(v2.is_local_private("192.168.50.10"),"192.168.50.10")
        for bad in ("8.8.8.8","127.0.0.1","169.254.1.1","0.0.0.0"):
            with self.assertRaises(ValueError):
                v2.is_local_private(bad)
        self.assertEqual(v2.plan()["live_receiver_limit"],1)
        self.assertEqual(len(v2.plan()["pairs"]),4)

    def test_discard_queue_probe_source(self):
        base = v2.baseline()
        a = v2.generated_renderer(base,48000,"precise","absolute","fifo",True)
        b = v2.generated_renderer(base,48000,"precise","absolute","discard",True)
        self.assertIn('open("/pcm-bridge/audio.fifo", 1)',a)
        self.assertNotIn('open("/pcm-bridge/audio.fifo", 1)',b)
        self.assertIn("mv2_unserved_frames",b)
        self.assertIn("mv2_consume(&queued",b)
        self.assertIn("int lab_pace(",b)
        with self.assertRaises(ValueError):
            v2.generated_renderer(base,48000,"legacy","absolute","fifo",True)

    def test_queue_capacity_experiment(self):
        base = v2.baseline()
        for capacity in v2.QUEUE_CAPACITIES:
            source = v2.generated_renderer(base,48000,"precise","absolute",
                                           "discard",True,capacity)
            self.assertIn(f"#define CAPACITY {capacity}U",source)
            self.assertIn("*capacity = CAPACITY;",source)
            self.assertIn("*available = CAPACITY - queued;",source)
        for capacity in (0, 2049, 65536):
            with self.assertRaises(ValueError):
                v2.generated_renderer(base,48000,"precise","absolute",
                                      queue_frames=capacity)
        with self.assertRaises(ValueError):
            v2.generated_renderer(base,48000,"legacy","absolute",queue_frames=4096)

    @unittest.skipUnless(shutil.which("gcc"),"host compiler unavailable")
    def test_clock_math_compiled(self):
        # Simulate both rates and variable poll spacing, no NUC or network.
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"clock.c"
            exe = Path(tmp)/"clock"
            src.write_text(r'''
#include <assert.h>
#include "clock_core.h"
int main(void) {
    for (unsigned rate=44100; rate<=48000; rate+=3900) {
        unsigned q=2048, f=0;
        unsigned long long elapsed=0;
        for (int i=0;i<1000;i++) {
            unsigned long long ns = 10000 + (i*37)%12000;
            elapsed += ns;
            assert(mv2_consume(&q,&f,rate,ns)==0);
        }
        assert(q == 2048 - elapsed*rate/1000000000ULL);
        assert(f == elapsed*rate%1000000000ULL);
        assert(mv2_consume(&q,&f,rate,5000000000ULL)==0);
        assert(q==0 && f==0);
        assert(mv2_consume(&q,&f,rate,10001ULL)==0);
        assert(q==0 && f==0);
    }
    /* A full 2048-frame queue cannot bridge 52.44 ms at 48 kHz;
       a full 4096/8192 queue can. This is a math test, not a proof of
       actual WMRM queue fill or device ABI compatibility. */
    unsigned q=2048, f=0;
    assert(mv2_consume(&q,&f,48000,52440000ULL)==0 && q==0);
    q=4096; f=0;
    assert(mv2_consume(&q,&f,48000,52440000ULL)==0 && q==1579);
    q=8192; f=0;
    assert(mv2_consume(&q,&f,48000,52440000ULL)==0 && q==5675);
    return 0;
}
''')
            subprocess.run(["gcc","-std=c99","-Wall","-Wextra","-Werror",
                            "-I",str(v2.V2_SOURCE),str(src),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)

    @unittest.skipUnless(shutil.which("gcc"),"host compiler unavailable")
    def test_renderers_host_compile(self):
        base=v2.baseline()
        with tempfile.TemporaryDirectory() as tmp:
            src=Path(tmp)/"renderer.c"
            for rate in v2.RATES:
                for renderer in ("legacy","precise"):
                    for pacing in ("relative","absolute"):
                        src.write_text(v2.generated_renderer(base,rate,renderer,pacing))
                        subprocess.run(["gcc","-std=c99","-fno-builtin","-fPIC","-c",
                                        "-I",str(v2.V2_SOURCE),str(src),
                                        "-o",str(Path(tmp)/"renderer.o")],check=True)
            for sink in ("fifo","discard"):
                for capacity in v2.QUEUE_CAPACITIES:
                    src.write_text(v2.generated_renderer(base,48000,"precise","absolute",sink,True,capacity))
                    subprocess.run(["gcc","-std=c99","-fno-builtin","-fPIC","-c","-I",
                                    str(v2.V2_SOURCE),str(src),"-o",str(Path(tmp)/"renderer.o")],check=True)
        # Host C compilation, not a MIPS/uClibc or firmware ABI test.


class WireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wire_spec = importlib.util.spec_from_file_location("master_v2_wire", REPO / "tools/master-v2-wire.py")
        cls.wire = importlib.util.module_from_spec(wire_spec)
        wire_spec.loader.exec_module(cls.wire)

    def test_reassembly_refuses_gap_and_conflict(self):
        syn = (0,100,2,1000,b"")
        data = (1,101,24,1000,b"abc")
        self.assertEqual(self.wire.reassemble([syn,data,(2,102,24,1000,b"bcde")])[0],b"abcde")
        with self.assertRaises(ValueError):
            self.wire.reassemble([syn,data,(2,105,24,1000,b"e")])
        with self.assertRaises(ValueError):
            self.wire.reassemble([syn,data,(2,102,24,1000,b"xx")])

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
            return self.wire.analyze(pcap,actual_rate=actual_rate)["sessions"][0]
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


if __name__ == "__main__":
    unittest.main()
