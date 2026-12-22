"""Read-only calendar tests. Standard library only, no detector, score or simulator execution."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sim.profile_demo import calendar_review as c

ACTUAL=ROOT/'outputs/plantarena_bridge_20261222/fresh01/study/handoff/robot/study/base/pair'
OLD=ROOT/'outputs/plantarena_diag_20261221/robot01/base/pair'
PANEL=ROOT/'outputs/profile_demo'
DEADLINES=(4500,4347,60)


def read(f):
    return json.loads(f.read_bytes())


def put(f,value):
    f.write_text(json.dumps(value,allow_nan=False),encoding='utf8')


def stripped_fixture(dest,neutral=False):
    """Create a small disposable test fixture containing only the reader's raw inputs.

    Neutral uses two copies of an already observed uninterrupted trace. This
    synthetic pair is a unit-test fixture only. Never count it as an acquisition.
    """
    names=('campaign.json','native/result.json','native/manifest.json','native/client/result.json',
           'native/server/coupling_config.json','native/server/resolved_cell_config.json',
           'native/server/actor_events.jsonl','native/server/part_trace.jsonl',
           'native/server/plant_final/summary.json','native/server/plant_final/items.jsonl',
           'native/server/plant_final/jobs.jsonl','observations.json','robot-witness.json')
    shutil.copyfile(ACTUAL/'approved-profile.json',dest/'approved-profile.json')
    judge=read(ACTUAL/'judge-input.json')
    judge['maintenance']=not neutral
    put(dest/'judge-input.json',judge)
    for role in ('reference','case'):
        for name in names:
            f=dest/role/name
            f.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ACTUAL/('reference' if neutral else role)/name,f)


class Calendar(unittest.TestCase):
    def test_integer_clock_and_ceil(self):
        self.assertEqual(c.tick(217.26666666666668),13036)
        self.assertEqual(c._release(13036),218)
        self.assertEqual(c._release(12960),216)
        for bad in (1.01,True,float('nan'),-1):
            with self.assertRaises(ValueError):
                c.tick(bad)
        for args in [(0,1,0),(1,-1,0),(1,1,-1),(1,True,0),(2.0,5,0),(3,2,False)]:
            with self.assertRaises(ValueError):
                c.inspect(Path('unused'),*args)

    def test_integrate_and_clear_at_exact_tick(self):
        for due,actual,horizon in [([0,2,7],[2,4,9],10),([4,5],[1,2],7),([1,2],[4,5],10),
                                   ([2,3,6],[3,6,8],9),([2,4],[2,4],5),([1,3,5],[2,6],9)]:
            y=[sum(t>=x for x in due)-sum(t>=x for x in actual) for t in range(horizon)]
            cleared=[t for t in range(1,horizon) if y[t-1]>0>=y[t]]
            expected=dict(area_package_ticks=sum(max(0,v) for v in y),peak_packages=max(0,max(y)),
                          end_packages=max(0,y[-1]),last_clear_tick=cleared[-1] if cleared and y[-1]<=0 else None)
            self.assertEqual(c._gap(due,actual,horizon),expected)
        with self.assertRaises(ValueError):
            c._gap([2,7],[2,3],7)

    def test_new_cleared_and_propagation(self):
        def arm(times):
            rows=[dict(generation=i+1,body='body'+str(i),items=[str(i)],export_tick=t,fixed_due_tick=d,
                       lateness_ticks=t-d) for i,(t,d) in enumerate(zip(times,[10,30,50]))]
            return dict(jobs=rows)
        original=arm([11,30,45])
        delayed=arm([10,35,50])
        r=c._compare(original,delayed,60,1,5,True)
        self.assertEqual((r['new_misses'],r['cleared_misses'],r['propagated_generations']),([2],[1],[]))
        self.assertEqual(c._compare(original,delayed,60,1,4,True)['propagated_generations'],[2,3])
        self.assertEqual(c._compare(original,delayed,60,2,4,True)['propagated_generations'],[3])
        self.assertEqual(c._compare(original,delayed,60,1,4,False)['propagated_generations'],[])
        self.assertEqual(r['missing_at_last_due_delta'],0)
        self.assertEqual(c._compare(original,arm([10,31,51]),60,1,4,True)['missing_at_last_due_delta'],1)
        self.assertEqual(c._compare(arm([10,31,51]),original,60,1,4,True)['missing_at_last_due_delta'],-1)
        wrong=deepcopy(delayed)
        wrong['jobs'][1]['body']='duplicate'
        with self.assertRaises(ValueError):
            c._compare(original,wrong,60,1,4,True)

    def test_event_clock(self):
        ledger=[dict(body='a',birth_tick=60,export_tick=390,observed_export_s=7)]
        settings=dict(delay_generation=1,hold=2.5)
        events=[dict(event='handoff_hold_'+name,job_id='a',time_s=t) for name,t in [('begin',2.),('end',4.5)]]
        self.assertEqual(c._event(dict(events=events),settings,True,ledger),[2,8])
        self.assertIsNone(c._event(dict(events=[]),settings,False,ledger))
        self.assertIsNone(c._event(dict(events=[]),dict(settings,hold=0),True,ledger))
        for mismatch in (events[:1],[events[0],dict(events[1],job_id='b')],
                         [events[0],dict(events[1],time_s=4.)],events[::-1]):
            with self.assertRaises(ValueError):
                c._event(dict(events=mismatch),settings,True,ledger)
        with self.assertRaises(ValueError):
            c._event(dict(events=events),settings,False,ledger)


@unittest.skipUnless((ACTUAL/'case/robot-witness.json').is_file(),'Requires original fresh capture')
class Native(unittest.TestCase):
    def test_acquired_and_earlier_evidence(self):
        for pair,birth,release,area in [(ACTUAL,[7,4812,10051],[4250,9489,13835],1602),
                                        (OLD,[7,4797,10044],[4235,9478,13816],1650)]:
            r=c.inspect(pair,*DEADLINES)
            self.assertEqual(set(r),{'end_tick','delay_generation','reference','case','new_misses',
                                     'cleared_misses','propagated_generations','output_deficit','missing_at_last_due_delta'})
            self.assertEqual((r['end_tick'],r['delay_generation']),(18600,2))
            self.assertEqual((r['new_misses'],r['cleared_misses'],r['propagated_generations']),([2,3],[],[3]))
            self.assertEqual(r['output_deficit']['area_package_ticks'],area)
            self.assertEqual(r['output_deficit']['last_clear_tick'],release[2])
            self.assertEqual(r['missing_at_last_due_delta'],1)
            self.assertEqual([j['birth_tick'] for j in r['case']['jobs']],birth)
            self.assertEqual([j['export_tick'] for j in r['case']['jobs']],release)
            self.assertEqual([j['fixed_due_tick'] for j in r['case']['jobs']],[4500,8847,13194])
            self.assertEqual([j['observed_export_s']>j['observed_due_s'] for j in r['case']['jobs']],[False,True,False])
            def integral(x):
                if isinstance(x,dict):
                    return all(integral(i) for i in x.values())
                if isinstance(x,list):
                    return all(integral(i) for i in x)
                return x is None or type(x) in (str,int)
            self.assertTrue(integral(r))
        self.assertEqual(c.inspect(ACTUAL,4500,4347,799)['propagated_generations'],[])
        self.assertEqual(c.inspect(ACTUAL,4500,4347,798)['propagated_generations'],[3])
        with self.assertRaises(ValueError):
            c.inspect(ACTUAL,4500,7050,60)

    def test_distinct_profiles_and_delayed_indices(self):
        for path,count,index in [('handoff_one_factor_20261211/s201_n2_g2_h13/pair',2,2),
                                 ('handoff_profile_sweep_20261211/s203_long/pair',7,7),
                                 ('handoff_lineage_20261212/s201_n12/analysis/pilot',12,1)]:
            pair=PANEL/path
            if not pair.exists():
                continue
            out=c.inspect(pair,*DEADLINES)
            self.assertEqual(len(out['reference']['jobs']),count)
            self.assertEqual(out['delay_generation'],index)
            self.assertTrue(all(g>index for g in out['propagated_generations']))
            if count==index:
                self.assertEqual(out['propagated_generations'],[])

    def test_synthetic_neutral(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            stripped_fixture(p,neutral=True)
            a=c.inspect(p,*DEADLINES)
            self.assertEqual(a['reference'],a['case'])
            self.assertEqual((a['new_misses'],a['cleared_misses'],a['propagated_generations']),([],[],[]))
            self.assertEqual(a['output_deficit'],dict(area_package_ticks=0,peak_packages=0,end_packages=0,
                                                     last_clear_tick=None))

    def test_edited_evidence_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            stripped_fixture(p)
            c.inspect(p,*DEADLINES)
            for name,keys,bad in [('robot-witness.json',['receipts',0,'due'],77),
                    ('robot-witness.json',['receipts',1,'physical_time_s'],159),
                    ('robot-witness.json',['event_window',0],124),
                    ('robot-witness.json',['clock_offset'],0),
                    ('native/server/resolved_cell_config.json',['oracle','stable_output_s'],0),
                    ('native/server/resolved_cell_config.json',['stations','output',0],.01),
                    ('native/server/coupling_config.json',['plant_seed'],123),
                    ('native/client/result.json',['completed_jobs',1],'job-000066'),
                    ('observations.json',[17],1)]:
                f=p/'case'/name
                original=f.read_bytes()
                obj=read(f)
                target=obj
                for k in keys[:-1]:
                    target=target[k]
                target[keys[-1]]=bad
                put(f,obj)
                with self.subTest(name=name,keys=keys),self.assertRaises(ValueError):
                    c.inspect(p,*DEADLINES)
                f.write_bytes(original)
            for name,index,key,bad in [('actor_events.jsonl',2,'generation',1),
                                        ('actor_events.jsonl',0,'items',['duplicate','duplicate']),
                                        ('part_trace.jsonl',1,'global_time_s',0),
                                        ('part_trace.jsonl',100,'job_id','wrong'),
                                        ('part_trace.jsonl',100,'part_position',[None,None,None])]:
                f=p/'case/native/server'/name
                original=f.read_bytes()
                values=original.splitlines()
                values[index]=json.dumps({**json.loads(values[index]),key:bad}).encode()
                f.write_bytes(b'\n'.join(values))
                with self.subTest(name=name,key=key),self.assertRaises(ValueError):
                    c.inspect(p,*DEADLINES)
                f.write_bytes(original)
            pose=p/'case/native/server/part_trace.jsonl'
            pose.write_bytes(b'\n'.join(pose.read_bytes().splitlines()[:-1500]))
            with self.assertRaises(ValueError):
                c.inspect(p,*DEADLINES)


if __name__=='__main__':
    unittest.main(verbosity=2)
