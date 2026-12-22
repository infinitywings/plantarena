"""Negative controls and sealed, optional, stdlib-only review of the fixed recordings."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('fixed_review', ROOT/'setup/review_fixed_inputs.py')
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)


class Accounting(unittest.TestCase):
    def test_no_lookahead_or_detector_execution(self):
        water = [7.5]*32
        water[29] = 2.
        water[30] = 7.46875  # Decline of 0.03125, below 0.005 times 12 m3.
        water[31] = 7.25
        self.assertEqual(review.witness('rolling', water, 12.0, False), {31})
        self.assertEqual(review.witness('inventory', water, 12.0, False), {29})
        tasks = [1]*9+[0]+[1]*21
        self.assertEqual(review.witness('inventory', tasks, 1, True), {29, 30})
        self.assertEqual(review.witness('rolling', tasks, 1, True), set(range(19,31)))
        with self.assertRaises(ValueError):
            review.witness('custom', tasks, 1, True)

    def test_corrupt_clock_type_or_missing_decision(self):
        rows = [[i,i,0.] for i in range(3)]
        header = dict(scale=12.,unit='m3')
        for damaged in (rows[:-1], [rows[0],rows[0],rows[2]], [[0,0,False],*rows[1:]],
                        [[0,0,1.],*rows[1:]], [[0,1,0.],*rows[1:]]):
            with self.assertRaises(ValueError):
                review.positives(damaged,[1.,2.,3.],'quiet',header)

    def test_one_tick_bridge_and_clean_exclusion(self):
        args = ({0,1,3,7,10,12,15,25,28},1,31,[[10,25,15]],[[6,9]])
        a = review.measure('case', *args)
        self.assertEqual(a['starts'], [1,7,10,15,25,28])
        self.assertEqual((a['hits'],a['duplicates'],a['leads'],a['timely']), (1,1,[5],1))
        self.assertEqual((a['clean'],a['false_starts'],a['occupied'],a['late_starts']), (12,3,4,1))
        b = review.measure('reference', *args)
        self.assertEqual((b['clean'],b['false_starts'],b['consequential']), (27,5,0))

    def test_exact_start_no_lead_and_censored_end(self):
        x = review.measure('case', {40,85,90},1,100,[[20,None,40]],[])
        self.assertEqual((x['timely'],x['hits'],x['leads'],x['late_starts']), (0,1,[0],2))
        self.assertEqual(x['clean'], 19)
        a = review.measure('case', set(range(1,100)),1,100,[[20,None,40]],[])
        self.assertEqual(a['hits'],0)
        self.assertEqual(a['occupied'],19)

    def test_threshold_equality_and_unavailable_coverage(self):
        arm = dict(clean=1800, false_starts=1, occupied=36, required=2000, valid=2000, consequential=1)
        other = dict(arm, false_starts=0)
        self.assertEqual(review.gates([arm,other]), [])
        self.assertEqual(review.gates([arm,dict(other,clean=1799)]), ['FALSE_STARTS','OCCUPANCY'])
        self.assertEqual(review.gates([dict(arm,consequential=0),dict(other,valid=1999,consequential=0)]),
                         ['COVERAGE','NO_EVENTS'])

    def test_silent_seconds_differ_from_wholly_silent_bins(self):
        flow = dict(reference=[.004]*3600, case=[.004]*3600, demand_m3_s=.004)
        flow['case'][360:380] = [.003]*20
        result = review.service(dict(flow=flow, physical=dict(first_incremental=360, excess=.02),
                                     events=[[360,1800,360]]), {360,362,1855})
        self.assertEqual((result['qualifying_s'],result['silent_s'],result['active_s']), (20,18,2))
        self.assertAlmostEqual(result['wholly_silent_excess_L'],10.)
        self.assertEqual(result['warning']['classification'], 'at_onset')

    def test_overlap_veto_includes_header_free_raw_values(self):
        def cell(n):
            return dict(physical_id=str(n), control_group=n, status='verified', header=dict(scale=n),
                        values=dict(reference=[n], case=[n+1]), native_sha256=dict(reference=n,case=n+1))
        a,b = cell(1),cell(3)
        review.partitions([a],[b])
        for k in ('physical_id','control_group','values','native_sha256'):
            modified = dict(b)
            modified[k] = a[k]
            with self.subTest(k=k), self.assertRaises(ValueError):
                review.partitions([a],[modified])

    def test_reordered_inputs_hidden_rank_and_unavailable_cost(self):
        rows = [dict(end=310,warmup=1,status='verified'),dict(end=3600,warmup=60,status='withheld')]
        self.assertEqual(review.cost(rows),dict(episodes=2,sim_ticks=620,scored=618,model_calls=0))
        with self.assertRaises(ValueError):
            review.same(rows[::-1], rows, 'schedule')
        altered = deepcopy(rows)
        altered[0]['rank'] = 1
        with self.assertRaises(ValueError):
            review.same(altered, rows, 'summary')

    def test_positive_gap_ignores_early_exports(self):
        self.assertEqual(review.deficit([5,10,15],[4,12,17],20),
                         dict(area_package_ticks=4,peak_packages=1,end_packages=0,last_clear_tick=17))


@unittest.skipUnless((review.TRIAL/'run02/receipt.json').exists(),'Requires the sealed local schedule')
class Captures(unittest.TestCase):
    def test_both_receipts_and_all_four_monitors_offline(self):
        with patch('subprocess.Popen', side_effect=AssertionError('No process launch')):
            z = review.audit()
        self.assertTrue(z['verified'])
        self.assertEqual(z['paired_attempts_per_run'],116)
        self.assertEqual(z['scored_per_run'],795432)
        self.assertEqual(z['checked_rows_per_run'],808880)
        self.assertEqual(z['repeat_non_cost_files_identical'],486)
        self.assertEqual(z['source_review']['distinct']['fixed']['raw'],dict(distinct=30,total=34))
        self.assertEqual(z['source_review']['shared_diagnostic_indices']['opaque / inventory'],[1,3,5])
        fixed = z['tracks']['fixed']['counts']
        self.assertEqual(fixed['rolling']['water']['silent_s'],14731)
        self.assertEqual(fixed['rolling']['robot']['false_starts'],5)
        self.assertEqual(fixed['quiet']['water']['eligible'],12)
        self.assertEqual(fixed['quiet']['water']['timely'],0)
        self.assertEqual(fixed['inventory']['robot']['timely_and_eligible'],1)
        self.assertIsNone(z['formal_rank'])


if __name__ == '__main__':
    unittest.main()
