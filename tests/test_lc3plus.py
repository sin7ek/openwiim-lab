import unittest
from openwiim_lab.lc3plus import Codec, self_test, benchmark


class CodecTest(unittest.TestCase):
    def test_roundtrip(self):
        try:
            codec = Codec()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        self.assertTrue(self_test(codec)['pass'])
        with self.assertRaises(ValueError):
            codec.context('decoder').decode(b'bad')


    def test_low_latency_benchmark(self):
        try:codec=Codec()
        except RuntimeError as exc:self.skipTest(str(exc))
        report=benchmark(codec,1)
        self.assertEqual([x["frame_ms"] for x in report["results"]],[2.5,5,10])
        self.assertEqual([x["bytes_per_mono_frame"] for x in report["results"]],[50,100,200])
        for row in report["results"]:
            if row["status"]=="measured":
                self.assertTrue(row["pass"])
                self.assertEqual(row["decode_errors"],0)
                self.assertEqual(row["decoded_peak_s16"][-1],0)
        self.assertTrue(report["results"][-1]["pass"])
        with self.assertRaises(ValueError):benchmark(codec,0)
