"""Offline checks and opt-in real EPANET round trips for the water v2 intake."""
from copy import deepcopy
from decimal import Decimal, localcontext
from fractions import Fraction
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from sim.profile_demo import intake, intake_precision as precise, intake_precision_review as check
from sim.profile_demo import study_fairness

ROOT=Path(__file__).resolve().parents[1]
BRIEF='Monitor water delivery from one pump, a filter and a tank'
FLOW=dict(lps='3.97',m3_s='0.00397')


class DecimalPlan(unittest.TestCase):
    def test_legacy_rejections_and_exact_binding(self):
        for rate in ('3.97','3.99','3.911'):
            text=BRIEF+' with demand '+rate+' L/s'
            self.assertEqual(intake.resolve(text)['status'],'needs_input')
            for layout in ('original','level-guard'):
                a=precise.resolve(text,layout=layout)
                self.assertEqual(a['status'],'ready')
                self.assertEqual(precise.approved(a),a)
                self.assertEqual(a['origins']['demand_lps'],'brief')
                cell=a['candidates'][0]
                self.assertEqual(cell['profile']['brief'],text)
                self.assertEqual(Fraction(cell['flow']['m3_s']),Fraction(rate)/1000)
                check.profile_demand(json.loads(json.dumps(cell['profile']),parse_float=Decimal),Fraction(rate)/1000)

    def test_exact_units_and_profile_identity(self):
        plans=[]
        for text in ('3.9700 L/s','0.00397 m³/s','238.2 L/min','0.2382 m3/min','14292 L/h',
                     '14.292 m3/h','３．９７ 升/秒','3.97 升每秒','0.00397 立方米/秒',
                     '238.2 升/分钟','14.292 立方米每小时','3.97 L/s (14.292 m3/h)'):
            plan=precise.resolve(BRIEF+' with demand '+text)
            self.assertEqual(plan['status'],'ready',text)
            plans.append(plan)
        plans.append(precise.resolve(BRIEF,demand_lps=Decimal('3.97000')))
        plans.append(precise.resolve('用户供水，水泵、过滤器和清水池，需求 3.97 升/秒',demand_lps=3.97))
        self.assertEqual(plans[-1]['origins']['demand_lps'],'brief_and_option')
        self.assertEqual(plans[-2]['origins']['demand_lps'],'option')
        ids=set()
        for record in plans:
            self.assertEqual(record['candidates'][0]['flow'],FLOW)
            ids.add(study_fairness.identity(record['candidates'][0]['profile']['objects']))
        self.assertEqual(len(ids),1)
        self.assertEqual(len({r['plan_id'] for r in plans}),len(plans))

    def test_grid_and_boundaries(self):
        seen=set()
        for n in range(2000,6001):
            expected=Fraction(n,1000)
            flow=precise.encode(expected)
            self.assertEqual(Fraction(flow['lps']),expected)
            self.assertEqual(Fraction(flow['m3_s']),expected/1000)
            self.assertEqual(Fraction(str(float(flow['m3_s']))),expected/1000)
            seen.add(precise.identity(flow))
        self.assertEqual(len(seen),4001)
        for rate in ('2','2.0000000001','3.9700000001','5.9999999999','6'):
            rate=Decimal(rate)
            p=precise.resolve(BRIEF,demand_lps=rate)
            self.assertEqual(p['status'],'ready')
            self.assertEqual(Decimal(p['candidates'][0]['flow']['lps']),rate)
        self.assertNotEqual(precise.resolve(BRIEF,demand_lps=3.97)['plan_id'],
                            precise.resolve(BRIEF,demand_lps=3.9700000001)['plan_id'])

    def test_context_independent_decimal_conversion(self):
        with localcontext() as ctx:
            ctx.prec=4
            p=precise.resolve('Water delivery at 3.9700000001 L/s')
            self.assertEqual(p['candidates'][0]['flow']['m3_s'],'0.0039700000001')

    def test_refuse_ambiguous_or_unrepresentable(self):
        for rate in (True,'3.97',Decimal('NaN'),float('inf'),Decimal('1.9999999999999999'),
                     Decimal('6.00000000000000001'),Decimal('3.97000000001'),-3.97,Decimal('1e500000')):
            p=precise.resolve(BRIEF,demand_lps=rate)
            self.assertNotEqual(p['status'],'ready')
            self.assertNotIn('candidates',p)
        for text in ('3.97 L/s to 4 L/s','3.97 L/s or 3.99 L/s','238.2 L/min or 238.2 L/min',
                     '3.97 L/s plus 3.97 L/s','3.97 L/s x 2','-3.97 L/s','3.97 gallons per second',
                     '3,97 L/s','3,970 L/s','3.97e0 L/s','3.97 L/s ± 0.1','about 3.97 L/s',
                     '3.97 L/s per customer','3.97 L/s plus a 3.99 L/s inlet',
                     '14.293 m3/h','238.21 L/min','3.97 L/s for one hour','3.97 L/s/hour',
                     '3.97 L/s with two pumps','3.97 L/s with chlorine control',
                     'a 3.97 L/s pump','pump output 3.97 L/s','a pump rated at 3.97 L/s',
                     'a 3.97 L/s filter','3.97 L/s and variable demand','a 3.97 L/s tank',
                     '3.97 L/s at 5 bar','3.97 L/s using two tanks','10,000.0000000000000000000000001 L tank'):
            with self.subTest(text=text):
                p=precise.resolve('Water delivery at '+text)
                self.assertNotEqual(p['status'],'ready')
                self.assertNotIn('candidates',p)
        self.assertEqual(precise.resolve('Water delivery at 3.97 L/s',demand_lps=3.9700000001)['status'],'needs_input')
        self.assertEqual(precise.resolve('Robot handoff 3 packages')['status'],'needs_input')
        self.assertEqual(precise.resolve('Monitor water delivery',jobs=2)['status'],'unsupported')
        self.assertNotEqual(precise.resolve('Monitor water delivery',service='quality')['status'],'ready')

    def test_incomplete_brief_and_alternatives(self):
        text='Check anomaly detection for a water pump with 3.97 L/s customer demand'
        self.assertEqual(precise.resolve(text)['status'],'needs_input')
        p=precise.resolve(text,service='delivery',alternatives=True)
        self.assertEqual(p['sensitivity'],{'capacity_m3':[8.,12.,16.]})
        self.assertEqual([c['assumptions']['capacity_m3'][0] for c in p['candidates']],[12.,8.,16.])
        self.assertTrue(all(c['flow']==FLOW for c in p['candidates']))
        q=precise.resolve('Water delivery from a 10,000 L tank',alternatives=True)
        self.assertEqual([c['flow']['lps'] for c in q['candidates']],['4','2','6'])
        self.assertEqual(q['origins']['demand_lps'],'default')
        self.assertEqual(len(precise.resolve(BRIEF,alternatives=True)['candidates']),5)
        self.assertEqual(precise.approved(q),q)

    def test_reject_rounded_json_tokens(self):
        record=precise.resolve(BRIEF,demand_lps=Decimal('3.97'))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'request.json'
            raw=json.dumps(record)
            path.write_text(raw)
            self.assertEqual(precise.load_plan(path),record)
            for literal,mutation in [('0.00397,','0.003970000000000000001,'),
                                     ('3.97,','3.9700000000000000001,')]:
                changed=raw.replace(literal,mutation)
                self.assertNotEqual(changed,raw)
                self.assertEqual(json.loads(changed),record)
                path.write_text(changed)
                with self.assertRaises(ValueError):
                    precise.load_plan(path)
        for field in ('lps','m3_s'):
            copy=deepcopy(record)
            copy['candidates'][0]['flow'][field]+='1'
            with self.assertRaises(ValueError):
                precise.approved(copy)
        altered=deepcopy(record)
        altered['candidates'][0]['profile']['objects']['testbed']['components'][3]['parameters']['initial_fraction']['value']=1.
        with self.assertRaises(ValueError):
            precise.approved(altered)

    def test_ambiguity_stops_before_acquisition(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(precise,'acquire') as run:
            target=Path(tmp)/'rejected'
            report=precise.evaluate({'brief':BRIEF+' with 3.97 L/s or 3.911 L/s'},'missing.py',target)
            self.assertEqual(report['status'],'needs_input')
            self.assertEqual([p.name for p in target.iterdir()],['intake.json'])
            run.assert_not_called()


class NativeChecks(unittest.TestCase):
    def test_literal_inp(self):
        content='[JUNCTIONS]\nCUSTOMER 0 3.97 ; literal\n[DEMANDS]\n[PATTERNS]\n[OPTIONS]\nUNITS LPS\nDEMAND MULTIPLIER 1\n'
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'hydraulic.inp'
            path.write_text(content)
            check.native_demand(path,Fraction('3.97'))
            for previous,new in [('3.97','3.9700000001'),('3.97','3.9700000000001'),
                                 ('3.97','3.97 A'),('LPS','GPM'),('MULTIPLIER 1','MULTIPLIER 0.9'),
                                 ('[PATTERNS]','[PATTERNS]\n1 1.2'),('[DEMANDS]','[DEMANDS]\nCUSTOMER 3.97'),
                                 ('[JUNCTIONS]','[JUNCTIONS]\nCUSTOMER 0 3.97')]:
                path.write_text(content.replace(previous,new))
                with self.assertRaises(ValueError):
                    check.native_demand(path,Fraction('3.97'))

    def test_partial_failure_retained(self):
        def fail(folder,*args):
            folder.mkdir()
            raise RuntimeError('Conformance test fixture')
        with tempfile.TemporaryDirectory() as tmp, patch.object(precise,'acquire',side_effect=fail):
            root=Path(tmp)/'bad'
            report=precise.evaluate(dict(brief=BRIEF,demand_lps=3.97,alternatives=True),
                                    ROOT/'sim/profile_demo/rolling_monitor.py',root)
            self.assertEqual((report['status'],report['planned'],report['verified']),('incomplete',3,0))
            self.assertEqual(len(report['failures']),3)
            self.assertTrue((root/'failure.json').exists())
            self.assertFalse((root/'receipt.json').exists())
            self.assertTrue(all((root/row['key']/'failure.json').exists() for row in report['failures']))

    @unittest.skipUnless(os.getenv('PLANTARENA_PRECISION_NATIVE')=='1','Opt in for fresh EPANET pairs')
    def test_native_and_mutations(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs=[]
            for i,token in enumerate(('3.97 L/s','14.292 m3/h')):
                folder=Path(tmp)/str(i)
                report=precise.evaluate(dict(brief=BRIEF+' with demand '+token,layout='level-guard'),
                                       ROOT/'sim/profile_demo/rolling_monitor.py',folder)
                self.assertEqual(report['status'],'verified')
                self.assertEqual(report,precise.verify(folder,precise.digest(folder/'receipt.json')))
                with self.assertRaises(ValueError):
                    precise.verify(folder,'0'*64)
                runs.append(report)
            self.assertEqual(runs[0]['cells'],runs[1]['cells'])
            self.assertNotEqual(runs[0]['plan_id'],runs[1]['plan_id'])
            cell=precise.read(folder/'intake.json')['candidates'][0]
            pair=folder/'base/pair'
            for name in ('reference/boundary.csv','case/boundary.csv','judge-input.json','profile.json'):
                path=pair/name
                before=path.read_bytes()
                changed=before.replace(b'0.00397,',b'0.003970000000000000001,',1)
                self.assertNotEqual(before,changed)
                path.write_bytes(changed)
                with self.assertRaises(ValueError):
                    check.inspect(folder/'base',cell)
                path.write_bytes(before)


if __name__=='__main__':
    unittest.main()
