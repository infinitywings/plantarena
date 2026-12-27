"""Independent offline rule controls. Does not import the producer, detector or historical judge."""
from copy import deepcopy
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
from sim.profile_demo import passive_readback as audit

WATER = 'stored_volume'
ROBOT = 'inspection_fixture_occupancy'
ROLES = ('reference', 'case')
EXAMPLE = dict(version='plantarena.passive_rules.v1',
               rules={WATER: dict(op='drop_fraction', lag=30, fraction=.005),
                      ROBOT: dict(op='occupied_for', samples=10)})
CAMP = ROOT / 'outputs/plantarena_checked_20261222/campaign01'
ROLLING = 'ffc32f1698040c6478f4a9615908af004d3727a3755260ffd8f51fb13402a298'
PINS = {
    'unspecified': 'b63eea1de6399a31b7a100012a2d9cde0ff9b62563b30c0b20f2b65fa6d38cc1',
    'precision': 'd97a590f125093b68f3e465d499a5770f166da9bb201343da4dc5d28d3943b96',
    'peak': '34d5dc7e1312acc53e205b135ae094c129f05406426393cc1e1f1b75a7aa5ddc',
    'negative_control': 'a9f124cd53ea815d57d7873adeab4fa8195156cc6ef955cb8b26715cd5413538',
    'robot': '462fa06a791601f6722f6ec1d5de7d6a604c070346dac4fd746968bcd29c01af'}


def header(semantic, scale=None):
    return dict(abi='plantarena.passive.v1', port='instrument.reported', sample_period_s=1,
                semantic=semantic, unit='m3' if semantic == WATER else 'item',
                scale=(10. if semantic == WATER else 1) if scale is None else scale)


def rows(n, high=()):
    active = set(high)
    return [[t, t, float(t in active)] for t in range(n)]


def fixture(n=200):
    spec = deepcopy(EXAMPLE)
    spec['rules'][ROBOT] = dict(op='occupied_for', samples=1)
    return dict(spec=spec, header=header(ROBOT), values={role: [0]*n for role in ROLES},
                scores={role: rows(n) for role in ROLES}, warmup=1, threshold=.5, events=[], excluded=[], grid=1)


def put_alarm(record, role, high):
    n = len(record['values'][role])
    record['scores'][role] = rows(n, high)
    active = set(high)
    record['values'][role] = [int(t in active) for t in range(n)]


class Expressions(unittest.TestCase):
    def test_lag_strict_and_bounded_combination(self):
        args = fixture(90)
        args.update(header=header(WATER, 8.), warmup=60, grid=10)
        below = dict(op='below_fraction', fraction=.5)
        drop = dict(op='drop_fraction', lag=3, fraction=.125)
        args['spec']['rules'][WATER] = dict(op='any', args=[dict(op='constant', value=0),
                                            dict(op='all', args=[below, drop])])
        x = [5.] * 90
        x[:2] = [2., 1.]  # no lag history yet
        x[59:64] = [4., 3., 3.5, 3., 1.875]
        # At 59 strict fraction equality is false. At 62 the loss is
        # exactly one litre, also false. The prior data include the warmup.
        args['values'] = dict(reference=[5.] * 90, case=x)
        args['scores']['case'] = rows(90, (60, 61, 63))
        args['events'] = [[60, None, 69]]
        out = audit.inspect(**args)
        self.assertEqual(out['identical_prefix_s'], 0)
        self.assertEqual(out['prefix_score_mismatch_s'], [])
        self.assertEqual(out['arms'][1]['starts'], [60])
        self.assertEqual(out['arms'][1]['leads'], [9])
        self.assertTrue(out['eligible'])

    def test_dwell_includes_warmup_and_resets(self):
        a = fixture(30)
        a['spec']['rules'][ROBOT] = dict(op='occupied_for', samples=3)
        a['values']['case'][:9] = [1, 1, 1, 1, 0, 1, 1, 1, 1]
        a['scores']['case'] = rows(30, [2, 3, 7, 8])
        got = audit.inspect(**a)
        self.assertEqual(got['arms'][1]['starts'], [2, 7])
        self.assertEqual(got['arms'][0]['occupied'], 0)
        self.assertEqual(got['arms'][1]['occupied'], 4)
        self.assertEqual(got['reasons'], ['FALSE_STARTS', 'OCCUPANCY', 'NO_EVENTS'])

    def test_boolean_subtree_never_loses_history(self):
        a = fixture()
        a['spec']['rules'][ROBOT] = dict(op='all', args=[dict(op='occupied_for', samples=4),
                                           dict(op='occupied_for', samples=6)])
        a['values']['case'][3:10] = [1]*7
        a['scores']['case'] = rows(200, [8, 9])
        self.assertEqual(audit.inspect(**a)['arms'][1]['starts'], [8])

    def test_depth_and_node_count_limits_apply_per_semantic(self):
        zero = dict(op='constant', value=0)
        pair = dict(op='all', args=[zero, zero])
        seven = dict(op='any', args=[pair, pair])
        fifteen = dict(op='all', args=[seven, seven])
        a = fixture()
        a['spec']['rules'] = {WATER: fifteen, ROBOT: fifteen}
        self.assertEqual(audit.inspect(**a)['reasons'], ['NO_EVENTS'])
        for expr in (dict(op='all', args=[seven, seven, zero]),
                     dict(op='all', args=[dict(op='any', args=[seven, zero]), zero])):
            with self.subTest(rule=expr), self.assertRaises(ValueError):
                a['spec']['rules'][WATER] = expr
                audit.inspect(**a)

    def test_inactive_tree_cannot_hide_an_invalid_expression(self):
        for expr in (None, [], {}, {'op': 'constant', 'value': True}, {'op': 'constant', 'value': 0.0},
                     {'op': 'constant', 'value': -1}, {'op': 'any', 'args': []},
                     {'op': 'all', 'args': [dict(op='constant', value=1)] * 5},
                     {'op': 'drop_fraction', 'lag': False, 'fraction': 1},
                     {'op': 'drop_fraction', 'lag': 121, 'fraction': .1},
                     {'op': 'drop_fraction', 'lag': 0, 'fraction': 0.},
                     {'op': 'occupied_for', 'samples': 1}, {'op': 'below_fraction', 'fraction': True},
                     {'op': 'below_fraction', 'fraction': float('nan')}, {'op': 'below_fraction', 'fraction': -1.},
                     {'op': 'below_fraction', 'fraction': 1.01}, {'op': 'any', 'args': [1, 2]},
                     {'op': 'constant', 'value': 1, 'feedback': True}, {'op': 'inspect_clock'}):
            a = fixture()
            a['spec']['rules'][WATER] = expr
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                audit.inspect(**a)

    def test_wrong_schema_types_and_malformed_release(self):
        for key, mutation in [
            ('spec', lambda x: x.update(version='v2')), ('spec', lambda x: x.update(extra=True)),
            ('spec', lambda x: x['rules'].pop(WATER)),
            ('spec', lambda x: x['rules'][ROBOT].update(samples=True)),
            ('spec', lambda x: x['rules'].update({ROBOT: dict(op='below_fraction', fraction=.1)})),
            ('header', lambda x: x.update(port='another')), ('header', lambda x: x.update(scale=1.)),
            ('header', lambda x: x.update(sample_period_s=True)), ('header', lambda x: x.update(clock='wall')),
            ('header', lambda x: x.update(unit='m3')), ('header', lambda x: x.update(semantic='other')),
            ('values', lambda x: x['case'].__setitem__(0, False)), ('values', lambda x: x['case'].__setitem__(3, 2)),
            ('values', lambda x: x['case'].__setitem__(1, 0.)), ('values', lambda x: x.update(other=[])),
            ('scores', lambda x: x['case'].pop()), ('scores', lambda x: x['reference'][0].__setitem__(2, 1.)),
            ('scores', lambda x: x['case'][1].__setitem__(2, 1)), ('scores', lambda x: x['case'][1].__setitem__(2, 0)),
            ('scores', lambda x: x['case'][2].__setitem__(1, 3)), ('scores', lambda x: x['case'][2].__setitem__(0, 1)),
            ('scores', lambda x: x['case'][3].__setitem__(2, float('nan'))),
            ('scores', lambda x: x['case'][0].__setitem__(0, False)), ('scores', lambda x: x.pop('case'))]:
            a = fixture()
            mutation(a[key])
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit.inspect(**a)

    def test_water_instrument_domain(self):
        a = fixture(90)
        a.update(header=header(WATER), grid=10, warmup=60)
        a['values'] = {k: [5.] * 90 for k in ROLES}
        a['values']['reference'][0] = -1e-5
        self.assertEqual(audit.inspect(**a)['identical_prefix_s'], 0)
        for sample in (-1.1e-5, 10.00002, 5, False, float('nan'), float('inf')):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                a['values']['reference'][0] = sample
                audit.inspect(**a)
        a['values']['reference'][0] = 5.
        for scale in (10, True, 7.999, 16.1, float('nan')):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                a['header']['scale'] = scale
                audit.inspect(**a)


class Temporal(unittest.TestCase):
    def test_censoring_duplicates_late_exclusions_and_ties(self):
        a = fixture()
        a.update(events=[[20, 100, 35], [115, None, 175]], excluded=[[10, 12], [10, 15]])
        put_alarm(a, 'case', [0, 2, 4, 11, 21, 26, 32, 34, 90, 175, 185])
        put_alarm(a, 'reference', [8, 11])
        before = deepcopy(a)
        result = audit.inspect(**a)
        self.assertEqual(a, before)
        self.assertEqual(set(result), {'arms', 'eligible', 'reasons', 'identical_prefix_s',
                         'prefix_score_mismatch_s', 'formal_rank', 'admitted'})
        self.assertIsNone(result['formal_rank'])
        self.assertFalse(result['admitted'])
        self.assertEqual(result['identical_prefix_s'], 0)
        ref, case = result['arms']
        self.assertEqual((ref['clean'], ref['occupied'], ref['false_starts']), (194, 1, 1))
        self.assertEqual(case['starts'], [2, 11, 21, 26, 32, 90, 175, 185])
        self.assertEqual((case['clean'], case['occupied'], case['false_starts']), (29, 2, 1))
        self.assertEqual((case['hits'], case['duplicates'], case['late_starts']), (2, 2, 3))
        self.assertEqual((case['consequential'], case['leads'], case['timely']), (2, [14, 0], 1))
        self.assertEqual(result['reasons'], ['FALSE_STARTS'])

    def test_unaffected_events_do_not_grant_timely_credit(self):
        a = fixture()
        a['events'] = [[20, 100, None]]
        put_alarm(a, 'case', [22])
        out = audit.inspect(**a)
        self.assertEqual(out['arms'][1]['hits'], 1)
        self.assertEqual(out['arms'][1]['leads'], [None])
        self.assertEqual(out['reasons'], ['NO_EVENTS'])
        self.assertFalse(out['eligible'])

    def test_warmup_restarts_alert_and_exposure(self):
        a = fixture(10)
        a['spec']['rules'][ROBOT] = dict(op='constant', value=1)
        a['scores'] = {role: rows(10, range(10)) for role in ROLES}
        a['excluded'] = [[1, 10]]
        out = audit.inspect(**a)
        self.assertEqual(out['reasons'], ['NO_CLEAN', 'NO_EVENTS'])
        self.assertEqual(out['arms'][0]['starts'], [1])
        self.assertEqual(out['identical_prefix_s'], 10)
        self.assertEqual(out['arms'][0]['late_starts'], 1)

    def test_exact_occupancy_and_false_start_boundaries(self):
        # A single false start in 3600 clean seconds and 72 active seconds
        # match the limits. One more positive leaves every start unchanged.
        a = fixture(1901)
        a['events'] = [[1701, None, 1710]]
        put_alarm(a, 'reference', range(1, 73))
        self.assertTrue(audit.inspect(**a)['eligible'])
        put_alarm(a, 'reference', range(1, 74))
        self.assertEqual(audit.inspect(**a)['reasons'], ['OCCUPANCY'])
        put_alarm(a, 'reference', [1, 4])
        self.assertEqual(audit.inspect(**a)['reasons'], ['FALSE_STARTS'])

    def test_window_cutoff_and_zero_lead(self):
        a = fixture()
        a['events'] = [[10, 110, 11]]
        put_alarm(a, 'case', [69])
        self.assertEqual(audit.inspect(**a)['arms'][1]['leads'], [-58])
        put_alarm(a, 'case', [70])
        self.assertEqual(audit.inspect(**a)['arms'][1]['leads'], [None])

    def test_invalid_grid_event_exposure_or_threshold(self):
        for changes in (dict(events=[[1, 4, 4]]), dict(events=[[4, 6, 3]]), dict(events=[[0, 20, None]]),
                        dict(events=[[1, None, 30], [40, 80, None]]), dict(events=[[1, 10, 5], [8, 30, 25]]),
                        dict(events=[[1, 10, True]]), dict(events=[[1, 10]]), dict(events=None),
                        dict(excluded=[[0, 14]]), dict(excluded=[[1, 201]]), dict(excluded=[[12, 12]]),
                        dict(excluded=[[1, True]]), dict(excluded=None), dict(warmup=True), dict(warmup=0),
                        dict(grid=10), dict(grid=True), dict(threshold=.49999)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                audit.inspect(**{**fixture(), **changes})
        with self.assertRaises(ValueError):
            audit.inspect(**fixture(1))


@unittest.skipUnless((CAMP/'unspecified/receipt.json').is_file(), 'Original local trial not present')
class Recorded(unittest.TestCase):
    def test_all_pinned_rolling_predictions_and_eligibility(self):
        checked = observations = scored = 0
        for name, pin in PINS.items():
            root = CAMP/name
            raw = (root/'receipt.json').read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), pin)
            files = json.loads(raw)
            def saved(path):
                data = (root/path).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), files[path])
                return data
            trial = json.loads(saved('results.json'))
            water = trial['domain'] == 'water'
            self.assertEqual(trial['detector_sha256'], ROLLING)
            for cell in trial['cells']:
                pair = cell['key'] + '/pair/' if water else 'robot/study/base/pair/'
                values = {k: json.loads(saved(pair + k + '/observations.json')) for k in ROLES}
                scores = {k: json.loads(saved(pair + k + '/scores.json')) for k in ROLES}
                events = json.loads(saved(pair + 'evaluation.json'))
                self.assertEqual(events['detector_digest'], ROLLING)
                excluded = []
                if water:
                    boundary = saved(pair+'reference/boundary.csv').decode('ascii').splitlines()
                    records = list(csv.DictReader(boundary))
                    self.assertEqual(len(records), 3600)
                    for n in range(60, 3600, 10):
                        increment = sum(Decimal(x['demand_m3_s'])-Decimal(x['delivery_m3_s'])
                                        for x in records[n:n+10])
                        if increment >= Decimal('.0001'):
                            excluded.append([n, n+10])
                result = audit.inspect(EXAMPLE, header(WATER, cell['capacity_m3']) if water else header(ROBOT),
                                       values, scores, warmup=60 if water else 1, threshold=.5,
                                       events=events['events'], excluded=excluded, grid=10 if water else 1)
                arms = [{k: v for k, v in r.items() if k != 'family'} for r in events['arms']]
                self.assertEqual(result['arms'], arms)
                self.assertEqual(result['eligible'], cell['eligible'])
                self.assertEqual(result['reasons'], events['development']['reasons'])
                self.assertEqual(result['identical_prefix_s'], cell['identical_observation_prefix_s'])
                checked += 1
                observations += sum(map(len, scores.values()))
                scored += sum(row['valid'] for row in result['arms'])
        self.assertEqual((checked, observations, scored), (9, 58220, 57258))


if __name__ == '__main__':
    unittest.main()
