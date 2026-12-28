import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from openwiim_lab import network
from openwiim_lab.app import create_app
from openwiim_lab.catalog import COMMANDS
from openwiim_lab.store import state_diff

DEVICE = {"ip": "192.168.1.50", "scheme": "https", "name": "WiiM test", "model": "Ultra",
          "firmware": "5.0.1", "uuid": "test", "location": "http://192.168.1.50:49152/description.xml"}


async def response(ip, scheme, name):
    return {"ip": ip, "scheme": scheme, "command": name, "outcome": "json",
            "http_status": 200, "data": {"mode": "stereo"}, "elapsed_ms": 1}


class NetworkTests(unittest.TestCase):
    def test_ip_scope(self):
        for addr in ["127.0.0.1", "8.8.8.8", "169.254.169.254", "localhost", "192.168.1.1:80"]:
            with self.assertRaises(ValueError):
                network.local_ip(addr)
        self.assertEqual(network.local_ip("192.168.1.50"), "192.168.1.50")

    def test_response_types(self):
        for raw, expected in [('{"vol":20}', "json"), ("Failed", "rejected"), ("OK", "acknowledged"),
                              ("<html>bad</html>", "inconclusive"), ('{"error":"unsupported"}', "rejected")]:
            self.assertEqual(network.classify(200, raw)[0], expected)
        self.assertEqual(network.classify(302, "redirect")[0], "http_error")
        self.assertEqual(network.classify(200, '{"status":"Failed"}')[0], "rejected")
        self.assertEqual(network.classify(200, '{"status":"play"}')[0], "json")

    def test_upnp(self):
        desc = """<root xmlns="urn:schemas-upnp-org:device-1-0"><device><serviceList><service>
           <serviceType>urn:test</serviceType><serviceId>id</serviceId><SCPDURL>/schema.xml</SCPDURL>
           <controlURL>http://8.8.8.8/control</controlURL></service></serviceList></device></root>"""
        result = network.parse_services(desc, DEVICE["location"], DEVICE["ip"])[0]
        self.assertEqual(result["SCPDURL"], "http://192.168.1.50:49152/schema.xml")
        self.assertEqual(result["controlURL"], "")
        schema = """<scpd xmlns="urn:schemas-upnp-org:service-1-0"><actionList><action>
         <name>GetVolume</name><argumentList><argument><name>Channel</name><direction>in</direction>
         <relatedStateVariable>A_ARG_TYPE_Channel</relatedStateVariable></argument></argumentList>
         </action></actionList></scpd>"""
        self.assertEqual(network.parse_scpd(schema)["actions"][0]["arguments"][0]["name"], "Channel")
        with self.assertRaises(ValueError):
            network.parse_xml("<!DOCTYPE foo><foo/>")

    def test_ssdp_headers(self):
        self.assertEqual(network.ssdp_headers(b"HTTP/1.1 200 OK\r\nLOCATION: http://192.168.1.50/d.xml\r\n")["location"],
                         "http://192.168.1.50/d.xml")
        self.assertEqual(network.ssdp_headers(b"garbage"), {})


class DiffTests(unittest.TestCase):
    def test_nested_changes_and_volatile_fields(self):
        changes = state_diff({"a":{"vol":2,"curpos":1,"old":False}}, {"a":{"vol":3,"curpos":9,"new":1}})
        self.assertEqual({c["path"] for c in changes}, {"/a/vol","/a/old","/a/new"})
        self.assertEqual(len(state_diff({"curpos":1},{"curpos":2},False)),1)
        self.assertEqual(state_diff({"date":"a","time":"1","update_check_count":"1"}, {"date":"b","time":"2","update_check_count":"2"}), [])

    def test_type_and_pointer(self):
        self.assertEqual(state_diff({"x/y":True},{"x/y":1})[0]["path"],"/x~1y")
        self.assertEqual(state_diff([1],[1,2])[0]["kind"],"added")


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"OPENWIIM_EXPERIMENTAL":"0", "OPENWIIM_PASSWORD":""})
        self.env.start()
        self.client = TestClient(create_app(self.tmp.name+"/test.sqlite3"), base_url="http://localhost")

    def tearDown(self):
        self.client.close()
        self.env.stop()
        self.tmp.cleanup()

    def test_index_and_guard(self):
        self.assertIn("OpenWiiM Lab",self.client.get("/").text)
        self.assertEqual(self.client.get("/static/app.js").status_code,200)
        self.assertEqual(self.client.get("/api/devices",headers={"Host":"invalid.example"}).status_code,400)
        self.assertEqual(self.client.get("/api/devices",headers={"Origin":"http://invalid.example"}).status_code,403)
        self.assertEqual(self.client.post("/api/devices",json={"ip":"8.8.8.8"}).status_code,400)
        self.assertEqual(self.client.post("/api/console",json={"ip":DEVICE["ip"],"command":"reboot","confirm":True}).status_code,403)

    def test_research_endpoints(self):
        from test_transport import pcap, frame
        self.assertEqual(self.client.post("/api/transport/analyze",content=b"bad",headers={"Content-Type":"application/octet-stream"}).status_code,400)
        capture=pcap([frame(2,1,480,b"A"*400)])
        result=self.client.post("/api/transport/analyze",content=capture,headers={"Content-Type":"application/octet-stream"})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json()["report"]["packet_count"],1)
        self.assertEqual(self.client.post("/api/firmware",json={"ip":DEVICE["ip"]}).status_code,404)
        with patch.object(network,"identify",AsyncMock(return_value=DEVICE.copy())), patch.object(network,"command",side_effect=response) as cmd:
            self.client.post("/api/devices",json={"ip":DEVICE["ip"]})
            result=self.client.post("/api/firmware",json={"ip":DEVICE["ip"]})
            self.assertEqual(result.status_code,200)
            self.assertEqual([x.args[2] for x in cmd.call_args_list],["getMvRemoteUpdateDeviceOtaInfo","getMvRemoteUpdateStatus","getStatusEx"])
            self.assertEqual(result.json()["writes_sent"],0)

    def test_discovery_scan_snapshots_and_export(self):
        with patch.object(network,"discover",AsyncMock(return_value=[DEVICE.copy()])), \
             patch.object(network,"identify",AsyncMock(return_value=DEVICE.copy())), \
             patch.object(network,"command",side_effect=response), \
             patch.object(network,"inspect_upnp",AsyncMock(return_value=[{"type":"test","actions":[]}])):
            self.assertEqual(self.client.post("/api/discover").status_code,200)
            self.assertEqual(self.client.post("/api/devices",json={"ip":DEVICE["ip"]}).status_code,200)
            self.assertEqual(len(self.client.get("/api/devices").json()),1)
            body={"ip":DEVICE["ip"]}
            scan=self.client.post("/api/scan",json=body).json()
            self.assertEqual({r["command"] for r in scan},COMMANDS)
            self.assertEqual(self.client.post("/api/upnp",json=body).json()[0]["type"],"test")
            self.assertEqual(self.client.post("/api/console",json={**body,"command":"getStatusEx"}).status_code,200)
            a=self.client.post("/api/snapshots",json={"label":"before","ips":[DEVICE["ip"]]}).json()
            b=self.client.post("/api/snapshots",json={"label":"after","ips":[DEVICE["ip"]]}).json()
            self.assertEqual(self.client.post("/api/compare",json={"before":a["id"],"after":b["id"]}).json(),[])
            self.assertEqual(self.client.get(f"/api/snapshots/{a['id']}").json(), a)
            self.assertEqual(self.client.get("/api/snapshots/99999").status_code, 404)
            export=self.client.get("/api/export").json()
            self.assertEqual(len(export["snapshots"]),2)
            self.assertEqual(len(export["observations"]),len(COMMANDS))

    def test_password(self):
        with patch.dict(os.environ,{"OPENWIIM_PASSWORD":"test"}):
            c=TestClient(create_app(self.tmp.name+"/auth.sqlite3"),base_url="http://localhost")
            self.assertEqual(c.get("/").status_code,401)
            self.assertEqual(c.get("/",auth=("lab","test")).status_code,200)
            c.close()

    def test_experimental_guard(self):
        with patch.dict(os.environ,{"OPENWIIM_EXPERIMENTAL":"1"}):
            c=TestClient(create_app(self.tmp.name+"/experiment.sqlite3"),base_url="http://localhost")
            self.assertEqual(c.post("/api/console",json={"ip":DEVICE["ip"],"command":"getUnknown"}).status_code,403)
            with patch.object(network,"identify",AsyncMock(return_value=DEVICE.copy())), patch.object(network,"command",side_effect=response):
                c.post("/api/devices",json={"ip":DEVICE["ip"]})
                self.assertEqual(c.post("/api/console",json={"ip":DEVICE["ip"],"command":"getUnknown","confirm":True}).status_code,200)
            c.close()
