import json
import unittest

from openwiim_lab.handshake_trace import analyze, direction_report
from test_control_trace import frame, pcap, session

MARKER = b"MARKER!!"
LONG = MARKER + b"Q"*24


def record(size, fill=b"a", long=True):
    prefix = LONG if long else MARKER + b"Z"*24
    return prefix + fill*(size-len(prefix))


class HandshakeTraceTest(unittest.TestCase):
    def test_candidate_lengths_and_comparison(self):
        rx = record(440) + record(96, long=False) + record(168)
        tx = record(440) + record(240) + record(384) + record(168) + record(240,b"b") + record(168)
        frames = session(rx, tx)
        # TCP segmentation differs from record boundaries.
        frames[-1:] = [frame("master", 2001, 16, tx[:503]),
                       frame("master", 2504, 16, tx[503:])]
        result = analyze([pcap(frames)])
        self.assertEqual(result["eligible_sessions"], 1)
        self.assertEqual(result["distinct_initial_8byte_markers"], 1)
        self.assertEqual(result["distinct_initial_32byte_prefixes"], 1)
        item = result["captures"][0]["sessions"][0]
        self.assertEqual(item["receiver"]["marker_offsets"], [0,440,536])
        self.assertEqual(item["receiver"]["long_prefix_marker_count"], 2)
        self.assertEqual(item["master"]["candidate_record_sizes"], {440:1,240:2,384:1,168:1})
        self.assertEqual(item["master"]["unbounded_tail_bytes"], 168)
        pair = item["master"]["same_length_comparisons"][0]
        self.assertEqual(pair["records"], [2,5])
        self.assertEqual(pair["different_aligned_block_offsets"], list(range(32,240,8)))
        self.assertNotIn(MARKER.decode(), json.dumps(result))
        self.assertNotIn("192.168", json.dumps(result))

    def test_unanchored_or_mismatched_prefix(self):
        frames = session(record(440), record(440))
        self.assertEqual(analyze([pcap(frames[2:])])["captures"][0]["sessions"][0]["status"],
                         "missing_bidirectional_syn_anchored_prefix")
        self.assertEqual(analyze([pcap(session(record(440), b"X"*440))])["captures"][0]["sessions"][0]["status"],
                         "no_shared_initial_32byte_prefix")

    def test_independent_markers_and_lengths(self):
        rx = record(440)+record(168)
        tx1 = record(440)+record(240)
        tx2 = (b"OTHER!!!"+b"Z"*24+b"b"*400)+(b"OTHER!!!"+b"Z"*24+b"c"*224)
        result=analyze([pcap(session(rx,tx1)),pcap(session(rx,tx2))],
                       independent_markers=True)
        self.assertEqual(result["eligible_sessions"],2)
        self.assertEqual(result["distinct_initial_8byte_markers"],2)
        second=result["captures"][1]["sessions"][0]
        self.assertFalse(second["shared_initial_8byte_marker"])
        self.assertEqual(second["master"]["marker_offsets"],[0,432])
        pair=result["independent_marker_comparisons"][0]
        self.assertEqual(pair["receiver_equal_8byte_blocks"],55)
        self.assertEqual(pair["master"]["candidate_lengths"],[440,432])
        self.assertFalse(pair["master"]["same_initial_marker"])
        self.assertEqual(pair["master"]["common_prefix_bytes"],0)
        self.assertNotIn("OTHER!!!",json.dumps(result))

    def test_independent_unbounded_tail(self):
        result=analyze([pcap(session(record(440),record(440))),
                        pcap(session(record(440),record(440)))],independent_markers=True)
        self.assertNotIn("master",result["independent_marker_comparisons"][0])

    def test_unaligned_and_tail(self):
        self.assertEqual(direction_report(LONG+b"x"+MARKER,MARKER,LONG)["status"],
                         "marker_alignment_unverified")
        report = direction_report(record(440), MARKER, LONG)
        self.assertEqual(report["records"], [])
        self.assertEqual(report["unbounded_tail_bytes"],440)

    def test_marker_limit(self):
        self.assertEqual(direction_report(MARKER*513,MARKER,LONG)["status"],"marker_limit_exceeded")

    def test_gap_not_filled(self):
        tx = record(440)+record(240)
        frames = session(record(440),tx[:440])
        frames.append(frame("master",2442,16,tx[440:]))
        result=analyze([pcap(frames)])["captures"][0]["sessions"][0]["master"]
        self.assertEqual(result["prefix_bytes"],440)
        self.assertEqual(result["records"],[])
