"""Commissioning driver controls without running native plant models."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('wet_slice',ROOT/'setup/run_s1_wet_prime.py')
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.cfg = run.read(run.CFG)
        self.join = self.cfg['join_tick']
        self.cup = run.Collector(self.cfg)

    def test_source_pin_and_measured_request_windows(self):
        self.assertEqual(run.sha(run.CFG),run.CFG_HASH)
        if not run.PLC.exists():
            self.skipTest('The original PLC history is local to the evidence host.')
        self.assertEqual(run.check_inputs(self.cfg)['lane_heads'],{'A':[1,'A'],'B':[2,'B']})

    def test_false_schedule_or_gap_fails(self):
        cfg = dict(join_tick=4,stop_tick=6,windows={'A':[[4,5]],'B':[[4,6]]})
        a = dict(tick=4,seq=4,diff=[],req=[1,1])
        b = dict(tick=5,seq=5,diff=[],req=[0,1])
        run.schedules(cfg,[a,b])
        for bad in ([a],[b],[a,a],[a,dict(b,seq=4)],[a,dict(b,diff=['D'])],[a,dict(b,req=[1,1])]):
            with self.assertRaises(ValueError):
                run.schedules(cfg,bad)

    def test_interlocks_and_switches(self):
        for tick in range(self.join,self.join+50):
            present,high = run.switches(self.cfg,tick,None)
            state = self.cup.scan(tick,0.,present,high,1)
            self.assertEqual(state,'absent' if tick<self.join+20 else 'high')
            self.assertEqual(run.distribution(self.cfg,tick,state),([0,0],[None,None]))
        self.assertFalse(self.cup.started)
        self.assertEqual(self.cup.scan(self.join+50,0.,True,False,1),'prime')

    def test_conservative_capacity(self):
        for load,grant in ((.01,1),(0.,2),(0.,4)):
            with self.assertRaises(ValueError):
                run.Collector(self.cfg).scan(0,load,True,False,grant)
        self.cup.cup['capacity_kg']=.29
        with self.assertRaises(ValueError):
            self.cup.scan(0,0.,True,False,1)

    def test_settled_tail_held_until_exchange(self):
        self.cup.scan(0,0.,True,False,1)
        self.assertEqual(self.cup.scan(5,.249,True,False,2),'prime')
        for tick in range(6,66):
            phase = self.cup.scan(tick,.25 if tick==6 else .256,True,False,2 if tick==6 else 1)
            self.assertEqual(phase,'settle')
            self.assertEqual(run.distribution(self.cfg,self.join+tick,phase),([0,0],[None,'cup']))
        for tick in range(66,96):
            self.assertEqual(self.cup.scan(tick,.256,False,False,1),'clearance')
        self.assertEqual(self.cup.scan(96,.256,False,False,1),'ready')
        self.cup.scan(150,1.26,False,False,2)
        self.assertEqual(self.cup.reported,.256)
        with self.assertRaises(ValueError):
            self.cup.scan(152,1.26,True,False,1)

    def test_missing_capacity_or_presence_latches(self):
        for present,high,kg in ((False,False,.02),(True,True,.21),(True,False,.300)):
            cup = run.Collector(self.cfg)
            cup.scan(0,0.,True,False,1)
            with self.assertRaises(ValueError):
                cup.scan(1,kg,present,high,2)
            with self.assertRaises(ValueError):
                cup.scan(2,.05,True,False,2)
            self.assertTrue(cup.fault)

    def test_missed_exchange_or_not_closed(self):
        self.cup.scan(0,0.,True,False,1)
        self.cup.scan(1,.25,True,False,2)
        for present,high,grant in ((True,False,1),(False,False,4),(False,True,1)):
            with self.assertRaises(ValueError):
                self.cup.scan(61,.258,present,high,grant)
        for state in ('absent','high','prime','settle','clearance'):
            with self.assertRaises(ValueError):
                run.distribution(self.cfg,29686,state)

    def test_packages_and_indexing(self):
        for state in ('ready','bypass'):
            for t,commands,recipients in ((29685,[0,0],[None,None]),(29686,[1,1],['A000','B000']),
                                          (30035,[0,1],['A000','B000']),(30042,[0,0],['A000','B000']),
                                          (30382,[1,0],['A001','B000']),(30389,[1,1],['A001','B001']),
                                          (30749,[0,0],['A001','B001'])):
                self.assertEqual(run.distribution(self.cfg,t,state),(commands,recipients))

    def test_no_untracked_packet_or_overflow(self):
        totals = {'cup':[0.,0.,0.],'A000':[0.,0.,0.],'unassigned':[0.,0.,0.]}
        run.book(totals,['A000','cup'],[[.01,1e-8,5],[.254,1.2e-8,100]],self.cfg)
        self.assertEqual(totals['cup'],[.254,1.2e-8,100])
        for recipient,amount in (('cup',.1),(None,.0001),('A000',-.002)):
            test = {k:list(v) for k,v in totals.items()}
            with self.assertRaises(ValueError):
                run.book(test,['A000',recipient],[[0,0,0],[amount,0,0]],self.cfg)


if __name__=='__main__':
    unittest.main()
