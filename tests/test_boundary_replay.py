"""Hand-written selector transcripts. No acquisition or producer dependencies."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest

verify = runpy.run_path(str(Path(__file__).resolve().parents[1]/'sim/profile_demo/boundary_replay.py'))['verify']

WATER = 'water.scheduled_standby_test@0.2.1'
ROBOT = 'robot.inspection_pickup_hold@0.2.1'
PORT = 'instrument.reported'
# seed 0, ordinals 0..3. Sorted order is B,D,A,C.
A = '830793b3b0ce4dde0bfd1231'
B = '448194c3291247ba75e7dc9f'
C = 'db4ff0172aaf13fe3a77e194'
D = '45ac12954e9ce973b77944bc'


def cell(join, scale=1):
    robot = join == 'handoff'
    size = 4 if robot else 62
    ref = [0]*size if robot else [5.]*size
    case = [1, 0, 0, 1] if robot else [6.]*60+[8., 7.]
    header = dict(abi='plantarena.passive.v1', port=PORT, sample_period_s=1, scale=scale,
                  semantic='inspection_fixture_occupancy' if robot else 'stored_volume',
                  unit='item' if robot else 'm3')
    return dict(domain='robot' if robot else 'water', join=join, status='verified',
                case_id=ROBOT if robot else WATER, end=size, warmup=1 if robot else 60,
                header=header, values=dict(reference=ref, case=case))


def panel():
    return [dict(cell('upstream', 10.), status='withheld', values=None),
            cell('downstream', 10.), cell('handoff'), cell('upstream', 12.), cell('handoff')]


def grant(method='first', **changes):
    base = dict(version='plantarena.boundary.policy.v1', seed=0, allowed_cases=[ROBOT, WATER],
                knowledge=[], observation_ports=[], history_ticks=0, feedback='none', method=method,
                budget=dict(episodes=4, sim_ticks=300, model_calls=0))
    return dict(base, **changes)


def turn(n, aliases, selected, ticks, *, counts=None, past=None, inventories=None):
    options = [dict(alias=a) for a in aliases]
    if inventories:
        for choice, info in zip(options, inventories, strict=True):
            choice.update(inventory=info)
    request = dict(choices=options)
    if counts is not None:
        request['coverage'] = dict(zip(aliases, counts, strict=True))
    if past is not None:
        request['history'] = dict(port=PORT, values=past)
    return dict(turn=n, request=request, selected=selected, episodes=2, sim_ticks=ticks)


def record(indices, ticks, scored, stop, *turns):
    return dict(indices=indices, episodes=2*len(indices), sim_ticks=ticks, scored=scored,
                model_calls=0, stop=stop, turns=list(turns))


def opaque():
    return record([2, 4], 16, 12, 'episodes', turn(1, [B, D, A, C], B, 8),
                  turn(2, [D, A, C], D, 8))


def trend():
    policy = grant('trend', observation_ports=[PORT], history_ticks=2, feedback='coverage',
                   budget=dict(episodes=6, sim_ticks=300, model_calls=0))
    transcript = record([2, 3, 4], 140, 16, 'episodes',
                        turn(1, [B, D, A, C], B, 8),
                        turn(2, [D, A, C], C, 124, counts=[1, 0, 0], past=[0, 1]),
                        turn(3, [D, A], D, 8, counts=[1, 0], past=[8., 7.]))
    return policy, transcript


class Replay(unittest.TestCase):
    def test_original_indices_alias_order_and_no_mutation(self):
        cells, policy, transcript = panel(), grant(), opaque()
        before = deepcopy((cells, policy, transcript))
        self.assertIs(verify(cells, policy, transcript), True)
        self.assertEqual((cells, policy, transcript), before)
        policy['allowed_cases'].reverse()
        for row in cells:
            row['scores'] = object()
            row['private_labels'] = object()
        self.assertTrue(verify(cells, policy, transcript))

    def test_coverage_and_history_grants_are_independent_of_method(self):
        policy = grant('coverage', observation_ports=[PORT], history_ticks=1, feedback='coverage')
        transcript = record([2, 1], 132, 10, 'episodes', turn(1, [B, D, A, C], B, 8),
                            turn(2, [D, A, C], A, 124, counts=[1, 0, 0], past=[1]))
        self.assertTrue(verify(panel(), policy, transcript))
        # Both grants still produce a request when first ignores them.
        transcript.update(indices=[2, 4], sim_ticks=16, scored=12)
        transcript['turns'][1].update(selected=D, sim_ticks=8)
        self.assertTrue(verify(panel(), dict(policy, method='first'), transcript))

    def test_high_scale_and_lowest_alias_tie(self):
        policy = grant('high_scale', knowledge=['scale'])
        transcript = record([3, 1], 248, 8, 'episodes',
            turn(1, [B, D, A, C], C, 124, inventories=[dict(scale=x) for x in [1, 1, 10., 12.]]),
            turn(2, [B, D, A], A, 124, inventories=[dict(scale=x) for x in [1, 1, 10.]]))
        self.assertTrue(verify(panel(), policy, transcript))
        cells = panel()
        cells[3]['header']['scale'] = 10.
        transcript['turns'][0]['request']['choices'][-1]['inventory']['scale'] = 10.
        with self.assertRaises(ValueError):
            verify(cells, policy, transcript)
        transcript['indices'] = [1, 3]
        transcript['turns'][0]['selected'] = A
        transcript['turns'][1] = turn(2, [B, D, C], C, 124, inventories=[dict(scale=x) for x in [1, 1, 10.]])
        self.assertTrue(verify(cells, policy, transcript))

    def test_trend_uses_last_closed_case_and_treats_flat_as_rising(self):
        policy, transcript = trend()
        self.assertTrue(verify(panel(), policy, transcript))
        cells = panel()
        cells[2]['values']['case'] = [1, 0, 1, 1]
        transcript['turns'][1]['request']['history']['values'] = [1, 1]
        self.assertTrue(verify(cells, policy, transcript))
        cells[3]['values']['case'][-1] = 7.000000000000001
        with self.assertRaises(ValueError):
            verify(cells, policy, transcript)

    def test_budget_filter_before_selection_and_stop_precedence(self):
        policy = grant(budget=dict(episodes=6, sim_ticks=16, model_calls=0))
        transcript = record([2, 4], 16, 12, 'ticks', turn(1, [B, D], B, 8), turn(2, [D], D, 8))
        self.assertTrue(verify(panel(), policy, transcript))
        policy['budget']['episodes'] = 4
        transcript['stop'] = 'episodes'
        self.assertTrue(verify(panel(), policy, transcript))
        policy['budget']['sim_ticks'] = 2
        self.assertTrue(verify(panel(), policy, record([], 0, 0, 'ticks')))
        policy = grant(allowed_cases=[ROBOT], budget=dict(episodes=4, sim_ticks=16, model_calls=0))
        transcript = record([4, 2], 16, 12, 'exhausted', turn(1, [B, A], B, 8), turn(2, [A], A, 8))
        self.assertTrue(verify(panel(), policy, transcript))

    def test_partial_inventory_and_history_longer_than_last_episode(self):
        cells = panel()
        policy = grant(allowed_cases=[ROBOT], knowledge=['unit', 'semantic'],
                       observation_ports=[PORT], history_ticks=100)
        info = dict(semantic='inspection_fixture_occupancy', unit='item')
        transcript = record([4, 2], 16, 12, 'exhausted',
                            turn(1, [B, A], B, 8, inventories=[info, info]),
                            turn(2, [A], A, 8, past=[1, 0, 0, 1], inventories=[info]))
        self.assertTrue(verify(cells, policy, transcript))
        transcript['turns'][0]['request']['choices'][0]['inventory']['scale'] = 1
        with self.assertRaises(ValueError):
            verify(cells, policy, transcript)

    def test_bad_grants_even_without_affordable_turns(self):
        policy = grant(budget=dict(episodes=2, sim_ticks=2, model_calls=0))
        transcript = record([], 0, 0, 'ticks')
        bad = [dict(version='old'), dict(seed=True), dict(seed=-1), dict(seed=2147483648),
               dict(allowed_cases=[]), dict(allowed_cases=[ROBOT, ROBOT]), dict(allowed_cases=['water.normal']),
               dict(knowledge=['unit', 'unit']), dict(knowledge=['status']), dict(knowledge=('scale',)),
               dict(observation_ports=[PORT]), dict(observation_ports=[PORT], history_ticks=101),
               dict(observation_ports=['sensor'], history_ticks=1), dict(history_ticks=False),
               dict(feedback='raw'), dict(method='unknown'), dict(method='high_scale'), dict(method='coverage'),
               dict(method='trend', observation_ports=[PORT], history_ticks=1), dict(extra=None)]
        for key, bad_value in [('episodes', 3), ('episodes', 130), ('episodes', 0), ('episodes', 2.),
                               ('sim_ticks', 1), ('sim_ticks', 1000001), ('sim_ticks', False),
                               ('model_calls', False), ('model_calls', 1), ('unexpected', 0)]:
            bad.append(dict(budget=dict(policy['budget'], **{key: bad_value})))
        for update in bad:
            with self.subTest(update=update), self.assertRaises(ValueError):
                verify(panel(), policy | update, transcript)
        for omitted in policy:
            with self.assertRaises(ValueError):
                verify(panel(), {k: v for k, v in policy.items() if k != omitted}, transcript)

    def test_bad_catalog_and_release_types(self):
        for cells in ([], panel()[:1], [panel()[1]], None):
            with self.assertRaises(ValueError):
                verify(cells, grant(allowed_cases=[ROBOT]), record([], 0, 0, 'exhausted'))
        for index, field, value in [(1, 'status', 'partial'), (1, 'join', 'handoff'), (1, 'case_id', ROBOT),
                                    (2, 'end', True), (2, 'warmup', True), (2, 'domain', 'other'),
                                    (1, 'header.scale', 10), (1, 'header.unit', 'item'),
                                    (2, 'header.scale', True), (2, 'header.sample_period_s', 1.),
                                    (2, 'header.other', 0), (2, 'values.reference', [0]*3),
                                    (1, 'values.case', [float('nan')]*62),
                                    (2, 'values.case', [0, 0, 0, True])]:
            cells = panel()
            obj = cells[index]
            *keys, key = field.split('.')
            for k in keys:
                obj = obj[k]
            obj[key] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify(cells, grant(), opaque())

    def test_extra_missing_repeated_and_reordered_turns(self):
        for edit in (lambda r: r['turns'].pop(),
                     lambda r: r['turns'].append(r['turns'][0]),
                     lambda r: r['turns'].reverse(),
                     lambda r: r['turns'][0]['request']['choices'].reverse(),
                     lambda r: r['turns'][1].update(selected=B),
                     lambda r: r['turns'][0]['request'].update(coverage={}),
                     lambda r: r['turns'][0]['request'].update(history={}),
                     lambda r: r['turns'][0]['request']['choices'][0].update(inventory={}),
                     lambda r: r['turns'][0].update(private=False),
                     lambda r: r['turns'][0].pop('turn'),
                     lambda r: r.update(extra=1)):
            changed = opaque()
            edit(changed)
            with self.assertRaises(ValueError):
                verify(panel(), grant(), changed)

    def test_strict_charges_history_coverage_and_types(self):
        policy, transcript = trend()
        for path, bad in [
            ('episodes', 6.), ('model_calls', False), ('scored', 140), ('sim_ticks', 16),
            ('indices', [2, 4, 3]), ('indices', (2, 3, 4)), ('stop', 'ticks'),
            ('turns.0.turn', True), ('turns.2.episodes', 1), ('turns.1.sim_ticks', 4),
            ('turns.0.selected', A), ('turns.1.request.history.values', [0, True]),
            ('turns.1.request.history.port', 'other'), ('turns.1.request.history.values', [1, 0, 1]),
            ('turns.2.request.history.values', [8, 7]), ('turns.2.request.coverage.'+D, 0),
            ('turns.2.request.coverage.'+A, False), ('turns.2.request.choices.0.alias', C),
        ]:
            changed = deepcopy(transcript)
            obj = changed
            *steps, field = path.split('.')
            for step in steps:
                obj = obj[int(step) if step.isdecimal() else step]
            obj[field] = bad
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify(panel(), policy, changed)


if __name__ == '__main__':
    unittest.main()
