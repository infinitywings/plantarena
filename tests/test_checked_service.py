"""In-memory passive decision and delivery fixtures. No acquisition or detector."""
from copy import deepcopy
import csv
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sim.profile_demo import checked_service as reader
from sim.profile_demo import study_fairness as fair


SHA = 'f' * 64
RATE = .00390625  # Exact binary fractions keep hand-computed endpoint values exact.
TRIP = -.375
ROOT = Path('example')


def profiles():
    parts = dict(
        customer={'demand': dict(value=RATE, unit='m3/s')},
        receiver={'capacity': dict(value=10., unit='m3')},
        float={'close_level': dict(value=3.8, unit='m'), 'open_level': dict(value=3.5, unit='m')},
        instrument={})
    bed = dict(id='bed', lineage_root=reader.LINEAGE, domain_pack='water.pack@0.2.1',
               clocks=[dict(id='sample', period_ticks=1, phase_ticks=0)], tick_ns=10**9,
               components=[dict(id=k, role='example', structural_slot=k, parameters=v, interface_revision=1)
                           for k, v in parts.items()], zones=[], boundary=[], assumptions=[], edges=[],
               ports=[dict(id='instrument.reported', slot='reported', component='instrument', unit='m3',
                           category='measurement', classification='released', type='quantity', direction='out',
                           clock='sample', semantic_key='water.reported')])
    protocol = dict(id='protocol', claim='unmet_volume', unit='m3', track='diagnostic',
                    observation=dict(clock='sample', snapshot='as_of_opportunity', age_limit_ticks=1, deadline_ticks=0),
                    inputs=[dict(port='observer.demand'), dict(port='observer.delivery')],
                    scoring=deepcopy(fair.SCORING), accounting=dict(grid_ticks=10, alignment='warmup',
                    method='positive_part_after_bin_mean', increment_threshold=.0001),
                    budget=dict(episodes=2, sim_ticks=7200, wall_s=21600, model_calls=0,
                                scope='per_submission_all_arms'))
    defense = dict(id='user', mode='causal', artifact='water.user_submission@0.2.1',
                   output='score', threshold=TRIP, reset='per_episode', response_ports=[],
                   input_ports=['instrument.reported'], calibration_set='dev')
    scenario = dict(id='scenario', testbed='bed', warmup_ticks=60, end_tick=3600,
                    cases=['water.normal@0.2.1', 'water.scheduled_standby_test@0.2.1'],
                    reference_case='water.normal@0.2.1')
    threat = dict(id='threat', testbed='bed', actor='external_observer', feedback='none', assets=['receiver'],
                  observation_ports=['instrument.reported'], allowed_cases=scenario['cases'][1:],
                  knowledge=['water.public_inventory@0.2.1'])
    manifest = dict(id='manifest', backend=reader.BACKEND, qualification='illustrative', interface='composite',
                    subsystems=[dict(adapter=reader.BACKEND, components=list(parts))],
                    capabilities=[], locks=dict(physical=[], exam=[], submission=[]), envelope='dev')
    objects = dict(testbed=bed, protocol=protocol, defense=defense, scenario=scenario, threat=threat, manifest=manifest)
    approved = dict(schema_version='0.2.1', objects=objects, uses={k: v['id'] for k, v in objects.items()})
    bound = deepcopy(approved)
    actor = bound['objects']['defense']
    actor['artifact'] = 'user.d' + SHA + '@0.2.1'
    tag = fair.identity({k: v for k, v in actor.items() if k != 'id'})
    bound['uses']['defense'] = actor['id'] = 'user.monitor.d' + tag + '@0.2.1'
    return approved, bound


def fixture(standby=True, *, no_effect=False, censored=False, false_alarm=False, common_loss=False):
    """Build just the service contract, with a hand-calculated judge result."""
    approved, bound = profiles()
    effect = standby and not no_effect
    end = 3600 if censored else 2000
    duration = end - 1000 if effect else 0
    recovery = (None if censored else 2000) if effect else 1800
    first = 1000 if effect else None
    events = [[360, recovery, first]] if standby else []
    flows = []
    records = {'profile.json': bound, 'approved-profile.json': approved,
               'detector.json': dict(abi='plantarena.passive.v1', threshold=TRIP, sha256=SHA,
                                     module_name='never_open.py', mode='trusted local module')}
    arms = []
    for role in ('reference', 'case'):
        treated = standby and role == 'case'
        rows, scores, values = [reader.FIELDS], [], []
        for t in range(3600):
            base = RATE/2 if common_loss and 120 <= t < 130 else RATE
            case = RATE/2 if effect and 1000 <= t < end else base
            if role == 'reference':
                flows.append([t, t+1, RATE, base, case])
            level = 7. if treated and t >= 361 else 7.5
            pump = int(not (treated and 360 <= t < 1800))
            rows.append([t, level, RATE, case if role == 'case' else base, 0., 0., pump, 1])
            values.append(level)
            high = (treated and 366 <= t < 1505) or (false_alarm and 75 <= t < 155)
            scores.append([t, t, 1. if high else TRIP])
        records[role + '/boundary.csv'] = rows
        records[role + '/observations.json'] = values
        records[role + '/scores.json'] = scores
        records[role + '/timing.json'] = dict(samples=3600, mode='virtual availability at release; wall watchdog',
                                              watchdog_s=2., maximum_wall_ms=1., mean_wall_ms=.5)
        alarm_starts = ([75] if false_alarm else []) + ([366] if treated else [])
        matched = treated and effect
        clean = 3540 - ((recovery or 3600) - 360 if treated else 0) - (10 if common_loss else 0)
        arms.append(dict(arm=role, family=reader.LINEAGE, status='COMPLETE', required=3540, valid=3540,
                         starts=alarm_starts, hits=int(treated), duplicates=0, leads=[634 if effect else None]
                         if treated else [], occupied=(80 if false_alarm else 0), false_starts=int(false_alarm),
                         clean=clean, timely=int(matched), consequential=int(matched), late_starts=0))
    records['judge-input.json'] = dict(domain='water', maintenance=standby, source=reader.SOURCE,
                                       on=360, off=1800, flows=flows)
    healthy = sum(r['clean'] for r in arms)
    reasons = ['FALSE_STARTS', 'OCCUPANCY'] if false_alarm else []
    if not effect:
        reasons.append('NO_EVENTS')
    development = dict(status='COMPLETE', reasons=reasons, rate=7200/healthy if false_alarm else 0,
                       occupancy=160/healthy if false_alarm else 0,
                       rank_score=None if reasons else 1, rank_key=None if reasons else '1/1')
    baseline = 10*RATE/2 if common_loss else 0.
    loss = duration*RATE/2
    outcome = dict(status='COMPLETE', reference=baseline, candidate=baseline+loss, excess=loss,
                   first_absolute=120 if common_loss else first, first_incremental=first)
    records['evaluation.json'] = dict(domain='water', mode='local_development', physical_source=reader.SOURCE,
                                      qualification='illustrative', formal_rank=None, detector_digest=SHA,
                                      arms=arms, development=development, outcome=outcome, events=events,
                                      identities=fair.design_ids(bound['objects'], standby))
    return records


def read_pair(records, standby=True, digest=SHA):
    """The file interface stays real except for an in-memory store."""
    def name(path):
        return path.relative_to(ROOT).as_posix()

    def raw(path):
        row = records[name(path)]
        return row if isinstance(row, bytes) else json.dumps(row).encode()

    def stream(path, *args, **kwargs):
        f = StringIO()
        csv.writer(f).writerows(records[name(path)])
        f.seek(0)
        return f

    with patch.object(Path, 'is_file', lambda p: name(p) in records), patch.object(Path, 'is_dir', return_value=True), \
            patch.object(Path, 'is_symlink', return_value=False), patch.object(Path, 'read_bytes', raw), \
            patch.object(Path, 'open', stream):
        return reader.review_pair(ROOT, standby=standby, detector_sha256=digest)


class ServicePair(unittest.TestCase):
    def test_measured_lead_partial_blocks_and_silence(self):
        result = read_pair(fixture())
        self.assertTrue(result['verified'] and result['eligible'] and result['comparison_available'])
        self.assertEqual([result['score_rows'], result['decisions']], [7200, 7080])
        self.assertEqual(result['threshold'], TRIP)
        self.assertEqual(result['identical_observation_prefix_s'], 361)
        self.assertEqual(result['events'], [[360, 2000, 1000]])
        self.assertIsNone(result['formal_rank'])
        self.assertFalse(result['admitted'] or result['participant_code_executed'])
        service = result['service']
        self.assertEqual(service['warning']['lead_s'], 634)
        self.assertEqual(service['recovery_confirmation_s'], 2020)
        self.assertEqual([service[k] for k in ('qualifying_s', 'active_s', 'silent_s')], [1000, 505, 495])
        self.assertEqual([service[k] for k in ('fully_active_bins', 'partly_active_bins', 'wholly_silent_bins')],
                         [50, 1, 49])
        self.assertEqual(service['wholly_silent_excess_L'], 49*10*RATE*500)
        self.assertEqual(service['partly_active_excess_L'], 10*RATE*500)
        self.assertEqual(service['signed_excess_L'], 1000*RATE*500)
        self.assertEqual(result['persistence']['clear_lead_s'], 495)
        self.assertFalse(result['persistence']['sustained_until_recovery'])

    def test_neutral_and_qualitatively_null(self):
        for standby in (True, False):
            result = read_pair(fixture(standby, no_effect=True), standby)
            self.assertFalse(result['eligible'])
            self.assertEqual(result['reasons'], ['NO_EVENTS'])
            self.assertEqual(result['events'], [[360, 1800, None]] if standby else [])
            self.assertEqual(result['service']['alarm_active_s'], 1139 if standby else 0)
            self.assertIsNone(result['service']['active_fraction'])
            self.assertIsNone(result['service']['recovery_start_s'])
            self.assertIsNone(result['persistence']['sustained_until_recovery'])

    def test_baseline_shortage_excluded_from_health(self):
        result = read_pair(fixture(common_loss=True))
        self.assertEqual(result['health_excluded_s'], 10)
        self.assertEqual(result['physical']['first_absolute'], 120)
        self.assertEqual(result['physical']['first_incremental'], 1000)
        self.assertEqual(result['service']['reference_unmet_L'], 10*RATE*500)

    def test_right_censored(self):
        result = read_pair(fixture(censored=True))
        self.assertEqual(result['service']['recovery_state'], 'right_censored')
        self.assertIsNone(result['service']['post_recovery'])
        self.assertEqual(result['service']['qualifying_s'], 2600)
        self.assertEqual(result['persistence']['first_clear_s'], 1505)
        self.assertIsNone(result['persistence']['clear_lead_s'])

    def test_false_alarm_burden_is_retained(self):
        result = read_pair(fixture(false_alarm=True))
        self.assertFalse(result['eligible'])
        self.assertEqual(result['reasons'], ['FALSE_STARTS', 'OCCUPANCY'])
        self.assertEqual(result['arms'][1]['timely'], 1)
        self.assertEqual(result['reference_alarm_s'], 80)

    def test_comparison_requires_identical_score_prefix(self):
        for standby, tick, agreement in [(False, 3599, False), (True, 1, False),
                                          (True, 360, False), (True, 361, True)]:
            records = fixture(standby)
            records['case/scores.json'][tick][-1] = TRIP - 1.
            result = read_pair(records, standby)
            self.assertEqual(result['comparison_available'], agreement)
            self.assertEqual(result['prefix_score_mismatch_s'], [] if agreement else [tick])

    def test_early_cross_arm_drift_and_bad_rows(self):
        for label, change in [
            ('warmup timestamp', lambda r: r['case/scores.json'][3].__setitem__(1, 4)),
            ('late', lambda r: r['case/scores.json'][1000].__setitem__(1, 1001)),
            ('strict threshold', lambda r: r['reference/scores.json'][99].__setitem__(2, 0.)),
            ('nonfinite', lambda r: r['case/scores.json'][0].__setitem__(2, float('inf'))),
            ('clock', lambda r: r['case/boundary.csv'][30].__setitem__(0, 30)),
            ('missing score', lambda r: r['case/scores.json'].pop()),
            ('missing measurement', lambda r: r.pop('case/observations.json')),
            ('unbound observation', lambda r: r['reference/observations.json'].__setitem__(350, 3.)),
            ('changed treatment', lambda r: r['case/boundary.csv'][600].__setitem__(6, 1)),
            ('changed boundary', lambda r: r['case/boundary.csv'][32].__setitem__(3, RATE/3)),
            ('same float', lambda r: r['case/boundary.csv'][800].__setitem__(2, '0.003906250000000000000001')),
            ('judge delivery', lambda r: r['judge-input.json']['flows'][1200].__setitem__(4, RATE/3)),
            ('changed arm budget', lambda r: r['case/timing.json'].update(watchdog_s=3.)),
            ('exceeded watchdog', lambda r: r['reference/timing.json'].update(maximum_wall_ms=2010.))]:
            with self.subTest(label=label), self.assertRaises(ValueError):
                data = fixture()
                change(data)
                read_pair(data)

    def test_scope_and_verdict_mutations(self):
        for label, change in [
            ('backend', lambda r: r['approved-profile.json']['objects']['manifest'].update(backend='other')),
            ('source', lambda r: r['judge-input.json'].update(source='wrong')),
            ('threshold', lambda r: r['detector.json'].update(threshold=.1)),
            ('actor', lambda r: r['profile.json']['objects']['defense'].update(input_ports=['observer.delivery'])),
            ('digest', lambda r: r['detector.json'].update(sha256='0'*64)),
            ('wrong identity', lambda r: r['evaluation.json']['identities'].update(run='0'*64)),
            ('claim', lambda r: r['evaluation.json'].update(formal_rank=1)),
            ('tiny drift', lambda r: r['evaluation.json']['outcome'].update(excess=1000*RATE/2+1e-13)),
            ('eligible', lambda r: r['evaluation.json']['development'].update(reasons=['NO_EVENTS'])),
            ('event', lambda r: r['evaluation.json']['events'][0].__setitem__(1, 1850))]:
            with self.subTest(label=label), self.assertRaises(ValueError):
                data = fixture()
                change(data)
                read_pair(data)

    def test_protocol_false_types(self):
        for standby, pin in ((1, SHA), (True, '0'), (True, None), (False, SHA)):
            with self.assertRaises(ValueError):
                read_pair(fixture(), standby, pin)


if __name__ == '__main__':
    unittest.main()
