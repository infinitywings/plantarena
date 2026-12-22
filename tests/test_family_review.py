"""Offline checks of the family reader, including negative controls and raw fixtures."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

from sim.profile_demo import family_review as audit

ROOT = Path(__file__).resolve().parents[1]
PILOT = ROOT/'outputs/plantarena_family_20261222/commission01'
HISTORICAL = ROOT/'outputs/plantarena_bridge_20261222/comparison02/unknown/downstream/base/pair'
SPEC = dict(filters=2,outlets=2,join='upstream',capacity_m3=12.,demand_lps='4',split='equal')


def direct2():
    return next(csv.reader(['0,CUSTOMER2,4.0,1.4142135623730951,1.4142135623730951,3']))


class Contracts(unittest.TestCase):
    def test_family_axes_and_binary_shapes(self):
        for filters in (1,2):
            for outlets in (1,2):
                for join in ('upstream','downstream'):
                    layout=audit.Layout(dict(SPEC,filters=filters,outlets=outlets,join=join))
                    self.assertEqual(layout.n,6+outlets)
                    self.assertEqual(layout.l,5+filters+outlets)
                    self.assertEqual(layout.incidence[:filters],[(0,1)]*filters)
                    self.assertEqual(layout.incidence[layout.edge['RESERVE_PIPE']][1],
                                     int(join=='downstream'))
                    self.assertEqual(layout.width.size,16*layout.n+32*layout.l)
                    self.assertEqual(layout.nodes[2:2+outlets],layout.customers)
                    self.assertEqual(layout.offset,1556+36*(outlets-1)+52*(layout.l-7))

    def test_domain_and_structural_types(self):
        for changes in ({'filters':True},{'outlets':3},{'capacity_m3':12},{'capacity_m3':math.nan},
                        {'demand_lps':'1.9999999999'},{'demand_lps':'6.0000000001'},
                        {'demand_lps':'3.12345678901'},{'demand_lps':'NaN'},{'demand_lps':4},
                        {'split':'weighted'},{'join':'parallel'},{'extra':0}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                audit.Layout(dict(SPEC,**changes))
        self.assertEqual(audit.Layout(dict(SPEC,demand_lps='2')).request,1)
        self.assertEqual(audit.Layout(dict(SPEC,demand_lps='6')).request,3)
        self.assertEqual(str(audit.Layout(dict(SPEC,demand_lps='2.0000000001')).request),'20000000001/20000000000')

    def test_direct_timestamp_identity_and_demand_model(self):
        self.assertEqual(audit._direct(direct2(),0,'CUSTOMER2',2.,4.,math.sqrt(2))[0],3)
        for col, bad in ((0,'1'),(1,'CUSTOMER'),(2,'nan'),(3,'-1.'),(4,'2.'),(5,'0')):
            changed=direct2()
            changed[col]=bad
            with self.subTest(field=col),self.assertRaises(ValueError):
                audit._direct(changed,0,'CUSTOMER2',2.,4.,math.sqrt(2))

    def test_exact_split_in_input_and_no_extra_controls(self):
        layout=audit.Layout(dict(SPEC,demand_lps='2.0000000001'))
        text=audit.base.TEMPLATE.replace('DIAMETER_M',str(math.sqrt(12/math.pi)))
        text=text.replace('CUSTOMER 0 DEMAND_LPS','CUSTOMER 0 1.00000000005\nCUSTOMER2 0 1.00000000005')
        text=text.replace('OUTLET MANIFOLD','FILTER2 PUMP_OUT MANIFOLD 15 120 120 3 Open\nOUTLET MANIFOLD')
        text=text.replace('RESERVE_PIPE RESERVE MANIFOLD',
                          'OUTLET2 MANIFOLD CUSTOMER2 12 120 120 0 Open\nRESERVE_PIPE RESERVE PUMP_OUT')
        text=text.replace('BUFFER 0.000000000','CUSTOMER2 0.000000000 0.000000000\nBUFFER 0.000000000')
        audit.network(text.encode(),layout,False)
        for old,new in [('1.00000000005','1'),('PDA','DDA'),('OUTLET2 MANIFOLD','OUTLET2 ENTRY'),
                        ('3 Open','4 Open'),('RESERVE_PIPE RESERVE PUMP_OUT','RESERVE_PIPE RESERVE MANIFOLD'),
                        ('[PATTERNS]','[PATTERNS]\n1 1.0 2.0')]:
            with self.subTest(change=new),self.assertRaises(ValueError):
                audit.network(text.replace(old,new).encode(),layout,False)


@unittest.skipUnless((PILOT/'dual/case/hydraulic.bin').exists(),'Requires retained native family receipts')
class Commissioning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout=audit.Layout(SPEC)
        cls.raw={name:(PILOT/'dual/case'/name).read_bytes() for name in audit.FILES}

    def test_all_receipts_and_prefix_causality(self):
        with patch('subprocess.Popen',side_effect=AssertionError('No simulator launch')):
            for group in ('single','dual'):
                folder=PILOT/group
                spec=json.loads((folder/'spec.json').read_bytes())
                prefixes=[]
                for arm in ('reference','case'):
                    standby=arm=='case'
                    meta=json.loads((folder/(arm+'.json')).read_bytes())
                    result=audit.audit_arm(spec,folder/arm,standby)
                    self.assertTrue(result['valid'],result['reasons'])
                    self.assertFalse(result['admitted'])
                    self.assertEqual(result['files'],meta['files'])
                    self.assertEqual(result['expected_engine_sha256'],meta['engine_sha256'])
                    self.assertEqual(result['metrics']['direct_peak_lps'],meta['direct_peak_lps'])
                    self.assertEqual(len(result['observations_m3']),3600)
                    self.assertEqual(result['metrics']['pumped_seconds'],2160 if standby else 3600)
                    self.assertEqual(list(result['delivery_m3_s']),meta['customers'])
                    self.assertTrue(all(len(x)==3600 for x in result['delivery_m3_s'].values()))
                    if group=='dual':
                        x,y=result['delivery_m3_s'].values()
                        self.assertEqual(x,y)
                        self.assertEqual(result['metrics']['filter_symmetry_m3_s'],0.)
                    prefixes.append(result['metrics']['pre_standby_sha256'])
                self.assertEqual(prefixes[0],prefixes[1])

    @unittest.skipUnless((HISTORICAL/'case/boundary.csv').exists(),'Requires the legacy WNTR projections')
    def test_single_layout_reproduces_legacy_abi(self):
        for arm in ('reference','case'):
            folder=PILOT/'single'
            result=audit.audit_arm(json.loads((folder/'spec.json').read_bytes()),folder/arm,arm=='case')
            prior=HISTORICAL/arm
            self.assertEqual((prior/'hydraulic.bin').read_bytes(), (folder/arm/'hydraulic.bin').read_bytes())
            self.assertEqual(result['observations_m3'],json.loads((prior/'observations.json').read_bytes()))
            with (prior/'boundary.csv').open() as f:
                self.assertEqual(result['delivery_m3_s']['CUSTOMER'],[float(x['delivery_m3_s']) for x in csv.DictReader(f)])

    def change(self,t,field,value):
        graph=self.layout
        raw=bytearray(self.raw['hydraulic.bin'])
        struct.pack_into('<f',raw,graph.offset+t*graph.width.size+4*field,value)
        return {**self.raw,'hydraulic.bin':bytes(raw)}

    def test_id_incidence_layout_and_report(self):
        data=self.raw['hydraulic.bin']
        pos=884+32*(self.layout.n+self.layout.l)
        for offset in (8,884+3*32,pos+4,pos+8*self.layout.l+4*(self.layout.l-2),self.layout.offset-32):
            changed=bytearray(data)
            changed[offset]^=1
            with self.subTest(offset=offset),self.assertRaises(ValueError):
                audit.decode(bytes(changed),self.layout,True)
        with self.assertRaises(ValueError):
            audit.readback(SPEC,self.raw,False)
        for old,new in [(b'PDA',b'DDA'),(b'60.00 min',b'30.00 min'),(b'Junctions',b'JunctionX')]:
            with self.assertRaises(ValueError):
                audit.report(self.raw['hydraulic.rpt'].replace(old,new),self.layout)

    def test_second_customer_omission_iteration_and_formula(self):
        lines=self.raw['observed.csv'].splitlines(keepends=True)
        for bad in (b'',lines[1],lines[2].rsplit(b',',1)[0]+b',1\n',lines[2].replace(b',2.0,',b',4.0,')):
            trace=b''.join([*lines[:2],bad,*lines[3:]])
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                audit.readback(SPEC,{**self.raw,'observed.csv':trace},True)
        with self.assertRaises(ValueError):
            audit.readback(SPEC,self.change(3600,3,0.),True)

    def test_hydraulic_vetoes_are_not_eligibility(self):
        g=self.layout
        flow=4*g.n
        status=flow+4*g.l
        # t=1000 is a near-zero filter flow in the native standby control.
        # Force a difference larger than the unchanged tolerance.
        cases=[(flow+1,1.,'FILTER_SYMMETRY'),(flow+3,0.,'CUSTOMER_SYMMETRY'),
               (flow+g.edge['RETURN'],-.0002,'BACKFLOW'),(status+g.edge['PUMP'],3.,'PUMP_SCHEDULE'),
               (3*g.n-1,3.8,'TANK_BALANCE'),(flow+g.l,1.,'VELOCITY'),
               (flow+2*g.l,100.,'HEAD_BALANCE')]
        for field,value,reason in cases:
            with self.subTest(reason=reason):
                result=audit.readback(SPEC,self.change(1000,field,value),True)
                self.assertFalse(result['valid'])
                self.assertIn(reason,result['reasons'])
        result=audit.readback(SPEC,{**self.raw,'hydraulic.rpt':self.raw['hydraulic.rpt']+b'\nWARNING\n'},True)
        self.assertIn('SOLVER_WARNING',result['reasons'])


if __name__=='__main__':
    unittest.main()
