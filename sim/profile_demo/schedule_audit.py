"""Second implementation for handoff.schedule.v1. Reconstruct results from native records."""
import argparse
import hashlib
import json
import math
from itertools import groupby
from pathlib import Path

from .pilot_profile import load, put, sha


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def rows(path):
    with path.open(encoding='utf8') as f:
        return [json.loads(line) for line in f]


def area(a, b, end):
    # Independent dense-clock integral. Only use the interval after each event.
    changes = [0] * (end+1)
    for t in a:
        changes[t] += 1
    for t in b:
        changes[t] -= 1
    count = cumulative = high = last = 0
    for t, change in enumerate(changes[:-1]):
        count += change
        if count > 0:
            cumulative += count
            high = max(high, count)
            last = t+1
    return dict(area_package_ticks=cumulative, peak_packages=high, end_packages=max(0,count),
                last_clear_tick=last if count==0 and last else None)


def check_trace(directory, ledger, arm_index, end):
    s = directory/'native/server'
    config = load(s/'resolved_cell_config.json')
    poses = rows(s/'part_trace.jsonl')
    body = rows(s/'actor_events.jsonl')
    completions = [x for x in rows(s/'plant_final/jobs.jsonl') if x['backend']=='isaac-ros2']
    commands = load(directory/'native/client/result.json')
    check(commands['completed_jobs']==[r['id'] for r in completions], 'Client job sequence changed')
    names = [(r['id'],r['items']) for r in completions]
    check([list(x) for x in names]==ledger['identities'], 'Custody identities disagree')
    offset = poses[0]['global_time_s']-poses[0]['time_s']
    threshold = config['oracle']
    machine = config['stations']['machine']
    output = config['stations']['output']
    ready = []
    births = []
    for i,(job,items) in enumerate(names):
        birth,retired = body[2*i:2*i+2]
        check(birth['generation']==retired['generation']==i+1 and birth['items']==items and
              birth['job_id']==retired['job_id']==job,'Identity does not match native generation')
        births.append(round(60*(birth['global_time_s']-offset)))
    check(ledger['relative_due'][arm_index]==[t+4500 for t in births], 'Invalid relative deadlines')
    def current(pose):
        if pose is None or pose['held_objects'] or not pose['job_id']:
            return 0, None
        pos = pose['part_position']
        occupied = int(math.dist(machine,pos)<config['inspection']['position_tolerance_m'])
        stable = (pose['process_complete'] and math.dist(output,pos)<threshold['output_position_tolerance_m']
                  and math.sqrt(sum(v*v for v in pose['part_velocity']))<threshold['output_speed_tolerance_m_s'])
        return occupied, pose['job_id'] if stable else None
    for pose in poses:
        occ, job = current(pose)
        ready.append((round(60*pose['time_s']),occ,job))
    # A contiguous interval in the sampled data closes when that identity disappears.
    def releases(points):
        times = {}
        for job, span in groupby(points, key=lambda r:r[2]):
            if job is None or job in times:
                continue
            t0 = next(span)[0]
            for t,_,_ in span:
                if t-t0 >= round(60*threshold['stable_output_s']):
                    times[job] = t
                    break
        return [times[name] for name,_ in names]
    measured = releases(ready)
    check(measured==ledger['raw_output'][arm_index], 'Native stable delivery disagrees')
    receipts = load(directory/'robot-witness.json')['receipts']
    check([r['observed_export'] for r in receipts]==[(v+59)//60 for v in measured]
          and [r['due'] for r in receipts]==[(v+4559)//60 for v in births], 'Prior tick ledger mismatch')
    holds=[round(60*e['time_s']) for e in commands['events'] if e['event'].startswith('handoff_hold_')]
    check(holds==(ledger['hold'] if arm_index else []), 'Hold timing mismatch')
    if arm_index and holds:
        g=ledger['attempt']['generation']-1
        check(ledger['window']==[60*(holds[0]//60),60*((measured[g]+59)//60+1)],'Window discrepancy')
    for rate in ledger['rates']:
        p=rate['period']
        i=0
        sampled=[]
        for t in range(rate['phase'],end,p):
            while i<len(ready) and ready[i][0]<=t:
                i+=1
            sampled.append((t,*ready[i-1][1:]) if i else (t,0,None))
        rec=rate['arms'][arm_index]
        check(len(sampled)==rec['sample_count'] and releases(sampled)==rec['observed_output'],
              'Resampled service mismatch')
        counts=[]
        for occupied, span in groupby(sampled,key=lambda r:r[1]):
            counts.extend(i if occupied else 0 for i,_ in enumerate(span,1))
        score=[n/48 for n in counts]
        check(hashlib.sha256(json.dumps(score).encode()).hexdigest()==rec['scores_sha256'],'Score replay differs')
        if p==60 and rate['phase']==0:
            check(load(directory/'scores.json')==[[i,i,x] for i,x in enumerate(score)],'Historical score rows changed')
        for key,scale in [('frozen',60),('time_scaled',p)]:
            positives=set()
            start=None
            for (t,_,_),n in zip(sampled,counts,strict=True):
                if t<ledger['warmup']:
                    continue
                if start is None:
                    start=t
                if n*scale>24*60:
                    positives.update(range(t,min(t+p,end)))
            w=ledger['window'] if arm_index else []
            clean=set(range(start,end))
            if w:
                clean.difference_update(range(*w))
            ordered=sorted(positives)
            starts=[v for j,v in enumerate(ordered) if j==0 or v-ordered[j-1]-1>60]
            hits=[]
            if w:
                fixed=ledger['plans']['fixed']
                h=fixed['due'][fixed['new_misses'][0]-1]+1 if fixed['new_misses'] else 0
                hits=[v for v in starts if w[0]<=v<min(w[1],max(w[0]+3600,h))]
            calculated=dict(starts=starts, match=hits[0] if hits else None,
                            false_starts=len(clean.intersection(starts)),clean_ticks=len(clean),
                            clean_positive_ticks=len(clean.intersection(positives)),positive_ticks=len(positives))
            check(calculated==rec[key],f'Alarm inconsistency at {p} ticks, {key}')


def verify(source, output, policy_path):
    policy=load(policy_path)
    manifest=load(output/'manifest.json')
    check(load(output/'policy.json')==policy,'Policy differs')
    check(sha(source/'archive_sha256.json')==manifest['index_sha256']==policy['source_index_sha256'][source.name],
          'Input manifest mismatch')
    check(sha(Path(__file__).with_name('schedule_metrics.py'))==manifest['reader_sha256'],'Scoring code changed')
    index=load(source/'archive_sha256.json')
    roster=sorted(Path(f).parent.name for f in index if f.endswith('/attempt.json'))
    check(roster==manifest['pairs'] and {tag+'.json' for tag in roster}|{'policy.json'}==set(manifest['files']),
          'Incomplete result set')
    for rel,value in manifest['files'].items():
        check(sha(output/rel)==value,'Changed result '+rel)
    scores=0
    for tag in roster:
        ledger=load(output/(tag+'.json'))
        pair=source/tag/'pair'
        profile=load(pair/'profile.json')['objects']
        check(ledger['attempt']==load(pair.parent/'attempt.json') and ledger['attempt']['exit']==0,'Invalid attempt')
        end=ledger['end']
        check(end==profile['scenario']['end_tick']*60 and ledger['warmup']==60,'Unexpected horizon')
        check([(r['period'],r['phase']) for r in ledger['rates']]==
              [(p,a) for p in policy['observer_period_ticks'] for a in (0,p//2)],'Missing rate or phase')
        for i,arm in enumerate(['reference','case']):
            check_trace(pair/arm,ledger,i,end)
        scores+=sum(x['sample_count'] for r in ledger['rates'] for x in r['arms'])
        a,b=ledger['raw_output']
        check(area(a,b,end)==ledger['output_gap'],'Paired gap disagreement')
        if ledger['hold']:
            onset=ledger['hold'][0]
            # With ordered deliveries the area also equals the sum of positive horizontal gaps
            # between the two cumulative staircases, clipped to the observation interval.
            gap=sum(max(0,y-max(x,onset)) for x,y in zip(a,b,strict=True))
            check(gap==ledger['output_gap_since_hold']['area_package_ticks'],'Post-activation deficit differs')
        else:
            check(ledger['output_gap_since_hold'] is None,'Null control has an attributed deficit')
        diffs=[y-x for x,y in zip(a,b,strict=True)]
        j=ledger['attempt']['generation']
        check(diffs==ledger['delta_ticks'] and diffs[j-1]==ledger['target_delay_ticks'] and
              sum(max(0,x) for x in diffs[j:])==ledger['downstream_positive_ticks'] and
              [i for i,x in enumerate(diffs,1) if i>j and x>policy['propagation_tolerance_ticks']]==ledger['downstream_delayed'],
              'Propagation disagreement')
        for name,step in [('fixed','cadence_ticks'),('sensitivity','sensitivity_cadence_ticks')]:
            deadlines=list(range(policy['first_due_tick'],policy['first_due_tick']+len(a)*policy[step],policy[step]))
            plan=ledger['plans'][name]
            check(deadlines==plan['due'],'Schedule mismatch')
            for releases,arm in [(a,'ref'),(b,'case')]:
                check(plan[arm+'_backlog']==area(deadlines,releases,end),'Plan deficit disagreement')
                check(plan[arm+'_lateness']==[t-d for d,t in zip(deadlines,releases,strict=True)],'Lateness mismatch')
            check(plan['new_misses']==[i+1 for i,d in enumerate(deadlines) if a[i]<=d<b[i]],'Missed deadline mismatch')
            check(plan['missing_at_plan_end']==sum(x<=deadlines[-1] for x in a)-sum(x<=deadlines[-1] for x in b),
                  'Final deadline shortage differs')
    return {'passed':True,'pairs':len(roster),'score_samples':scores,'manifest_sha256':sha(output/'manifest.json'),
            'audit_sha256':sha(Path(__file__)),'policy_sha256':sha(policy_path)}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ('source','policy','output'):
        parser.add_argument('--'+flag,type=Path,required=True)
    args=parser.parse_args()
    result=verify(args.source,args.output,args.policy)
    put(args.output/'verification.json',result)
    print(json.dumps(result))
