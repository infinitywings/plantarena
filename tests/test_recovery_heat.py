"""Check the acquisition clock, distinct interval energies and independent condensate witness."""
import io
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import review_recovery_heat as heat


def sample(tick, hot, a, b, cold=0., vapor=0., liquid=0., drain=0.):
    return {'time':tick*.1,'wet.recoveryHeat[1]':hot,'wet.recoveryHeat[2]':cold,
            'wet.hot.deliveredHeat[1]':a,'wet.hot.deliveredHeat[2]':b,
            'wet.recoveryFlow[1]':.06,'wet.hot.branchFlow[1]':.35,'wet.hot.branchFlow[2]':.35,
            'rec.vaporKg':vapor,'rec.condKg':liquid,'rec.condensateKg':drain}


class Thermal(unittest.TestCase):
    def test_both_and_condensate(self):
        study=heat.ThermalOverlap()
        study.add(sample(0,0,0,0,liquid=1.2))
        study.add(sample(1,4,3,2,-4,.0002,1.199,.0012))
        report=study.report()
        self.assertTrue(report['passed'])
        self.assertEqual(report['with_each'],[1,1])
        self.assertAlmostEqual(report['concurrent_liquid_gain_kg'],.0002)

    def test_history_is_not_overlap(self):
        study=heat.ThermalOverlap()
        study.add(sample(0,0,0,0))
        study.add(sample(1,1,0,0))
        study.add(sample(2,1,4,2,-3,.02,.02))
        self.assertFalse(study.report()['passed'])
        self.assertEqual(study.report()['intervals'],0)

    def test_interleaved_branches(self):
        study=heat.ThermalOverlap()
        study.add(sample(0,0,0,0))
        study.add(sample(1,1,0,3,-3,.02,.02))
        study.add(sample(2,2,1,3,-4,.04,.04))
        self.assertFalse(study.report()['passed'])
        self.assertEqual(study.report()['with_each'],[1,1])

    def test_missing_liquid_witness(self):
        study=heat.ThermalOverlap()
        study.add(sample(0,0,0,0))
        study.add(sample(1,4,3,2,-4,.0002))
        self.assertFalse(study.report()['passed'])

    def test_missing_clock(self):
        study=heat.ThermalOverlap()
        study.add(sample(0,0,0,0))
        with self.assertRaisesRegex(ValueError,'gap'):
            study.add(sample(2,4,3,2,-4,.0002))

    def test_original_native_scan_clock(self):
        with ZipFile(ROOT/'docs/evidence/plantarena-recovery-20261222/joint/connection.zip') as z:
            result=heat.review_scans(io.TextIOWrapper(z.open('solver.csv')),300)
        self.assertEqual(result['scans'],1501)
        self.assertEqual([x['tick'] for x in result['transitions']],[1000,1213])

    def test_scan_skip(self):
        s=heat.PhaseScans()
        with self.assertRaisesRegex(ValueError,'epoch'):
            s.add({'time':.2,'rec.scanNumber':1})


if __name__=='__main__':
    unittest.main()
