"""Align the local physics rows with the worker's passive observations, retaining duplicates."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from setup.audit_s1_local import diff, LIMIT, classify, audit
from setup.s1_local_cases import read, write, verify


def align(samples, messages, origin, clocks):
    """Use the update order, then check it against every articulation output.

    First active state stamped at the pre-step origin corresponds to physics step 1.
    Never use receiver wall time to infer a controller tick. Fail on coverage loss.
    """
    verify(len(samples)>0 and len(messages)==len(samples),'incomplete state evidence')
    prev=None
    last_stamp=-1
    stale=[]
    peak=0.
    mismatches=0
    for i,(row,msg) in enumerate(zip(samples,messages,strict=True),1):
        stamp=round(msg['state_ns']*120/1e9)-origin
        verify(row['frame']==i and row['step']==i+origin and abs(row['sim_s']-(origin+i)/120)<1e-7,'timebase')
        verify(last_stamp<=stamp<=i-1 and stamp>=0,'invalid state stamp order')
        verify(abs(msg['state_ns']-(stamp+origin)*1e9/120)<2,'off-grid state')
        verify(msg['received_ns']>0,'unrecorded callback time')
        verify(diff(msg['output'],row['post'])<=LIMIT and diff(row['after'],row['post'])<=LIMIT,
               'interface and post-step command mismatch')
        # Empirical one-step contract checked across all frames, including each stale target.
        source_error=diff(msg['output'],samples[stamp]['reference'])
        verify(source_error<=LIMIT,'output diverges from timestamped reference')
        peak=max(peak,source_error)
        violation=diff(row['post'],row['reference'])>LIMIT
        mismatches+=violation
        if stamp!=i-1 or violation:
            stale.append(dict(frame=i,token=row['token'],point=row['relative'],test=row['test'],
                              previous_clock_received=i-1 in clocks,previous_app_skipped=bool(prev and prev.get('skipped_app_update')),
                              controller_stamp=stamp,stale_steps=i-1-stamp,kind=classify(row,prev),
                              error_rad=diff(row['post'],row['reference']),
                              next_within_limit=i<len(samples) and diff(samples[i]['reference'],samples[i]['after'])<=LIMIT))
        prev=row
        last_stamp=stamp
    return dict(frames=len(samples),state_messages=len(messages),stale_or_deviant=stale,
                target_errors=mismatches,peak_stamp_aligned_error=peak,
                missing_clocks=sorted(set(range(1,len(samples)+1))-clocks),
                clean=not stale and set(range(1,len(samples)+1))<=clocks)


def inspect(folder, cases):
    independent=audit(folder,cases)
    origin=read(folder/'result.json')['origin_step']
    with gzip.open(folder/'samples.jsonl.gz','rb') as f:
        rows=[json.loads(line) for line in f]
    states=[]
    clocks=set()
    joints=next(j['joint_names'] for j in map(json.loads,(folder/'client.jsonl').read_bytes().splitlines()) if j['event']=='request')
    with (folder/'observer.jsonl').open('rb') as f:
        for line in f:
            msg=json.loads(line)
            if 'state_ns' in msg and round(msg['state_ns']*120/1e9)>=origin:
                verify(joints==msg['joints'],'controller joint order')
                states.append(msg)
            if 'clock_ns' in msg:
                clocks.add(round(msg['clock_ns']*120/1e9)-origin)
    result=align(rows,states,origin,clocks)
    verify(result['frames']==independent['frames'] and result['missing_clocks']==independent['missing_clock_stamps'],
           'independent observation coverage')
    expected={(v['token'],v['point']):v['rad'] for series in read(cases/'history.json')['archives'].values()
              for v in series['failures']} if independent['timing_test'] else {}
    found={(e['token'],e['point']):e for e in result['stale_or_deviant'] if e['kind']!='within_limit'}
    matched={k for k,e in found.items() if k in expected and abs(expected[k]-e['error_rad'])<1e-12 and
             e['kind']=='held_previous_target' and e['next_within_limit'] and e['stale_steps']==1 and
             e['previous_app_skipped'] and not e['previous_clock_received']}
    result.update(arm=independent['arm'],timing_test=independent['timing_test'],
                  expected_deviations=len(expected),matched=len(matched),additional=len(set(found)-set(expected)),
                  exact_deviation_set=(matched==set(expected) and len(found)==len(expected)==result['target_errors']))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('runs',nargs='+')
    a=parser.parse_args()
    report={}
    for run in a.runs:
        data=inspect(a.root/run,a.root/'cases')
        print(run,{k:v for k,v in data.items() if k!='stale_or_deviant'},flush=True)
        report[run]=data
    write(a.output,report)
