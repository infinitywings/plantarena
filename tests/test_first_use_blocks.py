"""Offline companion examples and controls."""
import importlib.util
import json
import math
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'outputs/plantarena_user_20261221/guest_a'
PACK=ROOT/'distribution/plantarena-local/first-use'
spec=importlib.util.spec_from_file_location('block_review',PACK/'check_water_blocks.py')
checks=importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)
PIN='c833dc7118ca292c16d9792f632154cce8114886ca4321c4e01a71214f704d5a'


class FirstUse(unittest.TestCase):
    def test_example_cancellation(self):
        sample=[.003]*5+[.005]*5
        self.assertEqual(checks.volume(sample,.004),0.)
        self.assertAlmostEqual(sum(max(0,.004-x) for x in sample),.005)

    def test_no_delivery(self):
        self.assertAlmostEqual(checks.volume([0]*10,.004),.04)
        self.assertAlmostEqual(checks.volume([.003]*10,.004),.01)

    def test_invalid_delivery(self):
        for samples in ([0.]*9,[0.]*11,[math.nan]*10,[math.inf]*10,[-.001]*10):
            with self.assertRaises(ValueError):
                checks.volume(samples,.004)

    def test_input_identity(self):
        with self.assertRaises(ValueError):
            checks.pairs([('sensor',1),('sensor',2)])

    def test_recorded_kit(self):
        root=ROOT/'docs/evidence/plantarena-controller-20261221'
        study=checks.read(root/'first_use01.json')
        package=checks.read(root/'example01/receipt.json')
        result=checks.read(root/'example01/recheck02.json')
        self.assertEqual(checks.sha(PACK/'check_water_blocks.py'),package['reader_sha256'])
        self.assertEqual(package['input_sha256'],study['external_receipt'])
        self.assertEqual(package['sha256'],result['zip_sha256'])
        self.assertTrue(result['coverage_cells_identical'])
        self.assertFalse(result['report_bytes_identical'])
        self.assertEqual(result['different_fields'],['python'])
        for a,b in zip(study['cells'],package['example']['cells'],strict=True):
            for k,v in b.items():
                self.assertAlmostEqual(v,a[k],places=7)

    @unittest.skipUnless((BASE/'service.json').exists(),'First user study on evidence host')
    def test_external_pin(self):
        result=checks.verify(BASE/'run',BASE/'service.json',PIN)
        self.assertEqual(len(result['cells']),3)
        with self.assertRaises(ValueError):
            checks.verify(BASE/'run',BASE/'service.json','a'*64)


if __name__=='__main__':
    unittest.main()
