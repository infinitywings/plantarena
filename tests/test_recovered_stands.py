"""Controller-only stand tests. Inputs are meters and state flags, no simulator."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.materialflow import release_hold
from sim.materialflow.dose_grant import DoseTwin

SPEC = importlib.util.spec_from_file_location('stand_module',ROOT/'setup/recovered_stands.py')
s = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(s)
PLAN = json.loads((ROOT/'configs/design/recovery_wet_control_v1.json').read_bytes())
A = 'line[1].fillA.transferredMass'
B = 'line[2].fillB.transferredMass'
RA = 'line[1].measuredReceiverMass'
RB = 'line[2].measuredReceiverMass'


class Stands(unittest.TestCase):
    def setUp(self):
        self.bank = s.StandBank(PLAN)
        self.dose = DoseTwin(s.HEADS)
        self.plc = SimpleNamespace(lines=[SimpleNamespace(line=i,phase='cip_fill',released=1) for i in (1,2)],
                                   release_mode=True,release_hold={},discharge={i:dict(open=False) for i in (1,2)})
        self.seen = dict.fromkeys(s.PUBLIC,0.)
        self.seen.update({RA:6.,RB:6.})
        self.t = 0

    def step(self, change=None):
        self.t += 1
        demand = self.bank.begin(self.t,self.seen,self.plc,self.dose)
        release_hold.update(self.plc,self.dose,s.HEADS,self.seen)
        if change:
            change()
        self.dose.scan(self.t,self.plc,self.seen,demand)
        self.bank.end(self.t,self.seen,self.plc,self.dose)
        return demand

    def advance(self,end):
        while self.t < end:
            self.step()

    def test_join_on_previous_scan_both_lanes_exact(self):
        self.plc.lines[0].released = 0
        self.assertFalse(any(self.step().values()))
        self.plc.lines[0].released = 1
        self.seen[RB] = 5.999
        self.assertFalse(any(self.step().values()))
        self.seen[RB] = 6.
        self.plc.discharge[2]['open'] = True
        self.assertFalse(any(self.step(lambda:self.plc.discharge[2].update(open=False)).values()))
        self.assertTrue(all(self.step().values()))
        report = self.bank.report()
        self.assertEqual(report['join'],dict(tick=4,receiver_kg=[6.,6.],released=[1,1]))
        for lane,kind in [('A','pot'),('B','prime')]:
            p = report['receivers'][lane]['pending']
            self.assertEqual((p['kind'],p['open_tick']),(kind,4))
            self.assertEqual(report['receivers'][lane]['next_tick'],654)
            self.assertGreater(p['capacity_kg'],p['close_kg'])

    def test_no_stock_join_timeout(self):
        self.seen[RB] = 0.
        self.advance(20)
        self.assertIsNone(self.bank.join)
        self.assertFalse(self.bank.trip)
        self.bank.tick = self.t = s.JOIN_LIMIT - 1
        self.assertFalse(any(self.step().values()))
        self.seen[RB] = 6.
        self.assertFalse(any(self.step().values()))
        self.assertEqual(self.bank.failures[0]['reason'],'first_batch_join_timeout')
        self.assertTrue(self.bank.trip)
        self.assertTrue(all(g.state == 1 for g in self.dose.lanes.values()))

    def test_in_progress_not_revoked_by_receiver_admission(self):
        self.step()
        self.plc.discharge[1]['open'] = True
        self.seen.update({A:.8, B:.249, RA:.2, RB:1.5})
        self.assertTrue(all(self.step().values()))
        self.assertTrue(self.plc.release_hold[2])
        self.assertTrue(all(g.state==2 for g in self.dose.lanes.values()))
        self.plc.discharge[1]['open'] = False
        self.seen.update({A:.997, B:.25})
        self.assertFalse(any(self.step().values()))
        self.assertTrue(all(g.state==4 for g in self.dose.lanes.values()))
        self.seen.update({A:1.002, B:.255})
        self.advance(12)
        self.assertTrue(all(not held for held in self.plc.release_hold.values()))
        self.advance(651)
        self.assertTrue(all(g.state==3 for g in self.dose.lanes.values()))
        self.assertTrue(all(x['pending'] is None for x in self.bank.lanes.values()))
        self.seen[RA] = s.GRANT_MIN_KG
        self.step()
        self.assertEqual(self.dose.lanes['A'].state,2)
        self.assertEqual(self.bank.lanes['A']['pending']['open_tick'],652)
        self.assertEqual(self.dose.lanes['B'].state,3)

    def test_grant_and_done_edges_late_residual(self):
        self.step()
        self.seen.update({A:.997,B:.25})
        self.step()
        self.seen.update({A:1.003,B:.252})
        self.advance(10)
        for k,limit in [('A',.997),('B',.25)]:
            r = self.bank.lanes[k]['completed'][0]
            self.assertEqual((r['open_tick'],r['close_tick'],r['at_close_kg']), (1,2,limit))
            self.assertIn(r['end_tick'],(8,9))
            self.assertEqual(r['quiet_readback_kg'],self.dose.lanes[k].last_reported_kg)
            self.assertAlmostEqual(r['settling_tail_kg'],r['delivered_kg']-limit)
        self.seen.update({A:1.004,B:.254})
        self.advance(650)
        self.assertFalse(any(item['pending'] for item in self.bank.lanes.values()))
        self.step()
        for k,extra in [('A',.001),('B',.002)]:
            ledger = self.bank.lanes[k]
            self.assertAlmostEqual(ledger['completed'][0]['idle_residual_kg'],extra)
            self.assertEqual(ledger['pending']['open_tick'],651)
            self.assertEqual(ledger['pending']['kind'],'pot')
            self.assertEqual(ledger['pending']['begin_kg'],ledger['completed'][0]['collected_kg'])
        self.seen.update({A:1.008,B:.262})
        result = self.bank.finish(652,self.seen)
        self.assertFalse(result['accounting_complete'])
        self.assertAlmostEqual(result['receivers']['A']['pending']['collected_kg'],.004)
        self.assertAlmostEqual(result['receivers']['B']['pending']['collected_kg'],.008)
        with self.assertRaises(ValueError):
            self.bank.finish(653,self.seen)

    def test_overshoot_latches_both_and_still_measures(self):
        self.step()
        self.seen.update({A:.1,B:.251})
        self.step()
        self.seen[B] = .351
        self.assertFalse(any(self.step().values()))
        self.assertTrue(self.bank.trip)
        self.assertEqual(self.bank.failures[0]['reason'],'prime_capacity')
        self.seen.update({A:.13,B:.355})
        self.advance(660)
        result = self.bank.finish(661, self.seen)
        self.assertFalse(result['accounting_complete'])
        self.assertEqual(result['receivers']['B']['completed'][0]['collected_kg'],.355)
        self.assertEqual(result['receivers']['A']['completed'][0]['close_reason'],'trip')
        self.assertTrue(all(len(item['completed'])==1 for item in result['receivers'].values()))

    def test_never_replace_38_full_pots(self):
        self.seen.update({RA:10.,RB:10.})
        for i in range(39):
            self.advance(i*650+1)
            if i < 38:
                self.seen[A] += 1.
            self.seen[B] += 1. if i else .25
            self.step()
            self.advance(i*650+10)
        self.advance(39*650+2)
        result = self.bank.finish(self.t+1,self.seen)
        self.assertTrue(result['accounting_complete'])
        self.assertFalse(result['trip'])
        self.assertEqual([len(x['completed']) for x in result['receivers'].values()],[38,39])
        for ledger in result['receivers'].values():
            self.assertEqual(ledger['remaining_pots'],0)
            self.assertEqual(ledger['residual_kg'],0.)
            self.assertIsNone(ledger['pending'])

    def test_gate_mutations_and_unauthorized_measurements(self):
        with self.assertRaises(ValueError):
            self.bank.begin(1,dict(self.seen,private_pressure=1.), self.plc,self.dose)
        self.bank.begin(1,self.seen,self.plc,self.dose)
        with self.assertRaises(ValueError):
            self.bank.end(1,self.seen,self.plc,self.dose)
        with self.assertRaises(ValueError):
            self.bank.report()

    def test_first_unowned_and_inactive_head_liquid(self):
        self.seen[A] = .01
        self.seen['line[1].fillB.transferredMass'] = .001
        self.assertFalse(any(self.step().values()))
        result = self.bank.finish(2,self.seen)
        self.assertEqual(result['receivers']['A']['idle_before_first_kg'],.01)
        self.assertEqual({f['reason'] for f in result['failures']},{'flow_before_first_grant','inactive_head_flow'})
        self.assertFalse(result['accounting_complete'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
