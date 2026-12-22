"""Read-only exposure controls on the three pinned public study artifacts."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import unittest


module = runpy.run_path(str(Path(__file__).resolve().parents[1]/'sim/profile_demo/boundary_exposure.py'))
describe = module['describe']
EVIDENCE = module['EVIDENCE']


class Exposure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = [module['_load'](EVIDENCE/name, kind)
                      for kind, name in [('plan', 'plan01.json'), ('summary', 'exam01.zip'), ('audit', 'audit01.json')]]
        cls.report = describe(*deepcopy(cls.inputs))

    def test_pins_immutable_and_json_roundtrip(self):
        before = deepcopy(self.inputs)
        args = json.loads(json.dumps(self.inputs, sort_keys=True))
        self.assertEqual(describe(*args), self.report)
        self.assertEqual(args, before)
        self.assertEqual(self.report['verified_participant_pairs'], 505)
        self.assertEqual(self.report['verified_decisions'], 3089490)
        self.assertFalse(self.report['held_out'])
        self.assertFalse(self.report['causal_effect_established'])
        self.assertFalse(self.report['admitted'])
        self.assertIsNone(self.report['formal_rank'])
        self.assertEqual(json.loads(json.dumps(self.report, allow_nan=False)), self.report)

    def test_reject_changes_to_selection_outcome_or_official_verification(self):
        for edit in (lambda p, s, a: p['config']['policies'][0].update(seed=83),
                     lambda p, s, a: p['diagnostic'][1].update(status='withheld'),
                     lambda p, s, a: s['diagnostic_01']['indices'].reverse(),
                     lambda p, s, a: s['diagnostic_02']['observations'][0]['results']['rolling'].update(eligible=1),
                     lambda p, s, a: s.pop('diagnostic_16'),
                     lambda p, s, a: a.update(verified=False),
                     lambda p, s, a: a.update(checked_decisions=0),
                     lambda p, s, a: a.update(receipt_sha256='0'*64)):
            inputs = deepcopy(self.inputs)
            edit(*inputs)
            with self.assertRaises(ValueError):
                describe(*inputs)
        with self.assertRaises(ValueError):
            module['_load'](EVIDENCE/'audit01.json', 'plan')

    def test_pool_counts_and_denominators(self):
        pool = self.report['diagnostic_population']
        self.assertEqual(pool['planned'], {'water': 16, 'robot': 3})
        self.assertEqual(pool['verified'], {'water': 14, 'robot': 3})
        self.assertEqual(pool['withheld_indices'], [15, 17])
        self.assertEqual(pool['unvisited_verified_across_all_18'], [18])
        self.assertEqual(len(self.report['schedules']), 12)
        for d in self.report['schedules'].values():
            counts = d['exposure']
            self.assertEqual(counts['pair_visits'], 4)
            self.assertEqual(counts['episodes_per_rule'], 8)
            self.assertEqual(counts['scored_all_rules'], counts['scored_per_rule']*5)
            for field in ('scheduled_pair_share', 'scored_share'):
                self.assertAlmostEqual(sum(row[field] for row in counts['domains'].values()), 1.)
            self.assertEqual(counts['scored_per_rule'],
                             sum(v['scored_per_rule'] for v in counts['domains'].values()))
            self.assertEqual(counts['releases_per_rule'],
                             sum(v['releases_per_rule'] for v in counts['domains'].values()))

    def test_observed_mix_and_repeated_pairs(self):
        for method, water, robot, distinct, groups, steps in [
                ('first', 10, 2, 9, 3, 72000), ('coverage', 9, 3, 9, 3, 65520),
                ('high_scale', 12, 0, 7, 2, 84960), ('trend', 10, 2, 9, 3, 72000)]:
            with self.subTest(method=method):
                x = self.report['by_method'][method]
                self.assertEqual(x['schedules'], 3)
                self.assertEqual(x['pair_visits'], 12)
                self.assertEqual(x['scored_per_rule'], steps)
                self.assertEqual(x['distinct_ordered_public_pairs'], distinct)
                self.assertEqual(x['distinct_physical_pairs'], distinct)
                self.assertEqual(x['distinct_coverage_groups'], groups)
                self.assertEqual(sum(x['visits_by_index'].values()), 12)
                w, r = x['domains']['water'], x['domains']['robot']
                self.assertEqual((w['pairs'], r['pairs']), (water, robot))
                self.assertEqual((w['affected'], r['affected']), (water, 0))
                self.assertAlmostEqual(r['scored_share'], robot*600/steps)
                self.assertAlmostEqual(r['scheduled_pair_share'], robot/12)
                self.assertAlmostEqual(r['pair_share_relative_to_pool'], (robot/12)/(3/17))
                self.assertEqual(w['rules']['rolling']['eligible_scored_opportunities'], water*7080)
                for name in ('rolling', 'candidate'):
                    self.assertEqual(w['rules'][name]['timely_eligible'], water)
                    self.assertEqual(w['rules'][name]['timely_eligible_per_affected'], 1.)
                self.assertEqual(w['rules']['inventory']['timely_eligible_per_affected'], 0.)

    def test_missing_domain_and_no_affected_domain_are_distinct(self):
        high = self.report['by_method']['high_scale']
        self.assertEqual(high['zero_support_domains'], ['robot'])
        self.assertEqual(high['domains']['robot']['support'], 'no_pairs')
        first = self.report['by_method']['first']
        self.assertEqual(first['zero_support_domains'], [])
        self.assertEqual(first['domains']['robot']['support'], 'no_affected_pairs')
        for x in (first, high):
            for rule in x['domains']['robot']['rules'].values():
                self.assertIsNone(rule['timely_eligible_per_affected'])
                self.assertIsNone(rule['timely_eligible_per_eligible'])
        self.assertIsNone(high['domains']['robot']['rules']['inventory']['eligible_pair_share'])
        self.assertEqual(first['domains']['robot']['rules']['inventory']['eligible_pair_share'], 0.)

    def test_overlap_and_conditioned_differences(self):
        pairs = self.report['within_seed_vs_first']
        for method, expected in [('coverage', [4, 3, 3]), ('high_scale', [1, 1, 3]), ('trend', [1, 1, 1])]:
            overall = self.report['overlap_vs_first'][method]
            self.assertEqual(overall['matched_visits'], sum(expected))
            self.assertEqual(overall['first_visits'], 12)
            self.assertEqual(overall['matched_rows_changed'], 0)
            water = overall['domains']['water']
            self.assertEqual(water['visits_delta'], water['timely_eligible_delta']['candidate'])
            for seed, n in zip(['17', '83', '241'], expected, strict=True):
                c = pairs[seed][method]
                self.assertEqual(c['matched'], n)
                self.assertEqual(len(c['shared_indices']), n)
                self.assertEqual(len(c['selector_only']), 4-n)
                self.assertAlmostEqual(c['jaccard'], n/(8-n))
                self.assertEqual(c['matched_rows_changed'], 0)
        self.assertEqual(self.report['overlap_vs_first']['high_scale']['delta_scored_per_rule'], 12960)
        self.assertEqual(pairs['241']['coverage']['selector_minus_first']['water']['pair_delta'], -1)

    def test_fixed_controls_and_extra_grants_separate(self):
        fixed = self.report['fixed']
        self.assertEqual(fixed['pair_visits'], 32)
        self.assertEqual(fixed['scored_per_rule'], 220098)
        self.assertEqual(self.report['fixed_population']['withheld_indices'], [22])
        for domain, affected in [('water', 23), ('robot', 1)]:
            d = self.report['fixed_negative_controls'][domain]
            self.assertEqual(d['quiet']['eligible'], affected)
            self.assertEqual(d['quiet']['timely_eligible'], 0)
            self.assertEqual(d['quiet']['occupied_clean_s'], 0)
            self.assertEqual(d['always']['eligible'], 0)
            self.assertEqual(d['always']['occupied_clean_s'], d['always']['clean_s'])
        extra = self.report['extra_policies']
        self.assertEqual(len(extra), 6)
        self.assertEqual(extra['water_only']['exposure']['zero_support_domains'], ['robot'])
        self.assertEqual(extra['robot_only']['exposure']['pair_visits'], 3)
        self.assertEqual(extra['short_budget']['exposure']['pair_visits'], 2)
        for name in ('extra_coverage', 'extra_history', 'extra_inventory'):
            self.assertTrue(extra[name]['unchanged_schedule_and_results'])
            self.assertTrue(extra[name]['transcript_changed'])


if __name__ == '__main__':
    unittest.main()
