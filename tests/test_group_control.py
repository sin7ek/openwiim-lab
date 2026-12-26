import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from openwiim_lab import network
from openwiim_lab.app import create_app
from openwiim_lab.group_control import ACTIVATE_PREFIX, activation_command, profile_plan
from openwiim_lab.groups import ACTIVE_COMMAND, SAVED_COMMAND, STATUS_COMMAND
from test_groups import LEADER, CENTER, SURROUND, report

PROFILE = {"group_id": "test-profile", "group_type": 3, "slavelist": [
    {"uuid": "SURROUND", "channel": 10}, {"uuid": "center", "channel": 3}]}
DEVICES = [LEADER, {**CENTER, "scheme": "https"}, {**SURROUND, "scheme": "https"}]
HEIGHT = {"ip":"192.168.10.13","uuid":"height","name":"Height","channel":0,"group_channel":13,"volume":20,"scheme":"https"}
HEIGHT_PROFILE = {**PROFILE,"slavelist":[*PROFILE["slavelist"],{"uuid":"height","channel":13}]}


class ControlTests(unittest.TestCase):
    def test_build_and_reject(self):
        plan = profile_plan(report({"grouplist": [PROFILE]}), "test-profile", LEADER, DEVICES)
        self.assertEqual(activation_command(plan), ACTIVATE_PREFIX +
                         '{"group_id":"test-profile","slavelist":[{"ipv4":"192.168.10.12","uuid":"SURROUND"},{"ipv4":"192.168.10.11","uuid":"center"}]}')
        for p in ({**PROFILE, "group_type": 1}, {**PROFILE, "slavelist": [{"uuid":"center","channel":13}]},
                  {**PROFILE, "slavelist": PROFILE["slavelist"] * 2}):
            with self.assertRaises(ValueError):
                profile_plan(report({"grouplist":[p]}), "test-profile", LEADER, DEVICES)
        with self.assertRaises(ValueError):
            profile_plan(report({"grouplist":[PROFILE]}), "test-profile", LEADER, DEVICES[:-1])

    def test_height_plan_opt_in(self):
        saved = report({"grouplist":[HEIGHT_PROFILE]})
        with self.assertRaises(ValueError):
            profile_plan(saved, "test-profile", LEADER, DEVICES+[HEIGHT])
        plan = profile_plan(saved, "test-profile", LEADER, DEVICES+[HEIGHT], allow_height=True)
        self.assertEqual(plan["roles"]["HEIGHT"],13)
        for role in (11,12,99):
            p={**HEIGHT_PROFILE,"slavelist":[*PROFILE["slavelist"],{"uuid":"height","channel":role}]}
            with self.assertRaises(ValueError):
                profile_plan(report({"grouplist":[p]}),"test-profile",LEADER,DEVICES+[HEIGHT],allow_height=True)

    def exercise(self, enabled=True, confirm=True, change=True, wrong_roles=False, follower=False, stale=False, already=False, height=False, height_enabled=False):
        profile = HEIGHT_PROFILE if height else PROFILE
        devices = DEVICES+[HEIGHT] if height else DEVICES
        active = already
        writes = []
        registered = {d["ip"]:d for d in devices}
        stale_now = False

        async def identify(ip):
            d = registered[ip].copy()
            if stale_now and stale and ip == CENTER["ip"]:
                d["uuid"] = "different"
            return d

        async def command(ip, scheme, name):
            nonlocal active
            self.assertEqual(ip, LEADER["ip"])
            if name.startswith(ACTIVATE_PREFIX):
                writes.append(name)
                active = change
                return report("OK", "acknowledged")
            if name == STATUS_COMMAND:
                return report({"group":1 if follower else 0})
            if name == SAVED_COMMAND:
                return report({"grouplist":[profile], "current_group_id":"test-profile" if active else "other"})
            if name == ACTIVE_COMMAND:
                members = [CENTER, SURROUND]+([HEIGHT] if height else []) if active else [{**m,"group_channel":-1} for m in (CENTER,SURROUND)]
                if active and wrong_roles:
                    members[-1] = {**members[-1],"group_channel":99}
                return report({"group_type":3 if active else 0,"slaves":len(members),"slave_list":members})
            self.fail(name)

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"OPENWIIM_GROUP_CONTROL":"1" if enabled else "0","OPENWIIM_HEIGHT_CONTROL":"1" if height_enabled else "0","OPENWIIM_PASSWORD":""}), \
                patch.object(network,"identify",side_effect=identify), patch.object(network,"command",side_effect=command), \
                patch("openwiim_lab.app.asyncio.sleep", new=AsyncMock()):
            with TestClient(create_app(tmp+"/test.sqlite3"),base_url="http://localhost") as client:
                self.assertEqual(client.get("/api/info").json()["height_control"], enabled and height_enabled)
                for d in devices:
                    self.assertEqual(client.post("/api/devices",json={"ip":d["ip"]}).status_code,200)
                stale_now = True
                response = client.post("/api/groups/activate",json={"ip":LEADER["ip"],"group_id":"test-profile","confirm":confirm})
                return response, writes

    def test_verified(self):
        r,w = self.exercise()
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.json()["verified"])
        self.assertEqual(len(w),1)

    def test_no_retry_unverified(self):
        for kwargs in ({"change":False},{"wrong_roles":True}):
            r,w=self.exercise(**kwargs)
            self.assertFalse(r.json()["verified"])
            self.assertEqual(len(w),1)

    def test_refused(self):
        for kwargs,code in [({"enabled":False},403),({"confirm":False},403),({"follower":True},409),({"stale":True},409)]:
            r,w=self.exercise(**kwargs)
            self.assertEqual(r.status_code,code)
            self.assertEqual(w,[])

    def test_height_activation_opt_in_and_readback(self):
        r,w=self.exercise(height=True)
        self.assertEqual(r.status_code,409)
        self.assertEqual(w,[])
        r,w=self.exercise(height=True,height_enabled=True)
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.json()["verified"])
        self.assertEqual(len(w),1)
        self.assertIn('"uuid":"height"',w[0])
        r,w=self.exercise(height=True,height_enabled=True,wrong_roles=True)
        self.assertFalse(r.json()["verified"])
        self.assertEqual(len(w),1)
        r,w=self.exercise(height=True,height_enabled=True,enabled=False)
        self.assertEqual(r.status_code,403)
        self.assertEqual(w,[])

    def test_noop(self):
        r,w=self.exercise(already=True)
        self.assertEqual(r.json()["outcome"],"already_active")
        self.assertEqual(w,[])


if __name__ == "__main__":
    unittest.main()
