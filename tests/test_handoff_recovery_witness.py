"""Fixed production calendar checks with archived and synthetic handoffs."""
from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.profile_demo.handoff_recovery_witness import inspect

PROOF = ROOT/'docs/evidence'


def arm(due, exports):
    rows = [dict(generation=n, body=f'job-{n}', items=[f'A-{n}', f'B-{n}'],
                 birth_tick=t-2, export_tick=t, fixed_due_tick=d)
            for n,(d,t) in enumerate(zip(due, exports, strict=True), 1)]
    return dict(jobs=rows)


def depth(due, exports, end):
    return [max(0, sum(x<=k for x in due)-sum(x<=k for x in exports)) for k in range(end)]


def tick_ledger(data, end):
    values = [0]*end
    for a,b,n in data['segments']:
        for t in range(a,b):
            values[t] += n
    return values


class Synthetic(unittest.TestCase):
    def test_compare_to_every_tick(self):
        # All triples of distinct, ascending fixed deadlines. Exercise
        # overlapping late deliveries, early exports and coincident events.
        left = [3,7,11]
        for due in combinations(range(1,14), 3):
            for right in ([2,6,9],[4,8,12],[2,9,11],[6,8,10]):
                out = inspect(arm(due,left),arm(due,right),2,None,None,14)
                for field,source,sink in (('case',due,right),('reference',due,left),
                                          ('output_deficit',left,right)):
                    actual = out[field]
                    y = depth(source,sink,14)
                    self.assertEqual(tick_ledger(actual,14),y)
                    self.assertEqual(actual['area_package_ticks'],sum(y))
                    self.assertEqual(actual['peak_packages'],max(y))
                    self.assertEqual(actual['end_packages'],y[-1])
                    on = [k for k in range(1,len(y)) if y[k]>0 and y[k-1]==0]
                    off = [k for k in range(1,len(y)) if y[k]==0 and y[k-1]>0]
                    self.assertEqual(actual['intervals'],[list(pair) for pair in zip(on,off,strict=True)])
                    self.assertEqual(actual['last_clear_tick'],off[-1] if off else None)
                self.assertEqual(out['catch_up']['status'],'no_hold')

    def test_clearance_needs_more_work(self):
        for horizon in (10,100000):
            y = inspect(arm([5],[4]),arm([5],[8]),1,6,8,horizon)
            self.assertEqual(y['case']['area_package_ticks'],3)
            self.assertEqual(y['catch_up']['first_clear_tick'],8)
            self.assertEqual(y['catch_up']['status'],'right_censored')
            self.assertIsNone(y['catch_up']['first_sustained_clear_tick'])
            self.assertIsNone(y['catch_up']['first_following_export_tick'])
            self.assertFalse(y['admitted'])

    def test_no_fabricated_recovery(self):
        # Pre-hold lateness alone and a relative output gap are insufficient.
        x = inspect(arm([5,14],[3,9]),arm([5,14],[7,13]),2,11,12,20)
        self.assertEqual(x['case']['intervals'],[[5,7]])
        self.assertEqual(x['output_deficit']['intervals'],[[3,7],[9,13]])
        self.assertEqual(x['catch_up']['status'],'no_deficit')
        self.assertIsNone(x['catch_up']['first_clear_tick'])

    def test_recurrent_episodes_and_following_job(self):
        due = [5,10,15,20,25,30]
        before = arm(due,[3,8,13,18,23,28])
        after = arm(due,[7,11,14,22,27,30])
        result = inspect(before,after,1,5,6,40)
        z = result['catch_up']
        self.assertEqual(z['first_clear_tick'],7)
        self.assertEqual(z['recurrence_ticks'],[10,20,25])
        self.assertEqual(z['next_debt_tick'],10)
        self.assertEqual(z['first_sustained_clear_tick'],27)
        self.assertEqual(z['first_following_export_tick'],30)
        self.assertEqual(z['observed_following_jobs'],1)
        self.assertEqual(z['status'],'observed_with_followup')

    def test_simultaneous_delivery_and_next_debt(self):
        early = arm([5,8,18],[4,6,12])
        late = arm([5,8,18],[8,10,17])
        result = inspect(early,late,1,6,7,19)
        self.assertEqual(result['case']['segments'],[[5,10,1]])
        self.assertEqual(result['catch_up']['first_clear_tick'],10)
        self.assertEqual(result['catch_up']['recurrence_ticks'],[])

    def test_invalid_timeline_or_identity(self):
        left = arm([7,18],[5,14])
        right = arm([7,18],[8,17])
        for key,value in [('body','job-1'),('body','job-3'),('items',['A-1','B-2']),
                          ('items',['B-2','A-2']),('items',['A-2','A-2']),
                          ('items',None), ('birth_tick',7),('export_tick',15),
                          ('fixed_due_tick',19),('generation',True),('export_tick',17.)]:
            wrong = deepcopy(right)
            wrong['jobs'][1][key] = value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                inspect(left, wrong,1,6,7,20)
        for params in [(True,6,7,20),(3,None,None,20),(1,None,7,20),(1,6,None,20),
                       (1,5,7,20),(1,6,6,20),(1,6,9,20),(1,6,7,18),(1,6,7,19.0)]:
            with self.assertRaises(ValueError):
                inspect(left,right,*params)


class Archived(unittest.TestCase):
    @staticmethod
    def guided():
        with ZipFile(PROOF/'plantarena-guided-20261222/revised/rechecked.zip') as z:
            rows = json.loads(z.read('robot/study/summary.json'))['calendar']
            actual = json.loads(z.read('robot/study/pair/case/native/client/result.json'))
        start,stop = [round(e['time_s']*60) for e in actual['events']
                      if e['event'] in ('handoff_hold_begin','handoff_hold_end')]
        return rows,start,stop

    def test_guided_207(self):
        rows,start,stop = self.guided()
        self.assertEqual([start,stop],[7381,8281])
        a,b = rows['reference'],rows['case']
        result = inspect(a,b,2,start,stop,rows['end_tick'])
        for k,claim in (('reference',a['deficit']),('case',b['deficit']),
                        ('output_deficit',rows['output_deficit'])):
            self.assertEqual({x:result[k][x] for x in claim},claim)
        self.assertEqual(result['case']['intervals'],[[9000,9489],[13500,13835]])
        self.assertEqual(result['case']['area_package_ticks'],824)
        self.assertEqual(result['output_deficit']['area_package_ticks'],1602)
        self.assertEqual(result['propagation'],[dict(generation=3,birth_shift_ticks=802,
                                                    processing_shift_ticks=-3,export_shift_ticks=799)])
        self.assertEqual(result['catch_up']['status'],'right_censored')
        self.assertEqual(result['catch_up']['recurrence_ticks'],[13500])
        # Recompute even if an incoming aggregate has been tampered with.
        b['deficit']['area_package_ticks'] = 0
        self.assertEqual(inspect(a,b,2,start,stop,rows['end_tick']),result)

    def test_timestamp_inconsistency(self):
        rows,start,stop = self.guided()
        for field in ('observed_export_s','observed_due_s','lateness_ticks'):
            case = deepcopy(rows['case'])
            case['jobs'][2][field] += 1
            with self.assertRaises(ValueError):
                inspect(rows['reference'],case,2,start,stop,rows['end_tick'])

    def test_epoch_catch_up_depends_on_calendar(self):
        arms = json.loads((PROOF/'plantarena-epoch-20261222/controlled/portable/review.json').read_bytes())['arms']
        episode = arms['a_sync_hold']['jobs'][1]
        def normalized(role, cadence):
            a = arms['a_sync_'+role]
            jobs = [dict(generation=n+1,body=row['job'],items=ids[1],birth_tick=row['born'],
                         export_tick=row['exported'],fixed_due_tick=4500+n*cadence)
                    for n,(ids,row) in enumerate(zip(a['ids'],a['jobs'],strict=True))]
            return dict(jobs=jobs)
        def check(cadence):
            return inspect(normalized('ref',cadence),normalized('hold',cadence),
                           2,episode['inspected'],episode['dispatch'],301*60)
        large,small = check(4500),check(4347)
        self.assertEqual(large['case']['area_package_ticks'],35)
        self.assertEqual(small['case']['area_package_ticks'],364)
        self.assertEqual(large['catch_up']['status'],'observed_with_followup')
        self.assertEqual(large['catch_up']['first_following_export_tick'],13370)
        self.assertEqual(small['catch_up']['status'],'right_censored')
        self.assertEqual(small['catch_up']['next_debt_tick'],13194)
        self.assertEqual(large['propagation'],small['propagation'])
        self.assertEqual(large['propagation'][0]['processing_shift_ticks'],0)


if __name__ == '__main__':
    unittest.main()
