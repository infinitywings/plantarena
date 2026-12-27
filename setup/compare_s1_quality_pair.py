"""Reconcile controlled changes in physical trajectories for the opt-in QA adapter.

Compare all released physical and PLC transcripts up to the original collection
scan, then require a persistent request and a measured dwell in the separate
quality reader. No assertion that a new QA path has unchanged post-hold physics.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'setup')]
from setup.s1_local_cases import verify,read,write,digest
from setup.audit_s1_clock_coupled import clock
from setup.s1_speed_gate import policy,canonical,STREAMS,PLC
from sim.materialflow.s1_delta import restored,PARENTS

PRE=ROOT/'outputs/s1_guard_coupled_20261221/trial01/short'
CHANGES={'sim/materialflow/native_robot_cycle.py','sim/materialflow/native_line_worker.py',
         'sim/materialflow/native_line_bridge.py','sim/materialflow/dry_plc_loop.py','setup/launch_s1_coupled.ps1'}
ADDED={'sim/materialflow/quality_release.py','configs/design/s1_quality_release_v1.json'}


def verify_manifests(a,b):
    left,right=[read(x/'manifest.json') for x in (a,b)]
    verify(right==read(b.parent.parent/'preflight/manifest.json'),'acquisition did not use prepared inputs')
    policy=right.pop('s1_quality_release')
    verify(policy==read(b/'source/configs/design/s1_quality_release_v1.json'),'policy identity')
    x=left.pop('source_sha256')
    y=right.pop('source_sha256')
    verify(left==right,'unreviewed change to experiment')
    for folder,files in [(a,x),(b,y)]:
        for n,h in files.items():
            verify(digest(folder/'source'/n)==h,'source mismatch '+n)
        files['rehearsal.json']=files.pop((folder.parent.parent/'rehearsal.json').relative_to(ROOT).as_posix())
    verify(set(y)-set(x)==ADDED and not set(x)-set(y),'source additions/removals')
    verify({n for n in x if x[n]!=y[n]}==CHANGES,'source changes')
    plc='build/plant_gc/PlantControl.st'
    code=digest(a.parent.parent/plc)
    verify(code==digest(b.parent.parent/plc),'controller text changed')
    return dict(plc=code,same=len(x)-len(CHANGES),changes=sorted(CHANGES),added=sorted(ADDED))


def stream(folder,name):
    if name in PARENTS:
        yield from restored(folder/name)
    else:
        path=folder/name
        with (gzip.open if path.suffix=='.gz' else open)(path,'rb') as f:
            if name in PLC:
                for line in f:
                    item=json.loads(line)
                    item.pop('exchange_ms')
                    yield canonical(item)+b'\n'
            else:
                yield from f


def compare(a,b,name,n):
    streams=[stream(folder,name) for folder in (a,b)]
    h=hashlib.sha256()
    for i in range(n):
        x,y=(next(it,None) for it in streams)
        verify(x is not None and x==y,f'{name} before hold differs on line {i+1}')
        h.update(x)
    # Consume both streams to verify gzip trailers and both delta sidecars.
    tails=[sum(1 for _ in it) for it in streams]
    return dict(prefix_rows=n,prefix_sha256=h.hexdigest(),tail_rows=tails)


def audit(short):
    a=PRE/'run01/attempt_1'
    b=short/'run01/attempt_1'
    result=read(b/'result.json')
    verify(not (b/'failure.json').exists() and not (b/'result_partial.json').exists()
           and result['component_expectation_met'] and not result['whole_testbed_qualified'],'incomplete trial')
    cfg=verify_manifests(a,b)
    guard=clock(b,b.parent/'attempt_1_timing',result)
    print('clock',guard,flush=True)
    original=read(a/'boundary_removals.json')
    revised=read(b/'boundary_removals.json')
    verify(set(original)==set(revised)=={'A000','B000'},'order count')
    tick=original['B000']['tick']
    for uid,old in original.items():
        new=revised[uid]
        verify(new['request']==old['request'] and old['tick']==old['request']['requested_tick'],'request history')
        verify(new['tick']-old['tick']==(6000 if uid=='B000' else 0),'actuation delay')
    # The original camera and electronics use one 600 Hz tick counter. Compare
    # completed physical frames strictly before the first differing actuator.
    verify(tick%60==0,'unexpected macro alignment, design needs explicit readback')
    n=tick//5-1
    macro=n//12
    join=read(a/'native_line/join.json')['join_tick']
    verify(read(a/'native_line/join.json')==read(b/'native_line/join.json'),'wet join')
    limits={k+'.jsonl.gz':n*(2 if k=='capper_physics_witnesses' else 1) for k in STREAMS}
    limits['trace.jsonl.gz']=macro
    limits['dry_plc_trace.jsonl.gz']=limits['dry_plc_journal.jsonl']=2*(n//6)+macro
    limits['native_line/wet_plc_trace.jsonl']=join+macro-1
    limits['native_line/line_res.csv']=join+macro+2
    hashes={}
    for name,count in limits.items():
        hashes[name]=compare(a,b,name,count)
        print('prefix',name,count,flush=True)
    old=policy(a/'trace.jsonl.gz')
    new=policy(b/'trace.jsonl.gz')
    return dict(passed=True,scope='paired pre-intervention parity and complete controller guard only',
                input_check=cfg,guard=guard,first_different_actuation_tick=tick,
                before=original['B000']['tick'],after=revised['B000']['tick'],
                streams=hashes,passive_policy_identical=old==new,old_policy=old,new_policy=new,
                admitted=False)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('short',type=Path)
    ap.add_argument('--output',type=Path,required=True)
    args=ap.parse_args()
    try:
        report=audit(args.short.resolve())
    except Exception as exc:
        write(args.output,dict(passed=False,admitted=False,error=repr(exc)))
        raise
    write(args.output,report)
