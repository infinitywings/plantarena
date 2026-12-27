"""Read-only adapter contract tests. No native simulation or detector execution."""
from copy import deepcopy
import csv
from decimal import Decimal
from fractions import Fraction
import math
import os
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from sim.profile_demo import checked_hydraulics as h
from sim.profile_demo import intake_dev5
from sim.profile_demo.study_fairness import design_ids


ROOT=Path(__file__).resolve().parents[1]
RAW=ROOT/'outputs/plantarena_checked_20261222/backend/trial01'
PIN='62c7603465f75f8ef992b6913e8a4bed67784ef62ad605ea542ce48869d41257'
WATER='Monitor water delivery through a filter, pump and storage tank.'


class Adapter(unittest.TestCase):
    def test_all_reviewed_completions(self):
        p=intake_dev5.resolve(WATER,layout='level-guard',alternatives=True)
        self.assertEqual(len(p['candidates']),5)
        for cell in p['candidates']:
            immutable=deepcopy(cell)
            result=h.build_profile(cell)
            self.assertEqual(cell,immutable)
            self.assertEqual(h._validate(result),cell)
            self.assertEqual(result['brief'],WATER)
            self.assertEqual(result['objects']['manifest']['backend'],h.BACKEND)
            self.assertEqual(result['objects']['manifest']['subsystems'][0]['resource'],h.RESOURCE)
            self.assertEqual(result['objects']['testbed']['assumptions'],
                             cell['profile']['objects']['testbed']['assumptions'])
            a=design_ids(cell['profile']['objects'],True)
            b=design_ids(result['objects'],True)
            for field in ('observation','family','defense'):
                self.assertEqual(a[field],b[field])
            for field in ('physical','pair','cohort','run'):
                self.assertNotEqual(a[field],b[field])

    def test_envelope_and_units(self):
        for capacity,rate in [(8,2),(16.,6.),(10.625,3.97),(14.125,Decimal('3.1438765291'))]:
            cell,=intake_dev5.resolve(WATER,capacity_m3=capacity,demand_lps=rate,
                                      threshold=.35,layout='level-guard')['candidates']
            result=h.build_profile(cell)
            self.assertEqual(h._validate(result),cell)
            self.assertEqual(result['objects']['defense']['threshold'],.35)
        for text in ('Water delivery from one 9.625 m³ tank, customer demand 3.91137 L/s',
                     'Water delivery from a 10000 L tank. Customer demand is unspecified.',
                     'Water delivery at 14.292 m³/h. I have no tank size yet.',
                     '一台泵供水，水箱容量未知。用户需求 3.97 升/秒。'):
            with self.subTest(text=text):
                plan=intake_dev5.resolve(text,layout='level-guard',alternatives=True)
                self.assertEqual(plan['status'],'ready')
                for cell in plan['candidates']:
                    self.assertEqual(h._validate(h.build_profile(cell)),cell)

    def test_bad_profile_or_assumption(self):
        cell,=intake_dev5.resolve(WATER,layout='level-guard')['candidates']
        wrong=intake_dev5.resolve(WATER,layout='original')['candidates'][0]
        for malformed in (None,{},wrong,{'profile':{}}, {'profile':{'brief':WATER}},
                          {**cell,'budget':{}},{**cell,'key':'unknown'},{**cell,'flow':{'lps':'3.97'}}):
            with self.assertRaises(ValueError):
                h.build_profile(malformed)
        original=h.build_profile(cell)
        for path,value in [
            (('brief',),'No tank in water delivery'),
            (('id',),'water.changed@0.1.0'),
            (('objects','manifest','backend'),'water.epanet23_local_limit@0.6.0'),
            (('objects','testbed','components',3,'parameters','capacity','value'),True),
            (('objects','testbed','components',4,'parameters','demand','value'),.00400000000001),
            (('objects','testbed','assumptions',1,'source'),'different'),
            (('objects','testbed','ports',0,'unit'),'L/s'),
            (('objects','testbed','clocks',1,'period_ticks'),2),
            (('objects','scenario','end_tick'),3599),
            (('objects','defense','input_ports'),['customer.delivery']),
            (('objects','threat','feedback'),'full'),
        ]:
            with self.subTest(path=path):
                altered=deepcopy(original)
                target=altered
                for p in path[:-1]:
                    target=target[p]
                target[path[-1]]=value
                with self.assertRaises(ValueError):
                    h._validate(altered)
        with self.assertRaises(ValueError):
            h.run_arm(original,RAW/'invalid',1)

    def test_absolute_engine_pin(self):
        for setting in ('',r'.\test.dll','relative.dll',str(Path(__file__).resolve()),r'\\host\share\solver.dll'):
            with patch.dict(os.environ,{h.ENGINE_OPTION:setting}),self.assertRaises(ValueError):
                h.engine_path()
        if h.DEFAULT_ENGINE.is_file():
            with patch.dict(os.environ,{h.ENGINE_OPTION:str(h.DEFAULT_ENGINE)}):
                self.assertEqual(h.digest(h.engine_path()),h.ENGINE_SHA256)
            different=ROOT/'outputs/plantarena_plc_20261221/versions01/original_23.dll'
            if different.is_file():
                with patch.dict(os.environ,{h.ENGINE_OPTION:str(different)}),self.assertRaises(ValueError):
                    h.engine_path()

    def test_endpoint_and_scored_residual_limits(self):
        a=[h.DIRECT_LIMIT]*3601
        b=[h.LAW_LIMIT]*3601
        self.assertTrue(h._admission(a,b,[])['admissible_for_scoring'])
        for t in (0,59,60,3599,3600):
            with self.subTest(t=t):
                x=a.copy()
                x[t]+=1e-8
                r=h._admission(x,b,[])
                self.assertFalse(r['admissible_for_scoring'])
                self.assertEqual(r['status'],'withheld')
                self.assertEqual(r['direct_check']['outside'],1)
                self.assertEqual(r['direct_check']['scored_outside'],int(60<=t<3600))
                self.assertEqual(r['reasons'],['DIRECT_DEMAND_RESIDUAL'])
        b[2]=math.nextafter(h.LAW_LIMIT,math.inf)
        self.assertEqual(h._admission(a,b,[])['reasons'],['BINARY_DEMAND_RESIDUAL'])
        b[2]=0.
        self.assertFalse(h._admission(a,b,['HYDRAULIC_READBACK'])['admissible_for_scoring'])
        for bad in [a[:3600],a+[0.],a[:-1]+[math.nan],a[:-1]+[-1.]]:
            with self.assertRaises(ValueError):
                h._admission(bad,b,[])

    def test_demand_law(self):
        for p,q in [(-1.,0.),(0.,0.),(2.,1.985),(8.,3.97),(9.,3.97)]:
            self.assertEqual(h.law(p,3.97),q)
        for p,q in [(8.,4e-3),(8.,6.1),(math.nan,3.97),(1.,math.inf)]:
            with self.assertRaises(ValueError):
                h.law(p,q)


@unittest.skipUnless((RAW/'outcomes.json').is_file(),'Requires trial01 acquisition-host files')
class FreshArms(unittest.TestCase):
    def test_binary_and_direct_endpoints(self):
        self.assertEqual(h.digest(RAW/'outcomes.json'),PIN)
        plan=h.read(RAW/'protocol.json')
        self.assertEqual(plan['source'],h.digest(Path(h.__file__)))
        self.assertEqual(plan['engine'],h.ENGINE_SHA256)
        outcomes=h.read(RAW/'outcomes.json')
        for name,capacity,demand in [('first',9.625,'3.91137'),('second',13.75,'4.3210987654')]:
            root=RAW/name
            original=intake_dev5.load_plan(root/'input.json')
            cell,=original['candidates']
            approved=h.build_profile(cell)
            self.assertEqual(h.read(root/'profile.json'),approved)
            for arm in ('reference','standby'):
                folder=root/arm
                meta=outcomes[name][arm]
                self.assertEqual(meta,h.read(root/(arm+'.json')))
                self.assertTrue(meta['admissible_for_scoring'])
                self.assertEqual(meta['backend'],h.BACKEND)
                self.assertEqual(meta['api_version'],20300)
                self.assertEqual(meta['engine_sha256'],h.ENGINE_SHA256)
                self.assertEqual(meta['standby'],arm=='standby')
                self.assertFalse(meta['official_release'])
                self.assertFalse(meta['admitted'])
                self.assertIsNone(meta['formal_rank'])
                self.assertEqual(meta['demand_lps'],demand)
                self.assertEqual(meta['capacity_m3'],capacity)
                self.assertEqual(meta['files'],{p.name:h.digest(p) for p in folder.iterdir()})
                h.exact.native_demand(folder/'hydraulic.inp',Fraction(demand))
                h.exact.boundary(folder/'boundary.csv',Fraction(demand)/1000)
                frames=h.read(folder/'observations.json')
                self.assertEqual(len(frames),3600)
                with (folder/'observed.csv').open(newline='') as f:
                    rows=list(csv.DictReader(f))
                raw=(folder/'hydraulic.bin').read_bytes()
                self.assertEqual(struct.unpack_from('<3i',raw,len(raw)-12),(3601,0,516114521))
                direct=0.
                binary=0.
                for t,row,native in zip(range(3601),rows,struct.iter_unpack('<84f',raw[1556:-28]),strict=True):
                    self.assertEqual(int(row['tick']),t)
                    self.assertGreaterEqual(int(row['iterations']),1)
                    expected=float(demand)*min(1.,math.sqrt(max(float(row['pressure_m']),0.)/8.))
                    direct=max(direct,abs(float(row['delivery_lps'])-expected))
                    expected=float(demand)*min(1.,math.sqrt(max(native[16],0.)/8.))
                    binary=max(binary,abs(native[2]-expected))
                    self.assertEqual(native[62],2 if arm=='standby' and 360<=t<1800 else 3)
                    if t<3600:
                        self.assertEqual(frames[t],native[20]*(capacity/4))
                self.assertAlmostEqual(direct,meta['direct_peak_lps'],places=12)
                self.assertLessEqual(direct,.00028317+1e-12)
                self.assertLessEqual(binary,.001)
                self.assertLess(meta['hydraulic_checks']['peak_step_m3'],1e-5)
                self.assertLess(abs(meta['hydraulic_checks']['global_residual_m3']),1e-4)
                self.assertLess(meta['hydraulic_checks']['node_error_m3_s'],1e-6)


if __name__=='__main__':
    unittest.main(verbosity=2)
