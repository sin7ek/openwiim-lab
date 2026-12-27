import unittest
from xml.etree import ElementTree as ET

from openwiim_lab.identity_advertise import description, udn, NS, RENDER_NS
from openwiim_lab.ssdp_identity import (
    addresses, parse_search, targets, response, reply_targets, MEDIA_RENDERER,
)

LAB_ID = "A05300000000000000000001"
IDENTIFIER = udn(LAB_ID)
LOCAL = "192.168.1.140"
PEER = "192.168.1.200"


def request(st="ssdp:all"):
    return (f'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n'
            f'MAN: "ssdp:discover"\r\nMX: 2\r\nST: {st}\r\n\r\n').encode()


class SSDPTest(unittest.TestCase):
    def test_all_and_specific(self):
        self.assertEqual(len(targets(parse_search(request()), IDENTIFIER)), 4)
        for target in ("upnp:rootdevice", IDENTIFIER, RENDER_NS, MEDIA_RENDERER):
            self.assertEqual(targets(parse_search(request(target)), IDENTIFIER), (target,))
        self.assertEqual(targets(parse_search(request("urn:unknown")), IDENTIFIER), ())

    def test_malformed(self):
        for data in (b"", request()[:-2], request().replace(b"MX: 2", b"MX: 99"),
                     request().replace(b"MX: 2", b"MX: 2\r\nMX: 3"),
                     request().replace(b"M-SEARCH", b"NOTIFY"),
                     request().replace(b"ssdp:discover", b"other"),
                     request().replace(b"239.255.255.250", b"1.2.3.4"),
                     request() + b"x" * 2048):
            self.assertIsNone(parse_search(data))

    def test_peer(self):
        self.assertEqual(reply_targets(request(), ("192.168.1.85", 12345), PEER, IDENTIFIER), ())
        self.assertEqual(reply_targets(request(), (PEER, 0), PEER, IDENTIFIER), ())
        self.assertEqual(len(reply_targets(request(), (PEER, 12345), PEER, IDENTIFIER)), 4)

    def test_response_matches_http_description(self):
        node = ET.fromstring(description("OpenSurround-Lab", LAB_ID, True))
        self.assertEqual(node.findtext(f".//{{{NS}}}UDN"), IDENTIFIER)
        self.assertEqual(node.findtext(f".//{{{NS}}}deviceType"), MEDIA_RENDERER)
        self.assertEqual(node.findtext(f".//{{{NS}}}serviceType"), RENDER_NS)
        for target in targets("ssdp:all", IDENTIFIER):
            text = response(target, IDENTIFIER, LOCAL, 59152).decode()
            self.assertTrue(text.startswith("HTTP/1.1 200 OK\r\n"))
            self.assertTrue(text.endswith("\r\n\r\n"))
            self.assertIn(f"LOCATION: http://{LOCAL}:59152/description.xml\r\n", text)
            self.assertIn(f"ST: {target}\r\n", text)
            expected = IDENTIFIER if target == IDENTIFIER else IDENTIFIER + "::" + target
            self.assertIn(f"USN: {expected}\r\n", text)

    def test_addresses(self):
        self.assertEqual(addresses(LOCAL, PEER), (LOCAL, PEER))
        for local, peer in [(LOCAL, LOCAL), (LOCAL, "8.8.8.8"),
                            ("127.0.0.1", PEER), (LOCAL, "239.255.255.250")]:
            with self.assertRaises(ValueError):
                addresses(local, peer)


if __name__ == "__main__":
    unittest.main()
