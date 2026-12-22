"""Band comparison boundaries and completeness controls."""
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import review_band_campaign as review


class BandCampaign(unittest.TestCase):
    def test_each_condition_required(self):
        self.assertTrue(review.decision(True,True,True,True,True))
        for index in range(5):
            control = [True]*5
            control[index] = False
            self.assertFalse(review.decision(*control))

    def test_nine_streams_and_unmatched_suffixes(self):
        def sample(n):
            return {k:list(range(n*(5 if k.startswith('dry_') else 12 if k=='rail_target' else 1)))
                    for k in ['dry_input','dry_output','dry_command','wet_input','wet_output','wet_command',
                              'product_endpoint','package_station','rail_target']}
        x, y = sample(3), sample(4)
        y['dry_command'][7] = 1000
        z = review.compare_streams(x,y,3)
        self.assertEqual(z['dry_command']['first'],dict(index=8,frame=24,block='K'))
        self.assertEqual(z['dry_input']['band_excess'],5)
        self.assertEqual(z['rail_target']['band_excess'],12)
        self.assertEqual(z['rail_target']['point_excess'],0)
        with self.assertRaises(ValueError):
            review.compare_streams(x,y,4)
        y.pop('dry_input')
        with self.assertRaises(ValueError):
            review.compare_streams(x,y,3)

    def test_control_cannot_claim_a_band(self):
        with self.assertRaises(ValueError):
            review.snapshot(ROOT,'0'*64)

    @unittest.skipUnless((review.TRIAL/'short/preflight/manifest.json').exists(), 'Requires local source snapshots')
    def test_registered_inputs(self):
        approved = review.preflight()
        self.assertEqual(approved['s1_collector']['rail']['revision'],2)
        self.assertEqual(approved['s1_collector']['rail']['half_width_m'],1e-5)
        self.assertEqual(approved['order_count'],2)
        self.assertEqual(len(approved['source_sha256']),128)
        with self.assertRaises(ValueError):
            review.snapshot(review.OLD/'short/preflight',review.BAND)


if __name__=='__main__':
    unittest.main()
