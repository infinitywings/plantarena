"""Portable checks of the publication boundary, applied clocks and bounded evidence."""
import importlib.util
import json
from pathlib import Path
import unittest
from zipfile import ZipFile

BASE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('connection',BASE/'setup/read_connection_recordings.py')
reader=importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)


class TestPair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(reader.DATA/'connection.zip') as z:
            cls.content={n:z.read(n) for n in z.namelist()}
        cls.receipts=[reader.document(reader.DATA/('live0'+str(i))/'receipt.json',p)
                      for i,p in enumerate(reader.PINS,1)]

    def test_replay(self):
        result=reader.replay()
        self.assertEqual(result['publications'],3001)
        self.assertEqual(result['raw_rows'],5975)
        self.assertEqual(result['off_grid'],14)
        self.assertEqual(len(result['command_observed_ticks']),11)
        self.assertEqual(len(result['changed']),4)
        self.assertEqual(result['origin_admitted_kg'],0)
        self.assertFalse(result['production_admitted'])

    def test_missing_opening(self):
        with self.assertRaises(ValueError):
            reader.restore(dict(self.content, **{'unpublished.csv':b''}),self.receipts)

    def test_edited_header(self):
        altered=dict(self.content)
        altered['native.csv']=altered['native.csv'].replace(b'wet.water.raw.mass',b'wet.stock.raw.mass',1)
        with self.assertRaises(ValueError):
            reader.restore(altered,self.receipts)

    def test_short_solver(self):
        altered=dict(self.content)
        altered['solver.csv']=altered['solver.csv'][:-1]
        with self.assertRaises(ValueError):
            reader.restore(altered,self.receipts)

    def test_swapped_receipts(self):
        with self.assertRaises(ValueError):
            reader.restore(self.content,list(reversed(self.receipts)))

    def test_nonfinite(self):
        for token in ('NaN','inf','-inf'):
            with self.assertRaises(ValueError):
                reader.number(token)


if __name__=='__main__':
    unittest.main()
