"""Unit and commissioning controls for the independent storage-service reader."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import gravity_service as service

COMMISSION=ROOT/'docs/evidence/plantarena-gravity-20261222/commission01.zip'
ARCHIVE='8eecdf683bcf809a5010f845860c95b9e2512f57297f297be38532fd9e068954'
BASE=dict(layout='direct',outlets=2,capacity_m3=12.,demand_lps='4',split='equal')


def pair(spec=BASE):
    n=spec['outlets']
    names=('CUSTOMER','CUSTOMER2')[:n]
    rate=Decimal(spec['demand_lps'])/n
    nodes=3+n+(spec['layout']=='trunk')
    result={}
    for role in ('reference','case'):
        result[role]=dict(valid=True,reasons=[],standby=role=='case',status='verified',
                          backend=service.BACKEND,observations_m3=[9.]*3600,
                          delivery_m3_s={k:[float(rate/1000)]*3600 for k in names},
                          metrics=dict(layout=spec['layout'],node_count=nodes,link_count=nodes-1,
                                       demand_lps=float(spec['demand_lps']),capacity_m3=spec['capacity_m3'],
                                       endpoints=3601,observations=3600,scored_seconds=3540,
                                       pre_standby_sha256='a'*64,
                                       customers={key:dict(demand_lps=float(rate)) for key in names}))
    return result


class Cases(unittest.TestCase):
    def test_direct_and_trunk_same_service_units(self):
        expected=None
        for layout in ('direct','trunk'):
            spec=dict(BASE,layout=layout)
            arms=pair(spec)
            case=arms['case']
            a=case['delivery_m3_s']['CUSTOMER']
            b=case['delivery_m3_s']['CUSTOMER2']
            # Opposite errors at simultaneous taps cannot cancel.
            a[360:370]=[.001]*10
            b[360:370]=[.003]*10
            # Within one bin the same tap makes up the deficit.
            a[370:380]=[.001]*5+[.003]*5
            arms['reference']['delivery_m3_s']['CUSTOMER2'][380:390]=[.0015]*10
            # The end of the untreated interval is a common state.
            case['observations_m3'][361:390]=[6.]*29
            old=deepcopy(arms)
            got=service.outcome(spec,arms)
            self.assertEqual(arms,old)
            self.assertEqual(got['qualifying'],[360])
            self.assertEqual(got['excluded'],[[380,390]])
            self.assertEqual(got['series'][12][:3],[360,9.,6.1])
            self.assertAlmostEqual(got['series'][12][3],5.)
            self.assertAlmostEqual(got['by_customer']['CUSTOMER']['excess_l'],10.)
            self.assertAlmostEqual(got['by_customer']['CUSTOMER2']['excess_l'],-5.)
            if expected is not None:
                self.assertEqual(got,expected)
            expected=got

    def test_negative_and_neutral_effects(self):
        arms=pair()
        for v in arms.values():
            x=v['delivery_m3_s']['CUSTOMER']
            x[0:70]=[0.]*70
        result=service.outcome(BASE,arms)
        self.assertEqual(result['qualifying_s'],0)
        self.assertIsNone(result['onset_s'])
        self.assertIsNone(result['recovery_s'])
        self.assertEqual(result['clear_s'],1800)
        self.assertEqual(result['excluded'],[[60,70]])
        self.assertEqual(result['series'][:2],[[0,9.,9.,0.],[30,9.,9.,0.]])
        arms['reference']['delivery_m3_s']['CUSTOMER'][360:370]=[0.]*10
        result=service.outcome(BASE,arms)
        self.assertAlmostEqual(result['reference_l'],40.)
        self.assertAlmostEqual(result['case_l'],20.)
        self.assertAlmostEqual(result['excess_l'],-20.)
        self.assertEqual(result['qualifying'],[])

    def test_decimal_share_and_20s_confirmation(self):
        for n,rate in ((1,'3.75'),(2,'3.750001'),(2,'5.000000')):
            spec=dict(BASE,outlets=n,demand_lps=rate)
            arms=pair(spec)
            data=arms['case']['delivery_m3_s']['CUSTOMER']
            data[3570:3580]=[0.]*10
            got=service.outcome(spec,arms)
            self.assertAlmostEqual(got['case_l'],10*float(rate)/n)
            self.assertEqual(got['recovery_s'],3580)
            data[3580:3590]=[0.]*10
            got=service.outcome(spec,arms)
            self.assertIsNone(got['recovery_s'])
            self.assertIsNone(got['clear_s'])
            self.assertEqual(got['qualifying_s'],20)

    def test_aggregate_threshold_and_recurrence(self):
        arms=pair()
        for series in arms['case']['delivery_m3_s'].values():
            for t in (360,1810,1830):
                series[t:t+10]=[.001994]*10
        got=service.outcome(BASE,arms)
        self.assertEqual(got['qualifying'],[360,1810,1830])
        self.assertEqual(got['onset_s'],360)
        self.assertEqual(got['recovery_s'],1840)
        self.assertAlmostEqual(math.fsum(row[3] for row in got['series']),.36)

    def test_unsupported_layouts_and_quantities(self):
        for change in (dict(outlets=True),dict(layout='reserve'),dict(join='upstream'),
                       dict(layout='trunk',outlets=1),dict(split='weighted'),dict(capacity_m3=12),
                       dict(capacity_m3=16.01),dict(capacity_m3=math.nan),dict(capacity_m3=9.),
                       *(dict(demand_lps=x) for x in ('3.749999','5.000001','4.0000000','4e0','４','NaN',4.))):
            with self.subTest(change=change),self.assertRaises(ValueError):
                service.outcome(dict(BASE,**change),pair())

    def test_clean_prefix_requires_complete_aligned_arms(self):
        for field,value in (('valid',1),('standby',False),('reasons',['BACKFLOW']),
                            ('status','withheld'),('backend','legacy')):
            arms=pair()
            arms['case'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                service.outcome(BASE,arms)
        for key,value in (('layout','trunk'),('endpoints',3600),('observations',3601),
                          ('scored_seconds',3540.),('pre_standby_sha256','b'*64),('capacity_m3',14.),
                          ('link_count',7),('node_count',8),('customers',{}),('demand_lps',2.)):
            arms=pair()
            arms['case']['metrics'][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                service.outcome(BASE,arms)
        arms=pair()
        arms['reference']['metrics']['customers']['CUSTOMER2']['demand_lps']=4.
        with self.assertRaises(ValueError):
            service.outcome(BASE,arms)

    def test_reject_incomplete_or_misreported_units(self):
        for key,tick,value in [('CUSTOMER',359,0.),('CUSTOMER2',0,.00201),('CUSTOMER',500,2.),
                               ('CUSTOMER',3599,-1e-12),('CUSTOMER',3599,True),('CUSTOMER',3000,math.inf),
                               ('V',360,8.),('V',361,13.),('V',2800,math.nan),('V',0,None)]:
            arms=pair()
            arm=arms['case']
            selected=arm['observations_m3'] if key=='V' else arm['delivery_m3_s'][key]
            selected[tick]=value
            with self.subTest(key=key,tick=tick,value=value),self.assertRaises(ValueError):
                service.outcome(BASE,arms)
        arms=pair()
        arms['case']['delivery_m3_s']['CUSTOMER2'].pop()
        with self.assertRaises(ValueError):
            service.outcome(BASE,arms)


class Original(unittest.TestCase):
    def test_direct_and_trunk_originals(self):
        from sim.profile_demo import gravity_review
        body=COMMISSION.read_bytes()
        self.assertEqual(hashlib.sha256(body).hexdigest(),ARCHIVE)
        expected=(('direct1',223.49755028262757,1160,3190,2030,
                   'd1ca0460b6ea2e92686e84f04fd591a3c94cf0322e68c73fdec909bb51d6f440'),
                  ('direct2',216.54803750105222,1170,3160,1990,
                   '922902a093b9bd4a5be48cbf3158269d88c825bb9ca5a080d1c327434248653c'),
                  ('trunk2',381.7345791962,940,None,2660,
                   '3da9e1adac869779da60c1c914c23495179f1735d87f3d91596158be552f7391'))
        for name,litres,onset,recovery,duration,pin in expected:
            with self.subTest(folder=name),patch('subprocess.Popen',side_effect=AssertionError('No launches')):
                with zipfile.ZipFile(io.BytesIO(body)) as z:
                    spec=json.loads(z.read(name+'/spec.json'))
                    arms={k:gravity_review.readback(spec,{f:z.read(f'{name}/{k}/{f}')
                          for f in gravity_review.FILES},k=='case') for k in ('reference','case')}
                result=service.outcome(spec,arms)
                self.assertEqual(result['reference_l'],0)
                self.assertEqual(result['excess_l'],litres)
                self.assertAlmostEqual(math.fsum(x['excess_l'] for x in result['by_customer'].values()),litres)
                self.assertEqual(result['onset_s'],onset)
                self.assertEqual(result['recovery_s'],recovery)
                self.assertEqual(result['qualifying_s'],duration)
                raw=json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False)
                self.assertEqual(hashlib.sha256(raw.encode()).hexdigest(),pin)


if __name__=='__main__':
    unittest.main(verbosity=2)
