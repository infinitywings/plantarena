"""Paired-view checks for closeout of the second return interval."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
import os

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'setup'))
import review_recovery_windows as windows

GATES=dict(clock_s=1e-7,reverse_kg=1e-8,origin_kg=1e-7,mass_kg=1e-6,
           origin_witness_kg=1e-6,marker_kg=1e-11,phase_ppm=[1.95,2.1],return_K=309.15)


def fixture():
    seq=[]
    m=first=second=0.
    for i,(a,b,u) in enumerate([(0,0,0),(.55,0,.01),(0,0,0),(.06,1.2,.02),(0,0,0)]):
        row=dict.fromkeys(windows.NAMES,0.)
        m+=a+b+u
        first+=a
        second+=b
        for k in ('rec.acceptedKg','wet.admittedMass'):
            row[k]=m
        for k in ('rec.acceptedT','wet.admittedTracer'):
            row[k]=2e-6*m
        for k in ('rec.acceptedOrigin','wet.admittedOrigin','rec.pumped'):
            row[k+'[1]']=first
            row[k+'[2]']=second
        row.update({'rec.trip':False,'time':i/10,'rec.accepted':float(a+b>0),'rec.transfer':float(a+b>0),
                    'rec.outPPM':2.,'rec.outT':305.})
        seq.append(row)
    return seq


class Returns(unittest.TestCase):
    def test_mixed_second_origin(self):
        r=windows.integrate(fixture(),GATES)
        self.assertAlmostEqual(r['windows'][1]['lot1_kg'],.06)
        self.assertAlmostEqual(r['windows'][1]['untagged_kg'],.02)
        self.assertAlmostEqual(r['windows'][1]['lot2_kg'],1.2)
        self.assertFalse(r['downstream_witnessed'])

    def test_open_edge_and_skips(self):
        rows=fixture()
        for bad in [rows[:-1],rows[1:],rows[:2]+rows[3:],rows[:2]+rows[1:]]:
            with self.assertRaises(ValueError):
                windows.integrate(bad,GATES)

    def test_no_alias_or_quality_override(self):
        for key in ('wet.admittedMass','wet.admittedOrigin[1]','rec.pumped[2]','rec.acceptedT',
                    'rec.outPPM','rec.outT','rec.transfer','rec.trip'):
            with self.subTest(key=key):
                rows=deepcopy(fixture())
                rows[1][key]=400.
                with self.assertRaises(ValueError):
                    windows.integrate(rows,GATES)

    def test_only_actual_outlet_counts(self):
        rows=fixture()
        rows[3]['wet.line[1].stockFeed.transferredOrigin[1]']=1e-8
        self.assertFalse(windows.integrate(rows,GATES)['downstream_witnessed'])
        rows[3]['wet.line[1].stockFeed.transferredOrigin[1]']=1e-4
        self.assertTrue(windows.integrate(rows,GATES)['downstream_witnessed'])

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Original sealed archive')
    def test_grid(self):
        r=windows.audit()
        self.assertEqual(r['rows'],51601)
        self.assertFalse(r['admitted'])
        self.assertAlmostEqual(r['gross_admission_kg'],1.90314,places=6)
        self.assertEqual([v['intervals'] for v in r['windows']],[466,1122])
        self.assertGreater(r['windows'][1]['lot1_kg'],.06)


if __name__=='__main__':
    unittest.main()
