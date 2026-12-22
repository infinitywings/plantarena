"""Small controls for the three-rinse half-open mass ledger."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import review_cleaning_overlap as audit


def fixture():
    # Three six-tick windows followed by two trailing ticks.
    rows={}
    for n in range(21):
        rows[n]=dict(water=n,drain=n,reactor_in=n,received=.5*n,
                     out=max(0,n-3),receiver=30+.5*n-max(0,n-3),reactor=2,buffer=n/10)
    clean=dict(complete=True,hot_s=60.,start_s=0.,end_s=1.8,drained_kg=18,
               rinses=[dict(start_s=t/10,end_s=(t+6)/10,water_kg=6,reactor_receipt_kg=6,waste_receipt_kg=6)
                       for t in (0,6,12)],
               prior_marker_fraction=2e-6,reactor_heel_fraction=.1e-6)
    return rows,clean


class Controls(unittest.TestCase):
    def test_partial_overlap_and_tail(self):
        rows,clean=fixture()
        v=audit.clean_totals(rows,clean,60)
        self.assertEqual(v['waste_kg'],18)
        self.assertEqual(v['residual_drain_to_checkpoint_kg'],2)
        self.assertEqual(v['simultaneous_drain_and_discharge_s'],1.5)
        self.assertEqual(v['peak_receiver_and_hoses_mass_error_kg'],0)
        rows[4]['receiver']+=.125
        self.assertEqual(audit.clean_totals(rows,clean,60)['peak_receiver_and_hoses_mass_error_kg'],.125)

    def test_refuse_wrong_boundary(self):
        rows,clean=fixture()
        for delta in (dict(hot_s=59.4),dict(complete=False),dict(reactor_heel_fraction=.3e-6),
                      dict(rinses=clean['rinses'][:2]),dict(drained_kg=19)):
            with self.assertRaises(ValueError):
                audit.clean_totals(rows,dict(clean,**delta),60)
        with self.assertRaises(ValueError):
            audit.clean_totals(rows,clean,18)

    def test_no_hiding_missing_timestep(self):
        rows,clean=fixture()
        del rows[11]
        with self.assertRaises(ValueError):
            audit.clean_totals(rows,clean,60)

    def test_gap_between_rinses(self):
        rows,clean=fixture()
        r=deepcopy(clean)
        r['rinses'][1]['start_s']=.5
        with self.assertRaises(ValueError):
            audit.clean_totals(rows,r,60)

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Read compressed raw rows')
    def test_45701_rows(self):
        r=audit.audit()
        self.assertFalse(r['balance_passed'])
        self.assertEqual(r['rows'],45701)
        self.assertEqual([v['end_s'] for v in r['lines']],[4555.1,4568.6])
        self.assertTrue(all(v['peak_receiver_and_hoses_mass_error_kg']<1e-8 for v in r['lines']))
        self.assertEqual([v['simultaneous_drain_and_discharge_s'] for v in r['lines']],[197.6,198.1])


if __name__=='__main__':
    unittest.main()
