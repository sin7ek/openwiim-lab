import json
import struct
import unittest

from openwiim_lab.control_trace import Direction, analyze, capture


def frame(direction, seq, flags, data=b"", sport=43210):
    sender = b"\xc0\xa8\x32\x01"
    receiver = b"\xc0\xa8\x32\x02"
    if direction == "receiver":
        a, b, sp, dp = receiver, sender, sport, 25012
    else:
        a, b, sp, dp = sender, receiver, 25012, sport
    ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 40+len(data), 0, 0, 64, 6, 0, a, b)
    tcp = struct.pack("!HHIIBBHHH", sp, dp, seq, 0, 0x50, flags, 0, 0, 0)
    return bytes(12)+b"\x08\x00"+ip+tcp+data


def pcap(frames):
    header = struct.pack("<IHHIIII", 0xa1b2c3d4, 2, 4, 0, 0, 65535, 1)
    return header+b"".join(struct.pack("<IIII", 1, i, len(f), len(f))+f for i, f in enumerate(frames))


def session(rx, tx, base=1000):
    return [frame("receiver", base, 2), frame("master", base+1000, 18),
            frame("receiver", base+1, 16, rx), frame("master", base+1001, 16, tx)]


class ReassemblyTest(unittest.TestCase):
    def test_out_of_order_overlap_wrap(self):
        d = Direction()
        d.observe(0xfffffffe, 2, b"")
        d.observe(199, 16, b"B"*240)
        d.observe(0xffffffff, 16, b"A"*200)
        d.observe(99, 16, b"A"*100+b"B"*20)
        r, w = d.reconstruct()
        self.assertEqual(w, b"A"*200+b"B"*240)
        self.assertEqual(r["overlap_bytes"], 120)
        self.assertEqual(r["gap_bytes"], 0)

    def test_gap_and_conflict_reject_window(self):
        d = Direction(syn=100)
        d.observe(101, 16, b"A"*200)
        d.observe(400, 16, b"B"*300)
        r, w = d.reconstruct()
        self.assertIsNone(w)
        self.assertEqual(r["gap_bytes"], 99)
        d = Direction(syn=100)
        d.observe(101, 16, b"A"*440)
        d.observe(201, 16, b"B")
        r, w = d.reconstruct()
        self.assertIsNone(w)
        self.assertTrue(r["conflicting_overlap"])

    def test_syn_gap_and_mid_capture(self):
        d = Direction(syn=100)
        d.observe(102, 16, b"A"*440)
        r, w = d.reconstruct()
        self.assertIsNone(w)
        self.assertEqual(r["gap_bytes"], 1)
        d = Direction()
        d.observe(200, 16, b"B"*240)
        d.observe(0, 16, b"A"*200)
        r, w = d.reconstruct()
        self.assertFalse(r["syn_seen"])
        self.assertEqual(w, b"A"*200+b"B"*240)

    def test_comparison_and_redaction(self):
        a = pcap(session(b"R"*440, b"A"*440))
        b = pcap(session(b"R"*440, b"A"*112+b"B"*328))
        c = pcap([frame("master", 2000, 18), frame("master", 2001, 16, b"A"*440)])
        result = analyze([a, b, c])
        self.assertEqual(len(result["comparisons"]), 1)
        match = result["comparisons"][0]
        self.assertEqual(match["common_prefix_bytes"], 112)
        self.assertEqual(match["equal_aligned_8byte_blocks"], 14)
        self.assertTrue(match["both_directions_syn_anchored"])
        self.assertEqual(len(result["identical_master_windows"]), 1)
        self.assertFalse(result["identical_master_windows"][0]["both_receiver_windows_available"])
        self.assertNotIn("192.168", json.dumps(result))
        self.assertNotIn("RRRR", json.dumps(result))

    def test_near_receiver_windows(self):
        a = pcap(session(b"R"*440, b"A"*440))
        b = pcap(session(b"R"*304+b"S"*8+b"R"*128,
                         b"A"*304+b"B"*8+b"A"*128))
        result = analyze([a, b])
        self.assertEqual(result["comparisons"], [])
        match = result["near_receiver_windows"][0]
        self.assertEqual(match["different_receiver_block_offsets"], [304])
        self.assertEqual(match["equal_aligned_8byte_blocks"], 54)

    def test_reused_tuple_and_retransmitted_syn(self):
        frames = session(b"R"*440, b"A"*440)
        frames.insert(1, frames[0])
        frames.append(frame("master", 2441, 4))
        frames.extend(session(b"R"*440, b"B"*440, base=5000))
        reports, windows = capture(pcap(frames))
        self.assertEqual(len(reports), 2)
        self.assertTrue(reports[0]["reset_seen"])
        self.assertEqual(len(windows), 2)

    def test_too_many_captures(self):
        with self.assertRaises(ValueError):
            analyze([])
        with self.assertRaises(ValueError):
            analyze([pcap([])]*9)


if __name__ == "__main__":
    unittest.main()
