"""Checks against the portable archive without running the original simulators."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import verify_prime_excerpt as excerpt


class PortableTrace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base=excerpt.EVIDENCE
        live=base/'live02'
        hashes=excerpt.read(base/'live_review/hr01.json')['files']
        cls.wet=excerpt.data(live,'joined.csv',excerpt.JOINED)
        cls.frames=[json.loads(b) for b in excerpt.data(live,'frames.jsonl',hashes['frames.jsonl'])]
        cls.receipts=[json.loads(b) for b in excerpt.data(live,'receipts.jsonl',hashes['receipts.jsonl'])]
        cls.cfg=excerpt.read(excerpt.v.wet.CFG)

    def test_checked_in_example(self):
        result=excerpt.review()
        self.assertEqual(result,excerpt.read(excerpt.EVIDENCE/'live_review/compact01.json'))
        self.assertEqual((result['scans'],result['transfers'],result['frames']),(240,150,2881))
        self.assertFalse(result['whole_testbed_qualified'])
        self.assertTrue(result['strict_timing'])

    def test_incomplete_wet_or_physics(self):
        for wet,frames,receipts in [(self.wet[:-1],self.frames,self.receipts),
                                    (self.wet,self.frames[1:],self.receipts),
                                    (self.wet,self.frames,self.receipts[:230])]:
            with self.assertRaisesRegex(ValueError,'Incomplete'):
                excerpt.liquid(wet,frames,receipts,self.cfg)

    def test_change_receipt_after_rehash(self):
        for j,field,value in [(58,'request',0),(144,'delta',[0,0,0]),(100,'phase','parked'),
                             (114,'permit_lower',True),(40,'high',False)]:
            altered=copy.deepcopy(self.receipts)
            altered[j][field]=value
            with self.subTest(tick=j),self.assertRaises(ValueError):
                excerpt.liquid(self.wet,self.frames,altered,self.cfg)

    def test_wrong_elapsed_order_and_wet_shift(self):
        wet=list(self.wet)
        wet[18],wet[19]=wet[19],wet[18]
        with self.assertRaises(ValueError):
            excerpt.liquid(wet,self.frames,self.receipts,self.cfg)
        with self.assertRaises(ValueError):
            excerpt.data(excerpt.EVIDENCE/'live02','joined.csv','0'*64)

    def test_missing_physical_presence(self):
        replacement=list(self.frames)
        n=12*63
        replacement[n]=dict(replacement[n],p=[3.15,-1.02,.92])
        with self.assertRaises(ValueError):
            excerpt.liquid(self.wet,replacement,self.receipts,self.cfg)


if __name__=='__main__':
    unittest.main()
