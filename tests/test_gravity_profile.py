"""Water quantity intake and contract checks only. No model is run."""
from copy import deepcopy
from fractions import Fraction
import json
import unittest

from jsonschema import Draft202012Validator

from sim.profile_demo import gravity_profile as g
from sim.profile_demo.pilot_profile import PACK, load
from sim.profile_demo.study_fairness import identity


BRIEF = 'Monitor water delivery from an elevated tank.'
EN = 'Monitor water delivery from a 12 m3 elevated tank to two taps. Total demand is 4 L/s.'
ZH = '监测高位水箱供水，容积12立方米，两个用水点，总需求每秒4升。'


def plan(brief=BRIEF, **options):
    return g.plan(dict(brief=brief, **options))


class Gravity(unittest.TestCase):
    def assert_refused(self, request, status=None):
        result = g.plan(request)
        self.assertIn(result['status'], ('needs_input', 'unsupported'))
        if status:
            self.assertEqual(result['status'], status)
        self.assertTrue(result['question'])
        self.assertNotIn('cells', result)

    def test_bilingual_equivalence_and_provenance(self):
        expected = plan(layout='both', outlets=2, capacity_m3='12', demand_lps='4')
        self.assertEqual(expected['scheduled'], 2)
        self.assertEqual([c['spec'] for c in expected['cells']], [
            dict(layout=l, outlets=2, capacity_m3=12., demand_lps='4', split='equal')
            for l in ('direct', 'trunk')])
        for text in (EN, ZH, '一座12立方米的高位水箱向两个用水点供水。总需求每分钟240升。',
                     'Water delivery from a 12000 L water tower. Two taps. Combined demand 14.4 m³/h.',
                     '供水。高位水箱容积１２立方米，两个用户均分总需求每秒４升。无备用水源。'):
            with self.subTest(text=text):
                p = plan(text, alternatives=True)
                self.assertEqual(p['status'], 'ready', p.get('question'))
                self.assertEqual(p['request']['brief'], text)
                self.assertEqual(p['parsed']['origins']['capacity_m3'], 'brief')
                self.assertEqual(p['parsed']['origins']['demand_lps'], 'brief')
                for field in p['parsed']['spans']:
                    self.assertEqual(field['text'], p['parsed']['normalized'][field['start']:field['end']])
                for actual, target in zip(p['cells'], expected['cells'], strict=True):
                    self.assertEqual(actual['profile']['brief'], text)
                    self.assertEqual(actual['spec'], target['spec'])
                    self.assertEqual(actual['graph'], target['graph'])
                self.assertEqual(g.approve(json.loads(json.dumps(p))), p)

    def test_defaults_options_and_inference(self):
        default = plan()
        self.assertEqual(default['cells'][0]['spec'], dict(layout='direct', outlets=1, capacity_m3=12.,
                                                              demand_lps='4', split='equal'))
        self.assertTrue({'capacity_m3', 'outlets', 'layout', 'demand_lps'} <=
                        {r['field'] for r in default['assumptions'] if r['uncertain']})
        self.assert_refused(dict(brief='Water delivery.'), 'needs_input')
        self.assert_refused(dict(brief='Water delivery from a tank.', outlets=2), 'needs_input')
        chosen = plan('Water delivery.', layout='trunk')
        self.assertEqual(chosen['parsed']['origins']['elevated'], 'layout option')
        self.assertTrue(chosen['parsed']['origins']['outlets'].startswith('inferred'))
        self.assertEqual(chosen['cells'][0]['spec']['outlets'], 2)
        self.assertEqual(plan('高位水箱供水。两个用水点共用干管。')['cells'][0]['spec']['layout'], 'trunk')
        direct = plan('Delivery from an elevated water tank to two direct taps.', alternatives=True)
        self.assertEqual([c['spec']['layout'] for c in direct['cells']], ['direct'])
        self.assertEqual(plan(EN, demand_lps='4.000000')['parsed']['origins']['demand_lps'], 'brief and option')

    def test_demand_precision_and_limits(self):
        for demand, capacity in [('3.75', '10'), ('5', '16'), ('4.000001', '11.625')]:
            p = plan(demand_lps=demand, capacity_m3=capacity, outlets=2, layout='both')
            self.assertEqual(p['status'], 'ready')
            for c in p['cells']:
                self.assertEqual(c['spec']['demand_lps'], demand)
                self.assertIs(type(c['spec']['capacity_m3']), float)
                for x in c['graph']['nodes'][-2:]:
                    q = x['parameters']['demand']
                    self.assertEqual(q['unit'], 'm3/s')
                    self.assertEqual(Fraction(str(q['value'])), Fraction(demand)/2000)
        for key, val in [('demand_lps', '3.749999'), ('demand_lps', '5.01'),
                         ('capacity_m3', '9.999'), ('capacity_m3', '16.0001')]:
            self.assert_refused(dict(brief=BRIEF, **{key: val}), 'unsupported')
        for text in ('Demand is 241 L/min.', 'Demand is 4.0000001 L/s.',
                     'Tank capacity is 12.0000000000000014 m3.'):
            self.assert_refused(dict(brief=BRIEF+' '+text), 'needs_input')

    def test_refuse_unresolved_numbers_or_mismatched_options(self):
        for suffix in ('Two taps, 4 L/s each.', 'Two taps. Demand is 4 L/s.',
                       'Demand 4 L/s and 4.2 L/s.', 'Demand 4–5 L/s.', 'Demand ~4 L/s.',
                       'Tank capacity 12 m3 or 16 m3.', 'Tank capacity 12 m3 with 9.',
                       'Tank capacity 12 plus 16 m3.', 'Tank capacity 12 m3. Demand is 4.',
                       'Demand is 4 L/s per tap.', 'One or two taps.', 'Partial 50% supply.',
                       'One tap on a shared trunk.', 'Two direct taps on a common distribution trunk.',
                       '两个用户各需每秒4升。', '2个水龙头，每秒4升。', '总需求为每秒4.3升，容积不确定。'):
            with self.subTest(suffix=suffix):
                self.assert_refused(dict(brief=BRIEF+' '+suffix))
        for opts in (dict(outlets=1), dict(capacity_m3='14'), dict(demand_lps='4.5')):
            self.assert_refused(dict(brief=EN, **opts), 'needs_input')
        self.assert_refused(dict(brief=BRIEF+' Two taps with a trunk.', layout='direct'))
        self.assert_refused(dict(brief='高位水箱供水，两个用水点直连。', layout='trunk'))

    def test_refuse_unsupported_physics_or_service(self):
        for suffix in ('No supply pump.', 'Without a filter.', 'Backup supply.', 'Bypass.',
                       'Pump capacity 4 L/s.', 'Two pumps.', 'Three taps.', 'Two elevated tanks.',
                       'Monitor chloride contamination.', 'Quality monitoring.', 'Pressure.',
                       'Evaluate plate count.', 'Pump to end users.', '要求含氯量合格。',
                       'Adjust initial volume.', 'A level controller.', 'Two taps receive unequal shares.',
                       '两个高位水箱。', '水质检测。', '含备用水源。', '使用旁路。', '三个用户。', '无水泵。'):
            with self.subTest(suffix=suffix):
                self.assert_refused(dict(brief=BRIEF+' '+suffix), 'unsupported')
        for suffix in ('No reserve.', 'No backup supply.', 'Without a bypass.', '无备用水源。'):
            self.assertEqual(plan(BRIEF+' '+suffix)['status'], 'ready')

    def test_bad_options_and_types(self):
        for request in (None, [], {}, {'brief': ''}, {'brief': 'x'*4097}, {'brief': True},
                        *[dict(brief=BRIEF, **opt) for opt in (
                            dict(layout=None), dict(layout='ring'), dict(outlets=True), dict(outlets=0),
                            dict(outlets=1.0), dict(outlets=3), dict(demand_lps=4), dict(demand_lps='nan'),
                            dict(demand_lps='4e0'), dict(capacity_m3=12), dict(capacity_m3='12 m3'),
                            dict(alternatives=1), dict(reserve_join='upstream'),
                            dict(layout='both', outlets=1))]):
            self.assert_refused(request)

    def test_graph_paths_and_fixed_hydraulics(self):
        cells = plan()['cells'] + plan(EN, layout='both')['cells']
        for c in cells:
            spec, graph = c['spec'], c['graph']
            trunk = spec['layout'] == 'trunk'
            taps = ['CUSTOMER', 'CUSTOMER2'][:spec['outlets']]
            nodes = {x['id']: x for x in graph['nodes']}
            links = {x['id']: x for x in graph['links']}
            self.assertEqual(list(nodes), ['SOURCE', 'PUMP_OUT', 'BUFFER']+(['HEADER'] if trunk else [])+taps)
            self.assertEqual(list(links), ['PUMP', 'FILTER']+(['TRUNK'] if trunk else [])+
                             ['OUTLET', 'OUTLET2'][:len(taps)])
            self.assertEqual(nodes['SOURCE']['parameters']['head']['value'], 0.)
            self.assertEqual(nodes['BUFFER']['parameters'], dict(
                elevation=g.q(6., 'm'), max_level=g.q(4., 'm'), min_level=g.q(0., 'm'),
                initial_fraction=g.q(.75, '1'), capacity=g.q(spec['capacity_m3'], 'm3')))
            self.assertEqual(graph['control'], dict(sensor='BUFFER', scheduled_link='PUMP',
                case_off_s=[360, 1800], admissible_level_m=[.15, 3.9]))
            self.assertEqual(graph['solver']['model'], 'PDD')
            self.assertEqual(graph['solver']['required_pressure'], g.q(8., 'm'))
            self.assertEqual(graph['public'], dict(node='BUFFER', observable='stored_volume', unit='m3', period_s=1))
            self.assertEqual([(x['flow']['value'], x['head']['value']) for x in links['PUMP']['parameters']['curve']],
                             [(0., 11.3), (.004, 9.4), (.009, 3.)])
            self.assertEqual((links['FILTER']['from'], links['FILTER']['to']), ('PUMP_OUT', 'BUFFER'))
            for edge in links.values():
                self.assertNotEqual(edge['kind'], 'check_pipe')
                if edge['id'] != 'PUMP':
                    length, diameter, loss = {'FILTER': (15., .12, 3.), 'TRUNK': (45., .09, 0.)}.get(
                        edge['id'], (12., .12, 0.))
                    self.assertEqual(edge['parameters'], dict(length=g.q(length, 'm'), diameter=g.q(diameter, 'm'),
                                                          roughness=g.q(120, '1'), minor_loss=g.q(loss, '1')))
            predecessor = {link['to']: link['from'] for link in links.values()}
            for tap in taps:
                route = [tap]
                while route[-1] != 'SOURCE' and len(route) <= len(nodes):
                    route.append(predecessor[route[-1]])
                self.assertEqual(route, [tap]+(['HEADER'] if trunk else [])+['BUFFER', 'PUMP_OUT', 'SOURCE'])

    def test_schema_ports_and_no_controller_leak(self):
        schema = Draft202012Validator(load(PACK/'evaluation-profile.schema.json'))
        for c in plan()['cells'] + plan(EN, layout='both')['cells']:
            p = c['profile']
            schema.validate(p)
            obj = p['objects']
            bed = obj['testbed']
            self.assertEqual(p['uses'], {k:v['id'] for k, v in obj.items()})
            self.assertEqual(bed['lineage_root'], 'water.elevated_delivery@0.1.0')
            self.assertEqual(obj['manifest']['backend'], 'water.epanet23_gravity@0.1.0')
            self.assertEqual(obj['protocol']['budget'], dict(episodes=2, sim_ticks=7200, wall_s=300,
                             model_calls=0, scope='per_submission_all_arms'))
            self.assertEqual(obj['defense']['threshold'], .5)
            ports = {x['id']:x for x in bed['ports']}
            self.assertEqual([k for k, v in ports.items() if v['classification']=='released'], ['instrument.reported'])
            self.assertEqual(obj['defense']['input_ports'], ['instrument.reported'])
            self.assertEqual(obj['threat']['observation_ports'], ['instrument.reported'])
            self.assertEqual(len(obj['protocol']['inputs']), 2*c['spec']['outlets'])
            self.assertEqual(len(ports), 2*len(bed['edges'])+1)
            for edge in bed['edges']:
                a, b = ports[edge['from']], ports[edge['to']]
                self.assertEqual((a['direction'], b['direction']), ('out', 'in'))
                for key in ('category', 'unit', 'type', 'clock', 'classification'):
                    self.assertEqual(a[key], b[key])
            for a in bed['assumptions']:
                value = bed
                for k in a['path'][1:].split('/'):
                    value = value[int(k)] if k.isdecimal() else value[k]
                self.assertLessEqual(a['range'][0], value)
                self.assertGreaterEqual(a['range'][1], value)

    def test_changed_plan_cannot_be_resealed(self):
        original = plan(EN, layout='both')
        for change in (
            lambda p: p['cells'][0]['graph']['links'][1].update(to='CUSTOMER'),
            lambda p: p['cells'][0]['profile']['objects']['defense'].update(threshold=.7),
            lambda p: p['cells'][1]['graph']['control'].update(closed_link='FILTER'),
            lambda p: p['cells'][0]['graph']['control'].update(case_off_s=(360, 1800)),
            lambda p: p['cells'][1]['spec'].update(outlets=1),
            lambda p: p['assumptions'].clear(), lambda p: p['parsed']['spans'].clear(),
            lambda p: p['cells'].reverse(), lambda p: p.update(admitted=True)):
            edited = deepcopy(original)
            change(edited)
            edited['plan_id'] = identity({k:v for k,v in edited.items() if k != 'plan_id'})
            with self.assertRaises(ValueError):
                g.approve(edited)
        with self.assertRaises(ValueError):
            g.approve(plan('Water delivery.'))
