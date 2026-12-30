import io
import json
import random
import socket
import struct
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from openwiim_lab import pcm_ingress as m


class IngressTests(unittest.TestCase):
    def setUp(self):
        self.roles = m.parse_map("FL,FR,C,LFE,SL,SR")
        self.frame = struct.pack("<6h", 1, 2, 3, 4, 5, 6)

    def test_map_six_to_eight(self):
        self.assertEqual(struct.unpack("<8h", m.remap(self.frame,self.roles,0)),
                         (1,2,3,4,5,6,0,0))

    def test_reorder_discard_and_gain(self):
        roles = m.parse_map("FR,FL,C,LFE,SL,SR,-,-")
        data = struct.pack("<8h", 200,100,300,400,500,600,700,800)
        self.assertEqual(struct.unpack("<8h",m.remap(data,roles,0)),
                         (100,200,300,400,500,600,0,0))
        out = m.remap(struct.pack("<2h", 10000,-10000),m.parse_map("FL,FR"),-20)
        self.assertEqual(struct.unpack("<8h",out),(1000,-1000,0,0,0,0,0,0))

    def test_validation(self):
        for val in ("FL,FL","FL,FR,C","FL,FR,C,LFE,RL,RR"):
            with self.assertRaises(ValueError):
                m.parse_map(val)
        for ip in ("8.8.8.8", "169.254.1.1", "localhost"):
            with self.assertRaises(ValueError):
                m.private_ip(ip)
        for gain in (float("nan"), 1, -61):
            with self.assertRaises(ValueError):
                m.remap(self.frame,self.roles,gain)
        with self.assertRaises(ValueError):
            m.remap(b"a",self.roles)
        with self.assertRaises(ValueError):
            m.Buffer(self.roles,40,40)

    def test_prebuffer_fragmentation_and_underrun_alignment(self):
        b = m.Buffer(self.roles,10,40)
        b.connect()
        raw = self.frame*m.BLOCK
        b.feed(raw[:17])
        self.assertEqual(b.take(0),bytes(m.BLOCK*16))
        b.feed(raw[17:] + self.frame[:3])
        self.assertEqual(b.take(0),m.remap(raw,self.roles,0))
        self.assertEqual(b.take(0),bytes(m.BLOCK*16))
        b.feed(self.frame[3:] + self.frame*(m.BLOCK-1))
        self.assertEqual(b.take(0),m.remap(raw,self.roles,0))
        self.assertEqual(b.snapshot()["underruns"],1)

    def test_overrun_bounded_and_disconnect(self):
        b = m.Buffer(self.roles,10,20)
        b.connect()
        b.feed(self.frame*(m.BLOCK*3))
        self.assertEqual(b.snapshot()["queue_frames"],m.BLOCK*2)
        self.assertEqual(b.snapshot()["discarded_frames"],m.BLOCK)
        b.disconnect()
        self.assertEqual(b.take(0),bytes(m.BLOCK*16))
        b.connect()
        self.assertFalse(b.snapshot()["prebuffered"])

    def test_bitstream_latched_across_frames(self):
        b = m.Buffer(self.roles,10,20)
        b.connect()
        b.feed(b"\x00"*10 + m.IEC_SYNC[:2])
        b.feed(m.IEC_SYNC[2:] + b"\x00"*10)
        self.assertTrue(b.snapshot()["fault"])
        b.disconnect()
        b.connect()
        b.feed(self.frame*m.BLOCK)
        self.assertEqual(b.take(0),bytes(m.BLOCK*16))

    def test_adaptive_common_phase_and_reset(self):
        b = m.Buffer(self.roles,40,200,"adaptive")
        b.connect()
        b.feed(self.frame*(m.BLOCK*8))
        out = b.take(0)
        self.assertEqual(struct.unpack("<8h",out[:16]),(1,2,3,4,5,6,0,0))
        self.assertGreater(b.snapshot()["correction_ppm"],0)
        self.assertLessEqual(b.snapshot()["correction_ppm_peak"],500)
        b.disconnect()
        self.assertEqual(b.snapshot()["correction_ppm"],0)
        # Interpolation uses a single phase, not independent channel clocks.
        frames = b"".join(struct.pack("<2h",i,-i) for i in range(m.BLOCK+2))
        out = m.interpolate(frames,("FL","FR"),0.5,1.0)
        self.assertTrue(all(x == -y for x,y in struct.iter_unpack("<2h",out)))

    def test_fixture_clock_and_jitter_schedule(self):
        self.assertAlmostEqual(m.fixture_offset_s(100000,250),1000/1.00025)
        self.assertGreater(m.fixture_offset_s(100000,-250),1000)
        self.assertAlmostEqual(m.fixture_offset_s(16,250,6)-m.fixture_offset_s(16,250),.006)
        times = [m.fixture_offset_s(i,1000,8) for i in range(100)]
        self.assertTrue(all(b>a for a,b in zip(times,times[1:])))

    def test_simulated_independent_source_clock(self):
        # Virtual 5-minute run, no wall-clock sleeps. Exercise the real
        # buffer/phase servo; bypass PCM math already covered separately.
        class NoopProcessor:
            gain_db = 0
            def process(self, raw, phase, ratio):
                return b""

        for ppm in (-250,250):
            for mode in ("off","adaptive"):
                with self.subTest(ppm=ppm,mode=mode):
                    b = m.Buffer(("FL","FR"),40,80,mode)
                    b.processor = NoopProcessor()
                    b.connect()
                    block = bytes(m.BLOCK*4)
                    source_slot = 0
                    for slot in range(30000):
                        while m.fixture_offset_s(source_slot,ppm,6) <= slot*.01:
                            b.feed(block)
                            source_slot += 1
                        b.take(0)
                    s = b.snapshot()
                    if mode == "off":
                        self.assertGreater(s["overruns"]+s["underruns"],0)
                    else:
                        self.assertEqual(s["overruns"]+s["underruns"],0)
                        self.assertEqual(s["post_start_silent_frames"],0)
                        self.assertEqual(s["discarded_frames"],0)
                        self.assertEqual(s["prebuffer_starts"],1)
                        mean = s["active_correction_ppm_sum"]/s["active_blocks"]
                        self.assertGreater(mean*ppm,0)
                        self.assertLess(abs(mean-ppm),100)
                        self.assertLessEqual(s["correction_ppm_peak"],500)

    def test_fused_processor_matches_scalar_reference(self):
        rng = random.Random(1234)
        for roles in (("FL","FR"), self.roles,
                      ("FR","FL","C","LFE","SL","SR","-","HL")):
            channels = len(roles)
            values = [rng.randrange(-32768,32768) for _ in range((m.BLOCK+2)*channels)]
            raw = struct.pack("<"+"h"*len(values), *values)
            for phase, ratio, gain in ((0.0,1.0,0),(.27,.9995,-18),(.72,1.0005,-26)):
                expected = m.remap(m.interpolate(raw,roles,phase,ratio),roles,gain)
                self.assertEqual(m.PCMProcessor(roles,gain).process(raw,phase,ratio),expected)
                try:
                    numpy = m.PCMProcessor(roles,gain,"numpy")
                except ValueError:
                    continue
                self.assertEqual(numpy.process(raw,phase,ratio),expected)
                self.assertEqual(numpy.process(raw),m.remap(raw,roles,gain))

    def test_absolute_pacing_preserves_slots(self):
        t = 1000000000
        # A 19 ms late block is recovered on the original timeline.
        self.assertEqual(m.scheduled_slot(t,1,t+29_000_000,100),(1,0))
        # A 50 ms stall skips three slots, with only two overdue slots recovered.
        self.assertEqual(m.scheduled_slot(t,1,t+60_000_000,100),(4,3))
        # End-of-session bound never extends or invents slots.
        self.assertEqual(m.scheduled_slot(t,98,t+2_000_000_000,100),(100,2))

    def test_skipped_slot_forces_fresh_prebuffer_without_frame_corruption(self):
        b = m.Buffer(self.roles,10,40)
        b.connect()
        raw = self.frame*m.BLOCK
        b.feed(raw + self.frame[:3])
        self.assertEqual(b.take(0),m.remap(raw,self.roles,0))
        b.skip_gap()
        self.assertEqual(b.take(0),bytes(m.BLOCK*16))
        b.feed(self.frame[3:] + self.frame*(m.BLOCK-1))
        self.assertEqual(b.take(0),m.remap(raw,self.roles,0))
        self.assertEqual(b.snapshot()["post_start_silent_frames"],m.BLOCK)

    def test_convert(self):
        dest = io.BytesIO()
        m.convert_stream(io.BytesIO(self.frame*3),dest,self.roles,0)
        self.assertEqual(dest.getvalue(),m.remap(self.frame*3,self.roles,0))
        with self.assertRaises(ValueError):
            m.convert_stream(io.BytesIO(b"x"),io.BytesIO(),self.roles,0)

    def test_pulse_sink_validation(self):
        state = [{"name":m.SINK,"driver":"module-null-sink.c",
                  "sample_specification":"s16le 8ch 48000Hz","channel_map":m.PULSE_MAP}]
        with patch.object(m.subprocess,"check_output",return_value=json.dumps(state)):
            self.assertIn("--no-remix",m.pulse_command())
        state[0]["driver"] = "module-alsa-card.c"
        with patch.object(m.subprocess,"check_output",return_value=json.dumps(state)):
            with self.assertRaises(RuntimeError):
                m.pulse_command()

    def test_no_source_is_not_pass(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port = s.getsockname()[1]
            r = subprocess.run([sys.executable,"-m","openwiim_lab.pcm_ingress",
                 "tcp","--host","127.0.0.1","--port",str(port),"--seconds","1"],
                 capture_output=True,timeout=5)
        report = json.loads(r.stdout)
        self.assertEqual(r.returncode,1)
        self.assertFalse(report["pass"])
        self.assertEqual(report["rendered_frames"],0)
        self.assertFalse(report["digital_input_observed"])

    def test_loopback_tcp_integration(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1",0))
            port = s.getsockname()[1]
        fixture = subprocess.Popen([sys.executable,"-m","openwiim_lab.pcm_ingress",
              "fixture","--port",str(port),"--seconds","4"],stderr=subprocess.PIPE)
        try:
            self.assertIn(b"listening",fixture.stderr.readline())
            r = subprocess.run([sys.executable,"-m","openwiim_lab.pcm_ingress",
                 "tcp","--host","127.0.0.1","--port",str(port),"--seconds","2",
                 "--prebuffer-ms","100"],capture_output=True,timeout=10)
            report = json.loads(r.stdout)
            self.assertEqual(report["connections"],1)
            self.assertGreater(report["rendered_frames"],48000)
            self.assertEqual(report["destination"],"discard")
            self.assertEqual(report["underruns"],0)
            self.assertEqual(report["overruns"],0)
            self.assertEqual(report["post_start_silent_frames"],0)
            self.assertEqual(report["output_frames"],96000)
            self.assertEqual(report["missed_blocks"],0)
            self.assertTrue(report["continuity_pass"])
        finally:
            fixture.terminate()
            fixture.wait(timeout=3)
            fixture.stderr.close()


if __name__ == "__main__":
    unittest.main()
