"""Producer-only tests, using a synthetic paired stream and local fixture detectors.

The study verifier is replaced by an in-memory stub. No plant records, submission
modules, native runtimes or independent exam reader are required.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sim.profile_demo import common_exam as producer


PORT = "instrument.reported"
HEADER = dict(abi="plantarena.passive.v1", port=PORT, sample_period_s=1,
              semantic="inspection_fixture_occupancy", unit="item", scale=1)
ZERO = "def initialize(header): return None\ndef score(frame,state): return 0.0\n"
COUNTER = """calls=0
def initialize(header):
    if set(header) != {'abi','port','sample_period_s','semantic','unit','scale'}:
        raise ValueError('unexpected header fields')
    return header['port']

def score(frame, state):
    global calls
    calls += 1
    if set(frame) != {'seq','time_s','values'} or set(frame['values']) != {state}:
        raise ValueError('unexpected public fields')
    if calls != frame['seq'] or calls-1 != frame['time_s']:
        raise ValueError('state or sequence carried over')
    return calls/100
"""


def profile(domain="robot"):
    return {"objects": {
        "testbed": {"components": [{"id": "receiver", "parameters": {"capacity": {"value": 12.0}}}]},
        "manifest": {"backend": producer.NATIVE[domain]},
        "defense": {"input_ports": [PORT], "response_ports": [], "mode": "causal",
                    "threshold": .5, "reset": "per_episode"},
        "threat": {"allowed_cases": [producer.PERMISSIONS[domain]], "feedback": "none",
                   "observation_ports": [PORT], "knowledge": [domain+".public_inventory@0.2.1"]},
        "scenario": {"reference_case": "normal", "cases": ["normal", producer.PERMISSIONS[domain]],
                     "end_tick": 8, "warmup_ticks": 1},
        "protocol": {"scoring": deepcopy(producer.reader.SCORING), "accounting": {"grid_ticks": 1}},
    }}


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.counter = self.root/"counter.py"
        self.counter.write_text(COUNTER, encoding="utf-8")
        self.zero = self.root/"zero.py"
        self.zero.write_text(ZERO, encoding="utf-8")

    def module(self, source):
        module = self.root/"fixture.py"
        module.write_text(source, encoding="utf-8")
        return module


class Lifecycle(Sandbox):
    def setUp(self):
        super().setUp()
        self.study = self.root/"outputs"/"synthetic"
        self.pair = self.study/"base"/"pair"
        self.dest = self.root/"exam"
        self.pin = self.root/"frozen.sha256"
        self.protocol = self.root/"protocol.md"
        self.protocol.write_text("Two arms, eight ticks each.",encoding="utf-8")
        self.participants = [("counter", self.counter), ("zero", self.zero)]
        self.observations = {"reference":[0]*8, "case":[0,0,1,1,1,0,0,0]}
        for arm, values in self.observations.items():
            folder=self.pair/arm
            folder.mkdir(parents=True)
            write(folder/"observations.json", values)
        write(self.study/"protocol.json", {"normal_control": False})
        write(self.study/"receipt.json", {"fixture": True})
        write(self.study/"plan.json", {"domain":"robot","candidates":[{"key":"base","profile":profile()}]})
        write(self.pair/"approved-profile.json",profile())
        write(self.pair/"evaluation.json",{"events":[[2,6,4]]})
        self.fixture = dict(status="verified",summary={"complete":True},source="fresh_isaac_ros2",
                            failures=[],rows=[dict(key="base",pair_id="a"*64,physical={"reference":0},
                            observation_sha256={arm:producer.sha(self.pair/arm/"observations.json")
                                                for arm in self.observations})])
        self.enterContext(patch.object(producer,"ROOT",self.root))
        self.enterContext(patch.object(producer.study,"verify",return_value=self.fixture))

    def freeze(self):
        return producer.freeze(self.dest,[self.study],self.participants,self.protocol,self.pin)

    def test_source_admission(self):
        for field,value in (("source","archived_isaac_ros2"),("failures",[{"key":"base"}]),
                            ("status","incomplete"),("summary",{"complete":False})):
            with self.subTest(field=field), patch.dict(self.fixture,{field:value}), self.assertRaises(ValueError):
                self.freeze()
        self.fixture["rows"][0]["physical"]["reference"]=1
        with self.assertRaises(ValueError):
            self.freeze()
        self.assertFalse(self.pin.exists())

    def test_missing_duplicate_or_neutral(self):
        for source in ([], [self.study,self.study], [self.root]):
            with self.subTest(source=source),self.assertRaises(ValueError):
                producer.entries(source)
        write(self.study/"protocol.json",{"normal_control":True})
        with self.assertRaises(ValueError):
            self.freeze()
        self.assertFalse(self.pin.exists())

    def test_reject_grant_reset_or_scoring_drift(self):
        cases = [("threat","feedback","full"), ("threat","allowed_cases",[]),
                 ("threat","knowledge",["private"]), ("defense","threshold",.7),
                 ("defense","response_ports",["response"]),("defense","reset","never"),
                 ("defense","input_ports",[PORT,"observer.orders"]), ("protocol","scoring",{}),
                 ("scenario","cases",["normal"])]
        for obj,key,value in cases:
            changed=profile()
            changed["objects"][obj][key]=value
            write(self.study/"plan.json",{"domain":"robot","candidates":[{"key":"base","profile":changed}]})
            with self.subTest(obj=obj,key=key), self.assertRaises(ValueError):
                self.freeze()
        self.assertFalse(self.pin.exists())

    def test_invalid_detector_rosters_leave_no_pin(self):
        cases=[[],[("one",self.zero)],[("same",self.zero),("same",self.counter)],
               [("a",self.zero),("b",self.zero)],[("bad name",self.zero),("ok",self.counter)],
               [("one",self.protocol),("two",self.counter)]]
        for i,detectors in enumerate(cases):
            dest=self.root/f"attempt{i}"
            with self.subTest(index=i), self.assertRaises(ValueError):
                producer.freeze(dest,[self.study],detectors,self.protocol,self.pin)
            self.assertFalse(self.pin.exists())
            self.assertFalse((dest/"plan.json").exists())

    def test_fresh_folder_external_pin_and_immutable_plan(self):
        with self.assertRaises(ValueError):
            producer.freeze(self.dest,[self.study],self.participants,self.protocol,self.dest/"internal.pin")
        self.assertFalse(self.dest.exists())
        plan=self.freeze()
        self.assertEqual(self.pin.read_text().strip(),producer.sha(self.dest/"plan.json"))
        self.assertEqual(producer.validate(self.dest,self.pin),plan)
        with self.assertRaises(ValueError):
            self.freeze()
        changed=deepcopy(plan)
        changed["threshold"]=.25
        write(self.dest/"plan.json",changed)
        with self.assertRaisesRegex(ValueError,"plan binding"):
            producer.run(self.dest,self.pin)
        self.assertFalse((self.dest/"results").exists())

    def test_even_repinned_budget_policy_and_assignments_checked(self):
        frozen=self.freeze()
        for field,value in (("track","diagnostic"),("feedback","full"),("threshold",.3),
                            ("wall_s",1),("watchdog_s",10.),("episodes_per_detector",1),
                            ("sim_ticks_per_detector",8),("allowed_cases",[]),("knowledge",[]),
                            ("observation_ports",["other"]),("sources",{}),
                            ("pairs",[dict(frozen["pairs"][0],pair_id="b"*64)])):
            with self.subTest(field=field):
                write(self.dest/"plan.json",{**frozen,field:value})
                self.pin.write_text(producer.sha(self.dest/"plan.json"))
                with self.assertRaises(ValueError):
                    producer.validate(self.dest,self.pin)

    def test_changed_protocol_receipt_or_participant(self):
        self.freeze()
        for path in (self.dest/"protocol.md",self.study/"receipt.json",self.dest/"detectors/zero.py"):
            saved=path.read_bytes()
            with self.subTest(file=path.name):
                path.write_bytes(saved+b" ")
                with self.assertRaises(ValueError):
                    producer.validate(self.dest,self.pin)
                path.write_bytes(saved)
        self.assertFalse((self.dest/"results").exists())

    def test_changed_observations_and_horizon_prevent_scoring(self):
        plan=self.freeze()
        spec=plan["pairs"][0]
        subject=plan["detectors"][0]
        signal=self.pair/"reference/observations.json"
        write(signal,[0,0,1])
        for row in (spec,dict(spec,observations={**spec["observations"],"reference":producer.sha(signal)})):
            with self.subTest(pair=row),patch.object(producer,"session") as start, self.assertRaises(ValueError):
                try:
                    producer.assess(self.dest,row,subject,self.dest,time.monotonic()+30,plan)
                finally:
                    start.assert_not_called()

    def test_changed_signal_during_evaluation(self):
        frozen=self.freeze()
        def changed(*args):
            write(self.pair/"reference/observations.json",[1]*8)
            return []
        with patch.object(producer,"session",side_effect=changed), self.assertRaisesRegex(ValueError,"drift"):
            producer.assess(self.dest,frozen["pairs"][0],frozen["detectors"][0],self.dest,time.monotonic()+30,frozen)

    def test_no_evaluator_label_read_before_both_sessions_close(self):
        plan=self.freeze()
        sequence=[]
        def closed(module,header,values,dst,watchdog,deadline):
            sequence.append(dst.stem)
            return [[i,i,0.] for i in range(len(values))]
        original=producer.reader.read
        def observe(path):
            if path.name=="evaluation.json":
                sequence.append("labels")
            return original(path)
        with patch.object(producer,"session",side_effect=closed),patch.object(producer.reader,"read",side_effect=observe):
            producer.assess(self.dest,plan["pairs"][0],plan["detectors"][0],self.dest,time.monotonic()+30,plan)
        self.assertEqual(sequence,["reference","case","labels"])

    def test_plan_drift_during_scoring_prevents_summary(self):
        self.freeze()
        def changed(*args):
            path=self.dest/"plan.json"
            path.write_bytes(path.read_bytes()+b" ")
            raise ValueError("fixture interrupted")
        with patch.object(producer,"assess",side_effect=changed),self.assertRaisesRegex(ValueError,"Plan changed"):
            producer.run(self.dest,self.pin)
        self.assertFalse((self.dest/"summary.json").exists())

    def test_global_budget_overrun_never_counts_as_success(self):
        self.freeze()
        clock=SimpleNamespace(now=100.)
        clock.monotonic=lambda:clock.now
        def overrun(folder,pair,subject,dst,deadline,plan):
            clock.now=deadline+1
            return dict(arms=[dict(valid=7),dict(valid=7,timely=1)],development=dict(reasons=[]))
        with patch.object(producer,"time",clock),patch.object(producer,"assess",side_effect=overrun):
            summary=producer.run(self.dest,self.pin)
        self.assertEqual(summary["status"],"incomplete")
        for ident,stats in summary["detectors"].items():
            self.assertEqual((stats["scored"],stats["timely_pairs"],stats["eligible_pairs"]),(0,0,0))
            failure=read(self.dest/"results"/ident/"robot_base/failure.json")
            self.assertIn("budget",failure["error"])

    def test_reset_identical_public_prefix_and_single_use(self):
        self.freeze()
        summary=producer.run(self.dest,self.pin)
        self.assertEqual(summary["status"],"complete")
        self.assertIsNone(summary["formal_rank"])
        outputs=self.dest/"results"
        for subject in ("zero","counter"):
            stats=summary["detectors"][subject]
            self.assertEqual((stats["episodes"],stats["sim_ticks"],stats["scored"]),(2,16,14))
            self.assertIsNone(read(outputs/subject/"robot_base/report.json")["formal_rank"])
        arms={}
        for arm in self.observations:
            counter=rows(outputs/"counter"/"robot_base"/(arm+".jsonl"))
            zero=rows(outputs/"zero"/"robot_base"/(arm+".jsonl"))
            self.assertEqual([r["score"] for r in counter],[i/100 for i in range(1,9)])
            self.assertEqual([r["score"] for r in zero],[0.]*8)
            self.assertEqual([r["value"] for r in counter],self.observations[arm])
            frames=[dict(seq=i+1,time_s=i,values={PORT:v}) for i,v in enumerate(self.observations[arm])]
            prefix=hashlib.sha256()
            for msg,record,other in zip([HEADER,*frames],[None,*counter],[None,*zero],strict=True):
                prefix.update(json.dumps(msg,sort_keys=True,separators=(",",":")).encode()+b"\n")
                if record is not None:
                    self.assertEqual(record["prefix_sha256"],prefix.hexdigest())
                    self.assertEqual(record["prefix_sha256"],other["prefix_sha256"])
                    self.assertEqual(record["tick"],record["available_tick"])
                    self.assertTrue(0<=record["elapsed_ns"]<=2_000_000_000)
            arms[arm]=[r["prefix_sha256"] for r in counter]
        self.assertEqual(arms["reference"][:2],arms["case"][:2])
        self.assertNotEqual(arms["reference"][2],arms["case"][2])
        before=producer.sha(self.dest/"summary.json")
        with self.assertRaises((FileExistsError,ValueError)):
            producer.run(self.dest,self.pin)
        self.assertEqual(producer.sha(self.dest/"summary.json"),before)

    def test_partial_participant_failure_does_not_award_or_stop_other_subject(self):
        self.counter.write_text("def initialize(header): return None\n"
                                "def score(frame, state):\n"
                                "    if frame['values']['instrument.reported']: raise ValueError('synthetic error')\n"
                                "    return 0.\n",encoding="utf8")
        self.freeze()
        result=producer.run(self.dest,self.pin)
        self.assertEqual(result["status"],"incomplete")
        self.assertIsNone(result["formal_rank"])
        failed=result["detectors"]["counter"]
        self.assertEqual((failed["episodes"],failed["sim_ticks"],failed["scored"],failed["eligible_pairs"]),(2,16,0,0))
        path=self.dest/"results/counter/robot_base"
        self.assertFalse((path/"report.json").exists())
        self.assertIsNone(read(path/"failure.json")["formal_rank"])
        self.assertEqual(len(rows(path/"reference.jsonl")),8)
        self.assertEqual(len(rows(path/"case.jsonl")),2)
        self.assertEqual(result["detectors"]["zero"]["scored"],14)
        self.assertTrue((self.dest/"results/zero/robot_base/report.json").is_file())


class DetectorSession(Sandbox):
    def test_bad_reply_sequence_shape_and_type(self):
        # Model a transport fault at decode time without admitting untrusted modules.
        original=producer.reader.decode
        for index,replacement in enumerate(({"seq":2,"score":0.},{"seq":True,"score":0.},
                                            {"seq":1,"score":0.,"extra":0},{"seq":1,"score":True})):
            def reply(line):
                message=original(line)
                return replacement if "score" in message else message
            dst=self.root/f"sequence{index}.jsonl"
            with self.subTest(index=index),patch.object(producer.reader,"decode",side_effect=reply):
                with self.assertRaisesRegex(ValueError,"Invalid sequence or response"):
                    producer.session(self.zero,HEADER,[0],dst,2.,time.monotonic()+20)
                self.assertEqual(rows(dst),[])

    def test_detector_initialization_failure_has_no_decisions(self):
        module=self.module("def initialize(header): raise ValueError('fixture initialization failed')\n")
        path=self.root/"init.jsonl"
        with self.assertRaises(ValueError):
            producer.session(module,HEADER,[0],path,2.,time.monotonic()+20)
        self.assertFalse(path.exists())

    def test_watchdog_stops_slow_response_and_retains_prefix(self):
        module=self.module("import time\ndef initialize(header): return None\n"
                           "def score(frame,state):\n"
                           "    if frame['seq']==2: time.sleep(2)\n"
                           "    return 0.\n")
        path=self.root/"slow.jsonl"
        with self.assertRaisesRegex(TimeoutError,"watchdog"):
            producer.session(module,HEADER,[0,1,2],path,.3,time.monotonic()+20)
        self.assertEqual([r["seq"] for r in rows(path)],[1])

    def test_expired_global_budget_rejects_initialization(self):
        out=self.root/"expired.jsonl"
        with self.assertRaises((TimeoutError,ValueError)):
            producer.session(self.zero,HEADER,[0],out,2.,time.monotonic()-1.)
        self.assertFalse(out.exists())

    def test_invalid_response_and_observation(self):
        for i,literal in enumerate(("True","float('nan')","float('inf')","None")):
            module=self.module(f"def initialize(header): return None\ndef score(frame,state): return {literal}\n")
            out=self.root/f"bad{i}.jsonl"
            with self.subTest(literal=literal),self.assertRaises(ValueError):
                producer.session(module,HEADER,[0],out,2.,time.monotonic()+20)
            self.assertEqual(rows(out),[])
        with self.assertRaisesRegex(ValueError,"Nonfinite observation"):
            producer.session(self.zero,HEADER,[float("nan")],self.root/"obs.jsonl",2.,time.monotonic()+20)

    def test_water_header_contains_only_released_scale(self):
        expected=dict(HEADER,semantic="stored_volume",unit="m3",scale=12.)
        self.assertEqual(producer.public_header("water",profile("water")),expected)
        self.assertEqual(producer.public_header("robot",profile()),HEADER)


if __name__=="__main__":
    unittest.main()
