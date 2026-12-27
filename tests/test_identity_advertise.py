import unittest
import json
import threading
import urllib.request
import urllib.error
from http.server import HTTPServer
from xml.etree import ElementTree as ET
from openwiim_lab.identity_advertise import udn, description, advertisement, handler_factory, app_status, NS

LAB_ID="A05300000000000000000001"

class IdentityAdvertisementTest(unittest.TestCase):
    def test_own_id_and_description(self):
        expected="uuid:A0530000-0000-0000-0000-0001A0530000"
        self.assertEqual(udn(LAB_ID),expected)
        node=ET.fromstring(description("OpenSurround & Lab",LAB_ID))
        self.assertEqual(node.findtext(f".//{{{NS}}}friendlyName"),"OpenSurround & Lab")
        self.assertEqual(node.findtext(f".//{{{NS}}}uuid"),LAB_ID)
        self.assertEqual(node.findtext(f".//{{{NS}}}UDN"),expected)

    def test_advertisement(self):
        cmd=advertisement("OpenSurround-Lab",LAB_ID,"02:00:00:00:00:01",
                          "00000000-0000-4000-8000-000000000001",59152)
        self.assertEqual(cmd[:4],["avahi-publish-service","OpenSurround-Lab","_linkplay._tcp","59152"])
        self.assertIn("uuid="+udn(LAB_ID),cmd)
        self.assertFalse(any(x.startswith("security=") for x in cmd))

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            udn("bad")
        with self.assertRaises(ValueError):
            description("bad\nname",LAB_ID)
        with self.assertRaises(ValueError):
            advertisement("Lab",LAB_ID,"bad","00000000-0000-4000-8000-000000000001",59152)


    def test_metadata_only_http(self):
        body=description("OpenSurround-Lab",LAB_ID)
        with HTTPServer(("127.0.0.1",0),handler_factory(body,{"127.0.0.1"},"127.0.0.2")) as srv:
            worker=threading.Thread(target=srv.serve_forever,daemon=True)
            worker.start()
            url=f"http://127.0.0.1:{srv.server_port}"
            try:
                with urllib.request.urlopen(url+"/description.xml",timeout=2) as response:
                    self.assertEqual(response.read(),body)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(url+"/httpapi.asp?command=anything",timeout=2)
                self.assertEqual(err.exception.code,404)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(urllib.request.Request(url+"/description.xml",data=b"x"),timeout=2)
                self.assertEqual(err.exception.code,501)
            finally:
                srv.shutdown()
                worker.join(timeout=3)

    def test_app_probe_status_and_rejection(self):
        status = app_status("OpenSurround-Lab", LAB_ID, "02:00:00:00:00:01", "127.0.0.1")
        self.assertNotIn("security", status["/httpapi.asp?command=getStatusEx"])
        self.assertNotIn("wmrm_version", status["/httpapi.asp?command=getStatusEx"])
        with HTTPServer(("127.0.0.1",0), handler_factory(b"<xml/>", {"127.0.0.1"}, "127.0.0.1", status)) as srv:
            worker = threading.Thread(target=srv.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{srv.server_port}"
            try:
                for path, want in status.items():
                    with urllib.request.urlopen(base+path, timeout=2) as response:
                        self.assertEqual(json.load(response), want)
                for path in ("/httpapi.asp?command=setPlayerCmd:play", "/httpapi.asp?command=getStatusEx&extra=1"):
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        urllib.request.urlopen(base+path, timeout=2)
                    self.assertEqual(err.exception.code, 404)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(urllib.request.Request(base+"/httpapi.asp?command=getStatusEx", data=b"x"), timeout=2)
                self.assertEqual(err.exception.code, 501)
            finally:
                srv.shutdown()
                worker.join(timeout=3)
