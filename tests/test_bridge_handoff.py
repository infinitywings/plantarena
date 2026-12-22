"""Independent read-only controls for the bridge's three-generation timing review."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_bridge_handoff as audit


class Timing(unittest.TestCase):
    def test_physical_clock_and_one_second_lattice(self):
        self.assertEqual(audit.tick(158.15),9489)
        self.assertEqual(audit.observed(9489),159)
        self.assertEqual(audit.observed(155*60),155)
        self.assertEqual(audit.observed(155*60+1),156)
        for value in (True,1.001,float('inf'),float('nan')):
            with self.assertRaises(ValueError):
                audit.tick(value)

    def test_no_lookahead_dwell_and_reset(self):
        values=[0]*310
        values[1:10]=[1]*9
        values[11:21]=[1]*10
        values[23:36]=[1]*13
        result=audit.decisions(values)
        self.assertEqual([t for t,s in enumerate(result) if s],[20,32,33,34,35])
        for bad in (values[:-1],[1]*309+[2],[False]+values[1:]):
            with self.assertRaises(ValueError):
                audit.decisions(bad)

    def test_half_open_window_and_alarm_merging(self):
        states=[0]*310
        for t in [10,12,60,62,129,131,158,160,162]:
            states[t]=1
        r=audit.alarm(states,[123,160],156,'case')
        self.assertEqual(r['starts'],[10,60,129,158])
        self.assertEqual(r['duplicates'],1)
        self.assertEqual(r['leads'],[27])
        self.assertEqual(r['clean'],272)
        self.assertEqual(r['occupied'],6)
        self.assertEqual(r['false_starts'],2)
        self.assertEqual(r['timely'],1)
        with self.assertRaises(ValueError):
            audit.alarm(states,[123,160],160,'case')

    def test_no_event_is_undefined(self):
        silent=audit.alarm([0]*310,None,None,'reference')
        neutral=audit.alarm([0]*310,None,None,'case')
        assessment=audit.pooled([silent,neutral])
        self.assertEqual(assessment['reasons'],['NO_EVENTS'])
        self.assertIsNone(assessment['rank_score'])
        self.assertIsNone(assessment['rank_key'])

    def test_cumulative_tardiness_and_timeout(self):
        self.assertEqual(audit.deficit([60,120,180],[60,120,180])['area_package_seconds'],0.)
        a=audit.deficit([60,120,180],[120,180,240])
        self.assertEqual(a,dict(area_package_seconds=3.,peak_packages=1,unresolved_at_horizon=0))
        b=audit.deficit([60,120,180],[180,240,300])
        self.assertEqual((b['peak_packages'],b['area_package_seconds']),(2,6.))
        with self.assertRaises(ValueError):
            audit.deficit([60,120,180],[60,120,310*60])


@unittest.skipUnless((audit.RUN/'study/receipt.json').exists(),'Requires both native receipts')
class Completed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=audit.verify()
        first=audit.NEW/'reference/native/server'
        cls.config=audit.read(first/'resolved_cell_config.json')
        cls.poses=list(audit.rows(first/'part_trace.jsonl'))

    def test_two_verified_negative_scores(self):
        self.assertEqual(self.report['fresh_receipt_sha256'],audit.FRESH)
        self.assertEqual(self.report['archive_manifest_sha256'],audit.OLD_PIN)
        self.assertEqual(self.report['physical_runs_started_by_auditor'],0)
        for name,expected,lead in [('fresh',156,31),('original',155,30)]:
            p=self.report[name]
            self.assertEqual(p['raw_decisions'],620)
            self.assertEqual(p['scored_decisions'],618)
            self.assertEqual(p['outcome'],dict(status='COMPLETE',reference=0,candidate=1,excess=1,
                                               first_incremental=expected))
            self.assertFalse(p['eligible'])
            self.assertEqual(p['development']['reasons'],['FALSE_STARTS','OCCUPANCY'])
            self.assertAlmostEqual(p['development']['rate'],18000/581)
            self.assertAlmostEqual(p['development']['occupancy'],15/581)
            self.assertEqual(p['detector'][1]['leads'],[lead])
            self.assertEqual([x['observed_tardiness_s'] for x in p['arms']['case']['jobs']],[0,3,0])
            self.assertIsNone(p['formal_rank'])

    def test_reference_deadline_and_propagation(self):
        test=self.report['fresh']
        jobs=test['arms']['case']['jobs']
        self.assertEqual([r['physical_export_tick'] for r in jobs],[4250,9489,13835])
        self.assertEqual([r['birth_tick'] for r in jobs],[7,4812,10051])
        self.assertAlmostEqual(jobs[1]['physical_elapsed_s'],77.95)
        self.assertAlmostEqual(test['shifts'][2]['birth_shift_s'],802/60)
        self.assertAlmostEqual(test['shifts'][2]['elapsed_service_shift_s'],-3/60)
        self.assertAlmostEqual(test['shifts'][2]['stable_export_shift_s'],799/60)
        plans=test['diagnostic_schedules']
        for name in ('fixed_72_45_s','sensitivity_75_s','same_reference_birth_deadlines'):
            self.assertEqual(plans[name]['new_misses'],[2,3])
        self.assertEqual(plans['case_observed_reference_lateness_s'],[-5,2,1])
        fixed=plans['fixed_72_45_s']
        self.assertEqual(fixed['due_ticks'],[4500,8847,13194])
        self.assertAlmostEqual(fixed['case_deficit']['area_package_seconds'],1283/60)
        self.assertEqual(fixed['case_deficit']['unresolved_at_horizon'],0)
        self.assertEqual(fixed['additional_missing_at_plan_end'],1)

    def test_reject_pose_gaps_and_clock_drift(self):
        with self.assertRaises(ValueError):
            audit.channel(self.poses[:20]+self.poses[30:],self.config)
        altered=[{**self.poses[0],'global_time_s':0.}]+self.poses[1:]
        with self.assertRaises(ValueError):
            audit.channel(altered,self.config)

    def test_preserve_material_identity(self):
        ref=self.report['fresh']['arms']['reference']['jobs']
        wrong=deepcopy(self.report['fresh']['arms']['case']['jobs'])
        wrong[1]['items']=wrong[0]['items']
        with self.assertRaises(ValueError):
            audit.timing(ref,wrong)
        block=[p for p in self.poses if p['job_id']=='job-000066']
        self.assertEqual(audit.witness(block,self.config)[0],4340)
        for changed in ([{**r,'process_complete':False} for r in block],
                        [{**r,'held_objects':[]} for r in block],block[:50],
                        [{**r,'part_velocity':[1.,2.,3.]} for r in block]):
            with self.assertRaises(ValueError):
                audit.witness(changed,self.config)


if __name__=='__main__':
    unittest.main(verbosity=2)
