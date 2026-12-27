"""Exercise the bundled V2 physical and PLC evidence without simulation."""
import copy
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import verify_collector_pair as verifier


class TestExcerpt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index=verifier.read(verifier.INDEX)
        cls.rows,_=verifier.endpoints(cls.index)
        def decode(name):
            raw=verifier.unpack('recovery/'+name+'.jsonl.gz',cls.index)
            return [verifier.wet.decode(line) for line in raw.splitlines()]
        cls.frames=decode('frames')
        cls.plc=decode('controller')
        cls.receipts=decode('receipts')
        cls.waste=decode('waste')

    def test_recorded_result(self):
        result=verifier.audit()
        self.assertEqual(verifier.encode(result),verifier.encode(verifier.read(verifier.PACKAGE/'compact01.json')))
        self.assertEqual(result['shift_s'],6.3)
        self.assertIsNone(result['arms']['matched']['observed_package_deliveries'])
        self.assertFalse(result['whole_testbed_qualified'])

    def test_disturbed_inputs(self):
        for n,word in [(1,5),(51,6),(232,7),(245,10),(301,12)]:
            plc=list(self.plc)
            plc[n+1]=copy.deepcopy(plc[n+1])
            plc[n+1]['written'][word]^=1
            with self.subTest(n=n),self.assertRaises(ValueError):
                verifier.control('recovery',self.frames,plc,self.receipts,self.waste,self.rows)

    def test_spurious_permit_or_pump(self):
        for n,field in [(1,'dose'),(155,'destination'),(231,'permit'),(248,'drain'),(388,'permit')]:
            receipts=list(self.receipts)
            receipts[n]=copy.deepcopy(receipts[n])
            receipts[n]['command'][field]^=1
            with self.subTest(n=n),self.assertRaises(ValueError):
                verifier.control('recovery',self.frames,self.plc,receipts,self.waste,self.rows)

    def test_source_and_motion_disagreement(self):
        for n,key,value in [(240,'frame',239),(2808,'mass_kg',.151),(600,'p',[3.15,-1.02,.92])]:
            frames=list(self.frames)
            frames[n]=dict(frames[n],**{key:value})
            with self.subTest(n=n),self.assertRaises(ValueError):
                verifier.control('recovery',frames,self.plc,self.receipts,self.waste,self.rows)

    def test_untracked_exchange(self):
        records=list(self.receipts)
        records[295]=dict(records[295],exchange=None)
        with self.assertRaises(ValueError):
            verifier.custody.total_stock(self.rows,records,self.waste,'recovery')

    def test_reject_changed_decompressed_pin(self):
        modified=copy.deepcopy(self.index)
        modified['files']['joined.csv.gz']['sha256']='a'*64
        with self.assertRaises(ValueError):
            verifier.endpoints(modified)


if __name__=='__main__':
    unittest.main()
