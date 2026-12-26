import os
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

from fastapi.testclient import TestClient

from openwiim_lab import network
from openwiim_lab.app import create_app
from openwiim_lab.groups import SAVED_COMMAND, STATUS_COMMAND, role
from openwiim_lab.research import PROBES, app_model_hint, preview_height_pair, summarize
from test_groups import LEADER, CENTER, SURROUND, report

SPARE = {"ip": "192.168.10.13", "name": "Spare", "uuid": "spare", "scheme": "https"}
DEVICES = [LEADER, {**CENTER, "scheme":"https"}, {**SURROUND, "scheme":"https"}, SPARE]
PROFILE = {"group_id":"theater", "group_name":"Theater", "group_type":3, "slavelist":[
    {"uuid":"center", "channel":3}, {"uuid":"surround", "channel":10}]}
SAVED = {"grouplist":[PROFILE, {"group_id":"other","group_type":0}], "current_group_id":"theater"}


class ResearchTests(unittest.TestCase):
    def test_gate_is_not_firmware_evidence(self):
        for project, gate in [("WiiM_Ultimate","external_height_ui"),("WiiM_Bar","bar_height_audio_ui"),
                              ("WiiM_Ultra","not_listed"),(None,"unknown")]:
            self.assertEqual(app_model_hint(project)[0],gate)
            result=summarize(LEADER,[{"command": STATUS_COMMAND, **report({"project":project})}])
            self.assertEqual(result["firmware_height_support"],"unknown")
            self.assertFalse(result["height_audio_verified"])

    def test_preview_preserves_backup_and_is_not_activation(self):
        saved=deepcopy(SAVED)
        result=preview_height_pair(LEADER,report(saved),"theater",SPARE,DEVICES)
        self.assertEqual(saved,SAVED)
        self.assertEqual(result["original_saved_response"],SAVED)
        self.assertEqual(result["proposed_profile"]["slavelist"][-1]["channel"],13)
        self.assertNotEqual(result["proposed_profile"]["group_id"],"theater")
        self.assertEqual(result["writes_sent"],0)

    def test_invalid_candidate_or_profile_refused(self):
        for candidate, group_id in [(CENTER,"theater"),(LEADER,"theater"),(SPARE,"other"),(SPARE,"missing")]:
            with self.assertRaises(ValueError):
                preview_height_pair(LEADER,report(SAVED),group_id,candidate,DEVICES)

    def test_retained_channel_label(self):
        self.assertIn("not a theater role",role("multiroom",-1,3))
        self.assertEqual(role("home_theater",3,3),"Center")

    def test_endpoints_fixed_read_only(self):
        devices={d["ip"]:d for d in DEVICES}
        calls=[]
        async def identify(ip):
            return devices[ip].copy()
        async def command(ip, scheme, name):
            self.assertEqual(ip,LEADER["ip"])
            self.assertIn(name,[c for c,_ in PROBES])
            calls.append(name)
            return report(SAVED if name==SAVED_COMMAND else {"project":"WiiM_Ultra"} if name==STATUS_COMMAND else {})
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"OPENWIIM_GROUP_CONTROL":"0","OPENWIIM_PASSWORD":""}), \
                patch.object(network,"identify",side_effect=identify),patch.object(network,"command",side_effect=command):
            with TestClient(create_app(tmp+"/test.sqlite3"),base_url="http://localhost") as client:
                for d in DEVICES:
                    self.assertEqual(client.post("/api/devices",json={"ip":d["ip"]}).status_code,200)
                r=client.post("/api/research/capabilities",json={"ip":LEADER["ip"]})
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.json()["model_gate"],"not_listed")
                self.assertEqual(calls,[c for c,_ in PROBES])
                calls.clear()
                req={"ip":LEADER["ip"],"height_ip":SPARE["ip"],"group_id":"theater"}
                r=client.post("/api/research/height-preview",json=req)
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.json()["writes_sent"],0)
                self.assertEqual(calls,[SAVED_COMMAND])
                r=client.post("/api/research/height-preview",json={**req,"height_ip":"192.168.10.99"})
                self.assertEqual(r.status_code,404)
                self.assertEqual(calls,[SAVED_COMMAND])
                devices[SPARE["ip"]]["uuid"]="new"
                r=client.post("/api/research/height-preview",json=req)
                self.assertEqual(r.status_code,409)
                self.assertEqual(calls,[SAVED_COMMAND])
