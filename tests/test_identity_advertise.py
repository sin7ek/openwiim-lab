import unittest
import json
import ipaddress
import socket
import contextlib
import io
import threading
import urllib.request
import urllib.error
from http.server import HTTPServer
from xml.etree import ElementTree as ET
from openwiim_lab.identity_advertise import udn, description, advertisement, handler_factory, app_status, BoundedHTTPServer, route_hint, read_only_route, command_hint, soap_hint, subnet_peers, control_scpd, CONTROL_ACTION, CONTROL_PATH, SCPD_PATH, SOAP_NS, RENDER_NS, NS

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
                for path in ("/httpapi.asp?command=setPlayerCmd:play", "/httpapi.asp?command=getStatusEx&command=setPlayerCmd:play"):
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        urllib.request.urlopen(base+path, timeout=2)
                    self.assertEqual(err.exception.code, 404)
                with self.assertRaises(urllib.error.HTTPError) as err:
                    urllib.request.urlopen(urllib.request.Request(base+"/httpapi.asp?command=getStatusEx", data=b"x"), timeout=2)
                self.assertEqual(err.exception.code, 501)
            finally:
                srv.shutdown()
                worker.join(timeout=3)

    def test_tls_and_idle_do_not_block_http(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with BoundedHTTPServer(("127.0.0.1",0), handler_factory(b"<xml/>", {"127.0.0.1"}, "127.0.0.1")) as srv:
                worker = threading.Thread(target=srv.serve_forever, daemon=True)
                worker.start()
                try:
                    with socket.create_connection(srv.server_address, timeout=1) as idle:
                        with socket.create_connection(srv.server_address, timeout=1) as tls:
                            tls.sendall(b"\x16\x03\x01")
                            self.assertEqual(tls.recv(1), b"")
                        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_port}/description.xml", timeout=1) as response:
                            self.assertEqual(response.read(), b"<xml/>")
                finally:
                    srv.shutdown()
                    worker.join(timeout=3)
        self.assertIn("event=tls-on-http-port", buf.getvalue())
        self.assertIn("status=200", buf.getvalue())

    def test_route_hint_redacts_query_and_numeric_segments(self):
        self.assertEqual(route_hint("/device.xml?token=secret"), "/device.xml")
        self.assertEqual(route_hint("http://192.168.1.1:80/upnp/device.xml?secret=x"), "/upnp/device.xml")
        self.assertEqual(route_hint("/abc123/description.xml"), "/[redacted]/description.xml")
        self.assertEqual(route_hint("/" + "a"*161), "[unparsed]")

    def test_description_and_status_query_normalization(self):
        status = app_status("OpenSurround-Lab", LAB_ID, "02:00:00:00:00:01", "127.0.0.1")
        self.assertEqual(read_only_route("/description.xml?timestamp=123", status), "/description.xml")
        self.assertEqual(read_only_route("/httpapi.asp?ts=1&command=getStatusEx", status), "/httpapi.asp?command=getStatusEx")
        self.assertIsNone(read_only_route("/httpapi.asp?command=getStatusEx&command=getPlayerStatus", status))
        self.assertIsNone(read_only_route("/httpapi.asp?command=setPlayerCmd:play", status))
        self.assertIsNone(read_only_route("http://elsewhere/description.xml", status))
        self.assertEqual(command_hint("/httpapi.asp?command=getStatus&token=secret"), " api=getStatus")
        self.assertEqual(command_hint("/httpapi.asp?command=setPlayerCmd:play:secret"), " api=[unknown-or-redacted]")

    def test_soap_diagnostic_no_execution(self):
        status = app_status("OpenSurround-Lab", LAB_ID, "02:00:00:00:00:01", "127.0.0.1")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with HTTPServer(("127.0.0.1",0), handler_factory(b"<xml/>", {"127.0.0.1"}, "127.0.0.2", status, {"127.0.0.1","127.0.0.2"})) as srv:
                worker = threading.Thread(target=srv.serve_forever, daemon=True)
                worker.start()
                try:
                    path = "/upnp/control/rendercontrol1"
                    req = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}"+path, data=b"privatebody", headers={"SOAPAction": '"urn:schemas-upnp-org:service:RenderingControl:1#GetVolume"'})
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        urllib.request.urlopen(req, timeout=2)
                    self.assertEqual(err.exception.code, 501)
                finally:
                    srv.shutdown()
                    worker.join(timeout=3)
        self.assertIn("authorized peer", buf.getvalue())
        self.assertIn("path=/upnp/control/rendercontrol1", buf.getvalue())
        self.assertIn("soap=RenderingControl#GetVolume", buf.getvalue())
        self.assertNotIn("privatebody", buf.getvalue())
        self.assertEqual(soap_hint("arbitrary secret"), "[unrecognized]")

    def test_subnet_opt_in_is_bounded_and_local(self):
        local = ipaddress.IPv4Address("192.168.1.140")
        peers = subnet_peers("192.168.1.0/24", local)
        self.assertIn(ipaddress.IPv4Address("192.168.1.85"), peers)
        self.assertIn(ipaddress.IPv4Address("192.168.1.200"), peers)
        self.assertNotIn(local, peers)
        self.assertEqual(len(peers),253)
        for value in ("0.0.0.0/0", "192.168.0.0/16", "192.168.2.0/24", "192.168.1.140/24"):
            with self.assertRaises(ValueError):
                subnet_peers(value, local)

    def test_control_device_info_read_only(self):
        status = app_status("OpenSurround-Lab", LAB_ID, "02:00:00:00:00:01", "127.0.0.1")
        desc = description("OpenSurround-Lab", LAB_ID, True)
        self.assertIn(CONTROL_PATH.encode(), desc)
        self.assertEqual(ET.fromstring(control_scpd()).findtext(".//{*}action/{*}name"), "GetControlDeviceInfo")
        request = (f'<s:Envelope xmlns:s="{SOAP_NS}"><s:Body><u:GetControlDeviceInfo xmlns:u="{RENDER_NS}"><InstanceID>0</InstanceID></u:GetControlDeviceInfo></s:Body></s:Envelope>').encode()
        with HTTPServer(("127.0.0.1",0), handler_factory(desc, {"127.0.0.1"}, "127.0.0.1", status)) as srv:
            worker = threading.Thread(target=srv.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{srv.server_port}"
            try:
                with urllib.request.urlopen(base+SCPD_PATH, timeout=2) as response:
                    self.assertEqual(response.read(), control_scpd())
                req = urllib.request.Request(base+CONTROL_PATH, data=request, headers={"SOAPAction": '"'+CONTROL_ACTION+'"'})
                with urllib.request.urlopen(req, timeout=2) as response:
                    xml = ET.fromstring(response.read())
                    self.assertEqual(json.loads(xml.findtext(".//Status"))["uuid"], LAB_ID)
                    self.assertEqual(json.loads(xml.findtext(".//SlaveList"))["slaves"], 0)
                    self.assertEqual(xml.findtext(".//CurrentMute"), "1")
                for bad in (request.replace(b">0<", b">1<"), b"<!DOCTYPE x>"+request, request.replace(b"GetControlDeviceInfo", b"SetVolume")):
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        urllib.request.urlopen(urllib.request.Request(base+CONTROL_PATH, data=bad, headers={"SOAPAction": CONTROL_ACTION}), timeout=2)
                    self.assertEqual(err.exception.code, 400)
            finally:
                srv.shutdown()
                worker.join(timeout=3)
