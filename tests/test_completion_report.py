"""Offline tests of completion synthesis, with no runner or simulation imports."""
from __future__ import annotations
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
from sim.profile_demo import completion_report as audit

CAMP = ROOT / 'outputs/plantarena_checked_20261222/campaign01'
PINS = {
    'unspecified': 'b63eea1de6399a31b7a100012a2d9cde0ff9b62563b30c0b20f2b65fa6d38cc1',
    'precision': 'd97a590f125093b68f3e465d499a5770f166da9bb201343da4dc5d28d3943b96',
    'peak': '34d5dc7e1312acc53e205b135ae094c129f05406426393cc1e1f1b75a7aa5ddc',
    'negative_control': 'a9f124cd53ea815d57d7873adeab4fa8195156cc6ef955cb8b26715cd5413538',
    'robot': '462fa06a791601f6722f6ec1d5de7d6a604c070346dac4fd746968bcd29c01af'}
SHA = 'a' * 64


def pinned(name):
    """Replay the exact stored verified summaries. Do not execute the participant."""
    folder = CAMP / name
    hashes = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(hashes).hexdigest() != PINS[name]:
        raise ValueError('Archive receipt changed')
    source = json.loads(hashes)
    records = []
    for f in ('plan.json', 'results.json'):
        raw = (folder / f).read_bytes()
        if hashlib.sha256(raw).hexdigest() != source[f]:
            raise ValueError('Archived plan or result changed')
        records.append(json.loads(raw))
    records[1]['receipt_sha256'] = PINS[name]
    return records


def seal(plan, result):
    raw = plan['intake']
    if plan['domain'] == 'water':
        raw['plan_id'] = audit._hash([raw['version'], raw['request'], raw['candidates'], raw['explicit_unknowns']])
    else:
        raw['plan_id'] = audit._hash(raw['plan'])
    plan['plan_id'] = result['plan_id'] = audit._hash({k: v for k, v in plan.items() if k != 'plan_id'})
    return plan, result


def projected(parent):
    profile = deepcopy(parent)
    tag = audit._hash([audit.WATER, audit.RESOURCE, audit.ENGINE, parent])[:24]
    profile['id'] = f'water.checked_guard.h{tag}@0.7.0'
    o = profile['objects']
    for k in ('manifest', 'scenario', 'threat', 'protocol', 'testbed'):
        profile['uses'][k] = o[k]['id'] = f'water.checked_guard_{k}.h{tag}@0.7.0'
    o['threat']['testbed'] = o['scenario']['testbed'] = o['testbed']['id']
    o['manifest']['backend'] = audit.WATER
    o['manifest']['subsystems'][0].update(adapter=audit.WATER, resource=audit.RESOURCE)
    return profile


def synthetic():
    """A fully controlled one-factor plan. Uses no trajectories or detector."""
    budget = dict(episodes=2, sim_ticks=7200, wall_s=21600, model_calls=0, scope='per_submission_all_arms')
    request = dict(alternatives=True, threshold=.675, demand_lps=4.125)
    base = dict(status='ready', domain='water', formal_rank=None)
    raw = dict(base, version='plantarena.intake.water.v3', request=request, layout='level-guard', service='delivery',
               sensitivity={'capacity_m3': [8., 12., 16.]}, candidates=[], explicit_unknowns=[{'field': 'capacity_m3'}],
               origins={'capacity_m3': 'default', 'demand_lps': 'option'})
    plan = dict(base, version=audit.STUDY, profiles={}, intake=raw, admitted=False)
    result = dict(version=audit.STUDY, domain='water', receipt_sha256=SHA, detector_sha256=SHA,
                  status='verified', verified=True, scheduled=3, completed=3, normal_control=False,
                  source='fresh_checked_epanet23', admitted=False, formal_rank=None,
                  all_eligible=True, comparison_available=True, cells=[])
    for cap in (12., 8., 16.):
        key = 'base' if cap == 12 else 'capacity_m3_' + str(int(cap))
        variation = {} if key == 'base' else {'capacity_m3': cap}
        o = dict(manifest=dict(backend='water.epanet_level_guard@0.3.0', qualification='illustrative',
                               subsystems=[dict(components=['receiver'])]),
                 defense=dict(mode='causal', threshold=.675, input_ports=['instrument.reported'], reset='per_episode'),
                 testbed=dict(lineage_root='water.split_storage@0.3.0', tick_ns=10**9,
                              clocks=[dict(id='sample', phase_ticks=0, period_ticks=1)], assumptions=[],
                              components=[dict(id='receiver', parameters=dict(capacity=dict(value=cap, unit='m3'))),
                                          dict(id='customer', parameters=dict(demand=dict(value=.004125, unit='m3/s')))]),
                 protocol=dict(track='diagnostic', claim='unmet_volume', unit='m3', budget=deepcopy(budget),
                               scoring=deepcopy(audit.SCORING),
                               observation=dict(clock='sample', deadline_ticks=0, age_limit_ticks=1,
                                                snapshot='as_of_opportunity'),
                               accounting=dict(grid_ticks=10, alignment='warmup',
                                               method='positive_part_after_bin_mean', increment_threshold=.0001)),
                 scenario=dict(warmup_ticks=60, end_tick=3600), threat={})
        for name, value in o.items():
            value['id'] = name
        parent = dict(objects=o, uses={k: k for k in o})
        profile = plan['profiles'][key] = projected(parent)
        flow = {'lps': '4.125', 'm3_s': '0.004125'}
        raw['candidates'].append(dict(key=key, variation=variation, threshold=.675, flow=flow,
                                     assumptions=dict(capacity_m3=[cap, 'default'], demand_lps=[4.125, 'given']),
                                     budget=deepcopy(budget), profile=parent))
        metrics = dict(endpoints=3601, observations=3600, capacity_m3=cap, demand_lps=4.125, scored_seconds=3540)
        for mode, limit in [('direct', .00028317), ('binary', .001)]:
            metrics[mode+'_check'] = dict(peak_lps=0., outside=0, scored_outside=0, first_outside=None)
            metrics[mode+'_peak_lps'], metrics[mode+'_limit_lps'] = 0., limit
        s = dict(treatment_s=[360, 1800], exposure_s=3540, reference_impaired_s=0,
                 reference_first_impaired_bin_s=None, reference_unmet_L=0., case_unmet_L=cap, signed_excess_L=cap,
                 first_incremental_bin_s=1000, qualifying_intervals_s=[[1000, 2000]], alarm_intervals_s=[[700, 1500]],
                 alarm_active_s=800, alarm_right_censored=False, active_fraction=.5, active_s=500, silent_s=500,
                 qualifying_bins=100, qualifying_s=1000, wholly_silent_bins=50, fully_active_bins=50, partly_active_bins=0,
                 wholly_silent_excess_L=cap/2, partly_active_excess_L=0., fully_active_excess_L=cap/2,
                 qualifying_excess_L=cap, wholly_silent_fraction=.5, event_clear_s=2000, recovery_start_s=2000,
                 recovery_confirmation_s=2020, recovery_state='confirmed',
                 post_recovery=dict(observed_s=1600, active_s=0),
                 warning=dict(classification='early', new_alarm_s=700, lead_s=300))
        arms = [dict(arm=arm, required=3540, valid=3540, occupied=0, false_starts=0, clean=3540-1640*i,
                     starts=[700] if i else [], duplicates=0, leads=[300] if i else [],
                     hits=i, timely=i, family='water.split_storage@0.3.0', status='COMPLETE', consequential=i)
                for i, arm in enumerate(('reference', 'case'))]
        result['cells'].append(dict(
            key=key, status='verified', verified=True, backend=audit.WATER, threshold=.675, detector_sha256=SHA,
            eligible=True, reasons=[], score_rows=7200, decisions=7080, watchdog_s=2., standby=True,
            identical_observation_prefix_s=361, prefix_score_mismatch_s=[], comparison_available=True,
            physical=dict(status='COMPLETE', reference=0., candidate=cap/1000, excess=cap/1000, first_incremental=1000),
            numerical=dict(reference=dict(metrics, pumped_seconds=3600), case=dict(metrics, pumped_seconds=2160)),
            development=dict(status='COMPLETE', reasons=[], rate=0., occupancy=0., rank_score=1., rank_key='1/1'),
            flow=dict(flow, native_inputs=2, boundary_rows=7200, judge_rows=3600),
            identities=dict(physical=audit._hash(['physical', cap]), pair=audit._hash(['pair', cap]),
                            run=audit._hash(['run', cap]), family=SHA, observation=SHA,
                            defense=audit._water_detector(profile, SHA)),
            capacity_m3=cap, demand_m3_s=.004125, reference_alarm_s=0, health_excluded_s=0,
            service=s, events=[[360, 2000, 1000]], arms=arms, persistence=dict(
                sustained_until_recovery=False, at_shortage_onset=True, warning_start_s=700, first_clear_s=1500)))
    return seal(plan, result)


class Controlled(unittest.TestCase):
    def test_one_variable_deltas_and_no_input_mutation(self):
        p, r = synthetic()
        copy = deepcopy([p, r])
        report = audit.summarize(p, r)
        self.assertEqual([p, r], copy)
        self.assertEqual(report['status'], 'sensitivity')
        self.assertEqual(report['changes'], {})
        contrasts = report['factors']['capacity_m3']['contrasts']
        self.assertEqual(len(contrasts), 2)
        self.assertAlmostEqual(contrasts[0]['deltas']['incremental'], -.004)
        self.assertAlmostEqual(contrasts[1]['deltas']['incremental'], .004)
        self.assertEqual(report['unit'], 'm3')
        self.assertFalse(report['admitted'])
        self.assertIsNone(report['formal_rank'])

    def test_withheld_failure_and_no_denominator_loss(self):
        p, r = synthetic()
        r.update(status='incomplete', verified=False, all_eligible=False, completed=1, comparison_available=False)
        for idx, status in [(1, 'withheld'), (2, 'incomplete')]:
            prior = r['cells'][idx]
            row = dict(key=prior['key'], status=status, decisions=0, eligible=False, comparison_available=False)
            if idx == 1:
                row.update(reasons=dict(reference=[], case=['PRESSURE']), numerical=prior['numerical'])
            else:
                row.update(error=dict(status='incomplete', error='MissingObservation'))
            r['cells'][idx] = row
        out = audit.summarize(p, r)
        self.assertEqual(out['status'], 'unavailable')
        self.assertIsNone(out['changes'])
        self.assertEqual(out['counts'], dict(planned=3, verified=1, comparable=1, eligible=1, eligible_denominator=1,
                                             incomplete=1, withheld=1, planned_alternatives=2, available_alternatives=0))
        self.assertIsNone(out['cells'][1]['eligible'])
        self.assertIsNone(out['cells'][2]['outcome'])
        self.assertIsNone(out['factors']['capacity_m3']['changes'])
        r['cells'][1]['physical'] = r['cells'][0]['physical']
        with self.assertRaises(ValueError):
            audit.summarize(p, r)

    def test_base_prefix_mismatch_invalidates_contrasts_only(self):
        p, r = synthetic()
        r['cells'][0].update(prefix_score_mismatch_s=[100], comparison_available=False)
        r['comparison_available'] = False
        out = audit.summarize(p, r)
        self.assertEqual(out['status'], 'unavailable')
        self.assertEqual(out['counts']['verified'], 3)
        self.assertEqual(out['counts']['comparable'], 2)
        self.assertEqual(out['counts']['available_alternatives'], 0)
        self.assertTrue(out['cells'][0]['eligible'])

    def test_refuse_missing_mixed_duplicate_or_wrong_budget(self):
        for label, change in [
            ('omit', lambda x: x['cells'].pop()),
            ('duplicate', lambda x: x['cells'].__setitem__(1, x['cells'][0])),
            ('domain', lambda x: x.update(domain='robot')),
            ('source', lambda x: x.update(source='archived_isaac_ros2')),
            ('receipt', lambda x: x.pop('receipt_sha256')),
            ('plan', lambda x: x.update(plan_id='d'*64)),
            ('threshold', lambda x: x['cells'][1].update(threshold=.5)),
            ('participant', lambda x: x.update(detector_sha256='d'*64)),
            ('cell digest', lambda x: x['cells'][0].update(detector_sha256='c'*64)),
            ('watchdog', lambda x: x['cells'][1].update(watchdog_s=10.)),
            ('eligibility', lambda x: x['cells'][2].update(eligible=False)),
            ('role', lambda x: x['cells'][1]['arms'].reverse()),
            ('pool', lambda x: x['cells'][0]['development'].update(occupancy=.05)),
            ('timely', lambda x: x['cells'][0]['arms'][1].update(timely=0)),
            ('numerical', lambda x: x['cells'][0]['numerical']['case'].update(direct_limit_lps=.1)),
            ('decisions', lambda x: x['cells'][0].update(decisions=7079)),
            ('exposure', lambda x: x['cells'][0]['service'].update(active_s=499)),
            ('unearned', lambda x: x.update(admitted=True))]:
            with self.subTest(label=label), self.assertRaises(ValueError):
                p, r = synthetic()
                change(r)
                audit.summarize(p, r)

    def test_rehashed_multi_factor_and_layout_changes(self):
        for field in ['variation', 'profile', 'budget']:
            with self.subTest(field=field), self.assertRaises(ValueError):
                p, r = synthetic()
                second = p['intake']['candidates'][1]
                if field == 'variation':
                    second['variation']['demand_lps'] = 3.
                elif field == 'budget':
                    second['budget']['model_calls'] = 1
                else:
                    second['profile']['objects']['testbed']['extra_component'] = 'another_path'
                    p['profiles'][second['key']] = projected(second['profile'])
                audit.summarize(*seal(p, r))


@unittest.skipUnless((CAMP/'unspecified/receipt.json').exists(), 'Acquisition campaign unavailable')
class Campaign(unittest.TestCase):
    def test_unreported_volume_vs_real_eligibility(self):
        out = audit.summarize(*pinned('unspecified'))
        self.assertEqual(out['counts']['planned'], 5)
        self.assertEqual(out['counts']['eligible'], 4)
        self.assertEqual(out['changes']['eligible'], ['demand_lps_2'])
        self.assertEqual(out['changes']['baseline_impaired'], ['demand_lps_6'])
        self.assertEqual(out['factors']['capacity_m3']['changes'], {})
        low, high = [s['outcome'] for s in out['cells'][-2:]]
        self.assertGreater(low['incremental_L'], 0.)
        self.assertFalse(low['effect'])
        self.assertIsNone(low['active_fraction'])
        self.assertTrue(low['case_hit'])
        self.assertIsNone(low['timely'])
        self.assertEqual(high['recovery_state'], 'right_censored')
        self.assertIsNone(high['recovery_start_s'])
        self.assertGreater(high['reference_L'], 32)
        self.assertLess(high['incremental_L'], high['candidate_L'])

    def test_single_no_claim_clean_and_peak(self):
        for name in ('precision', 'negative_control', 'peak'):
            out = audit.summarize(*pinned(name))
            self.assertEqual(out['status'], 'single_completion')
            self.assertIsNone(out['changes'])
            self.assertEqual(out['factors'], {})
            if name == 'peak':
                self.assertEqual(out['cells'][0]['reasons'], ['FALSE_STARTS', 'OCCUPANCY'])
            if name == 'negative_control':
                self.assertEqual(out['cells'][0]['reasons'], ['NO_EVENTS'])
                self.assertIsNone(out['cells'][0]['outcome']['warning_lead_s'])

    def test_archive_robot_and_synthetic_live_label(self):
        p, r = pinned('robot')
        out = audit.summarize(p, r)
        self.assertTrue(out['recorded'])
        self.assertEqual(out['unit'], 'package')
        self.assertEqual(out['cells'][0]['outcome']['incremental'], 1)
        self.assertEqual(out['cells'][0]['outcome']['first_incremental_s'], 155)
        self.assertNotIn('recovery_state', out['cells'][0]['outcome'])
        self.assertEqual(out['cells'][0]['reasons'], ['FALSE_STARTS', 'OCCUPANCY'])
        # No actual live acquisition. Confirm that the result's recorded
        # source declaration is never silently relabeled by the reader.
        r['source'] = 'fresh_isaac_ros2'
        self.assertFalse(audit.summarize(p, r)['recorded'])
        r['cells'][0]['eligible'] = True
        with self.assertRaises(ValueError):
            audit.summarize(p, r)


if __name__ == '__main__':
    unittest.main()
