import unittest
import json
import zipfile
import io
from contextlib import redirect_stdout
import csv
from pathlib import Path
import tempfile
from unittest.mock import Mock,patch

from openwiim_lab.night_soak import plan,ready,summarize,STEPS,write_comparison,run,main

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

    def run_mock(self, statuses, phases=2, *, fail_ready_at=None, free_values=None, planned=None, retries=2, finish_by=None):
        """End-to-end orchestration without network, playback or raw captures."""
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);out=root/"out";lab=Mock();starts=[]
            info=dict(enabled=True,v7_available=True,latency_sweep_available=True,
                      soak_volume_limit_available=True,capture_tool_available=True,
                      rootfs_available=True,queue_1024_available=True,input_directory=str(root/"audio-inputs"))
            def call(path,payload=None):
                if path=="audio-tests/info":return info
                if path=="audio-tests/start-multi":
                    i=len(starts);rid=f"{i+1:032x}";starts.append(payload)
                    d=root/"audio-tests"/rid;d.mkdir(parents=True)
                    with zipfile.ZipFile(d/"summary.zip","w") as z:z.writestr("run.txt",rid)
                    return {"id":rid}
                if path.startswith("audio-tests/runs/"):
                    i=int(path.split("/")[-1],16)-1
                    status=statuses[i]
                    if isinstance(status,str):status={"status":status}
                    return dict(id=f"{i+1:032x}",files=["summary.zip"],**status)
                raise AssertionError(path)
            lab.call.side_effect=call
            ready_count=0
            def readiness(*args,**kwargs):
                nonlocal ready_count
                ready_count+=1
                if ready_count==fail_ready_at:raise RuntimeError("Not standalone")
            with patch("openwiim_lab.night_soak.ready",side_effect=readiness) as check, patch(
                "openwiim_lab.night_soak.shutil.disk_usage") as disk:
                disk.return_value=Mock(free=100*1024**3)
                if free_values is not None:disk.side_effect=[Mock(free=v) for v in free_values]
                try:ok=run(lab,planned or plan(IPS,120,steps=phases),out,lower=True,retries=retries,finish_by=finish_by)
                except RuntimeError:ok=None
            results=json.loads((out/"results.json").read_text()) if (out/"results.json").exists() else []
            outcomes=json.loads((out/"phase-results.json").read_text())
            with zipfile.ZipFile(out/"night-summary.zip") as z:
                names=z.namelist()
            return ok,starts,results,outcomes,names,[c.kwargs.get("lower",False) for c in check.call_args_list]

    def test_two_retries_then_next_phase(self):
        ok,starts,results,outcomes,names,lower=self.run_mock(["failed","failed","completed","completed"])
        self.assertTrue(ok)
        self.assertEqual([(r["phase"],r["attempt"]) for r in results],[(1,1),(1,2),(1,3),(2,1)])
        self.assertEqual([o["attempts"] for o in outcomes],[3,1])
        self.assertEqual(sum(n.endswith(".zip") for n in names),4)
        self.assertEqual(lower,[True,False,False,False,False])
        self.assertEqual(starts[0],starts[1])
        self.assertEqual(starts[1],starts[2])

    def test_exhausted_phase_continues(self):
        ok,starts,results,outcomes,names,lower=self.run_mock(["failed","failed","failed","completed"])
        self.assertFalse(ok)
        self.assertEqual([o["status"] for o in outcomes],["failed","completed"])
        self.assertEqual(outcomes[0]["reason"],"attempts_exhausted")

    def test_safety_and_cancel_abort(self):
        for row in ({"status":"failed","warnings":["Overnight volume guard: over limit or unavailable; stopping playback."]},
                    {"status":"cancelled"},
                    {"status":"failed","analysis":{"sender":{"error":"Receiver volume exceeds the explicitly requested test limit"}}}):
            with self.subTest(row=row):
                ok,starts,results,outcomes,names,lower=self.run_mock([row])
                self.assertIsNone(ok)
                self.assertEqual(len(starts),1)
                self.assertEqual([o["status"] for o in outcomes],["aborted","pending"])

    def test_unsafe_retry_preflight_aborts(self):
        ok,starts,results,outcomes,names,lower=self.run_mock(["failed"],fail_ready_at=2)
        self.assertIsNone(ok)
        self.assertEqual(len(starts),1)
        self.assertEqual(outcomes[0]["status"],"aborted")

    def test_completed_starvation_is_valid_measurement(self):
        row={"status":"completed","analysis":{"sender":{"virtual_queue_samples":[{"unserved_frames":43}]}}}
        ok,starts,results,outcomes,names,lower=self.run_mock([row,"completed"])
        self.assertTrue(ok)
        self.assertEqual(len(starts),2)
        self.assertEqual(results[0]["virtual_unserved_frames"],43)

    def test_preserve_space_for_later_phase(self):
        from openwiim_lab.night_soak import capture_budget
        budget=capture_budget(plan(IPS,120)[0]);reserve=2*1024**3
        free=reserve+2*budget
        ok,starts,results,outcomes,names,lower=self.run_mock(
            ["failed","completed"],free_values=[free,free,free-1,reserve+budget])
        self.assertFalse(ok)
        self.assertEqual(len(starts),2)
        self.assertEqual(outcomes[0]["reason"],"retry_budget_exhausted")


    def test_cli_help(self):
        with patch("sys.argv",["night_soak","--help"]), redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as exc:main()
        self.assertEqual(exc.exception.code,0)
        self.assertIn("--retries",output.getvalue())

    def test_split_profiles(self):
        a=plan(IPS,profile="low-latency-a")
        b=plan(IPS,profile="low-latency-b",candidate_input=2,candidate_queue=2048)
        self.assertEqual(len(a),8)
        self.assertEqual(len(b),4)
        self.assertEqual([(p["request"]["prebuffer_blocks"],p["request"]["native_queue_frames"]) for p in a[1::2]],
                         [(1,4096),(2,2048),(1,2048),(1,1024)])
        self.assertEqual(sum(p["request"]["seconds"] for p in a if p["kind"]=="soak"),14400)
        self.assertEqual(sum(p["request"]["seconds"] for p in b if p["kind"]=="soak"),7200)
        self.assertEqual(b[-1]["request"]["native_queue_frames"],2048)
        self.assertEqual(len(plan(IPS,120,profile="low-latency-a")),4)
        self.assertEqual(plan(IPS,profile="low-latency-b",multichannel_monitor="eight.monitor")[-1]["request"]["live_backend"],"pulse-multichannel")

    def test_smoke_gates_long_run(self):
        planned=plan(IPS,profile="low-latency-a",steps=2)
        good={"status":"completed","analysis":{"sender":{"sender_pass":True,"virtual_queue_samples":[{"queued":990,"empty_events":0,"unserved_frames":0}]},
          "routing":{"verified":True,"receivers":[{"pair":pair,"verified":True} for pair in ("front","center-sub","surround","height")]}}}
        bad={"status":"completed","analysis":{"sender":{"sender_pass":True,"virtual_queue_samples":[{"queued":0,"empty_events":1,"unserved_frames":10}]},
          "routing":good["analysis"]["routing"]}}
        ok,starts,results,outcomes,names,lower=self.run_mock([bad,good,good],planned=planned,retries=0)
        self.assertFalse(ok)
        self.assertEqual([o["status"] for o in outcomes],["failed","skipped","completed","completed"])
        self.assertEqual([p["seconds"] for p in starts],[120,120,3600])
        self.assertEqual(results[1]["sampled_queue_min_frames"],990)
        self.assertTrue(results[1]["smoke_pass"])

    def test_finish_by_reserves_time(self):
        import time
        planned=plan(IPS,profile="low-latency-a",steps=1)
        ok,starts,results,outcomes,names,lower=self.run_mock([],planned=planned,finish_by=time.time()+60)
        self.assertFalse(ok)
        self.assertEqual(starts,[])
        self.assertEqual(outcomes[0]["reason"],"finish_by_budget")
        self.assertEqual(outcomes[1]["reason"],"smoke_not_passed")
