"""Screening controls, no native runtime launch."""
from pathlib import Path
import sys
import unittest
import os

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import wet_numerical_screen as s


class Check(unittest.TestCase):
    def test_unsigned_template_rejected(self):
        for arm in s.TRIALS:
            with self.assertRaisesRegex(ValueError,'initialization'):
                s.change(b'<DefaultExperiment/>',arm)

    def test_unregistered_setting(self):
        with self.assertRaises(ValueError):
            s.change(b'', 'other')

    def test_never_run_unlocked(self):
        if not os.environ.get('PLANTARENA_WET_SCREEN'):
            with self.assertRaisesRegex(ValueError,'exclusive'):
                s.run(Path('no-screen'),'1'*64)

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Local archives')
    def test_frozen_startup(self):
        pin='e84a0c23ae954e91b82cf814afe1fffce76579dc80d1ac5d6f0950bf8abfd850'
        design=s.validate(s.HOME/'screen02',pin)
        baseline=design['baseline']
        self.assertEqual(baseline['samples'],3001)
        self.assertEqual(baseline['changes'],[2,21,234,601,904,1054,1217,2362,2537,2656,2866])
        self.assertAlmostEqual(baseline['peaks']['phase_energy_J'],.8309864231850952,places=7)
        self.assertEqual(len({a['exe'] for a in design['settings'].values()}),1)
        self.assertEqual(len({a['xml'] for a in design['settings'].values()}),4)
        self.assertFalse(design['admitted'])
        self.assertFalse(design['verified'])


if __name__=='__main__':
    unittest.main()
