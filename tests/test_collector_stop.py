"""Offline generated-program replay readback. No simulator or controller owner.

python -I -S -B tests/test_collector_stop.py --evidence outputs/plantarena_plc_20261221/stop_checks/trial02
"""
import json
from pathlib import Path
import sys
import unittest

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from setup import check_collector_stop as s

EXPLICIT=__name__=='__main__' and sys.argv[1:2]==['--evidence']
FOLDER=s.OUT/'trial02'
if EXPLICIT:
    FOLDER=Path(sys.argv[2]).resolve()
    del sys.argv[1:3]


class Controls(unittest.TestCase):
    def test_scope(self):
        for p in [s.OUT,s.QA,s.PRIME,s.GROUP]:
            with self.assertRaises(ValueError):
                s.execute(p)

    def test_order_and_sizes(self):
        self.assertEqual(s.LAYOUTS[True].size,628)
        self.assertEqual(s.LAYOUTS[False].size,4248)
        self.assertEqual(len(s.STOPS),8)
        self.assertEqual(len(set(s.CASES)),13)
        self.assertIn('plc.run();',s.DRIVER)

    def test_corrupt_sequence(self):
        with self.assertRaises(ValueError):
            s.image(dict(written=[1],seq=1,qw=[2]),True)


@unittest.skipUnless(EXPLICIT or (FOLDER/'report.json').is_file(), 'Native archive not present')
class Compiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=s.review(FOLDER)
        cls.old=s.decode(FOLDER,'2')
        cls.new=s.decode(FOLDER,'3')

    def test_bound_readback(self):
        self.assertEqual(self.report,s.read(FOLDER/'report.json'))
        self.assertFalse(self.report['whole_testbed_qualified'])
        self.assertEqual(self.report['original_schedule'],dict(dry=33960,wet=6792))
        self.assertEqual(s.sha(FOLDER/'images.bin'),'d4ecd9a8380b2cbc3e08fcb141f7b4d1a09b1696091006e6bb690af22967831f')
        for key in ['2','3']:
            self.assertEqual((FOLDER/('v'+key)/'run.stderr').read_bytes(),b'')

    def test_first_disagreement_and_held_dose(self):
        old,new=self.old['fill'],self.new['fill']
        self.assertEqual(next(r['scan'] for r in old if r['dry_diff'] or r['wet_diff']),4000)
        self.assertFalse(any(r['dry_diff'] or r['wet_diff'] for r in new))
        fields=('item','cmd','head','valve','allow','stop','mask')
        self.assertEqual(tuple(old[3999][k] for k in fields),(2006,0,4,0,0,1,259))
        self.assertEqual(tuple(new[3999][k] for k in fields),(2006,23,2,1000,1,1,259))
        self.assertEqual((old[-1]['phase'],old[-1]['done']),(9,5))
        self.assertEqual((new[-1]['phase'],new[-1]['done']),(8,7))

    def test_eight_phase_boundaries(self):
        for phase,(name,at) in enumerate(s.STOPS.items(),1):
            old,new=self.old[name],self.new[name]
            self.assertEqual(new[at-1]['before'],phase)
            self.assertEqual(old[at-1]['before'],phase)
            self.assertTrue(all(not r['ext_a'] and not r['ext_b'] for r in new[at-1:4440]))
            self.assertEqual((new[4337]['phase'],new[4337]['done'],new[4434]['phase']),(8,6,1))
            if phase in (2,3,5,6,7):
                self.assertEqual(old[4439]['phase'],phase)
                self.assertEqual(old[4439]['mask'] & 32,32)
                self.assertEqual(new[4439]['mask'] & 32,0)

    def test_stopped_and_resume(self):
        rows=self.new['fill']
        self.assertEqual([r['scan'] for r in rows if r['stop']==2],list(range(6681,6781)))
        self.assertTrue(all(r['mask']==0 and r['allow'] and not r['valve'] for r in rows[6680:6780]))
        self.assertEqual([rows[n-1]['stop'] for n in (6781,6782)],[3,0])

    def test_tail_and_small_residual(self):
        tail=self.new['fill'][4300:4323]
        self.assertEqual(len(tail),23)
        self.assertTrue(all((r['head'],r['route'],r['valve'])==(4,2,0) for r in tail))
        self.assertEqual(self.new['fill'][4323]['route'],0)
        p=self.report['historical_packets']
        self.assertAlmostEqual(p['after_request_kg'],.005824743008163935,places=14)
        self.assertAlmostEqual(p['from_432_4s_kg'],5.75660257240429e-8,places=15)

    def test_controls(self):
        for name,code in [('home_lost',15),('stale_echo',2),('wrong_grams',21)]:
            for row in self.new[name][3999:]:
                self.assertEqual((row['failure'],row['allow'],row['cmd'],row['valve']),(code,0,0,0))
        for row in self.new['receiver_wait'][3924:]:
            self.assertEqual((row['head'],row['route'],row['valve']),(3,0,0))
        self.assertEqual(self.old['receiver_wait'][3924]['route'],2)
        self.assertEqual(self.new['blocked_feed'][3923]['cmd'],7)
        self.assertEqual(self.new['blocked_feed'][3924]['valve'],0)
        self.assertEqual(self.new['blocked_feed'][3925]['valve'],1000)

    def test_corrupt_evidence(self):
        for name,n,patch in [('fill',4000,dict(cmd=0)),('fill',4000,dict(ext_b=1)),
                             ('tail',4310,dict(route=0)),('home_lost',4000,dict(allow=1)),
                             ('fill',6685,dict(mask=32)),('fill',6000,dict(wet_diff=1))]:
            rows=list(self.new[name])
            rows[n-1]=rows[n-1]|patch
            with self.subTest(name=name,n=n),self.assertRaises(ValueError):
                s.measure(name,rows,'3')


if __name__=='__main__':
    unittest.main()
