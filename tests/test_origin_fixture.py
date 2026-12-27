"""No solver required. Reject missing, premature and deliberately changed readings."""
import importlib.util
from pathlib import Path
import unittest
from zipfile import ZipFile
import json

spec=importlib.util.spec_from_file_location('check',Path(__file__).resolve().parents[1]/'setup/audit_origin_fixture.py')
reader=importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)


class TestOriginReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan=json.loads(reader.SPEC.read_bytes())
        with ZipFile(reader.DATA/'source-readings.zip') as z:
            cls.original=z.read('labelled/trace.csv')

    def test_independent_arithmetic(self):
        study=reader.audit()
        self.assertTrue(study['passed'])
        self.assertFalse(study['package_delivery'])
        self.assertFalse(study['phase_recovery'])
        self.assertEqual(len(study['arms']),3)

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            reader.numbers(self.original[:-1])

    def test_public_clock(self):
        rows=reader.numbers(self.original)
        rows[234]['plant.consumedEpoch']=2
        with self.assertRaisesRegex(ValueError,'epoch'):
            reader.arm('labelled',rows,self.plan)

    def test_impossible_early_label(self):
        rows=reader.numbers(self.original)
        rows[10]['m1[2]']=.002
        with self.assertRaisesRegex(ValueError,'premature'):
            reader.arm('labelled',rows,self.plan)

    def test_ledger_replacement(self):
        rows=reader.numbers(self.original)
        rows[-1]['plant.storedOrigin[1]']=.09
        with self.assertRaisesRegex(ValueError,'origin'):
            reader.arm('labelled',rows,self.plan)

    def test_wrong_treatment(self):
        with self.assertRaises(ValueError):
            reader.arm('sealed',reader.numbers(self.original),self.plan)


if __name__=='__main__':
    unittest.main()
