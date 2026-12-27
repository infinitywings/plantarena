"""Subsecond boundaries, recovery eligibility and archived handoff alarms."""
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.profile_demo.handoff_alarm_witness import audit
from sim.profile_demo.handoff_recovery_witness import inspect


def tape(*alarms, end=40):
    return bytes(int(t in alarms) for t in range(end))


def arm(*times):
    return dict(jobs=[dict(generation=n, body=f'j{n}', items=[f'a{n}',f'b{n}'],
                           birth_tick=t-135, export_tick=t, fixed_due_tick=300*n)
                      for n,t in enumerate(times, 1)])


def calendar(start=241, end=40):
    return inspect(arm(220,510), arm(361,550), 1, start, 320, end*60)


class HandoffAlarms(unittest.TestCase):
    def test_native_bounds_and_single_gap(self):
        data = calendar()
        for samples, first in [([4,6], None), ([3,6],360), ([5,7],300), ([4,5,6],None), ([7],None)]:
            self.assertEqual(audit(tape(*samples),241,361,data)['strict_start_tick'],first)
        self.assertEqual(audit(tape(4),240,361,calendar(240))['strict_start_tick'],240)
        changed = inspect(arm(220,510),arm(360,550),1,241,320,2400)
        self.assertIsNone(audit(tape(6),241,360,changed)['strict_start_tick'])

    def test_unweighted_overlap_and_partial_seconds(self):
        data = inspect(arm(225,450),arm(652,850),1,539,560,2400)
        self.assertEqual(data['case']['area_package_ticks'],602)
        actual = audit(tape(5,8,10,14),539,652,data)
        self.assertEqual(actual['debt_ticks'],550)
        self.assertEqual(actual['silent_ticks'],550-60*3-10)
        self.assertEqual(actual['follow_status'],'right_censored')
        self.assertIsNone(actual['follow_alarm_s'])
        self.assertIsNone(actual['follow_start_s'])
        self.assertIsNone(actual['strict_start_tick'])

    def test_first_sample_does_not_count_or_block(self):
        def pair(e):
            return dict(jobs=[dict(generation=1,body='job',items=['a','b'],
                                   birth_tick=0,export_tick=e,fixed_due_tick=30)])
        data = inspect(pair(29),pair(95),1,0,15,2400)
        self.assertIsNone(audit(tape(0),0,95,data)['strict_start_tick'])
        self.assertEqual(audit(tape(0),0,95,data)['silent_ticks'],65)
        self.assertEqual(audit(tape(0,1),0,95,data)['strict_start_tick'],60)
        self.assertEqual(audit(tape(0,1),0,95,data)['silent_ticks'],30)

    def test_clean_exactly_thirty_seconds(self):
        data = calendar(end=37)
        result = audit(tape(6,7,9,36,end=37),241,361,data)
        self.assertEqual(result, dict(strict_start_tick=360, silent_ticks=60, debt_ticks=61,
                                      follow_alarm_s=3,follow_start_s=7,follow_status='complete_clean'))
        self.assertEqual(audit(tape(37),241,361,calendar())['follow_alarm_s'],0)
        partial = audit(tape(end=36),241,361,calendar(end=36))
        self.assertEqual(partial['follow_status'],'insufficient_time')
        self.assertIsNone(partial['follow_alarm_s'])
        self.assertIsNone(partial['follow_start_s'])

    def test_one_tick_reference_overlap(self):
        for end,status in [(420,'complete_clean'),(421,'impaired')]:
            data = inspect(arm(end,580),arm(361,550),1,241,320,2400)
            result = audit(tape(7),241,361,data)
            self.assertEqual(result['follow_status'],status)
            if status == 'impaired':
                self.assertIsNone(result['follow_alarm_s'])
                self.assertIsNone(result['follow_start_s'])

    def test_no_hold_and_no_deficit(self):
        no_hold = inspect(arm(220),arm(350),1,None,None,2400)
        result = audit(tape(5),None,350,no_hold)
        self.assertEqual(result['follow_status'],'no_hold')
        self.assertIsNone(result['strict_start_tick'])
        self.assertEqual(result['silent_ticks'],0)
        no_loss = inspect(arm(220),arm(290),1,160,170,2400)
        result = audit(tape(3),160,290,no_loss)
        self.assertEqual(result['strict_start_tick'],180)
        self.assertEqual(result['follow_status'],'no_deficit')
        self.assertIsNone(result['follow_start_s'])

    def test_untrusted_bounds_and_nonbinary_input(self):
        for damaged in (bytes([2])*40,tape(end=39),tape(end=41),[],b''):
            with self.assertRaises(ValueError):
                audit(damaged,241,361,calendar())
        for a,b in [(241,361.),(241,320-1),(True,361),(240,361),(None,361),(241,2400)]:
            with self.assertRaises(ValueError):
                audit(tape(),a,b,calendar())
        for gaps in ([[2,3],[1,2]],[[0,1],[0,5]],[[0,2401]],[[0,True]]):
            data = calendar()
            data['case']['intervals'] = gaps
            with self.assertRaises(ValueError):
                audit(tape(),241,361,data)

    def test_recorded_candidate_at_60hz(self):
        with ZipFile(ROOT/'docs/evidence/plantarena-guided-20261222/revised/rechecked.zip') as z:
            study = json.loads(z.read('robot/study/summary.json'))['calendar']
            scores = json.loads(z.read('robot/study/candidate.json'))['scores']['case']
        data = inspect(study['reference'],study['case'],2,7381,8281,18600)
        result = audit(bytes(int(v) for _,_,v in scores),7381,9489,data)
        self.assertEqual(result,dict(strict_start_tick=127*60,silent_ticks=824,debt_ticks=824,
                                     follow_status='right_censored',follow_alarm_s=None,follow_start_s=None))


if __name__ == '__main__':
    unittest.main()
