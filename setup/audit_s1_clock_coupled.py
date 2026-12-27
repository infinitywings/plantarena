"""Independent clock and equivalence readback for the two-order guarded S1 commissioning trial."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import statistics
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from setup.audit_s1_local import diff, LIMIT
from setup.s1_local_cases import read, write, verify, digest
from setup.s1_speed_gate import policy, compare_stream, sha
from sim.materialflow.s1_delta import records

ORIGINAL=ROOT/'outputs/s1_speed_20261213'
INPUTS={
    'sim/materialflow/controller_clock.py','sim/materialflow/coupled_clock.py',
    'setup/launch_s1_coupled.ps1','setup/run_ros2_robot_cycle.py',
    'setup/ros2_stack_wrapper.py','setup/s1_topic_observer.py'
}


def inputs(short,folder):
    original=read(ORIGINAL/'optimized/short/preflight/manifest.json')
    current=read(folder/'manifest.json')
    verify(current==read(short/'preflight/manifest.json'),'preflight identity')
    verify(current.pop('s1_clock_guard')==dict(revision=1,frequency_hz=120,deadline_s=2.,target_rad=1e-6),'guard policy')
    x=original.pop('source_sha256')
    y=current.pop('source_sha256')
    verify(original==current and current['order_count']==2,'rehearsal inputs')
    # Check the exact bytes used at acquisition even after later checkout changes.
    # This path never executes snapshot code. Current-source checks stay in preflight.
    frozen=read(ROOT/'docs/evidence/plantarena-v1-20261221/source-pins.json')
    for k,v in y.items():
        verify(digest(folder/'source'/k)==v,'acquired source changed '+k)
        if not k.startswith('outputs/'):
            verify(digest(ROOT/k)==v or frozen.get(k,{}).get('sha256')==v,'unrecognized source '+k)
    old=(ORIGINAL/'optimized/short/rehearsal.json').relative_to(ROOT).as_posix()
    new=(short/'rehearsal.json').relative_to(ROOT).as_posix()
    verify(x.pop(old)==y.pop(new),'rehearsal differs')
    driver='sim/materialflow/native_robot_cycle.py'
    verify(x.pop(driver)=='c7ef8eb9712b785ce6b02bda83920753fba906390ef261e08ee0a00b6f261c8a','unrecognized predecessor')
    revision=y.pop(driver)
    verify(set(y)-set(x)==INPUTS and all(y[k]==h for k,h in x.items()),'physical source change')
    plc=digest(short/'build/plant_gc/PlantControl.st')
    verify(plc==digest(ORIGINAL/'optimized/short/build/plant_gc/PlantControl.st'),'PLC text changed')
    return dict(plc=plc,driver=revision,common_pins=len(x)+1)


def clock(folder,timing,report):
    start=read(timing/'origin.json')
    step0=start['origin_step']
    close=read(timing/'clock_close.json')
    recorded=read(folder/'native_recording.json')
    captures={f['physics_step'] for f in recorded['frames']}
    verify(len(captures)==len(recorded['frames'])==close['captures'] and captures,'capture count')
    for f in recorded['frames']:
        verify(f['physics_step']==step0+round(f['sim_s']*120) and not f['render_extra_physics_steps'] and
               digest(folder/f['file'])==f['sha256'],'render evidence')
    states=[]
    stamps={}
    repeated=[]
    offsets={}
    with (timing/'observer.jsonl').open('rb') as stream:
        for line in stream:
            if stream.tell()>close['last_offset']:
                break
            msg=json.loads(line)
            if 'state_ns' in msg:
                stamp=msg['state_ns']
                if round(stamp*120/1e9)<step0:
                    continue
                verify(abs(stamp-(step0+len(states))*1e9/120)<2 and msg['joints']==start['joints'],
                       'stale, missing or duplicate JTC state')
                states.append(msg)
                offsets['state',len(states)]=stream.tell()
            elif 'clock_ns' in msg:
                ns=msg['clock_ns']
                k=round(ns*120/1e9)
                if k<=step0:
                    continue
                verify(abs(ns-k*1e9/120)<2,'clock off grid')
                if k in stamps:
                    verify(k==step0+len(stamps) and k in captures and stamps[k]==ns,
                           'repeat outside a frozen recorded frame')
                    repeated.append(k)
                else:
                    verify(k==step0+len(stamps)+1,'clock gap')
                    stamps[k]=ns
                    offsets['clock',k-step0]=stream.tell()
    n=close['credited']
    verify(n==len(stamps)==len(states) and repeated==close['render_clock_steps'] and not close['failed'],
           'clock coverage')
    previous=start['initial_target']
    waits=[]
    worst=0.
    with gzip.open(timing/'clock_samples.jsonl.gz','rb') as sample,gzip.open(folder/'ros2_control_trace.jsonl.gz','rb') as commands,(timing/'guard.jsonl').open('rb') as log:
        bodies=records(folder/'handling_physics_witnesses.jsonl.gz')
        for frame,(v,cmd,gate,jtc,body) in enumerate(zip(map(json.loads,sample),map(json.loads,commands),
                                                        map(json.loads,log),states,bodies,strict=True),1):
            step=step0+frame
            verify(frame==v['frame']==cmd['frame']==gate['frame']==body['frame'] and v['step']==gate['step']==step,
                   'mismatched frame counters')
            verify(v['sim_s']==cmd['sim_s']==gate['sim_s'] and abs(v['sim_s']-step/120)<1e-7
                   and abs(body['sim_s']-frame/120)<1e-7,'simulation time mismatch')
            verify(v['before']==previous and v['after']==cmd['target']==body['robot']['joint_targets']
                   and v['q']==body['robot']['joints'] and v['reference']==cmd['reference']==body['robot']['ros2_reference_targets']
                   and v['token']==cmd['token'],'command record discrepancy')
            verify(gate['state_ns']==jtc['state_ns'] and gate['clock_ns']==stamps[step] and
                   gate['offset']==max(offsets['state',frame],offsets['clock',frame]),'observer receipt')
            verify(0<=gate['wait_ns']<=2e9,'observer timeout')
            waits.append(gate['wait_ns']/1e6)
            err=[diff(v['post'],jtc['output']),diff(v['after'],v['post']),diff(v['after'],v['reference']),
                 diff(v['post'],v['reference'])]
            verify(err==[gate['error_rad'][k] for k in ('interface','render','target','physics')] and
                   max(err)<=LIMIT,'target disagreement')
            worst=max(worst,max(err))
            previous=v['after']
    verify(frame==n==report['samples']*12 and n==round(report['final_sim_s']*120),'wrong horizon')
    return dict(credited=n,controller_updates=len(states),captures=len(captures),repeated_clocks=len(repeated),
                repeated_at_captures=len(set(repeated)),peak_rad=worst,
                median_wait_ms=statistics.median(waits),peak_wait_ms=max(waits))


def audit(short,output):
    series=short/'run01'
    folder=series/'attempt_1'
    timing=series/'attempt_1_timing'
    result=dict(passed=False,whole_plant_admitted=False,scope='Two-order coupled development only')
    try:
        verify(not any((folder/name).exists() for name in ('failure.json','result_partial.json'))
               and not (timing/'rejected_step.json').exists(),'incomplete or rejected attempt')
        report=read(folder/'result.json')
        verify(report['component_expectation_met'] and not report['whole_testbed_qualified'],'endpoint')
        result['inputs']=inputs(short,folder)
        result['clock']=clock(folder,timing,report)
        print(result['clock'],flush=True)
        original=read(ORIGINAL/'comparison.json')
        verify(original['passed'],'prior comparison unavailable')
        result['streams']={}
        for name,reference in original['streams'].items():
            current=compare_stream(ORIGINAL/'baseline/short/run01/attempt_1',folder,name)
            verify(all(current[k]==reference[k] for k in ('sha256','rows','decoded_or_normalized_bytes')),'stream drift '+name)
            result['streams'][name]=current
            print(name,current['rows'],flush=True)
        result['event_digests']={}
        for name,(first,second) in original['events'].items():
            values=read(folder/name)
            if name=='robot_motion_events.json':
                for event in values:
                    event.pop('ros2_ack_wall_ms',None)
            verify(sha(values)==first==second,'event changed '+name)
            result['event_digests'][name]=first
        result['policies']=policy(folder/'trace.jsonl.gz')
        verify(result['policies']==original['verdicts']['optimized']['alarms'],'policy coverage changed')
        result['shipped']=report['outbound']['boundary_collection']['shipped']
        verify(result['shipped']==read(ORIGINAL/'optimized/short/run01/attempt_1/result.json')['outbound']['boundary_collection']['shipped'],
               'different shipments')
        result['passed']=True
    except Exception as exc:
        result['error']=repr(exc)
        raise
    finally:
        write(output,result)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('short',type=Path)
    ap.add_argument('output',type=Path)
    args=ap.parse_args()
    verify(not args.output.exists(),'use fresh output')
    audit(args.short.resolve(),args.output)
