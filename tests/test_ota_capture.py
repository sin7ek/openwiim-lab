import struct
import unittest
from openwiim_lab.ota_capture import dns_names,tls_names,safe_host,analyze

def hello(host):
    name=bytes([0])+struct.pack("!H",len(host))+host
    ext=struct.pack("!HHH",0,len(name)+2,len(name))+name
    body=b"\x03\x03"+b"0"*32+b"\x00"+b"\x00\x02\x13\x01"+b"\x01\x00"+struct.pack("!H",len(ext))+ext
    msg=b"\x01"+len(body).to_bytes(3,"big")+body
    return b"\x16\x03\x01"+struct.pack("!H",len(msg))+msg

class TestOtaCapture(unittest.TestCase):
    def test_dns_query_and_reject_unrelated(self):
        def query(name):
            labels=b"".join(bytes([len(part)])+part for part in name.split(b"."))
            return struct.pack("!6H",1,0x100,1,0,0,0)+labels+b"\x00\x00\x01\x00\x01"
        self.assertEqual(dns_names(query(b"wiimhome-ota.linkplay.com")),["wiimhome-ota.linkplay.com"])
        self.assertEqual(dns_names(query(b"example.org")),[])
        self.assertEqual(dns_names(query(b"linkplay.com.example.org")),[])
        self.assertEqual(dns_names(b"bad"),[])

    def test_tls_complete_and_truncated(self):
        packet=hello(b"wiimhome-ota.linkplay.com")
        self.assertEqual(tls_names(packet),["wiimhome-ota.linkplay.com"])
        self.assertEqual(tls_names(packet[:-1]),[])
        self.assertEqual(tls_names(hello(b"example.org")),[])

    def test_opaque_ids(self):
        self.assertEqual(safe_host(b"sample-device.iot.eu-central-1.amazonaws.com"),"*.iot.eu-central-1.amazonaws.com")
        self.assertEqual(safe_host(b"0123456789abcdef.cloudfront.net"),"*.cloudfront.net")
        self.assertIsNone(safe_host(b"person.local"))

    def test_invalid_capture(self):
        with self.assertRaises(ValueError):analyze(b"not pcap")
