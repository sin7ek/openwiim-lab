import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

from openwiim_lab.protocol_analyzer import (
    analyze, apk_inventory, dex_inventory, entropy, native_inventory,
    phase_sweep, recurrence,
)
from test_handshake_matrix import example
from test_handshake_trace import record, MARKER


def dex_fixture(strings):
    header = bytearray(112)
    header[:8] = b"dex\n035\x00"
    pos = 112 + 4 * len(strings)
    ids = bytearray()
    bodies = bytearray()
    for s in strings:
        ids.extend(struct.pack("<I",pos + len(bodies)))
        bodies.extend(bytes([len(s)]) + s + b"\x00")
    struct.pack_into("<III",header,32,pos+len(bodies),112,0x12345678)
    struct.pack_into("<II",header,56,len(strings),112)
    return bytes(header+ids+bodies)


class ProtocolAnalyzerTest(unittest.TestCase):
    def test_alignment_and_duplicate_invariance(self):
        a = bytes(32)
        b = a[:8]+bytes([255])*8+a[16:]
        s = phase_sweep([a, b, b, a])
        self.assertEqual(s["distinct_same_length_pairs"],1)
        self.assertEqual(s["local_pair_changed_bit_histogram"],{64:1})
        self.assertEqual(s["width_phase_profiles"][0]["phases"][0]["affected_block_histogram"],{2:1})
        self.assertEqual(s["width_phase_profiles"][1]["phases"][0]["affected_block_histogram"],{1:1})
        self.assertEqual(s["width_phase_profiles"][1]["phases"][1]["affected_block_histogram"],{2:1})
        self.assertEqual(phase_sweep([bytes(32),bytes([255])*32])["local_pairs_span_at_most_16_bytes"],0)

    def test_recurrence_different_slots_offsets(self):
        a = b"A"*32 + b"\x01"*8 + b"B"*8
        b = b"C"*32 + b"D"*8 + b"\x01"*8
        r = recurrence([[a,a],[b],[],[],[]],8)
        self.assertEqual(r["distinct_blocks_recurrent_across_slots_at_different_offsets"],1)
        self.assertEqual(r["top_position_pairs"][0]["offsets"],[32,40])
        self.assertEqual(recurrence([[a],[a],[],[],[]],8)["distinct_position_pairs"],0)

    def test_recurrence_limit(self):
        r = recurrence([[bytes(4096)],[bytes(4096)],[],[],[]],4)
        self.assertEqual(r["blocks_skipped_by_position_or_work_limit"],1)
        self.assertEqual(r["distinct_position_pairs"],0)

    def test_capture_fixture_and_redaction(self):
        a = record(440)
        b = a[:112]+b"X"*8+a[120:]
        r = analyze([example(a),example(b)])
        self.assertEqual(r["eligible_sessions"],2)
        self.assertEqual(r["slots"][1]["distinct_records"],2)
        report = json.dumps(r)
        self.assertNotIn(MARKER.decode(),report)
        self.assertNotIn("192.168",report)
        self.assertNotIn("XXXXXXXX",report)

    def test_entropy(self):
        self.assertIsNone(entropy(b""))
        self.assertEqual(entropy(bytes(20)),0)
        self.assertEqual(entropy(bytes(range(256))),8)

    def test_dex_and_elf_inventory(self):
        d = dex_fixture([b"DES/ECB/PKCS5Padding",b"wmrm_version",
                         b"Blowfish",b"Ljcifs/Foo;",b"private-test-value"])
        r = dex_inventory(d)
        self.assertEqual(r["exact_indicator_strings"],{"des":1,"wmrm":1,"blowfish":1})
        self.assertEqual(r["namespace_descriptor_strings"],{"jcifs":1})
        self.assertNotIn("private-test-value",json.dumps(r))
        elf = native_inventory(b"\x7fELF\x00DES_encrypt\x00AES\x00")
        self.assertEqual(elf["symbol_like_occurrences"],{"des_symbols":1})
        self.assertEqual(elf["indicator_occurrences"],{"aes":1})
        with self.assertRaises(ValueError):
            dex_inventory(b"bad")
        with self.assertRaises(ValueError):
            native_inventory(b"bad")

    def test_nested_apk_no_extraction(self):
        inner = io.BytesIO()
        with zipfile.ZipFile(inner,"w") as z:
            z.writestr("classes.dex",dex_fixture([b"SearchGroup"]))
            z.writestr("lib/arm64-v8a/libtest.so",b"\x7fELF\x00Blowfish")
            z.writestr("../private.txt","should not be extracted")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"input.xapk"
            with zipfile.ZipFile(path,"w") as z:
                z.writestr("base.apk",inner.getvalue())
            r = apk_inventory(path)
            self.assertEqual(len(r["members"]),2)
            self.assertEqual(r["members"][0]["exact_indicator_strings"],{"group":1})
            self.assertEqual(list(Path(temp).iterdir()),[path])
