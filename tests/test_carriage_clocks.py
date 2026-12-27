"""Negative controls for measured PhysX time and selected drive replay."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import audit_carriage_clocks as audit


class CallbackEvidence(unittest.TestCase):
    def samples(self,hz=120):
        dt = audit.prior.f32(1/hz)
        return [dict(pre_s=[],post_s=[])]+[dict(pre_s=[dt],post_s=[dt]) for _ in range(2880)]

    def test_authored_rate_is_insufficient(self):
        for hz,registered,passed in [(60,[],False),(120,[],False),(120,[1/120],True)]:
            with self.subTest(hz=hz,registered=registered):
                rows,meta = audit.clocks(self.samples(hz),dict(author_hz=120,reported_dt=1/hz,scene_dts=registered))
                self.assertEqual(meta['clock_consistent'],passed)
                self.assertAlmostEqual(meta['callback_elapsed_s'],2880/hz,places=5)
                self.assertEqual(rows[-1],{})

    def test_callback_disagreement_or_missing_frame(self):
        settings = dict(author_hz=120,reported_dt=1/120,scene_dts=[1/120])
        for field,values in [('pre_s',[]),('post_s',[1/120,1/120]),('post_s',[audit.prior.f32(1/60)])]:
            rows = self.samples()
            rows[117][field]=values
            with self.assertRaises(ValueError):
                audit.clocks(rows,settings)
        with self.assertRaises(ValueError):
            audit.clocks(self.samples()[:-1],settings)
        with self.assertRaises(ValueError):
            audit.clocks(self.samples(),dict(settings,scene_dts=[1/120,1/120]))

    def test_archive_preserves_incompatible_results(self):
        result = audit.read(ROOT/'docs/evidence/plantarena-diagnostic-20261221/carriage_review/clocks01.json')
        self.assertEqual(result['reader'],audit.digest(Path(audit.__file__)))
        self.assertEqual(result['accepted'],['fresh_PGS_position'])
        self.assertEqual(len(result['rejected']),3)
        self.assertFalse(result['whole_testbed_qualified'])
        tgs = result['runs']['fresh_TGS_position']
        self.assertTrue(tgs['clock']['clock_consistent'])
        self.assertFalse(tgs['timing']['velocity_passed'])
        imported = result['runs']['import_PGS_position']
        self.assertEqual(imported['hashes']['scene.usda'],result['runs']['fresh_PGS_position']['hashes']['scene.usda'])
        self.assertFalse(imported['clock']['clock_consistent'])

    @unittest.skipUnless((ROOT/'outputs/plantarena_diag_20261221/clocks01').is_dir(),'Local evidence host')
    def test_full_readback(self):
        from replay_carriage_archive import historical_inputs
        self.enterContext(historical_inputs(audit.baseline))
        report = audit.audit(ROOT/'outputs/plantarena_diag_20261221/clocks01')
        self.assertEqual(report,audit.read(ROOT/'docs/evidence/plantarena-diagnostic-20261221/carriage_review/clocks01.json'))


if __name__=='__main__':
    unittest.main()
