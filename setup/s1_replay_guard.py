"""Replay already recorded sensor/state pairs through the live per-step acceptance rule."""
import argparse
import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sim.materialflow.controller_clock import check_observation, RejectedStep
from setup.s1_local_cases import read, write, verify
from setup.s1_timing_readback import inspect


def replay(folder, cases):
    original=inspect(folder,cases)
    origin=read(folder/'result.json')['origin_step']
    messages=[json.loads(row) for row in (folder/'observer.jsonl').read_bytes().splitlines()]
    states=[row for row in messages if 'state_ns' in row and round(row['state_ns']*120/1e9)>=origin]
    clocks={}
    for msg in messages:
        if 'clock_ns' in msg:
            tick=round(msg['clock_ns']*120/1e9)
            if tick>origin:
                verify(tick not in clocks,'duplicate clock')
                clocks[tick]=msg['clock_ns']
    jobs=read(cases/'jobs.json')
    joints=read(Path(__file__).resolve().parents[1]/'configs/robot/ur10_cell.json')['joints']
    verify(len(jobs)==6 and len(states)==original['frames'],'incomplete fixture')
    previous=None
    refused=[]
    with gzip.open(folder/'samples.jsonl.gz','rb') as f:
        for n,(line,state) in enumerate(zip(f,states,strict=True),1):
            row=json.loads(line)
            try:
                check_observation(row,state,clocks.get(n+origin),joints,origin,n,
                                  previous if previous is not None else row['before'])
            except RejectedStep as exc:
                refused.append(dict(frame=n,reason=str(exc),command_error=max(abs(a-b) for a,b in
                                                        zip(row['post'],row['reference']))))
            previous=row['after']
    expected=set(original['missing_clocks'])|{x['frame'] for x in original['stale_or_deviant']}
    verify(expected=={x['frame'] for x in refused},'offline guard and independent history disagree')
    return dict(frames=n,refused=refused,verified_prefix=refused[0]['frame']-1 if refused else n,
                complete=not refused,scope='offline comparison, suffix after rejection never credited')


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('source',type=Path)
    ap.add_argument('output',type=Path)
    args=ap.parse_args()
    data={}
    for name in ('reference02','optimized01','reference_clock01','optimized_clock01'):
        row=data[name]=replay(args.source/name,args.source/'cases')
        print(name,row['frames'],row['verified_prefix'],len(row['refused']),flush=True)
    write(args.output,data)
