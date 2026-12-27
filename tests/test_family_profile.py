"""Exercise intake and schema projection only. No solver or participant."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import json
import unittest

from sim.profile_demo import bridge, family_profile as family
from sim.profile_demo.study_fairness import identity
from sim.profile_demo.water_structure import _reachable


EN = ('Monitor water delivery through a pump, two parallel filters and a 12 m3 tank. '
      'Two customers share total demand of 4 L/s equally. The reserve joins before the filter.')
ZH = ('监测供水系统的水量是否异常。有一个水泵、两个并联过滤器和一个12立方米的储水罐。'
      '两个用户平均分摊总需求每秒4升。备用水源接在过滤器上游。')


def plan(brief='Water delivery.', **opts):
    return family.plan(dict(brief=brief, **opts))


class Family(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = plan()
        cls.two = plan(EN)
        cls.full = plan(alternatives=True)

    def test_original_words_and_unit_conversions(self):
        left = self.two
        right = plan(ZH)
        for record, brief in ((left, EN), (right, ZH)):
            self.assertEqual(record['status'], 'ready')
            self.assertEqual(record['request']['brief'], brief)
            self.assertEqual(record['cells'][0]['profile']['brief'], brief)
            self.assertEqual(record['cells'][0]['spec'], dict(filters=2, outlets=2, join='upstream',
                             capacity_m3=12., demand_lps='4', split='equal'))
            for edit in record['projection']['count_edits']:
                self.assertEqual(record['projection']['normalized'][edit['start']:edit['end']], edit['text'])
        self.assertNotEqual(left['plan_id'], right['plan_id'])
        self.assertEqual(right['flow_conversion']['rewrites'][0]['proof']['decimal_lps'], '4')
        for key in ('nodes', 'links', 'control', 'solver'):
            self.assertEqual(left['cells'][0]['graph'][key], right['cells'][0]['graph'][key])

    def test_singular_baseline(self):
        singular = self.base['cells'][0]
        self.assertEqual(singular['spec'], dict(filters=1, outlets=1, join='downstream',
                         capacity_m3=12., demand_lps='4', split='equal'))
        self.assertTrue(all(a['uncertain'] for a in self.base['assumptions']))
        default = bridge.plan(self.base['bridge_request'])['executable']['downstream']['base']
        self.assertEqual(singular['bridge_profile_sha256'], identity(default['profile']))
        for field in ('nodes', 'links', 'control', 'solver', 'public'):
            self.assertEqual(singular['graph'][field], default['typed_graph'][field])

    def test_bounded_cartesian_layouts_and_quantity_axis(self):
        self.assertEqual(self.full['scheduled'], 40)
        variants = self.full['cells']
        self.assertEqual(len({identity(c['spec']) for c in variants}), 40)
        self.assertEqual(len({c['profile']['id'] for c in variants}), 40)
        counts = [(c['spec']['join'], c['spec']['filters'], c['spec']['outlets']) for c in variants[:8]]
        self.assertEqual(counts, [(j, f, o) for j in ('downstream', 'upstream') for f in (1, 2) for o in (1, 2)])
        self.assertTrue(all(c['spec']['capacity_m3'] == 12 or c['spec']['demand_lps'] == '4' for c in variants))
        single = plan('Water delivery. One customer and one filter. Tank capacity is unknown.',
                      demand_lps=4, alternatives=True)
        self.assertEqual(single['scheduled'], 6)
        self.assertEqual(single['explicit_unknowns'][0]['field'], 'capacity_m3')

    def test_order_connectivity_and_demand(self):
        for c in self.full['cells'][:8]:
            g, s = c['graph'], c['spec']
            nodes = {n['id']: n for n in g['nodes']}
            links = {e['id']: e for e in g['links']}
            customers = ['CUSTOMER', 'CUSTOMER2'][:s['outlets']]
            filters = ['FILTER', 'FILTER2'][:s['filters']]
            self.assertEqual(list(nodes), ['SOURCE', 'PUMP_OUT', 'MANIFOLD'] + customers + ['BUFFER', 'RESERVE', 'ENTRY'])
            self.assertEqual(list(links), ['PUMP'] + filters + ['OUTLET', 'OUTLET2'][:s['outlets']]
                             + ['RESERVE_PIPE', 'RETURN', 'BUFFER_PIPE', 'CV_IN'])
            self.assertEqual(g['judge']['nodes'], customers)
            self.assertEqual(g['judge']['bin_s'], 10)
            self.assertEqual(g['solver']['model'], 'PDD')
            self.assertEqual(nodes['BUFFER']['parameters']['capacity']['value'], s['capacity_m3'])
            self.assertEqual(g['control']['case_off_s'], [360, 1800])
            self.assertEqual(sum(Fraction(str(nodes[k]['parameters']['demand']['value'])) for k in customers),
                             Fraction(s['demand_lps'])/1000)
            for inlet in ('SOURCE', 'RESERVE', 'BUFFER'):
                self.assertTrue(set(customers) <= _reachable(g['links'], inlet))
            no_filters = [e for e in g['links'] if e['id'] not in filters]
            self.assertNotIn('CUSTOMER', _reachable(no_filters, 'SOURCE'))
            self.assertEqual('CUSTOMER' in _reachable(no_filters, 'RESERVE'), s['join'] == 'downstream')
            for k in filters:
                self.assertEqual(links[k], dict(links['FILTER'], id=k))

    def test_private_witnesses_and_ownership(self):
        for c in self.full['cells'][:8]:
            family.SCHEMA.validate(c['profile'])
            self.assertEqual(c['profile']['schema_version'], '0.2.1')
            obj = c['profile']['objects']
            bed = obj['testbed']
            self.assertEqual(obj['manifest']['backend'], family.BACKEND)
            self.assertEqual(obj['defense']['threshold'], .5)
            self.assertEqual(obj['protocol']['budget']['wall_s'], 300)
            self.assertEqual(obj['protocol']['split'], 'water.transparent_development@0.9.0')
            self.assertEqual(obj['threat']['actor'], 'external_observer')
            self.assertEqual(obj['threat']['history_ticks'], 100)
            self.assertEqual(obj['defense']['input_ports'], ['instrument.reported'])
            self.assertEqual(obj['threat']['observation_ports'], ['instrument.reported'])
            ports = {p['id']: p for p in bed['ports']}
            self.assertEqual([k for k, p in ports.items() if p['classification'] == 'released'],
                             ['instrument.reported'])
            self.assertEqual(len(obj['protocol']['inputs']), 2*c['spec']['outlets'])
            for p in obj['protocol']['inputs']:
                self.assertEqual(ports[p['port']]['classification'], 'judge')
            for k, p in ports.items():
                if p['category'] in ('material', 'witness'):
                    self.assertEqual(sum(k in (e['from'], e['to']) for e in bed['edges']), 1)
            for assumption in bed['assumptions']:
                value = bed
                for key in assumption['path'][1:].split('/'):
                    value = value[int(key) if key.isnumeric() else key]
                self.assertLessEqual(assumption['range'][0], value)
                self.assertGreaterEqual(assumption['range'][1], value)

    def test_conflicts_ambiguity_and_negation(self):
        for clause in ('Two filters.', 'Parallel filters.', 'One or two parallel filters.',
                       'Maybe use two parallel filters.', 'Two parallel filters or a single line.',
                       'Two customers share demand of 4 L/s equally.', 'Two customers. Total demand is 4 L/s.',
                       'Two customers. Demand per customer is 4 L/s.', 'Not two parallel filters.',
                       'Two parallel filters and one filter.', 'Two customers with 4 L/s each.',
                       'Two parallel filters. Demand 4 L/s and 5 L/s.', 'Two customers split equally. '
                       'Total tank capacity 12 m3. Customer demand 4 L/s.'):
            with self.subTest(clause=clause):
                self.assertEqual(plan('Water delivery. '+clause)['status'], 'needs_input')
        for clause in ('两个过滤器。', '双过滤器。', '两个用户各需每秒4升。', '两个用户均分需求每秒4升。',
                       '两个用户。总需求每秒4升。', '一个或两个并联过滤器。'):
            with self.subTest(clause=clause):
                self.assertEqual(plan('供水。'+clause)['status'], 'needs_input')
        for opts in (dict(filters=1), dict(outlets='both'), dict(capacity_m3=10),
                     dict(demand_lps=5), dict(reserve_join='downstream')):
            self.assertEqual(plan(EN, **opts)['status'], 'needs_input')

    def test_unsupported_and_malformed(self):
        for brief in ('Water quality monitoring.', 'Water delivery. Two filters in series.',
                      'Robot handoff.', 'Water delivery. Three parallel filters.',
                      'Water delivery. Two pumps.', '供水。两个过滤器串联。', '供水。两个用户需求不同。'):
            with self.subTest(brief=brief):
                self.assertEqual(plan(brief)['status'], 'unsupported')
        for request in (None, {}, {'brief': ' '}, {'brief': 'Water delivery.', 'hold_s': 3},
                        *[dict(brief='Water delivery.', **opts) for opts in (
                            dict(demand_lps=None), dict(filters=False), dict(outlets=1.0),
                            dict(capacity_m3=True), dict(filters=3), dict(alternatives=1),
                            dict(reserve_join='other'), dict(capacity_m3=17), dict(demand_lps=7),
                            dict(outlets=2, demand_lps='4.00000000001'))]):
            result = family.plan(request)
            self.assertNotEqual(result['status'], 'ready')
            self.assertTrue(result['question'])
            self.assertNotIn('cells', result)

    def test_exact_rate_and_roundtrip(self):
        p = plan('Water delivery. Two customers share total demand equally.', filters=2,
                 demand_lps=Decimal('3.97137'), capacity_m3='11.5')
        self.assertEqual(p['status'], 'ready')
        c, = p['cells']
        self.assertEqual(c['spec']['demand_lps'], '3.97137')
        self.assertEqual(c['graph']['nodes'][3]['parameters']['demand']['value'], .001985685)
        self.assertEqual(family.approve(json.loads(json.dumps(p))), p)
        extra = plan(outlets=2, demand_lps='4.0000000001')
        customer = extra['cells'][0]['graph']['nodes'][4]
        self.assertEqual(customer['parameters']['demand']['value'], .00200000000005)

    def test_reject_modified_profiles_graphs_and_forged_claims(self):
        for key in ('demand', 'geometry', 'threshold', 'spec'):
            altered = deepcopy(self.two)
            c = altered['cells'][0]
            if key == 'demand':
                c['graph']['nodes'][4]['parameters']['demand']['value'] = .004
            elif key == 'geometry':
                c['graph']['links'][2]['to'] = 'CUSTOMER'
            elif key == 'spec':
                c['spec']['outlets'] = 1
            else:
                c['profile']['objects']['defense']['threshold'] = .4
            altered['plan_id'] = identity({k:v for k,v in altered.items() if k != 'plan_id'})
            with self.assertRaises(ValueError):
                family.approve(altered)
