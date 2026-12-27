"""Missing measurements, hard exclusions and reviewed intake provenance."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sim.profile_demo import intake_dev5 as v3, intake_precision as v2

BRIEF='I want to test an anomaly detector for water delivery. There is a pump and one storage tank, and customer demand is 14.292 m³/h. I have no tank size yet.'
REFORM=BRIEF.replace('I have no tank size yet.','Tank capacity is unspecified.')


class MissingMeasurements(unittest.TestCase):
    def test_original_and_known_equivalent(self):
        self.assertEqual(v2.resolve(BRIEF)['status'],'unsupported')
        a=v3.resolve(BRIEF,layout='level-guard',alternatives=True)
        b=v2.resolve(REFORM,layout='level-guard',alternatives=True)
        self.assertEqual([a['status'],b['status']],['ready','ready'])
        self.assertEqual(a['origins']['capacity_m3'],'default')
        self.assertEqual(a['origins']['demand_lps'],'brief')
        self.assertEqual(a['sensitivity'],{'capacity_m3':[8.,12.,16.]})
        self.assertEqual(a['request']['brief'],BRIEF)
        self.assertEqual(v3.approved(a),a)
        self.assertEqual(len(a['candidates']),3)
        self.assertNotEqual(a['plan_id'],b['plan_id'])
        self.assertEqual(a['explicit_unknowns'],[dict(field='capacity_m3',statement='I have no tank size yet',
                                                      span=[129,152])])
        for c,d in zip(a['candidates'],b['candidates'],strict=True):
            self.assertEqual(c['profile']['brief'],BRIEF)
            self.assertEqual(c['flow'],{'lps':'3.97','m3_s':'0.00397'})
            self.assertEqual(c['profile']['objects'],d['profile']['objects'])

    def test_unknown_variants(self):
        for end in ('I have no tank size yet.','No tank size yet.','The water tank volume is not known.',
                    'Tank capacity is unspecified.','We do not know the tank size.',
                    'I don’t know the tank volume yet.', 'No tank capacity has been provided.',
                    'No tank size was given.', '水箱容量未知。','我还不知道水箱容量。'):
            with self.subTest(statement=end):
                brief='Water delivery.\r\n  '+end+'  \n'
                a=v3.resolve(brief,alternatives=True)
                self.assertEqual(a['status'],'ready')
                note,=a['explicit_unknowns']
                start,stop=note['span']
                self.assertEqual(brief[start:stop],note['statement'])
                self.assertEqual(note['field'],'capacity_m3')
                self.assertEqual(len(a['candidates']),5)
        q=v3.resolve('Water delivery from a 10,000 L tank. Customer demand is unknown.',alternatives=True)
        self.assertEqual(q['sensitivity'],{'demand_lps':[2.,4.,6.]})
        self.assertEqual(q['explicit_unknowns'][0]['field'],'demand_lps')
        p=v3.resolve('Water delivery. Demand is unspecified. Tank size unknown.',alternatives=True)
        self.assertEqual(len(p['explicit_unknowns']),2)
        self.assertEqual(len(p['candidates']),5)

    def test_unsupported_absences_and_ambiguous_wording(self):
        for end in ('I have no tank.', 'I have no tank yet.', 'No storage tank.', 'There is no storage.',
                    'We do not have a tank.', 'We don’t have a tank.', 'There isn’t a tank.',
                    'The storage tank is not installed.', 'No tank capacity.', 'No pump.', 'No filter.',
                    'I have no pump or tank size yet.', 'I have no tank size yet and no pump.',
                    'I have no tank size yet, no filter.', 'The tank is absent.', 'No demand.',
                    'No customer demand yet.', 'Tank: none.', 'Without a pump.', 'No water filter.',
                    'No tank size yet. Pump is not available.', '没有水箱。','过滤器未知，未配水箱。'):
            with self.subTest(statement=end):
                a=v3.resolve('Water delivery. '+end,alternatives=True)
                self.assertNotEqual(a['status'],'ready')
                self.assertNotIn('candidates',a)
        for end in ('I have no tank size yet, or pump.', 'The equipment is unknown.', 'Pump size unknown.',
                    'The tank is unknown.', 'Tank capacity is uncertain.'):
            self.assertNotEqual(v3.resolve('Water delivery. '+end)['status'],'ready')

    def test_conflicts_prevent_launch(self):
        cases=[(BRIEF,dict(capacity_m3=12)),(REFORM,dict(capacity_m3=8.)),
               ('Water delivery from a 10,000 L tank. I have no tank size yet.',{}),
               ('Water delivery from a 10 m³ tank. Tank capacity is unspecified.',{}),
               ('Water delivery. Customer demand is unknown.',dict(demand_lps=Decimal('3.97'))),
               (BRIEF+' Customer demand is unknown.',{}),('供水，水箱容量未知。水箱容量为10立方米。',{})]
        with tempfile.TemporaryDirectory() as tmp, patch.object(v2,'acquire') as run:
            for i,(brief,opts) in enumerate(cases):
                with self.subTest(brief=brief):
                    target=Path(tmp)/str(i)
                    r=v3.evaluate(dict(brief=brief,alternatives=True,**opts),'unavailable.py',target)
                    self.assertEqual(r['status'],'needs_input')
                    self.assertEqual(r['brief'],brief)
                    self.assertEqual([p.name for p in target.iterdir()],['intake.json'])
            run.assert_not_called()

    def test_known_quantities_preserved(self):
        text='Water delivery from a 10,000 L tank at customer demand 14.292 m³/h.'
        a=v3.resolve(text,alternatives=True,layout='level-guard')
        b=v2.resolve(text,alternatives=True,layout='level-guard')
        self.assertEqual(a['candidates'],b['candidates'])
        self.assertEqual(a['explicit_unknowns'],[])
        self.assertEqual(len(a['candidates']),1)
        for text in ('Water delivery at 14.293 m3/h. No tank size yet.',
                     'Water delivery at 3.97 L/s or 4 L/s. Tank size unknown.',
                     'Water delivery with two pumps. Tank capacity unknown.',
                     'Water treatment. No tank size yet.', 'Robot handoff. No tank size yet.'):
            self.assertNotEqual(v3.resolve(text)['status'],'ready')

    def test_tamper_and_legacy_readback(self):
        a=v3.resolve(BRIEF,alternatives=True)
        for key in ('explicit_unknowns','brief','plan_id'):
            b=deepcopy(a)
            b[key]=[] if key=='explicit_unknowns' else 'changed'
            with self.assertRaises(ValueError):
                v3.approved(b)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'old.json'
            old=v2.resolve(REFORM,alternatives=True)
            v2.pilot.put(p,old)
            self.assertEqual(v3.load_plan(p),old)
            contradictory=v2.resolve(REFORM,capacity_m3=12)
            self.assertEqual(contradictory['status'],'ready')
            with self.assertRaises(ValueError):
                v3.evaluate(contradictory,'none.py',Path(tmp)/'refused')


if __name__=='__main__':
    unittest.main(verbosity=2)
