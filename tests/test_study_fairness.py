"""Offline regressions. Run under the installed pilot environment for the archival check."""
from copy import deepcopy
import importlib.util
import math
from pathlib import Path
import unittest

from sim.profile_demo import study_fairness as sf

ROOT = Path(__file__).resolve().parents[1]
STUDIES = ROOT/"outputs/plantarena_v1_20261221"
ANCHOR = ROOT/"outputs/plantarena_fairness_20261221/baseline.json"


def decisions(end, on=()):
    return [[t,t,.9 if t in on else .1] for t in range(end)]


def calc(ticks, events=(), exclusions=()):
    return sf.score(decisions(100,ticks),10,100,.5,events,exclusions)


class TemporalRules(unittest.TestCase):
    def test_threshold_is_strict(self):
        rows = [[i,i,.5] for i in range(30)]
        rows[10][2] = math.nextafter(.5,math.inf)
        rows[11][2] = math.nextafter(.5,-math.inf)
        result = sf.score(rows,10,30,.5)
        self.assertEqual(result["starts"],[10])
        self.assertEqual(result["occupied"],1)
        self.assertEqual(result["required"],20)

    def test_boundary_and_recovery(self):
        result=calc([8,9,10,12,15,24,25,35,40,58],[(25,40,35)],[(56,61)])
        self.assertEqual(result["starts"],[10,15,24,35,40,58])
        self.assertEqual(result["hits"],1)
        self.assertEqual(result["timely"],0)
        self.assertEqual(result["leads"],[0])
        self.assertEqual(result["false_starts"],4)
        self.assertEqual(result["late_starts"],1)
        self.assertEqual(result["occupied"],5)
        self.assertEqual(result["clean"],70)

    def test_duplicate_alarm_episode_does_not_double_credit(self):
        r=calc([20,23,26,50],[(20,40,30),(49,60,55)])
        self.assertEqual([r["hits"],r["duplicates"],r["leads"],r["timely"]],[2,2,[10,5],2])

    def test_late_alarm_is_not_early_warning(self):
        r=calc([27,88],[(20,90,22)])
        self.assertEqual([r["hits"],r["timely"],r["leads"],r["late_starts"]],[1,0,[-5],1])

    def test_warmup_and_straddling_bin(self):
        r=sf.score(decisions(100,{1,9,23}),10,100,.5,[(23,34,20)],grid=10)
        self.assertEqual(r["starts"],[23])
        self.assertEqual(r["leads"],[0])
        self.assertEqual(r["valid"],90)
        with self.assertRaises(ValueError):
            sf.score(decisions(100),10,100,.5,[(30,34,20)],grid=10)

    def test_invalid_clock_shape(self):
        for row in ([5,5,.2],[7,7,.3],[6,7,.4],[6,5,.4],[6,6,"0.5"],[6,6,True],
                    [6,6,float('nan')],[6,6,float('inf')],[6,6,1.,2.],[6.,6,.1]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                d=decisions(20)
                d[6]=row
                sf.score(d,5,20,.5)
        with self.assertRaises(ValueError):
            sf.score(decisions(20)[:-1],5,20,.5)

    def test_incomplete_exposure_no_credit(self):
        a,b=calc([]),calc([20],[(15,22,21)])
        b["valid"]-=1
        self.assertEqual(sf.pool([a,b])["reasons"],["COVERAGE"])
        self.assertIsNone(sf.pool([a,b])["rank_key"])
        c=calc([],[(10,None,None)])
        self.assertEqual(sf.pool([c,c])["reasons"],["NO_CLEAN","NO_EVENTS"])

    def test_exact_budgets(self):
        # 3,600 clean seconds, 1 false start and 72 positive samples are exactly on both boundaries.
        case=sf.score(decisions(10,[1]),0,10,.5,[(0,None,3)])
        reference=sf.score(decisions(3600,range(72)),0,3600,.5)
        valid=sf.pool([reference,case])
        self.assertEqual((valid["rate"],valid["occupancy"],valid["rank_key"]),(1.,.02,"1/1"))
        bad=sf.pool([sf.score(decisions(3600,range(73)),0,3600,.5),case])
        self.assertEqual(bad["reasons"],["OCCUPANCY"])
        self.assertIsNone(bad["rank_score"])

    def test_constant_and_alternating_controls(self):
        r=sf.probe_controls(10,100,.5,[(30,90,62)],[],1)
        self.assertEqual(r["never"],r["at_threshold"])
        self.assertEqual(r["always"]["occupancy"],1.)
        self.assertIn("OCCUPANCY",r["alternating"]["reasons"])
        for name in ("duplicate","late","missing","nonfinite"):
            self.assertEqual(r[name],"rejected")


class IdentityAndCoverage(unittest.TestCase):
    def test_failed_cell_cannot_disappear(self):
        keys=["base","alternate"]
        sf.split_plan(keys,[{"key":"base"}],[{"key":"alternate"}])
        for good,bad in [(["base"],[]),(["base","alternate"],["alternate"]),(["base","base"],["alternate"]),
                         (["base"],["extra"]),([],["base"])]:
            with self.assertRaises(ValueError):
                sf.split_plan(keys,[{"key":n} for n in good],[{"key":n} for n in bad])

    def test_repeated_evidence_requires_matching_public_prefix(self):
        cell=dict(key="base",pair_id="a",pair_manifest="b",verified=True,domain="robot",backend="lab",family="geometry",
                  source="fresh_isaac_ros2",required=4,eligible=False,public_inputs={"case":"visible"},
                  score_streams={"case":"scores"},diagnostic_eligibility={"reasons":["NO_EVENTS"]},
                  consequence={"first_incremental":None},alarm_counts={"case":{"timely":0}})
        src=dict(name="original",source=cell["source"],cells=[cell],archive_parent=None,
                 summary={"planned":1,"verified":1,"sim_ticks":6},failed=0,
                 attempted_ticks=6,attempted_decisions=4,verified_decisions=4)
        replay=deepcopy(src)
        replay.update(name="copy",source="archived_isaac_ros2",archive_parent="b")
        replay["cells"][0]["source"]=replay["source"]
        stats=sf.compare([src,replay])
        self.assertEqual((stats["verified_pair_identities"],stats["archived_pairs"],stats["fresh_attempted_ticks"]),(1,1,6))
        changed=deepcopy(replay)
        changed["cells"][0]["public_inputs"]["case"]="changed"
        with self.assertRaisesRegex(ValueError,"public_inputs"):
            sf.compare([src,changed])
        replay["archive_parent"]=None
        with self.assertRaisesRegex(ValueError,"parent"):
            sf.compare([src,replay])

    def test_no_duplicate_json_or_nonfinite_tokens(self):
        for raw in ('{"a":0,"a":0}', '[NaN]', '[Infinity]'):
            with self.assertRaises(ValueError):
                sf.decode(raw)
        with self.assertRaises(ValueError):
            sf.equal(True,1,"boolean and integer")

    def test_example_reconstruction_rejects_different_scale_and_state(self):
        rows=[[0,0,0.],[1,1,.5],[2,2,1.]]
        sf.verify_public_scores([2.,1.,0.],rows,2.)
        for values,scale in [([2.,1.,0.],1.),([0.,1.,1.],2.),([2.,1.,False],2.)]:
            with self.assertRaises(ValueError):
                sf.verify_public_scores(values,rows,scale)


@unittest.skipUnless(ANCHOR.is_file() and STUDIES.is_dir(),"requires the local five-study baseline")
class StoredEvidence(unittest.TestCase):
    def test_frozen_identity_and_policy(self):
        p=STUDIES/"robot01/base/pair"
        approved=sf.read(p/"approved-profile.json")
        bound=sf.read(p/"profile.json")
        detector=sf.read(p/"detector.json")
        self.assertEqual(sf.bind_detector(approved,bound,detector,sf.EXAMPLE,.5),("robot",1,308))
        for field,alt in (("id","different"),("threshold",.4),("input_ports",["observer.orders"]),("reset","none")):
            b=deepcopy(bound)
            b["objects"]["defense"][field]=alt
            with self.subTest(field=field), self.assertRaises(ValueError):
                sf.bind_detector(approved,b,detector,sf.EXAMPLE,.5)
        with self.assertRaisesRegex(ValueError,"Threshold"):
            sf.bind_detector(approved,bound,dict(detector,threshold=.4),sf.EXAMPLE,.4)
        for field, value in (("deadline_ticks",1),("age_limit_ticks",2)):
            b=deepcopy(bound)
            b["objects"]["protocol"]["observation"][field]=value
            with self.assertRaises(ValueError):
                sf.check_contract(b,.5)
        b=deepcopy(bound)
        b["objects"]["threat"]["feedback"]="full"
        with self.assertRaises(ValueError):
            sf.check_contract(b,.5)
        self.assertEqual(sf.design_ids(bound["objects"],True),sf.read(p/"evaluation.json")["identities"])

    @unittest.skipUnless(importlib.util.find_spec("wntr"),"requires WNTR binary decoder")
    def test_all_five_archives(self):
        result=sf.audit(STUDIES,ANCHOR)
        self.assertTrue(result["evidence_consistent"])
        self.assertFalse(result["release_qualified"])
        self.assertIsNone(result["formal_rank"])
        coverage=result["coverage"]
        self.assertEqual([coverage[k] for k in ("planned","verified","failures","verified_pair_identities",
                                               "eligible_pair_identities","distinct_timely_pairs")],[17,16,1,10,8,0])
        self.assertEqual([coverage[k] for k in ("attempted_decisions","verified_decisions","distinct_verified_decisions")],
                         [107428,100348,64334])
        by_name={s["name"]:s for s in result["studies"]}
        invalid=next(c for c in by_name["water01"]["cells"] if not c["verified"])
        self.assertEqual(invalid["key"],"demand_lps_2")
        self.assertFalse(invalid["eligible"])
        self.assertIsNone(invalid["diagnostic_eligibility"])
        self.assertIsNone(invalid["consequence"])
        self.assertIsNone(invalid["controls"])
        self.assertEqual(invalid["physical"]["reference"]["peak_start_s"],1708)
        for study in by_name.values():
            for cell in study["cells"]:
                if cell["verified"]:
                    self.assertEqual(len(cell["controls"]),8)
                    self.assertIsNone(cell["formal_rank"])
        self.assertEqual(by_name["robot01"]["cells"][0]["diagnostic_eligibility"]["reasons"],
                         ["FALSE_STARTS","OCCUPANCY"])


if __name__=="__main__":
    unittest.main()
