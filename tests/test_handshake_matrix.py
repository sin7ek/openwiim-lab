import json
import unittest

from openwiim_lab.handshake_matrix import analyze, compare
from test_control_trace import pcap, session
from test_handshake_trace import record, MARKER


def example(first=None, second_size=240, receiver=None):
    rx = (receiver or record(440)) + record(168)
    tx = (first or record(440)) + record(second_size) + record(384) + record(168) + record(168)
    return pcap(session(rx,tx))


class HandshakeMatrixTest(unittest.TestCase):
    def test_controlled_field_change(self):
        a = record(440)
        b = a[:112] + b"X"*8 + a[120:]
        result = analyze([example(a),example(b),example(a)])
        self.assertEqual(result["eligible_sessions"],3)
        classes=result["equivalence_classes"]
        self.assertEqual([len(x["classes"]) for x in classes],[1,2,1,1,1])
        pair=result["pairs"][0]["records"]
        self.assertEqual(pair[1]["different_block_offsets"],[112])
        self.assertTrue(all(x["identical"] for x in pair[2:]))
        self.assertNotIn(MARKER.decode(),json.dumps(result))
        self.assertNotIn("192.168",json.dumps(result))

    def test_bit_distances(self):
        a = bytes(16)
        b = b"\xff" * 8 + b"\x01" * 8
        self.assertEqual(compare(a,b)["changed_block_bit_distances"],[64,8])
        self.assertEqual(compare(a,b)["total_different_bits"],72)
        self.assertEqual(compare(a,a)["changed_block_bit_distances"],[])
        self.assertEqual(compare(a,a)["total_different_bits"],0)
        self.assertNotIn("total_different_bits",compare(a,b[:8]))

    def test_different_sizes_and_receiver(self):
        rx = record(440)
        other = rx[:304]+b"Z"*8+rx[312:]
        result = analyze([example(),example(second_size=256,receiver=other)])
        pair = result["pairs"][0]["records"]
        self.assertEqual(pair[0]["different_block_offsets"],[304])
        self.assertEqual(pair[2]["status"],"different_lengths")
        self.assertTrue(pair[3]["identical"])

    def test_missing_tail_excluded(self):
        rx=record(440)+record(168)
        tx=record(440)+record(240)+record(384)+record(168)
        result=analyze([pcap(session(rx,tx))])
        self.assertEqual(result["eligible_sessions"],0)
        self.assertEqual(len(result["skipped_sessions"]),1)

    def test_input_limit(self):
        with self.assertRaises(ValueError):
            analyze([example()]*17)
        with self.assertRaises(ValueError):
            analyze([])
