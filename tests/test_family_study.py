"""Plan admission, service accounting and no-score dispositions. No solver is started."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from sim.profile_demo import family_study as s


class TestPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel=s.fp.plan({'brief':'Water delivery.'})

    def test_guide(self):
        plan=s.fp.plan(dict(brief='Monitor water delivery. Two customers share total demand of 4 L/s equally.',
                            filters='both',reserve_join='both'))
        self.assertEqual(plan['scheduled'],4)
        self.assertEqual({c['spec']['outlets'] for c in plan['cells']},{2})
        self.assertEqual(plan,s.fp.approve(plan))

    def test_schedule_pin_and_budget(self):
        plan=s.envelope([self.panel])
        self.assertEqual(plan,s.approved(plan))
        for key,val in [('order',[[0,0],[0,0]]),('sources',{}),('allowance',{}),('primary',0)]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                s.approved(dict(plan,**{key:val}))

    def test_unreviewed_projection(self):
        plan=s.envelope([deepcopy(self.panel)])
        plan['panels'][0]['cells'][0]['graph']['control']['case_off_s'][0]=0
        with self.assertRaises(ValueError):
            s.approved(plan)

    def test_duplicate_water_rule(self):
        other=s.rules.example('rolling')
        other['rules'][s.rules.ROBOT]['samples']=21
        with self.assertRaisesRegex(ValueError,'Repeated water'):
            s.envelope([self.panel],other)

    def test_keep_both_attempts_without_monitor(self):
        with TemporaryDirectory() as tmp, patch.object(s.eng,'solve',side_effect=ValueError('absent')) as solve, \
                patch.object(s.ev,'score') as score:
            plan=s.envelope([self.panel])
            out=Path(tmp)/'result'
            pin=s.execute(out,plan)
            self.assertEqual(solve.call_count,2)
            self.assertFalse(score.called)
            self.assertFalse(s.verify(out,pin)['verified'])
            self.assertEqual(s.read(out/'summary.json')['rows'][0]['status'],'failed')
            with self.assertRaises(FileExistsError):
                s.execute(out,plan)
            with self.assertRaisesRegex(ValueError,'Receipt mismatch'):
                s.verify(out,'0'*64)

    def test_no_exposure_on_veto(self):
        with patch.object(s,'audit',side_effect=[dict(reasons=[]),dict(reasons=['BACKFLOW'])]), \
                patch.object(s.ev,'score') as score:
            row=s.evaluate(Path('case_001'),{},dict(rolling={}),True)
            self.assertEqual(row['status'],'withheld')
            self.assertEqual(row['reasons'],['case:BACKFLOW'])
            self.assertFalse(row['monitors'])
            self.assertFalse(score.called)

    def test_one_outlet_cannot_subsidize_another(self):
        spec=dict(demand_lps='4',outlets=2)
        ref=dict(CUSTOMER=[.002]*3600,CUSTOMER2=[.002]*3600)
        case=deepcopy(ref)
        case['CUSTOMER'][360:370]=[.001]*10
        case['CUSTOMER2'][360:370]=[.003]*10
        arms={k:dict(delivery_m3_s=streams,observations_m3=[9.]*3600)
              for k,streams in [('case',case),('reference',ref)]}
        result=s.ev.boundary(spec,arms)
        self.assertEqual(result['qualifying'],[360])
        self.assertAlmostEqual(result['excess_l'],10)
        self.assertEqual(result['by_customer']['CUSTOMER2']['excess_l'],0)


if __name__=='__main__':
    unittest.main()
