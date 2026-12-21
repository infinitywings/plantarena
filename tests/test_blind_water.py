"""Control cases for setup/check_blind_water.py. No participant modules are imported."""
from copy import deepcopy
from pathlib import Path
import importlib.util
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'outputs/plantarena_blind_20261221'
spec = importlib.util.spec_from_file_location('independent_water_reader', ROOT/'setup/check_blind_water.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class Decisions(unittest.TestCase):
    def test_drawdown_threshold_and_warmup(self):
        # One drop during initialization, one later after a fresh high.
        signal = [9., 6., 9., 7.5]
        scores = [[t, t, v] for t,v in enumerate(audit.predictions('a', signal))]
        self.assertEqual(audit.alerts('a',signal,scores,start=2), {3})
        self.assertEqual(audit.metrics({100,102,105},[])['starts'],[100,105])
        threshold = 2.*.1*12.
        self.assertEqual(audit.alerts('a',[threshold,threshold/2],[[0,0,0.],[1,1,.5]],start=0),set())

    def test_b_needs_full_window(self):
        signal = [10.]*29 + [9.,8.,8.]
        self.assertEqual(list(audit.predictions('b',signal)), [0.]*30+[1.,1.])
        self.assertEqual(list(audit.predictions('b',[8.]*31))[-1],0.)

    def test_missing_duplicate_and_late(self):
        signals=[8.]*5
        good=[[i,i,0.] for i in range(5)]
        for malformed in (good[:-1],good[:4]+[good[3]],good[:4]+[[4,5,0.]],good[:4]+[[4,4,False]],
                          good[:4]+[[4,4,float('nan')]],good[:4]+[[4,4,.2]]):
            with self.assertRaises(ValueError):
                audit.alerts('a',signals,malformed,start=1)

    def test_no_optimistic_timing_credit(self):
        event=[[360,2020,1000]]
        self.assertEqual(audit.metrics({1000},event)['timely'],0)
        self.assertEqual(audit.metrics({1001},event)['late_starts'],1)
        self.assertEqual(audit.metrics({999},event)['leads'],[1])
        self.assertEqual(audit.metrics({359,360,361},event)['hits'],0)
        self.assertEqual(audit.metrics({359,360,361},event)['false_starts'],1)
        self.assertEqual(audit.metrics({2020},event)['false_starts'],1)

    def test_exact_clean_budget(self):
        quiet=dict(clean=1800,occupied=0,false_starts=0)
        paid=dict(clean=1800,occupied=72,false_starts=1,consequential=1)
        self.assertEqual(audit.pool([quiet,paid])['reasons'],[])
        self.assertEqual(audit.pool([quiet,dict(paid,occupied=73)])['reasons'],['OCCUPANCY'])
        self.assertEqual(audit.pool([quiet,dict(paid,false_starts=2)])['reasons'],['FALSE_STARTS'])
        self.assertEqual(audit.pool([quiet,dict(paid,consequential=0)])['reasons'],['NO_EVENTS'])

    def test_header_changes_input_digest(self):
        signal=[3.,2.,1.]
        self.assertNotEqual(audit.input_digest(signal,8),audit.input_digest(signal,12))
        self.assertNotEqual(audit.input_digest(signal,8),audit.input_digest(signal[::-1],8))

    def test_unobserved_recovery_and_alarm_clear_are_independent(self):
        ref=[.004]*3600
        case=ref[:960]+[.003]*2640
        outcome,events,seconds=audit.service(ref,case,4,True)
        stats=audit.account_delivery(outcome,events,set(range(660,1700)),seconds,case,4)
        self.assertEqual(events,[[360,None,960]])
        self.assertTrue(stats['service_right_censored'])
        self.assertFalse(stats['alarm_right_censored'])
        self.assertIsNone(stats['clear_before_recovery_s'])
        self.assertEqual(stats['unalarmed_in_qualifying_bins_s'],1900)
        self.assertEqual(stats['fully_silent_bins'],190)
        self.assertAlmostEqual(stats['unmet_in_fully_silent_bins_L'],1900.)

    def test_recovery_requires_two_bins_and_excludes_partial_alarm_bin(self):
        ref=[.004]*3600
        case=ref[:1790]+[.003]*10+ref[1800:1810]+[.003]*10+ref[1820:]
        outcome,events,seconds=audit.service(ref,case,4,True)
        self.assertEqual(events,[[360,1820,1790]])
        self.assertEqual(len(seconds),20)
        stats=audit.account_delivery(outcome,events,{1790},seconds,case,4)
        self.assertEqual(stats['fully_silent_bins'],1)
        self.assertAlmostEqual(stats['unmet_in_fully_silent_bins_L'],10.)
        self.assertEqual(stats['recovery_confirmation_boundary_s'],1840)

    def test_control_must_reproduce_baseline(self):
        ref=[.004]*3600
        outcome,events,seconds=audit.service(ref,ref,4,False)
        self.assertEqual((outcome['excess'],events,seconds),(0.,[],set()))
        with self.assertRaisesRegex(ValueError,'neutral arm'):
            audit.service(ref,ref[:-1]+[.003],4,False)

    def test_truncated_binary_and_wrong_order(self):
        with self.assertRaisesRegex(ValueError,'length'):
            audit.binary_rows(b'abc')
        with self.assertRaisesRegex(ValueError,'units'):
            audit.binary_rows(bytes(1211520))


@unittest.skipUnless((SOURCE/'participant_a/paired/receipt.json').is_file() and
                     (SOURCE/'participant_b/matched/receipt.json').is_file(), 'local archives required')
class OriginalRecords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=audit.reconcile(SOURCE)

    def test_denominators(self):
        self.assertEqual(self.report['totals'],dict(studies=5,pairs=15,arms=30,samples=108000,
            scored_opportunities=106200,unique_pairs=10,unique_arm_binaries=10,shared_pairs=2,
            distinct_workloads=5,distinct_consequential_pairs=4,zero_flow_seconds=0))
        self.assertFalse(self.report['admitted'])
        self.assertIsNone(self.report['formal_rank'])

    def test_exact_shared_profiles_and_coverage(self):
        outage, = [r for r in self.report['shared'] if r['maintenance']]
        self.assertEqual((outage['capacity_m3'],outage['demand_lps']),(12,4))
        self.assertEqual([outage[x]['lead_s'] for x in 'ab'],[779,1002])
        self.assertEqual(outage['a']['pooled_clean']['occupied_s'],810)
        self.assertEqual(outage['b']['service']['active_in_qualifying_bins_s'],362)
        self.assertEqual(outage['b']['service']['unalarmed_in_qualifying_bins_s'],988)
        self.assertEqual(outage['b']['service']['fully_silent_bins'],98)
        self.assertEqual(outage['b']['service']['service_recovered_bin_s'],2790)
        self.assertAlmostEqual(outage['b']['service']['unmet_in_fully_silent_bins_L'],75.72804003)
        clean, = [r for r in self.report['shared'] if not r['maintenance']]
        for who in 'ab':
            self.assertEqual(clean[who]['pooled_clean']['reasons'],['NO_EVENTS'])
            self.assertEqual(clean[who]['pooled_clean']['occupied_s'],0)

    def test_no_comparison_if_one_identity_changes(self):
        x=self.report['subjects']['a']['studies']['paired']['cells'][0]
        y=self.report['subjects']['b']['studies']['matched']['cells'][0]
        with self.assertRaisesRegex(ValueError,'different physical pairs'):
            audit.matched_cells(x,dict(y,pair_id='changed'))
        bad=deepcopy(y)
        bad['arms']['case']['reconstructed_input_sha256']='changed'
        with self.assertRaisesRegex(ValueError,'different detector inputs'):
            audit.matched_cells(x,bad)
        for key in ('hydraulic.inp','hydraulic.bin','boundary.csv','observations.json'):
            bad=deepcopy(y)
            bad['arms']['reference']['hashes'][key]='changed'
            with self.assertRaisesRegex(ValueError,'different'):
                audit.matched_cells(x,bad)

    def test_unspecified_quantity_cannot_become_explicit(self):
        c=audit.read(SOURCE/'participant_a/review01.json')['candidates'][1]
        c['profile']['objects']['testbed']['assumptions'][1]['source_kind']='brief'
        with self.assertRaisesRegex(ValueError,'explicit'):
            audit.profile_check(c,'a',c['profile']['brief'])


if __name__=='__main__':
    unittest.main(verbosity=2)
