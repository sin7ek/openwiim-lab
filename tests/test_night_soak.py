import unittest
import csv
from pathlib import Path
import tempfile
from unittest.mock import Mock,patch

from openwiim_lab.night_soak import plan,ready,summarize,STEPS,write_comparison

IPS=["192.168.10."+str(i) for i in range(10,14)]

class NightSoakTests(unittest.TestCase):
    def test_six_runs(self):
        phases=plan(IPS)
        self.assertEqual(sum(p["request"]["seconds"] for p in phases),21600)
        for p,(_,b,q) in zip(phases,STEPS):
            r=p["request"]
            self.assertEqual((r["prebuffer_blocks"],r["native_queue_frames"]),(b,q))
            self.assertEqual(r["max_volume"],5)
            self.assertEqual(r["live_backend"],"fixture")
            self.assertEqual(r["gain_db"],[8]*8)
            self.assertEqual(r["matrix"]["center-sub"][1],[0]*8)

    def test_radio_and_multichannel(self):
        r=plan(IPS,120,"radio.monitor","eight.monitor")
        self.assertEqual(r[0]["request"]["rotation_mode"],"channels")
        self.assertEqual(r[0]["request"]["gain_db"],[0]*8)
        for p in r[1:]:
            self.assertEqual(p["request"]["live_backend"],"pulse-multichannel")
            self.assertEqual(p["request"]["gain_db"],[-18]*8)
        with self.assertRaises(ValueError):plan(IPS,120,None,"mic")
        with self.assertRaises(ValueError):plan([IPS[0]]*4)

    def test_volume_lower_only(self):
        lab=Mock()
        def call(path,payload=None):
            if path=="audio-tests/info":return {"active":None}
            if path=="groups":return {"control_mode":"ungrouped"}
            if path=="player/state":return {"volume":8,"mute":0}
            if path=="player/control":
                self.assertEqual(payload["volume"],5)
                return {"verified":True,"state":{"volume":5,"mute":0}}
            raise AssertionError(path)
        lab.call.side_effect=call
        targets=plan(IPS,120)[0]["request"]["targets"]
        with self.assertRaises(RuntimeError):ready(lab,targets)
        ready(lab,targets,lower=True)
        self.assertEqual(sum(c.args[0]=="player/control" for c in lab.call.call_args_list),4)

    def test_must_be_standalone(self):
        lab=Mock()
        lab.call.side_effect=lambda path,payload=None:{"active":None} if path=="audio-tests/info" else {"control_mode":"follower"}
        with self.assertRaises(RuntimeError):ready(lab,plan(IPS,120)[0]["request"]["targets"],wait_seconds=0)
        self.assertFalse(any(c.args[0]=="player/control" for c in lab.call.call_args_list))

    def test_comparison_does_not_claim_missing_measurements(self):
        with tempfile.TemporaryDirectory() as td:
            row=summarize({"id":"a"*32,"status":"failed","settings":{}}, "reference")
            write_comparison(Path(td),[row])
            with (Path(td)/"comparison.csv").open() as f:
                result=next(csv.DictReader(f))
            self.assertEqual(result["all_peers_verified"],"False")
            self.assertEqual(result["zero_virtual_starvation"],"False")
            self.assertEqual(result["virtual_unserved_frames"],"")
