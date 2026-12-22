"""Independent shortage, deadline and paired-reader controls. No native launches."""
from copy import deepcopy
from decimal import Decimal
import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

from sim.profile_demo import family_review as hydraulic
from sim.profile_demo import family_service_review as service

PILOT=Path(__file__).resolve().parents[1]/'outputs/plantarena_family_20261222/commission01'
SPEC=dict(filters=2,outlets=2,join='upstream',capacity_m3=12.,demand_lps='4',split='equal')


def fixture(spec=SPEC):
    result={}
    names=('CUSTOMER','CUSTOMER2')[:spec['outlets']]
    total=Decimal(spec['demand_lps'])
    each=total/len(names)
    for arm in ('reference','case'):
        result[arm]=dict(valid=True,reasons=[],standby=arm=='case',
            observations_m3=[9.]*3600,delivery_m3_s={k:[float(each/1000)]*3600 for k in names},
            metrics=dict(pre_standby_sha256='a'*64,endpoints=3601,observations=3600,
                         capacity_m3=spec['capacity_m3'],demand_lps=float(total),
                         node_count=6+len(names),link_count=5+spec['filters']+len(names),
                         customers={k:dict(demand_lps=float(each)) for k in names}))
    return result


class Service(unittest.TestCase):
    def test_exact_alarm_boundary_by_total_bin(self):
        totals=[[0.,0.] for _ in range(354)]
        totals[0]=[.0001,.0001]
        totals[1]=[math.nextafter(.0001,0.),0.]
        totals[30]=[0.,math.nextafter(.0001,0.)]
        totals[31]=[0.,.0001]
        totals[32]=[.0001,.0002]
        z=service._labels(totals)
        self.assertEqual(z['qualifying'],[370,380])
        self.assertEqual(z['excluded'],[[60,70],[380,390]])
        self.assertEqual((z['onset_s'],z['clear_s'],z['recovery_s']),(370,1800,1800))

    def test_adjacent_bins_count_and_horizon_censoring(self):
        for end,clear in ((3580,3580),(3590,None),(3600,None)):
            arms=fixture()
            arms['case']['delivery_m3_s']['CUSTOMER'][2000:end]=[0.]*(end-2000)
            y=service.outcome(SPEC,arms)
            self.assertEqual((y['recovery_s'],y['clear_s']),(clear,clear))
            self.assertEqual(y['qualifying_s'],end-2000)
            self.assertEqual(y['onset_s'],2000)
        arms=fixture()
        for t in (360,1810,1830):
            arms['case']['delivery_m3_s']['CUSTOMER'][t:t+10]=[0.]*10
        self.assertEqual(service.outcome(SPEC,arms)['recovery_s'],1840)

    def test_neutral_arms_and_unhealthy_common_bins(self):
        arms=fixture()
        for arm in arms.values():
            for start in (0,50,60,1800):
                arm['delivery_m3_s']['CUSTOMER'][start:start+10]=[0.]*10
        z=service.outcome(SPEC,arms)
        self.assertIsNone(z['onset_s'])
        self.assertIsNone(z['recovery_s'])
        self.assertEqual(z['clear_s'],1800)
        self.assertEqual(z['excluded'],[[60,70],[1800,1810]])
        self.assertEqual((z['reference_l'],z['case_l'],z['excess_l']),(40.,40.,0.))
        self.assertEqual(z['series'][:2],[[0,9.,9.,0.],[30,9.,9.,0.]])

    def test_clip_per_customer_after_time_aggregation(self):
        arms=fixture()
        a,b=arms['case']['delivery_m3_s'].values()
        a[360:370]=[0.]*10
        b[360:370]=[.004]*10
        a[370:380]=[0.]*5+[.004]*5
        arms['reference']['delivery_m3_s']['CUSTOMER2'][380:390]=[.0015]*10
        arms['case']['observations_m3'][361:390]=[6.]*29
        z=service.outcome(SPEC,arms)
        self.assertEqual((len(z['series']),z['series'][-1][0]),(120,3570))
        self.assertEqual(z['series'][12][:3],[360,9.,6.1])
        self.assertAlmostEqual(z['series'][12][3],15.)
        self.assertAlmostEqual(z['reference_l'],5.)
        self.assertAlmostEqual(z['case_l'],20.)
        self.assertAlmostEqual(z['by_customer']['CUSTOMER']['excess_l'],20.)
        self.assertAlmostEqual(z['by_customer']['CUSTOMER2']['excess_l'],-5.)
        self.assertEqual(z['qualifying'],[360])
        self.assertEqual(z['excluded'],[[380,390]])

    def test_sum_two_individually_subthreshold_outlets(self):
        arms=fixture()
        for series in arms['case']['delivery_m3_s'].values():
            series[360:370]=[.001994]*10
        self.assertEqual(service.outcome(SPEC,arms)['qualifying'],[360])

    def test_exact_split_and_input_immutability(self):
        spec=dict(SPEC,demand_lps='2.0000000001')
        arms=fixture(spec)
        arms['case']['delivery_m3_s']['CUSTOMER2'][3590:]=[0.]*10
        original=deepcopy(arms)
        value=service.outcome(spec,arms)
        self.assertEqual(arms,original)
        self.assertAlmostEqual(value['case_l'],10.0000000005)
        self.assertEqual(value['onset_s'],3590)
        self.assertIsNone(value['clear_s'])

    def test_ineligible_or_misaligned_arms_refused(self):
        for change in ('invalid','wrong_role','other_prefix','partial','changed_tank','changed_delivery',
                       'negative','nonfinite','boolean','customer_id','assigned_demand'):
            arms=fixture()
            arm=arms['case']
            q=arm['delivery_m3_s']['CUSTOMER2']
            if change=='invalid':
                arm.update(valid=False,reasons=['BACKFLOW'])
            elif change=='wrong_role':
                arm['standby']=False
            elif change=='other_prefix':
                arm['metrics']['pre_standby_sha256']='b'*64
            elif change=='partial':
                q.pop()
            elif change=='changed_tank':
                arm['observations_m3'][360]-=.1
            elif change=='changed_delivery':
                q[359]=0.
            elif change=='negative':
                q[-1]=-.003
            elif change=='nonfinite':
                q[-1]=math.inf
            elif change=='boolean':
                q[-1]=True
            elif change=='customer_id':
                del arm['delivery_m3_s']['CUSTOMER']
            else:
                arm['metrics']['customers']['CUSTOMER2']['demand_lps']=4.
            with self.subTest(change=change),self.assertRaises(ValueError):
                service.outcome(SPEC,arms)


@unittest.skipUnless((PILOT/'dual/case/hydraulic.bin').exists(),'Requires local commissioning data')
class Native(unittest.TestCase):
    def test_measured_outcomes(self):
        for folder,volume,begin,end,seconds in (
            ('single',146.601663483307,1160,2790,1630),
            ('dual',141.2390848249199,1170,2760,1590),
        ):
            with self.subTest(folder=folder),patch('subprocess.Popen',side_effect=AssertionError('No solver')):
                root=PILOT/folder
                spec=json.loads((root/'spec.json').read_bytes())
                arms={k:hydraulic.audit_arm(spec,root/k,k=='case') for k in ('reference','case')}
                x=service.outcome(spec,arms)
                self.assertEqual(x['reference_l'],0.)
                self.assertEqual(x['case_l'],volume)
                self.assertEqual(x['excess_l'],volume)
                self.assertEqual((x['onset_s'],x['recovery_s'],x['clear_s'],x['qualifying_s']),
                                 (begin,end,end,seconds))
                self.assertEqual(x['qualifying'],list(range(begin,end,10)))
                self.assertEqual(len(x['series']),120)
                self.assertEqual(x['excluded'],[])
                for item in x['by_customer'].values():
                    self.assertEqual(item['case_l'],volume/spec['outlets'])
                self.assertAlmostEqual(math.fsum(row[3] for row in x['series']),volume)


if __name__=='__main__':
    unittest.main()
