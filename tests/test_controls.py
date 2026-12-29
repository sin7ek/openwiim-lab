import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from openwiim_lab.app import create_app
from openwiim_lab import network
from openwiim_lab.controls import join_command

A={"ip":"192.168.1.130","name":"Ultra","scheme":"https","uuid":"AA"*12,"model":"Ultra","firmware":"5.2"}
B={"ip":"192.168.1.134","name":"Mini","scheme":"https","uuid":"BB"*12,"model":"Mini","firmware":"4.6"}


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"OPENWIIM_GROUP_CONTROL":"1","OPENWIIM_PASSWORD":""})
        self.env.start()
        self.client=TestClient(create_app(self.temp.name+"/db"))
        self.ids={d["ip"]:d for d in (A,B)}
        self.volumes={A["ip"]:10,B["ip"]:16}
        self.mutes={A["ip"]:0,B["ip"]:0}
        self.members=[]
        self.commands=[]
        self.theater=False
        self.ident=patch.object(network,"identify",side_effect=self.identify)
        self.cmd=patch.object(network,"command",side_effect=self.command)
        self.ident.start();self.cmd.start()
        for d in (A,B):
            self.assertEqual(self.client.post("/api/devices",json={"ip":d["ip"]}).status_code,200)

    def tearDown(self):
        self.client.close();self.cmd.stop();self.ident.stop();self.env.stop();self.temp.cleanup()

    async def identify(self,ip):
        return self.ids[ip].copy()

    async def command(self,ip,scheme,cmd):
        self.commands.append((ip,cmd))
        data=None
        if cmd=="getStatusEx":
            data={"group":1 if ip in self.members else 0,"wmrm_version":"4.3"}
        elif cmd=="multiroom:getSlaveList":
            members=self.members if ip==A["ip"] else []
            data={"group_type":3 if self.theater and members else 0 if members else -1,"slaves":len(members),
                  "slave_list":[{"ip":m,"uuid":self.ids[m]["uuid"],"volume":self.volumes[m],"mute":self.mutes[m]} for m in members]}
        elif cmd=="multiroom:getnamegrouplist":
            data={"grouplist":[]}
        elif cmd in ("getPlayerStatusEx","getPlayerStatus"):
            data={"vol":self.volumes[ip],"mute":self.mutes[ip]}
        elif cmd.startswith("setPlayerCmd:vol:"):
            self.volumes[ip]=int(cmd.rsplit(":",1)[1])
        elif cmd.startswith("multiroom:SlaveVolume:"):
            _,_,member,vol=cmd.split(":")
            self.volumes[member]=int(vol)
        elif cmd.startswith("setPlayerCmd:mute:"):
            self.mutes[ip]=int(cmd.rsplit(":",1)[1])
        elif cmd.startswith("multiroom:JoinGroup:"):
            self.members.append(ip)
        elif cmd.startswith("multiroom:SlaveKickout:"):
            self.members.remove(cmd.rsplit(":",1)[1])
        elif cmd=="multiroom:Ungroup":
            self.members=[]
        return {"outcome":"json" if data is not None else "acknowledged","data":data}

    def post(self,path,**req):
        return self.client.post("/api/"+path,json=req)

    def test_device_volume_and_mute(self):
        self.assertEqual(self.post("player/state",ip=A["ip"]).json()["volume"],10)
        r=self.post("player/control",ip=A["ip"],volume=71,confirm=True)
        self.assertTrue(r.json()["verified"])
        self.assertEqual(r.json()["state"]["volume"],71)
        self.assertEqual(self.post("player/control",ip=A["ip"],volume=101,confirm=True).status_code,422)
        self.assertEqual(self.post("player/control",ip=A["ip"],volume=55).status_code,403)
        self.assertEqual(self.post("player/control",ip=A["ip"],volume=5,mute=True,confirm=True).status_code,400)
        self.assertTrue(self.post("player/control",ip=A["ip"],mute=True,confirm=True).json()["verified"])
        self.assertEqual(self.commands.count((A["ip"],"setPlayerCmd:vol:71")),1)

    def test_group_join_member_volume_and_kick(self):
        r=self.post("groups/edit",ip=A["ip"],member_ip=B["ip"],action="join",confirm=True)
        self.assertTrue(r.json()["verified"])
        self.assertIn((B["ip"],join_command(A,"modern")),self.commands)
        r=self.post("player/control",ip=B["ip"],leader_ip=A["ip"],volume=48,confirm=True)
        self.assertTrue(r.json()["verified"])
        self.assertIn((A["ip"],f'multiroom:SlaveVolume:{B["ip"]}:48'),self.commands)
        r=self.post("groups/edit",ip=A["ip"],member_ip=B["ip"],action="kick",confirm=True)
        self.assertTrue(r.json()["verified"])
        self.assertEqual(self.members,[])

    def test_ungroup_and_protect_theater(self):
        self.members=[B["ip"]];self.theater=True
        self.assertEqual(self.post("groups/edit",ip=A["ip"],action="ungroup",confirm=True).status_code,409)
        self.theater=False
        self.assertTrue(self.post("groups/edit",ip=A["ip"],action="ungroup",confirm=True).json()["verified"])
        self.assertEqual(self.commands.count((A["ip"],"multiroom:Ungroup")),1)

    def test_reject_stale_identity(self):
        self.ids[B["ip"]]={**B,"uuid":"CC"*12}
        self.assertEqual(self.post("player/control",ip=B["ip"],volume=20,confirm=True).status_code,409)
