"""Offline independent water pilot. No simulation, accelerator or solver bindings."""
import copy
import json
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_water_structure as w


class Service(unittest.TestCase):
    def test_window_and_reset(self):
        values = [7.5]*3600
        values[61] = 7.44
        values[62] = 7.46
        scores = [[t,t,float(t==61)] for t in range(3600)]
        self.assertEqual(w.monitor(values,scores),{61})
        scores[61][1] += 1
        with self.assertRaises(ValueError):
            w.monitor(values,scores)
        scores[61][1] -= 1
        scores[2][2] = 1.
        with self.assertRaises(ValueError):
            w.monitor(values,scores)

    def test_clip_after_bin_aggregation(self):
        ref = [.004]*3600
        case = ref.copy()
        case[900],case[901] = .003,.005
        case[910],case[911] = .002,.005
        rows,out,clear = w.accounting(ref,case,.004)
        self.assertEqual(out['first_incremental'],910)
        self.assertAlmostEqual(out['excess'],.001)
        self.assertEqual(clear,1800)
        report = w.coverage(rows,{909,910,911,920})
        self.assertEqual(report['affected_s'],10)
        self.assertEqual(report['active_s'],2)
        self.assertEqual(report['bin_count'],dict(full=0,partial=1,silent=0))
        self.assertAlmostEqual(report['bin_excess_L']['partial'],1.)

    def test_reference_loss_and_censoring(self):
        ref = [.004]*3600
        ref[210] = 0.
        case = ref.copy()
        case[1800:] = [.003]*1800
        rows,out,clear = w.accounting(ref,case,.004)
        self.assertEqual(out['first_absolute'],210)
        self.assertEqual(out['first_incremental'],1800)
        self.assertIsNone(clear)
        arm = w.score('case',{60,61,62,210,350,360,362,777,1801},rows,clear,1800)
        self.assertEqual(arm['starts'],[60,210,350,360,777,1801])
        self.assertEqual(arm['duplicates'],1)
        self.assertEqual(arm['clean'],290)
        self.assertEqual(arm['false_starts'],2)
        self.assertEqual(arm['leads'],[1440])
        self.assertEqual(arm['late_starts'],2)
        case[120] = .00399
        with self.assertRaises(ValueError):
            w.accounting(ref,case,.004)

    def test_no_event_coverage_undefined(self):
        ref = [.005]*3600
        rows,out,clear = w.accounting(ref,ref,.005)
        self.assertIsNone(out['first_incremental'])
        self.assertEqual(clear,1800)
        self.assertIsNone(w.coverage(rows,{380})['fraction'])
        controls = [w.score(k,{380} if k=='case' else set(),rows,clear,None) for k in w.ARMS]
        self.assertEqual(w.pooled(controls)['reasons'],['NO_EVENTS'])

    def test_clean_burden_uses_raw_ticks(self):
        ref = [.004]*3600
        case = ref.copy()
        case[500] = 0.
        rows,out,clear = w.accounting(ref,case,.004)
        a,b = [w.score(k,set(w.WINDOW),rows,clear,out['first_incremental']) for k in w.ARMS]
        self.assertEqual(a['occupied'],3540)
        self.assertEqual(b['timely'],0)
        self.assertEqual(w.pooled([a,b])['reasons'],['FALSE_STARTS','OCCUPANCY'])


@unittest.skipUnless((w.TRIAL/'receipt.json').is_file(), 'Original native acquisition required')
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = w.TRIAL/'litres_upstream'
        cls.raw = (cls.path/'pair/case/hydraulic.bin').read_bytes()
        cls.rows,cls.energy = w.binary(cls.raw,'upstream',True)
        cls.graph = w.load(cls.path/'graph.json')

    def test_all_native_pairs(self):
        r = w.audit(w.TRIAL)
        self.assertEqual(len(r['cells']),6)
        self.assertEqual(r['scored_decisions'],42480)
        self.assertEqual(r['raw_decisions'],43200)
        self.assertEqual(r['independent_families'],1)
        self.assertTrue(r['structural_readback_passed'])
        self.assertFalse(r['physical_service_validity_established'])
        self.assertEqual(len(r['pressure_law_departures']),6)
        self.assertAlmostEqual(r['contrasts']['litres']['upstream_minus_downstream_excess_L'],13.014557506)
        self.assertEqual(r['cells']['upper_upstream']['coverage']['active_s'],818)
        self.assertEqual(r['cells']['litres_downstream']['coverage']['active_s'],340)
        self.assertIsNone(r['cells']['upper_downstream']['recovered_s'])
        self.assertEqual(r['cells']['lower_upstream']['eligibility_exclusions'],['NO_EVENTS'])

    def test_frozen_binary_graph_and_warning(self):
        with self.assertRaises(ValueError):
            w.binary(self.raw,'downstream',True)
        for pos,fmt,change in [(0,'i',0),(1332,'i',3),(1388,'i',0),(1436,'f',10.),
                               (1468,'f',20.),(1496,'f',140.),(1528,'f',100.),(-8,'i',2)]:
            data = bytearray(self.raw)
            struct.pack_into('<'+fmt,data,pos,change)
            with self.subTest(offset=pos),self.assertRaises(ValueError):
                w.binary(data,'upstream',True)
        for v in [self.raw[:-1],self.raw+b'0']:
            with self.assertRaises(ValueError):
                w.binary(v,'upstream',True)

    def test_graph_mutations(self):
        for path,value in [(('solver','pressure_exponent','value'),1.),
                           (('control','closed_link'),'RETURN'),
                           (('public','node'),'CUSTOMER'),
                           (('judge','unit'),'L/s'),
                           (('links',0,'parameters','curve',0,'head','value'),11.4),
                           (('links',1,'parameters','minor_loss','value'),1),
                           (('links',3,'to'),'MANIFOLD'),
                           (('links',3,'kind'),'pipe'),
                           (('nodes',4,'parameters','capacity','value'),9.)]:
            model = copy.deepcopy(self.graph)
            cur = model
            for step in path[:-1]:
                cur = cur[step]
            cur[path[-1]] = value
            with self.subTest(path=path),self.assertRaises(ValueError):
                w.check_graph(model,'litres','upstream')

    def test_invalid_native_measurements(self):
        for t,index,v in [(0,34,-1.),(0,7,6.),(0,48,10.),(0,30,-1.),(0,20,7.5),
                          (1,29,.7),(1,8,float('nan')),(360,62,3.),(360,34,1.)]:
            rows = self.rows.copy()
            z = list(rows[t])
            z[index] = v
            rows[t] = tuple(z)
            with self.subTest(t=t,index=index),self.assertRaises(ValueError):
                w.physical(rows,'upstream',True,3.97,self.energy)

    def test_mismatched_inputs(self):
        old = w.baseline('litres')
        current = self.path/'pair/case/hydraulic.inp'
        with self.assertRaises(ValueError):
            w.verify_inp(current,old/'case/hydraulic.inp','litres','downstream')
        with self.assertRaises(ValueError):
            w.verify_inp(current,old/'case/hydraulic.inp','upper','upstream')
        with self.assertRaises(ValueError):
            w.verify_inp(current,old/'reference/hydraulic.inp','litres','upstream')

    def test_pressure_law_warning_not_silenced_by_clock_shift(self):
        stats = w.law(self.rows,3.97)
        self.assertFalse(stats['within_0_001_L_s'])
        self.assertTrue(all(v['seconds_over_0_001_L_s']>250 for v in stats['shifts'].values()))
        self.assertAlmostEqual(stats['shifts']['0']['peak_abs_L_s'],.10541911140371907)
        self.assertEqual(stats['witness'][0]['t_s'],1275)


if __name__ == '__main__':
    unittest.main()
