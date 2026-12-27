"""Check separate priming, previous S identity, and post-close custody."""
import unittest
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.materialflow.collector_custody import ReceiptRouter
from sim.materialflow.quality_release import Segregation

ROOT=Path(__file__).resolve().parents[1]
JOIN=29318


class Handoff(unittest.TestCase):
    def setUp(self):
        self.router=ReceiptRouter(JOIN)
        self.events=[]
        import json
        p=json.loads((ROOT/'configs/design/s1_quality_release_v1.json').read_bytes())
        self.qa=Segregation(p,JOIN,self.events.append)

    def advance(self,state=1,item=None,feed=False,seen=None,kg=0.,prime=False,batch=1):
        t=self.router.next
        image=dict(A=dict(state=1,batch=1,prime=False),B=dict(state=state,batch=batch,prime=prime))
        previous=dict(A=dict(item=None,feed=False),B=dict(item=item,feed=feed))
        receipt=self.router.observe(t,(t-JOIN)*60,image,previous,dict(A=None,B=seen),
                                    dict(A=[0.,0.,0.],B=[kg,kg*1e-6,kg*100000.]))
        self.qa.grant((1+t-JOIN)*60,receipt['wet'],receipt['feed'])
        return receipt['receipts']['B']

    def test_prime_and_real_package_with_post_idle_tail(self):
        self.advance()
        x=self.advance(2,seen='CUP_B',kg=.24,prime=True)
        self.assertTrue(x['collector_grant'])
        self.assertFalse(x['package_grant'])
        for state in (4,1):
            self.assertTrue(self.advance(state,seen='CUP_B',kg=.001,prime=True)['tail'])
        self.advance()
        self.assertFalse(self.qa.lots)
        self.assertEqual(self.qa.last_batch,{'A':0,'B':0})
        self.assertTrue(self.advance(3,'B000',True,'B000')['waiting'])
        for i in range(2):
            self.assertTrue(self.advance(2,'B000',True,'B000',.48)['package_grant'])
        for state in (4,1):
            row=self.advance(state,'B000',False,'B000',.003)
            self.assertEqual(row['owner'],'B000')
            self.assertTrue(row['tail'])
        self.advance()
        self.advance(2,'B001',True,'B001',.1)
        self.assertEqual([(x['item_id'],x['first']) for x in self.events],[('B000',True),('B001',False)])

    def test_no_cross_booking(self):
        for args in ((2,None,False,None,.01,False),(2,'B000',True,'CUP_B',.01,True),
                     (2,None,False,'B000',.01,True),(3,'B000',True,'B000',.005,False),
                     (2,'A002',True,'B000',.01,False),(4,'B000',False,'B000',.01,False),
                     (1,None,False,None,.001,False),(1,None,False,None,-.001,False)):
            self.setUp()
            with self.subTest(args=args),self.assertRaises(ValueError):
                self.advance(*args)
            with self.assertRaisesRegex(ValueError,'Latched'):
                self.advance()

    def test_id_and_batch_must_match_until_quiet(self):
        for item,seen,batch in [('B001','B000',1),('B000','B001',1),('B000','B000',2)]:
            self.setUp()
            self.advance(2,'B000',True,'B000',.1)
            with self.assertRaises(ValueError):
                self.advance(4,item,False,seen,.001,batch=batch)

    def test_no_duplicate_openings(self):
        self.advance(2,seen='CUP_B',kg=.24,prime=True)
        self.advance(4,seen='CUP_B',kg=.002,prime=True)
        with self.assertRaises(ValueError):
            self.advance(2,seen='CUP_B',kg=.001,prime=True)
        self.setUp()
        self.advance(2,'B001',True,'B001',.1)
        self.advance(4,'B001',False,'B001',.001)
        with self.assertRaises(ValueError):
            self.advance(2,'B001',True,'B001',.01)

    def test_late_or_duplicate_scan(self):
        for tick,clock in ((JOIN+1,0),(JOIN,60),(JOIN-1,0),(True,0)):
            with self.assertRaisesRegex(ValueError,'clocks'):
                ReceiptRouter(JOIN).observe(tick,clock,{},{},{},{})


if __name__=='__main__':
    unittest.main()
