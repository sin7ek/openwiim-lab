import os
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch, AsyncMock
from pathlib import Path
import json

from fastapi.testclient import TestClient

from openwiim_lab import network
from openwiim_lab.app import create_app
from openwiim_lab.groups import SAVED_COMMAND, STATUS_COMMAND, role
from openwiim_lab.research import PROBES, app_model_hint, preview_height_pair, summarize, plan_height_create, verify_height_create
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

    def test_create_plan_and_verification(self):
        preview=preview_height_pair(LEADER,report(SAVED),"theater",SPARE,DEVICES)
        args=(LEADER,report(SAVED),"theater",SPARE,DEVICES)
        payload,proposal=plan_height_create(*args,preview["revision"],"Height test")
        self.assertEqual(payload["grouplist"][:-1],SAVED["grouplist"])
        self.assertEqual(payload["current_group_id"],SAVED["current_group_id"])
        self.assertEqual(proposal["slavelist"][-1]["channel"],13)
        self.assertNotIn("ipv4",proposal["slavelist"][-1])
        self.assertTrue(verify_height_create(SAVED,payload,proposal))
        changed=deepcopy(payload)
        changed["grouplist"][0]["group_name"]="lost"
        self.assertFalse(verify_height_create(SAVED,changed,proposal))
        changed=deepcopy(payload)
        changed["current_group_id"]=proposal["group_id"]
        self.assertFalse(verify_height_create(SAVED,changed,proposal))
        with self.assertRaises(ValueError):
            plan_height_create(*args,"0"*64,"Height test")
        with self.assertRaises(ValueError):
            plan_height_create(*args,preview["revision"],"theater")

    def exercise_create(self, enabled=True, confirm=True, stale=False, corrupt=False, backup_fail=False):
        actual=deepcopy(SAVED)
        devices={d["ip"]:d for d in DEVICES}
        writes=[]
        async def identify(ip):
            return devices[ip].copy()
        async def command(ip, scheme, name):
            self.assertEqual(ip,LEADER["ip"])
            if name==STATUS_COMMAND:return report({"group":"0"})
            self.assertEqual(name,SAVED_COMMAND)
            return report(deepcopy(actual))
        async def save(ip, scheme, payload):
            self.assertEqual(ip,LEADER["ip"])
            files=list((Path(tmp)/"profile-backups").glob("*.json"))
            self.assertEqual(len(files),1)
            self.assertEqual(json.loads(files[0].read_text())["original_saved_response"],SAVED)
            writes.append(payload)
            actual.clear()
            actual.update(deepcopy(payload))
            if corrupt:actual["grouplist"].pop(0)
            return report("OK","acknowledged")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{
            "OPENWIIM_GROUP_CONTROL":"1","OPENWIIM_HEIGHT_CONTROL":"1",
            "OPENWIIM_PROFILE_WRITE":"1" if enabled else "0","OPENWIIM_PASSWORD":""}), \
            patch.object(network,"identify",side_effect=identify),patch.object(network,"command",side_effect=command), \
            patch.object(network,"save_profile_list",side_effect=save),patch("openwiim_lab.app.asyncio.sleep",new=AsyncMock()):
            with TestClient(create_app(tmp+"/test.sqlite3"),base_url="http://localhost") as client:
                for d in DEVICES:
                    self.assertEqual(client.post("/api/devices",json={"ip":d["ip"]}).status_code,200)
                req={"ip":LEADER["ip"],"height_ip":SPARE["ip"],"group_id":"theater"}
                preview=client.post("/api/research/height-preview",json=req).json()
                if stale:actual["current_group_id"]="other"
                if backup_fail:Path(tmp,"profile-backups").touch()
                r=client.post("/api/research/height-create",json={**req,"name":"Height test","revision":preview["revision"],"confirm":confirm})
                return r,writes

    def test_create_endpoint(self):
        r,writes=self.exercise_create()
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.json()["verified"])
        self.assertFalse(r.json()["activation_sent"])
        self.assertEqual(len(writes),1)
        r,writes=self.exercise_create(corrupt=True)
        self.assertFalse(r.json()["verified"])
        self.assertEqual(len(writes),1)

    def test_create_refuses_without_write(self):
        for kwargs,code in [({"enabled":False},403),({"confirm":False},403),({"stale":True},409),({"backup_fail":True},500)]:
            r,writes=self.exercise_create(**kwargs)
            self.assertEqual(r.status_code,code)
            self.assertEqual(writes,[])

class DeleteTests(unittest.TestCase):
    def exercise(self, *, active=False, confirm=True, stale=False, enabled=True, corrupt=False, bad_name=False, backup_fail=False):
        actual=deepcopy(SAVED)
        candidate={"group_id":"height", "group_name":"OpenWiiM 5.1.2 - Spare", "group_type":3,
                   "slavelist":[{"uuid":"spare","channel":13}]}
        if bad_name:candidate["group_name"]="Official theater"
        actual["grouplist"].append(candidate)
        if active:actual["current_group_id"]="height"
        writes=[]
        async def command(ip, scheme, name):
            if name==STATUS_COMMAND:return report({"group":"0"})
            if name=="multiroom:getSlaveList":return report({"group_type":-1,"slaves":0,"slave_list":[]})
            self.assertEqual(name,SAVED_COMMAND)
            return report(deepcopy(actual))
        async def save(ip, scheme, payload):
            self.assertEqual(len(list((Path(tmp)/"profile-backups").glob("height-delete-*.json"))),1)
            writes.append(deepcopy(payload))
            actual.clear();actual.update(deepcopy(payload))
            if corrupt:actual["grouplist"].pop()
            return report("OK","acknowledged")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{
            "OPENWIIM_GROUP_CONTROL":"1","OPENWIIM_HEIGHT_CONTROL":"1",
            "OPENWIIM_PROFILE_WRITE":"1" if enabled else "0","OPENWIIM_PASSWORD":""}), \
            patch.object(network,"identify",AsyncMock(return_value=LEADER.copy())), \
            patch.object(network,"command",side_effect=command), \
            patch.object(network,"save_profile_list",side_effect=save),patch("openwiim_lab.app.asyncio.sleep",new=AsyncMock()):
            with TestClient(create_app(tmp+"/test.sqlite3"),base_url="http://localhost") as client:
                self.assertEqual(client.post("/api/devices",json={"ip":LEADER["ip"]}).status_code,200)
                req={"ip":LEADER["ip"],"group_id":"height"}
                preview=client.post("/api/research/height-delete-preview",json=req)
                if preview.status_code!=200:return preview,writes
                self.assertEqual(preview.json()["writes_sent"],0)
                if stale:actual["grouplist"][0]["group_name"]="Edited"
                if backup_fail:Path(tmp,"profile-backups").touch()
                r=client.post("/api/research/height-delete",json={**req,"revision":preview.json()["revision"],"confirm":confirm})
                return r,writes

    def test_delete_verified_and_preserves_every_other_profile(self):
        r,writes=self.exercise()
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.json()["verified"])
        self.assertTrue(r.json()["topology_unchanged"])
        self.assertFalse(r.json()["activation_sent"])
        self.assertEqual(writes,[SAVED])

    def test_delete_guards(self):
        for kwargs,code in [({"active":True},409),({"bad_name":True},409),({"stale":True},409),
                            ({"enabled":False},403),({"confirm":False},403),({"backup_fail":True},500)]:
            with self.subTest(kwargs=kwargs):
                r,writes=self.exercise(**kwargs)
                self.assertEqual(r.status_code,code)
                self.assertEqual(writes,[])

    def test_bad_readback_no_retry(self):
        r,writes=self.exercise(corrupt=True)
        self.assertFalse(r.json()["verified"])
        self.assertEqual(len(writes),1)
