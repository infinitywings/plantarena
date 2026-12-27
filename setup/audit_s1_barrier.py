"""Independently certify a complete timing guard trace or verify a refused prefix."""
from pathlib import Path
import argparse
import gzip
import json
import statistics
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from setup.s1_local_cases import ROOT, read, write, verify, digest
from setup.audit_s1_local import diff, LIMIT, audit, source_match
from setup.s1_timing_readback import align


def check_guard(folder, cases):
    launch=read(folder/('launch.json' if (folder/'launch.json').exists() else 'manifest.json'))
    origin=read(folder/'origin.json')
    initial=origin['origin_step']
    joints=origin['joints']
    verify(abs(initial/120-origin['origin_s'])<1e-7,'incorrect origin')
    verify(launch['guard']==digest(ROOT/'sim/materialflow/controller_clock.py'),'changed guard')
    verify(launch['fixture']==digest(cases/'recipe.json'),'different case')
    verify(all(source_match(ROOT/'setup',name,value) for name,value in launch['sources'].items()),'changed harness')
    verify(digest(folder/'ros2_controllers.yaml')==read(cases/'recipe.json')['yaml'],'JTC parameters')
    verify(joints==read(ROOT/'configs/robot/ur10_cell.json')['joints'],'joint identity')
    with gzip.open(folder/'samples.jsonl.gz','rb') as f:
        rows=list(map(json.loads,f))
    with gzip.open(folder/'ros2_control_trace.jsonl.gz','rb') as f:
        host=list(map(json.loads,f))
    credits=[json.loads(line) for line in (folder/'guard.jsonl').read_bytes().splitlines()]
    rejected=(folder/'rejected_step.json').exists()
    verify(len(rows)==len(host)==len(credits)+int(rejected) and len(credits)>0,'missing samples or invalid prefix')
    states=[]
    clocks={}
    offsets={}
    with (folder/'observer.jsonl').open('rb') as f:
        for line in f:
            event=json.loads(line)
            if 'state_ns' in event:
                stamp=event['state_ns']
                tick=round(stamp*120/1e9)
                if tick>=initial:
                    verify(joints==event['joints'] and abs(stamp-tick*1e9/120)<2,'invalid state')
                    states.append(event)
                    offsets[('state',len(states))]=f.tell()
            if 'clock_ns' in event:
                ns=event['clock_ns']
                tick=round(ns*120/1e9)
                if tick>initial:
                    verify(tick not in clocks and abs(ns-tick*1e9/120)<2,'invalid clock')
                    clocks[tick]=ns
                    offsets[('clock',tick-initial)]=f.tell()
    previous=origin['initial_target']
    delays=[]
    peaks=[0.]*4
    for i,(v,logged,credit,state) in enumerate(zip(rows,host,credits,states),1):
        step=initial+i
        verify(v['frame']==i==logged['frame']==credit['frame'] and
               v['step']==step==credit['step'] and
               v['sim_s']==logged['sim_s']==credit['sim_s'] and abs(v['sim_s']-step/120)<1e-7,'step mismatch')
        verify(credit['clock_ns']==clocks[step] and state['state_ns']==credit['state_ns']
               and abs(state['state_ns']-(step-1)*1e9/120)<2,'misaligned stamps')
        verify(credit['offset']==max(offsets['state',i],offsets['clock',i]),'unwitnessed credit')
        verify(0<=credit['wait_ns']<=2_000_000_000,'observer deadline')
        delays.append(credit['wait_ns']/1e6)
        verify(v['before']==previous and v['after']==logged['target'] and logged['reference']==v['reference']
               and logged['token']==v['token'] and not v.get('skipped_app_update'),'unexpected target mutation')
        values=[diff(v['post'],state['output']),diff(v['post'],v['after']),diff(v['after'],v['reference']),
                diff(v['post'],v['reference'])]
        verify(max(values)<=LIMIT and values==[credit['error_rad'][k] for k in ('interface','render','target','physics')],
               'error mismatch')
        peaks=list(map(max,peaks,values))
        previous=v['after']
    verify(len(delays)==len(credits),'missing controller messages')
    aligned=align(rows[:len(credits)],states[:len(credits)],initial,
                  {s-initial for s in clocks if s-initial<=len(credits)})
    verify(aligned['clean'],'independent prefix alignment failed')
    result=dict(arm=launch['arm'],clock_guard_verified=True,whole_plant_admitted=False,
                credited=len(credits),samples=len(rows),peak_errors=peaks,median_wait_ms=statistics.median(delays),
                max_wait_ms=max(delays),complete=not rejected,negative_control=False,loaded=launch['loaded'])
    if rejected:
        refusal=read(folder/'rejected_step.json')
        last=rows[-1]
        verify((folder/'failure.json').exists() and not (folder/'result.json').exists()
               and read(folder/'exit.json')['exit_code']!=0 and refusal['verified_prefix']==len(credits)
               and refusal['frame']==len(rows) and refusal['sample']==last and not refusal['admission'],
               'invalid refusal receipt')
        verify(last['frame']==len(rows) and last['step']==initial+len(rows) and last['before']==previous and
               host[-1]['target']==last['after'] and host[-1]['frame']==len(rows),'invalid first refused step')
        cause=refusal['reason']
        result['reason']=cause
        if launch['timing_test']:
            scheduled={x['token']:x['point'] for s in read(cases/'history.json')['archives'].values() for x in s['failures']}
            if not launch['loaded']:
                verify(last['token']=='PICK_CLEAR:A000' and last['relative']+1==scheduled[last['token']],'wrong omission')
            verify(last['skipped_app_update'] and last['step'] not in clocks and cause=='evidence timeout: clock'
                   and len(states)==len(rows) and refusal['waited_ns']>=2_000_000_000,'wrong rejection')
            result['negative_control']=True
    else:
        verify(not launch['timing_test'] and read(folder/'exit.json')['exit_code']==0 and
               read(folder/'result.json')['frames']==len(credits)==len(clocks)==len(states),'not a complete run')
        if not launch['loaded']:
            meta=audit(folder,cases)
            verify(meta['pass_at_original_limit'],'JTC target verification failed')
            result.update(archived_points=meta['archived_points'],command_sha256=meta['commands'],
                          geometry_sha256=meta['geometry'])
        else:
            raw=read(folder/'ros2_requests.json')
            events=[json.loads(x) for x in (folder/'client.jsonl').read_bytes().splitlines()]
            tokens=[r['token'] for r in raw['requests']]
            verify(len(tokens)==len(set(tokens))==len(raw['results']) and len(tokens)>0,'request identity')
            for request in raw['requests']:
                token=request['token']
                window=[m for m in events if m.get('token')==token]
                verify([m['event'] for m in window]==['request','ack','result'] and window[1]['accepted']
                       and window[2]['status']==raw['results'][token]['status']==4 and window[2]['error_code']==0
                       and abs(request['start_s']-(initial+request['frame']+30)/120)<1e-7
                       and raw['acks'][token]['sim_s']<request['start_s'],'invalid loaded request')
            result['action_count']=len(tokens)
    return result


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('folder',type=Path)
    ap.add_argument('cases',type=Path)
    ap.add_argument('output',type=Path)
    args=ap.parse_args()
    try:
        data=check_guard(args.folder,args.cases)
    except Exception as exc:
        write(args.output,dict(clock_guard_verified=False,whole_plant_admitted=False,error=repr(exc)))
        raise
    write(args.output,data)
    print(data)
