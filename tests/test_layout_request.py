"""Regression of the complete blind request and conflicting fact boundaries."""
from copy import deepcopy
from pathlib import Path
import json
import runpy
import unittest

from sim.profile_demo import layout_request as layout

ROOT = Path(__file__).resolve().parents[1]
BRIEF = '我只有一座14立方米的高位水箱，两个用水点，总需求每秒4.6升。如何监测供水异常？我不确定两个用水点之间的管路怎么接。'
EN = 'Monitor water delivery from an elevated tank to two taps. Total demand is 4.6 L/s. '
FIXTURE = ROOT/'docs/evidence/plantarena-duration-20261222'


def panel(intake):
    base = dict(outlets=2, capacity_m3=14., demand_lps='4.6',split='equal')
    cells = [dict(spec=dict(base, layout=k)) for k in ('direct','trunk')]
    return dict(panels=[dict(request=intake['effective'],cells=cells)])


class Intake(unittest.TestCase):
    def test_lossless_repeated_taps(self):
        data = layout.resolve(dict(brief=BRIEF))
        self.assertEqual(data['original'], dict(brief=BRIEF))
        self.assertTrue(data['effective']['alternatives'])
        info = data['uncertainty']
        self.assertTrue(info['inferred_alternatives'])
        self.assertEqual(info['normalized'][slice(*info['clause_span'])], info['clause'])
        self.assertEqual(info['normalized'][slice(*info['original_outlet_span'])], '两个用水点')
        self.assertEqual(info['repeated_outlets'], '两个用水点')
        layout.validate(data, panel(data))

    def test_english_and_chinese_reference(self):
        for phrase in ('I am unsure how the two taps are connected.', 'Pipe routing is unknown.',
                       'The piping layout is unspecified.'):
            data = layout.resolve(dict(brief=EN+phrase))
            self.assertTrue(data['effective']['alternatives'])
            self.assertEqual(data['effective']['brief'], EN.strip().casefold())
        data = layout.resolve(dict(brief=BRIEF.replace('两个用水点之间的管路','管路'),alternatives=True))
        self.assertFalse(data['uncertainty']['inferred_alternatives'])

    def test_unrelated_unknowns_or_conditions_never_removed(self):
        for suffix in ('Pump output is unknown.', 'Routing is unknown and demand is 5 L/s.',
                       'I am unsure how the three taps are connected.', 'Routing is unknown. Add a pump.',
                       '水质不确定。', '管路未知且水压不足。', '管路未知，另有两个用水点。'):
            item = dict(brief=EN+suffix)
            result = layout.resolve(item)
            self.assertEqual(result['effective'], item)
            self.assertIsNone(result['uncertainty'])

    def test_ambiguous_and_conflicting_references(self):
        for brief in (BRIEF.replace('两个用水点，','一个用水点，'),BRIEF.replace('两个用水点之间','两个出水口之间'),
                      EN.replace('two taps','two taps and two taps')+'Routing is unknown.',
                      EN.replace('two taps','two direct taps')+'Routing is unknown.'):
            with self.assertRaises(ValueError):
                layout.resolve(dict(brief=brief))
        with self.assertRaises(ValueError):
            layout.resolve(dict(brief=BRIEF, layout='trunk'))

    def test_mutating_request_or_alternative_is_rejected(self):
        data = layout.resolve(dict(brief=BRIEF))
        for field in ('capacity_m3','demand_lps','outlets','layout','split'):
            plan = panel(data)
            plan['panels'][0]['cells'][1]['spec'][field] = 'changed'
            with self.assertRaises(ValueError):
                layout.validate(data, plan)
        copy = deepcopy(data)
        copy['uncertainty']['clause_span'][0] += 1
        with self.assertRaises(ValueError):
            layout.validate(copy, panel(data))

    def test_genuine_approved_profile(self):
        plan = json.loads((FIXTURE/'revised/approved.json').read_bytes())
        tool = runpy.run_path(str(ROOT/'setup/evaluate_service.py'))
        self.assertEqual(tool['protocol'](plan['primary'],plan['extension']['intake']),plan['extension'])
        self.assertEqual(plan['extension']['intake']['original'], dict(brief=BRIEF))
        self.assertEqual([c['spec']['demand_lps'] for c in plan['primary']['panels'][0]['cells']],['4.6','4.6'])
        self.assertEqual([c['spec']['capacity_m3'] for c in plan['primary']['panels'][0]['cells']],[14.,14.])
