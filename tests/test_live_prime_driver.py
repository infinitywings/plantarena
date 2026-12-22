"""Pure control and clock checks. These never initialize a simulation."""
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'setup'))
import run_s1_live_prime as live


class Interlocks(unittest.TestCase):
    def setUp(self):
        self.cfg = live.read(live.base.CONFIG)
        self.home = self.cfg['base_m']
        self.dock = [3.15,-.75,.92]
        self.zero = [0.,0.,0.]
        self.unit = live.Interlock(self.cfg)

    def scan(self,n,**changes):
        opts = dict(frame=n*12,p=self.home if n<20 or n>=230 else self.dock,v=self.zero,raised=True,
                    kg=0. if n<140 else .25,high=20<=n<50)
        opts.update(changes)
        return self.unit.measure(**opts)

    def test_schedule_no_simultaneous_loading_or_lowering(self):
        steps = [self.scan(n) for n in range(240)]
        self.assertEqual([i for i,s in enumerate(steps) if s['request']],list(range(50,140)))
        self.assertEqual([i for i,s in enumerate(steps) if s['permit_lower']],list(range(230,240)))
        self.assertTrue(all(not (s['request'] and s['permit_lower']) for s in steps))
        self.assertTrue(all(s['present'] and not s['high'] for s in steps if s['request']))

    def test_grant_uses_totalizer(self):
        for n in range(92):
            self.scan(n)
        trigger = self.scan(92,kg=.25)
        self.assertEqual(trigger['phase'],'settle')
        self.assertFalse(trigger['request'])
        self.assertEqual(self.unit.close,92)

    def test_missing_or_moving_container_blocks(self):
        for at,kw in [(50,dict(p=self.home)),(50,dict(v=[0.,.0051,0.])),(50,dict(kg=.01)),
                      (112,dict(high=True)),(112,dict(kg=.300)),(112,dict(raised=False)),
                      (150,dict(p=self.home)),(150,dict(high=True)),(230,dict(p=self.dock)),
                      (233,dict(p=[3.15,-1.01,.92]))]:
            self.unit=live.Interlock(self.cfg)
            for n in range(at):
                self.scan(n)
            with self.subTest(at=at,kw=kw), self.assertRaises(ValueError):
                self.scan(at,**kw)
            with self.assertRaisesRegex(ValueError,'Latched'):
                self.scan(at)

    def test_readings_and_sequence(self):
        for kw in [dict(kg=float('nan')),dict(p=[0.,float('inf'),0.]),dict(raised=1),dict(high='False'),
                   dict(frame=12),dict(raised=False)]:
            self.unit=live.Interlock(self.cfg)
            with self.assertRaises(ValueError):
                self.scan(0,**kw)

    def test_late_cutoff_blocks_return(self):
        for n in range(200):
            self.scan(n,kg=.25 if n>=141 else 0.)
        with self.assertRaisesRegex(ValueError,'Tail not cleared'):
            self.scan(200)

    def test_deny_multiple_or_unregistered_clocks(self):
        dt = 1/120
        for scene,manager in [([],dt),([dt,dt],dt),([dt],1/60),([1/60],dt)]:
            with self.assertRaises(ValueError):
                live.authorize_clock(dict(scene_dts=scene,reported_dt=manager,author_hz=120),dt)
        live.authorize_clock(dict(scene_dts=[dt],reported_dt=dt,author_hz=120),dt)
        live.measure_clock(1,[.008333333767950535],[.008333333767950535],dt)
        for before,after in [([],[dt]),([dt,dt],[dt,dt]),([1/60],[1/60]),([dt],[])]:
            with self.assertRaises(ValueError):
                live.measure_clock(1,before,after,dt)


if __name__=='__main__':
    unittest.main()
