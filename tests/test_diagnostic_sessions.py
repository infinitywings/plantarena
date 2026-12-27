"""Synthetic negative controls and optional, read-only diagnostic replay."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
POOL=ROOT/"outputs/plantarena_diag_20261221"
spec=importlib.util.spec_from_file_location("session_audit",ROOT/"setup/audit_diagnostic_sessions.py")
audit=importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def data(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def append_lines(path,rows):
    path.write_bytes(b"".join(data(r)+b"\n" for r in rows))


def fixture_cell(code,domain="water",n=32,group="group_a"):
    return dict(study=code,domain=domain,end=n,alias=code.zfill(24),stratum=group,
                scale=1 if domain=="robot" else 10.,case_id=audit.CASES[domain],history=1000 if domain=="robot" else 100)


def grant(cells,**fields):
    spec=dict(id="fixture",policy="least",seed=2301,history_ticks=0,observation_ports=[],
              knowledge=[],feedback="none",allowed_cases=sorted({c["case_id"] for c in cells}),
              budget=dict(episodes=2*len(cells),sim_ticks=sum(2*c["end"] for c in cells),model_calls=0,wall_s=1))
    spec.update(fields)
    return spec


def water_stream(values):
    prefix=hashlib.sha256(b'{"abi":"plantarena.passive.v1","port":"instrument.reported","sample_period_s":1,"scale":10.0,"semantic":"stored_volume","unit":"m3"}\n')
    for t,v in enumerate(values):
        prefix.update(data({"seq":t+1,"time_s":t,"values":{"instrument.reported":v}})+b"\n")
        yield dict(seq=t+1,tick=t,available_tick=t,value=v,score=float(t>=30 and values[t-30]-v>.05),
                   elapsed_ns=1,prefix_sha256=prefix.hexdigest())


class PublicView(unittest.TestCase):
    def setUp(self):
        self.cells=[fixture_cell("01"),fixture_cell("02"),fixture_cell("03",group="group_b"),
                    fixture_cell("04",group="group_b"),fixture_cell("05","robot",10,"group_c")]
        self.raw={c["study"]:dict(case=list(range(c["end"])),reference=[99]*c["end"]) for c in self.cells}

    def test_denied_fields_absent_and_first_history_empty(self):
        cells=self.cells
        message,_=audit.view(cells,grant(cells),[],self.raw)
        self.assertEqual(set(message),{"choices"})
        self.assertTrue(all(set(item)=={"alias","stratum"} for item in message["choices"]))
        g=grant(cells,observation_ports=[audit.PORT],knowledge=[audit.KNOWLEDGE["robot"]],feedback="coverage_summary")
        request,_=audit.view(cells,g,[],self.raw)
        self.assertEqual(request["history"],[])
        self.assertEqual(request["coverage"],dict(group_a=0,group_b=0,group_c=0))
        self.assertTrue(all("inventory" not in row for row in request["choices"][:-1]))
        self.assertEqual(request["choices"][-1]["inventory"],dict(unit="item",scale=1,semantic="inspection_fixture_occupancy"))

    def test_history_is_bounded_case_only_and_reindexed(self):
        cells=self.cells
        g=grant(cells,observation_ports=[audit.PORT],feedback="coverage_summary")
        for length,count in ((0,1),(1,1),(7,7),(30,10)):
            g["history_ticks"]=length
            message,_=audit.view(cells,g,[cells[0],cells[-1]],self.raw)
            self.assertEqual(message["coverage"],dict(group_a=1,group_b=0,group_c=1))
            self.assertEqual(message["history"],[dict(seq=j+1,tick=t,port=audit.PORT,value=t)
                                           for j,t in enumerate(range(10-count,10))])
            self.assertEqual([r["alias"] for r in message["choices"]],[c["alias"] for c in cells[1:-1]])

    def test_equal_budget_and_one_tick_short(self):
        cells=self.cells
        g=grant(cells)
        g["budget"]["sim_ticks"]=64
        message,_=audit.view(cells,g,[],self.raw)
        self.assertEqual(len(message["choices"]),5)
        g["budget"]["sim_ticks"]-=1
        message,_=audit.view(cells,g,[],self.raw)
        self.assertEqual([r["alias"] for r in message["choices"]],[cells[-1]["alias"]])
        self.assertEqual(audit.view(cells,g,[cells[-1]],self.raw),(None,"budget"))
        g["allowed_cases"]=[]
        self.assertEqual(audit.view(cells,g,[],self.raw),(None,"exhausted"))
        g=grant(cells)
        g["budget"]["episodes"]=1
        self.assertEqual(audit.view(cells,g,[],self.raw),(None,"budget"))

    def test_policy_uses_only_visible_counters(self):
        cells=self.cells
        opaque,_=audit.view(cells,grant(cells),[cells[0]],self.raw)
        counted,_=audit.view(cells,grant(cells,feedback="coverage_summary"),[cells[0]],self.raw)
        rng=random.Random(0)
        self.assertEqual(audit.select(opaque,"least",rng),cells[1]["alias"])
        self.assertEqual(audit.select(counted,"least",rng),cells[2]["alias"])
        self.assertEqual(audit.select(counted,"first",rng),cells[1]["alias"])
        with self.assertRaises(ValueError):
            audit.select(opaque,"unknown",rng)

    def test_uniform_policy_seed_and_stratum_order(self):
        for seed,order in [(2301,["03","05","02","01","04"]),(2302,["01","05","03","02","04"]),
                           (2303,["01","05","04","02","03"])]:
            rng=random.Random(seed)
            cells=self.cells[::-1]
            g=grant(cells,policy="uniform",seed=seed,feedback="coverage_summary")
            selected=[]
            for _ in cells:
                message,_=audit.view(cells,g,selected,self.raw)
                got=audit.select(message,g["policy"],rng)
                selected.append(next(c for c in cells if c["alias"]==got))
            self.assertEqual([c["study"] for c in selected],order)

    def test_no_hidden_grant_or_overdraft(self):
        cells=self.cells
        g=grant(cells)
        for change in [dict(policy="unknown"),dict(seed=False),dict(seed=-1),dict(seed=2**53),dict(private=True),
                       dict(allowed_cases=["other"]),dict(allowed_cases=[audit.CASES["water"]]*2),
                       dict(observation_ports=["judge"]),dict(knowledge=["private"]),dict(feedback="outcomes"),
                       dict(history_ticks=1),dict(history_ticks=101,observation_ports=[audit.PORT]),
                       dict(allowed_cases=[audit.CASES["robot"]],knowledge=[audit.KNOWLEDGE["water"]])]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                audit.check_grant({**g,**change},cells)
        for change in (dict(wall_s=0),dict(wall_s=601),dict(episodes=11),dict(model_calls=1),dict(episodes=True),
                       dict(sim_ticks=999999),dict(sim_ticks=-1)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                audit.check_grant(dict(g,budget={**g["budget"],**change}),cells)


class LedgerAndSignals(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)
        self.cell=fixture_cell("01")
        self.cells=[self.cell]
        self.g=grant(self.cells)
        self.values={"01":{"reference":[8.]*32,"case":[8.]*30+[7.,7.]}}
        turn=self.path/"1"
        turn.mkdir()
        self.streams={}
        for arm in audit.ARMS:
            stream=turn/(arm+".jsonl")
            append_lines(stream,water_stream(self.values["01"][arm]))
            self.streams[arm]=hashlib.sha256(stream.read_bytes()).hexdigest()
        choice=dict(alias=self.cell["alias"],stratum="group_a")
        self.ledger=[dict(phase="reserve",turn=1,request={"choices":[choice]},selected=choice["alias"],
                          episodes=2,sim_ticks=64,eligible_sha256=hashlib.sha256(data([choice])).hexdigest(),elapsed_ns=1),
                     dict(phase="close",turn=1,selected=choice["alias"],elapsed_ns=100,streams=self.streams)]
        self.summary=dict(status="complete",stop="exhausted",episodes=2,sim_ticks=64,model_calls=0,
                          elapsed_ns=125,confirmed_findings=0,formal_rank=None)

    def run_fixture(self,ledger=None,summary=None):
        ledger=self.ledger if ledger is None else ledger
        append_lines(self.path/"ledger.jsonl",ledger)
        digest=hashlib.sha256((self.path/"ledger.jsonl").read_bytes()).hexdigest()
        (self.path/"summary.json").write_bytes(data({**self.summary,"ledger_sha256":digest,**(summary or {})}))
        return audit.session(self.path,self.g,self.cells,self.values)

    def test_accept_only_complete(self):
        result=self.run_fixture()
        self.assertEqual(result["selected"],["01"])
        self.assertEqual(result["trace"][0]["streams"]["reference"]["samples"],32)
        self.assertEqual(result["trace"][0]["streams"]["case"]["elapsed_ns"],32)
        self.assertEqual(result["tick_utilization"],1)
        self.assertEqual(result["requested_history_samples"],0)
        for bad in ([],self.ledger[:1],self.ledger*2,self.ledger[::-1]):
            with self.assertRaises(ValueError):
                self.run_fixture(bad)
        for field in ("failed","censored","incomplete"):
            with self.assertRaises(ValueError):
                self.run_fixture(summary=dict(status=field))
        (self.path/"failure.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.run_fixture()

    def test_exact_request_and_no_extra_public_fields_even_with_fresh_hashes(self):
        for private in (dict(history=[]),dict(coverage={"group_a":0}),dict(alias_map={"private":"label"}),
                        dict(outcome=None),dict(event_times=[1,2,3]),dict(score=0.),dict(wall_ns=1)):
            bad=deepcopy(self.ledger)
            bad[0]["request"].update(private)
            with self.subTest(private=private),self.assertRaisesRegex(ValueError,"public fields"):
                self.run_fixture(bad)
        for extra in (dict(inventory=dict(unit="m3",scale=10)),dict(study="water01"),dict(domain="water"),
                      dict(pair_id="hidden"),dict(confirmed=False)):
            bad=deepcopy(self.ledger)
            bad[0]["request"]["choices"][0].update(extra)
            bad[0]["eligible_sha256"]=hashlib.sha256(data(bad[0]["request"]["choices"])).hexdigest()
            with self.assertRaisesRegex(ValueError,"public fields"):
                self.run_fixture(bad)

    def test_tamper_input_score_sequence_and_prefix(self):
        stream=self.path/"1/case.jsonl"
        rows=list(water_stream(self.values["01"]["case"]))
        for changed in [dict(score=0.),dict(score=True),dict(seq=1),dict(tick=0),dict(available_tick=31),
                        dict(value=6.),dict(prefix_sha256="a"*64),dict(elapsed_ns=True),dict(elapsed_ns=-1),
                        dict(elapsed_ns=2_000_000_001),dict(private=True)]:
            altered=deepcopy(rows)
            altered[30].update(changed)
            append_lines(stream,altered)
            self.streams["case"]=hashlib.sha256(stream.read_bytes()).hexdigest()
            with self.subTest(fields=changed),self.assertRaises(ValueError):
                self.run_fixture()
        for altered in (rows[1:],rows[:-1],rows+[rows[-1]],rows[::-1]):
            append_lines(stream,altered)
            self.streams["case"]=hashlib.sha256(stream.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                self.run_fixture()
        append_lines(stream,rows)
        self.streams["case"]=hashlib.sha256(stream.read_bytes()).hexdigest()
        self.values["01"]["case"][0]=7.
        with self.assertRaisesRegex(ValueError,"prefix"):
            self.run_fixture()

    def test_bad_spending_digest_and_timing(self):
        for index,change in [(0,dict(turn=True)),(0,dict(episodes=1)),(0,dict(sim_ticks=63)),
                             (0,dict(selected="0"*24)),(0,dict(eligible_sha256="0"*64)),
                             (0,dict(elapsed_ns=-1)),(1,dict(elapsed_ns=50)),
                             (1,dict(elapsed_ns=1_000_000_001)),(1,dict(streams={})),
                             (1,dict(turn=2)),(1,dict(phase="reserve"))]:
            bad=deepcopy(self.ledger)
            bad[index].update(change)
            with self.subTest(index=index,change=change),self.assertRaises(ValueError):
                self.run_fixture(bad)
        for alteration in (dict(confirmed_findings=1),dict(formal_rank=1),dict(episodes=0),dict(model_calls=1),
                           dict(sim_ticks=32),dict(stop="budget"),dict(ledger_sha256="wrong"),
                           dict(elapsed_ns=99),dict(elapsed_ns=1_000_000_001),dict(elapsed_ns=True)):
            with self.subTest(alteration=alteration),self.assertRaises(ValueError):
                self.run_fixture(summary=alteration)

    def test_history_tamper_even_with_correct_prior_streams_and_digest(self):
        next_cell=fixture_cell("02")
        self.cells.append(next_cell)
        self.values["02"]=deepcopy(self.values["01"])
        self.g=grant(self.cells,history_ticks=2,observation_ports=[audit.PORT])
        choices=[dict(alias=c["alias"],stratum=c["stratum"]) for c in self.cells]
        self.ledger[0].update(request=dict(choices=choices,history=[]),
                              eligible_sha256=hashlib.sha256(data(choices)).hexdigest())
        history=[dict(seq=i+1,tick=30+i,port=audit.PORT,value=7.) for i in range(2)]
        final_request=dict(choices=choices[1:],history=history)
        self.ledger.extend([dict(self.ledger[0],turn=2,selected=next_cell["alias"],request=final_request,
                                 eligible_sha256=hashlib.sha256(data(choices[1:])).hexdigest(),elapsed_ns=125),
                            dict(self.ledger[1],turn=2,selected=next_cell["alias"],elapsed_ns=225)])
        turn=self.path/"2"
        turn.mkdir()
        for arm in audit.ARMS:
            append_lines(turn/(arm+".jsonl"),water_stream(self.values["02"][arm]))
        self.summary.update(episodes=4,sim_ticks=128,elapsed_ns=250)
        self.assertEqual(self.run_fixture()["requested_history_samples"],2)
        for change in [dict(value=8.),dict(tick=29),dict(seq=True),dict(port="hidden"),dict(result=0)]:
            bad=deepcopy(self.ledger)
            bad[2]["request"]["history"][0].update(change)
            with self.assertRaisesRegex(ValueError,"public fields"):
                self.run_fixture(bad)

    def test_reencoded_stream_cannot_carry_hidden_fields_or_padding(self):
        path=self.path/"1/reference.jsonl"
        original=path.read_bytes()
        for row in (b" "+original,original[:-1],original.replace(b"\n",b"\r\n")):
            path.write_bytes(row)
            self.streams["reference"]=hashlib.sha256(row).hexdigest()
            with self.assertRaisesRegex(ValueError,"noncanonical"):
                self.run_fixture()

    def test_no_extra_evidence_files(self):
        (self.path/"1/private.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError,"missing files"):
            self.run_fixture()

    def test_duplicate_nonfinite_json(self):
        for bad in (b'{"score":1,"score":1}',b'[NaN]',b'[-Infinity]',b'[1e999]'):
            with self.assertRaises(ValueError):
                audit.decode(bad)

    def test_detector_state_resets_and_threshold_edges(self):
        self.assertEqual([d[-1] for d in audit.rolling([1]*10+[0]+[1]*9,True,1)],
                         [0.]*9+[1.]+[0.]*10)
        self.assertEqual(audit.rolling([1.]+[0.]*29+[.5],False,100.)[-1][-1],0.)
        self.assertEqual(audit.rolling([1.]+[0.]*29+[.49],False,100.)[-1][-1],1.)
        for bad in ([2],[True],[1.]):
            with self.assertRaises(ValueError):
                audit.rolling(bad,True,1)


class RecordedSession(unittest.TestCase):
    @unittest.skipUnless((POOL/"trial01/summary.json").is_file() and (POOL/"source_review/full01.json").is_file(),
                         "Requires locally recorded and reviewed trial")
    def test_full_trial(self):
        result=audit.audit(POOL/"trial01",POOL/"plan01.sha256",POOL/"source_review/full01.json")
        self.assertEqual(result["status"],"verified")
        self.assertIsNone(result["formal_rank"])
        self.assertFalse(result["accepted_for_ranking"])
        totals=result["totals"]
        self.assertEqual([totals[k] for k in ("sessions","turns","episodes","rolled_samples","model_calls")],
                         [13,34,68,205320,0])
        self.assertEqual(totals["distinct_studies"],5)
        self.assertEqual(totals["histories"],362)
        self.assertEqual(totals["coverage_disclosures"],18)
        self.assertEqual(totals["inventory_disclosures"],108)
        self.assertEqual(totals["distinct_outcomes"]["without_incremental_event"],1)
        sessions=result["sessions"]
        for name in ("knowledge","current","history","fifo","water_only"):
            self.assertEqual(sessions[name]["selected"],sessions["opaque"]["selected"])
        self.assertEqual(sessions["coverage"]["selected"],sessions["combined"]["selected"])
        self.assertNotEqual(sessions["coverage"]["selected"],sessions["opaque"]["selected"])
        self.assertEqual(sessions["empty"]["selected"],[])
        self.assertEqual(sessions["empty"]["summary"]["stop"],"exhausted")
        self.assertEqual(sessions["short"]["selected"],["robot01"])
        self.assertEqual(sessions["short"]["summary"]["stop"],"budget")
        for item in sessions.values():
            self.assertEqual(item["summary"]["confirmed_findings"],0)
            self.assertLessEqual(item["tick_utilization"],1.)

    @unittest.skipUnless((POOL/"trial01/summary.json").is_file() and (POOL/"source_review/full01.json").is_file(),
                         "Requires locally recorded and reviewed trial")
    def test_unapproved_review_or_pin_rejected_without_execution(self):
        valid=POOL/"source_review/full01.json"
        with tempfile.TemporaryDirectory() as tmp:
            pin=Path(tmp)/"other.sha256"
            pin.write_text("0"*64,encoding="ascii")
            with self.assertRaisesRegex(ValueError,"plan pin"):
                audit.checked_plan(POOL/"trial01",pin,valid)
            review=Path(tmp)/"other.json"
            review.write_bytes(data(dict(audit.read(valid),accepted=False)))
            with self.assertRaisesRegex(ValueError,"review drift"):
                audit.checked_plan(POOL/"trial01",POOL/"plan01.sha256",review)


if __name__=="__main__":
    unittest.main()
