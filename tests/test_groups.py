import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from openwiim_lab import network
from openwiim_lab.app import create_app
from openwiim_lab.groups import ACTIVE_COMMAND, SAVED_COMMAND, STATUS_COMMAND, normalize

# Synthetic identities. Only the numeric protocol fields are based on observations.
LEADER = {"ip":"192.168.10.10","uuid":"leader","name":"Ultra","model":"WiiM_Ultra",
          "firmware":"5.2.example","scheme":"https"}
CENTER = {"ip":"192.168.10.11","uuid":"center","name":"Center","channel":3,"group_channel":3,"volume":20}
SURROUND = {"ip":"192.168.10.12","uuid":"surround","name":"Surround","channel":0,"group_channel":10,"volume":20}


def report(data, outcome="json"):
    return {"outcome":outcome,"data":data}


class TopologyTests(unittest.TestCase):
    def topology(self, data, status=None, saved=None):
        return normalize(LEADER, report(status if status is not None else {"group":"0"}), report(data), saved)

    def test_home_theater(self):
        result = self.topology({"group_type":3,"slaves":2,"surround":1,"slave_list":[SURROUND,CENTER]})
        t = result["topology"]
        self.assertEqual(t["mode"],"home_theater")
        self.assertEqual([x["role"] for x in t["members"]],["Center","Surround pair"])
        self.assertEqual(t["warnings"],[])

    def test_multiroom_not_center(self):
        center = {**CENTER,"group_channel":-1,"channel":0}
        surround = {**SURROUND,"group_channel":-1}
        t = self.topology({"group_type":"0","slaves":"2","slave_list":[center,surround]})["topology"]
        self.assertEqual(t["mode"],"multiroom")
        self.assertEqual([m["role"] for m in t["members"]],["Stereo","Stereo"])

    def test_ungrouped_and_unknown(self):
        self.assertEqual(self.topology({"group_type":-1,"slaves":0})["topology"]["mode"],"ungrouped")
        for data in ({},{"group_type":2,"slaves":1},{"group_type":3,"slaves":0},{"group_type":True,"slaves":1}):
            self.assertEqual(self.topology(data)["topology"]["mode"],"unknown")
        t = normalize(LEADER,report({"group":0}),report("Failed","rejected"))["topology"]
        self.assertEqual(t["mode"],"unknown")
        self.assertTrue(t["warnings"])

    def test_follower(self):
        t=self.topology({"group_type":-1,"slaves":0},{"group":"1","master_ip":"192.168.10.1","master_uuid":"other"})["topology"]
        self.assertEqual(t["mode"],"follower")
        self.assertEqual(t["leader_ip"],"192.168.10.1")

    def test_unknown_roles_and_incomplete_list(self):
        t=self.topology({"group_type":3,"slaves":2,"slave_list":[{**CENTER,"group_channel":99}]})["topology"]
        self.assertEqual(t["members"][0]["role"],"Unknown theater role")
        self.assertTrue(t["warnings"])

    def test_signature_ignores_order_and_volume(self):
        a=self.topology({"group_type":3,"slaves":2,"slave_list":[CENTER,SURROUND]})
        b=self.topology({"group_type":3,"slaves":2,"slave_list":[{**SURROUND,"volume":30},CENTER]})
        self.assertEqual(a["signature"],b["signature"])
        c=self.topology({"group_type":3,"slaves":2,"slave_list":[{**SURROUND,"group_channel":99},CENTER]})
        self.assertNotEqual(a["signature"],c["signature"])

    def test_saved_profiles_not_active_and_signature(self):
        p={"group_id":"example","group_name":"Theater","group_type":3,"update_time":"1",
           "slavelist":[{"uuid":"center","channel":3},{"uuid":"surround","channel":10}]}
        s=report({"grouplist":[p],"current_group_id":""})
        data={"group_type":-1,"slaves":0}
        a=self.topology(data,saved=s)
        b=self.topology(data,saved=report({"grouplist":[{**p,"update_time":"2","slavelist":list(reversed(p["slavelist"]))}],"current_group_id":""}))
        self.assertEqual(a["topology"]["mode"],"ungrouped")
        self.assertEqual(a["signature"],b["signature"])
        self.assertNotEqual(a["signature"],self.topology(data,saved=report({"grouplist":[{**p,"group_type":0}]}))["signature"])


class GroupEndpointTests(unittest.TestCase):
    def test_endpoint_only_reads_registered_selected_device(self):
        async def command(ip, scheme, name):
            self.assertEqual(ip,LEADER["ip"])
            return report({STATUS_COMMAND:{"group":"0"},ACTIVE_COMMAND:{"group_type":3,"slaves":2,"slave_list":[CENTER,SURROUND]},
                           SAVED_COMMAND:{"grouplist":[]}}[name])

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"OPENWIIM_PASSWORD":"","OPENWIIM_EXPERIMENTAL":"0"}), \
             patch.object(network,"identify",AsyncMock(return_value=LEADER.copy())), \
             patch.object(network,"command",side_effect=command) as calls:
            with TestClient(create_app(tmp+"/test.sqlite3"),base_url="http://localhost") as client:
                self.assertEqual(client.post("/api/groups",json={"ip":LEADER["ip"]}).status_code,404)
                self.assertEqual(client.post("/api/devices",json={"ip":LEADER["ip"]}).status_code,200)
                r=client.post("/api/groups",json={"ip":LEADER["ip"]})
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.json()["topology"]["mode"],"home_theater")
                self.assertEqual([c.args[2] for c in calls.call_args_list],[STATUS_COMMAND,ACTIVE_COMMAND,SAVED_COMMAND])
                self.assertIn("captured",r.json())
                calls.reset_mock()
                r=client.post("/api/groups",json={"ip":LEADER["ip"],"include_saved":False})
                self.assertEqual(r.json()["saved"]["outcome"],"not_requested")
                self.assertEqual([c.args[2] for c in calls.call_args_list],[STATUS_COMMAND,ACTIVE_COMMAND])
