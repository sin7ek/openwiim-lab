import unittest
from openwiim_lab.lc3plus import Codec, self_test


class CodecTest(unittest.TestCase):
    def test_roundtrip(self):
        try:
            codec = Codec()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        self.assertTrue(self_test(codec)['pass'])
        with self.assertRaises(ValueError):
            codec.context('decoder').decode(b'bad')
