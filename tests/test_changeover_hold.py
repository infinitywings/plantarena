"""Regression checks for the archived second hold and inventory projection."""
import json
import os
from pathlib import Path
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1]
audit = runpy.run_path(str(ROOT/'setup/check_changeover_hold.py'))


class Changeover(unittest.TestCase):
    def test_half_open_and_gaps(self):
        band = audit['band']([0., 327., 328., 330., 329., 330., 328.], 328., 1, 6)
        self.assertEqual(band, dict(first_s=.1, last_s=.4, exposure_s=.3, interruptions=1, longest_s=.2))

    def test_invalid_dwell(self):
        for interval in ((0, 2), (1, 1), (-1, 1), (1, 5)):
            with self.assertRaises(ValueError):
                audit['band']([0., 0.], 328., *interval)

    def test_opposite_shift_after_changeover(self):
        for requested, prior in ((.3, .6),(.6, .3)):
            f = audit['forecast'](requested,prior,1.75,2.,18.,prior)
            self.assertAlmostEqual(f['predicted_with_planned_mass'], requested)
            self.assertAlmostEqual(f['predicted_with_charge_marker']-requested, (prior-requested)*.25/20.)
        with self.assertRaises(ValueError):
            audit['forecast'](.3, .6, 1.75, 2., 0., .59)

    @unittest.skipUnless(os.getenv('PLANTARENA_WET_OBSERVE')=='1','Full seven-part archive')
    def test_archived_result(self):
        expected = json.loads((audit['OBS']/'hold11.json').read_bytes())
        result = audit['evaluate']()
        self.assertEqual(result, expected)
        self.assertEqual(result['rows'], 76001)
        self.assertFalse(result['admitted'])
        self.assertEqual([row['physical']['exposure_s'] for row in result['lines']], [241.,181.])
        self.assertEqual([row['sensor']['exposure_s'] for row in result['lines']], [240.,180.])
        self.assertTrue(all(row['second_dose'] is None for row in result['lines']))
        self.assertEqual([v['sample'] for v in result['failures']], [28787, 28791, 34199])
