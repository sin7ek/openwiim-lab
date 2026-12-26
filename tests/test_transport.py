import struct
import json
import unittest
from openwiim_lab import transport, firmware


def frame(dst, seq, tick, body, src_port=40000):
    data = bytearray(56)
    data[:4] = transport.MAGIC
    struct.pack_into("<HH", data, 4, 456, 5)
    struct.pack_into("<IQ", data, 12, seq, tick)
    udp = struct.pack("!HHHH", src_port, 26002, 464, 0) + data + body
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, len(udp)+20, 0, 0, 64, 17, 0,
                     bytes([192,168,1,1]), bytes([192,168,1,dst]))
    return b"\0"*12+b"\x08\x00"+ip+udp


def pcap(frames, ticks=None):
    return struct.pack("<IHHIIII", 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1)+b"".join(
        struct.pack("<IIII", 1+(t//1_000_000), t%1_000_000, len(f), len(f))+f for t,f in zip(ticks if ticks is not None else (i*1000 for i in range(len(frames))),frames))


def net_frame(src, dst, sport, dport, data, proto=17):
    if proto==17:
        segment=struct.pack("!HHHH",sport,dport,len(data)+8,0)+data
    else:
        segment=struct.pack("!HHIIBBHHH",sport,dport,0,0,0x50,0x18,0,0,0)+data
    ip=struct.pack("!BBHHHBBH4s4s",0x45,0,len(segment)+20,0,0,64,proto,0,
                   bytes([192,168,1,src]),bytes([192,168,1,dst]))
    return b"\0"*12+b"\x08\x00"+ip+segment


class TransportTest(unittest.TestCase):
    def test_compare(self):
        r = transport.analyze(pcap([frame(2, 10, 4800, b"A"*400),
                                    frame(3, 10, 4800, b"A"*400, 40001),
                                    frame(2, 11, 5280, b"B"*400),
                                    frame(3, 11, 5280, b"C"*400, 40001)]))
        c = r["report"]["comparisons"][0]
        self.assertEqual(c["matched_sequence_and_tick"], 2)
        self.assertEqual(c["identical_candidate_bodies"], 1)
        self.assertEqual(c["identical_body_fraction"], .5)
        self.assertNotIn("192.168", str(r["report"]))
        self.assertEqual(r["report"]["streams"][0]["sample_tick_step"]["median"],480)

    def test_sessions_not_receiver_comparisons(self):
        same_receiver=pcap([frame(2,0,0,b"A"*400),frame(2,0,0,b"A"*400,40001)])
        self.assertEqual(transport.analyze(same_receiver)["report"]["comparisons"],[])
        separate_times=pcap([frame(2,0,0,b"A"*400),frame(3,0,0,b"A"*400,40001)],[0,2_000_000])
        self.assertEqual(transport.analyze(separate_times)["report"]["comparisons"],[])

    def test_session_redaction_and_clock(self):
        info=json.dumps({"WMRM":"SearchGroup","version":"4.3","uuid":"private-id",
                         "slavelist":["private-id"],"channels":[10,3,13]}).encode()
        frames=[net_frame(1,2,18004,18004,info),
                net_frame(2,1,35533,24012,struct.pack("<IIQQQ",0,0,100,0,0),6),
                net_frame(1,2,24012,35533,struct.pack("<IIQQQ",0,1,100,500,0),6)]
        r=transport.analyze(pcap(frames))["report"]["session"]
        self.assertEqual(r["wmrm_announcements"][0]["channel_roles"],[10,3,13])
        self.assertEqual(r["candidate_clock_exchanges"][0]["matched_sequence_echo"],1)
        self.assertEqual(r["candidate_clock_exchanges"][0]["capture_response_minus_request_ms"]["median"],1)
        self.assertNotIn("192.168",str(r));self.assertNotIn("private-id",str(r))

    def test_invalid(self):
        for bad in (b"", pcap([frame(2, 1, 0, b"A"*400)])[:-3]):
            with self.assertRaises(ValueError):
                transport.analyze(bad)

    def test_firmware_redaction(self):
        r = firmware.summarize({"model":"Ultra","firmware":"5.2"},
               {"outcome":"json","data":{"fwVersion":"5.2","macAddr":"secret","deviceUid":"secret",
                 "projectId":"secret","imgList":[{"imgName":"hdmi","imgVersion":"1100","url":"secret"}]}},
               {"outcome":"text","data":"20"})
        self.assertEqual(r["images"], [{"name":"hdmi","version":"1100"}])
        self.assertEqual(r["status_code"], "20")
        self.assertNotIn("secret", str(r))
