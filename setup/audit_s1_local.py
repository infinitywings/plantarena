"""Recompute per-frame joint command and timestamp alignment from native samples."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from setup.s1_local_cases import read, verify, digest, write, SELECTION, ROOT
from sim.materialflow.arm_feedforward import ros2_velocity_feedforward

LIMIT=1e-6


def source_match(code, name, expected):
    """Validate an original source file without running code from an archive."""
    current=code/name
    if current.is_file() and digest(current)==expected:
        return True
    if (code==ROOT/'setup' and name=='run_ros2_robot_cycle.py'
            and expected=='b0612aa2fc1ff83ef4670e9676e68947f71ad4e8d0de64825ede0d289f1bca9a'):
        archived=ROOT/'outputs/s1_clock_guard_20261221/preintegration'/name
        return archived.is_file() and digest(archived)==expected
    if (code==ROOT/'setup' and name=='s1_guard_loaded.py'
            and expected=='bcafb963c969ea2414da6c12898cbd3a3e0b8812887a574da2aa40aef6450229'):
        archived=ROOT/'outputs/s1_clock_guard_20261221/loaded01/source/setup'/name
        return archived.is_file() and digest(archived)==expected
    return False


def diff(a,b):
    verify(len(a)==len(b)==6 and all(math.isfinite(x) for x in list(a)+list(b)), 'invalid joint vector')
    return max(abs(x-y) for x,y in zip(a,b))


def classify(row,previous):
    error=diff(row['reference'],row['after'])
    if error<=LIMIT:
        return 'within_limit'
    if diff(row['post'],row['after'])>LIMIT:
        return 'changed_during_app_update'
    if previous is not None and row['after']==previous['after'] and diff(previous['reference'],row['after'])<=LIMIT:
        return 'held_previous_target'
    return 'other_deviation'


def audit(folder,cases):
    m=read(folder/'manifest.json')
    receipt=read(folder/'result.json')
    recipe=read(cases/'recipe.json')
    verify(receipt['arm']==m['arm'] and read(folder/'exit.json')['exit_code']==0 and
           m['fixture']==digest(cases/'recipe.json') and digest(folder/'ros2_controllers.yaml')==recipe['yaml'],'configuration mismatch')
    code=folder.parent/'native_v1_source' if 'timing_test' not in m else ROOT/'setup'
    verify(all(source_match(code,k,h) for k,h in m['sources'].items()) and
           all(digest(cases/k)==h for k,h in recipe['hashes'].items()),'source changed')
    jobs={j['token']:j for j in read(cases/'jobs.json')}
    verify(tuple(jobs)==SELECTION,'incorrect selection')
    schedule=read(folder/'schedule.json')
    requests=read(folder/'ros2_requests.json')
    client={}
    for line in (folder/'client.jsonl').open('rb'):
        event=json.loads(line)
        if 'token' in event:
            client.setdefault(event['token'],[]).append(event)
    verify(len(schedule)==len(requests['requests'])==len(requests['results'])==len(client)==12,'missing action')
    origin=receipt['origin_step']
    verify(abs(origin/120-receipt['origin_s'])<1e-7,'origin')
    for event,r in zip(schedule,requests['requests'],strict=True):
        token=event['token']
        log=client[token]
        verify([v['event'] for v in log]==['request','ack','result'] and log[1]['accepted'] and log[2]['status']==4
               and log[2]['error_code']==0 and requests['results'][token]['status']==4,'action failure '+token)
        verify(r['token']==token and r['frame']+30==event['start'] and event['frames']==r['points']==log[0]['points']
               and abs(log[0]['dt_s']-1/120)<1e-14 and r['start_s']==log[0]['start_s']
               and abs((origin+event['start'])/120-r['start_s'])<1e-7 and requests['acks'][token]['accepted']
               and requests['acks'][token]['sim_s']<r['start_s'],'invalid start')
    states={}
    duplicates=Counter()
    ambiguous=set()
    clocks=Counter()
    for line in (folder/'observer.jsonl').open('rb'):
        msg=json.loads(line)
        if 'state_ns' in msg:
            frame=round(msg['state_ns']*120/1e9)-origin
            if frame>0:
                verify(abs(msg['state_ns']-(origin+frame)*1e9/120)<2,'invalid controller stamp')
                if frame in states:
                    duplicates[frame]+=1
                    if any(msg[k]!=states[frame][k] for k in ('reference','output','joints')):
                        ambiguous.add(frame)
                    continue
                states[frame]=msg
        elif 'clock_ns' in msg:
            frame=round(msg['clock_ns']*120/1e9)-origin
            clocks[frame]+=1
    results={}
    scheduled={e['token']:e['point'] for s in read(cases/'history.json')['archives'].values()
               for e in s['failures']} if m.get('timing_test') else {}
    skipped=[]
    windows=[]
    for name in jobs:
        results[name]=dict(points=0,clocks=0,states=0,previous_output_messages=0,peak_post_rad=0.,
                           peak_after_rad=0.,peak_state_reference_rad=0.,peak_prior_output_rad=0.,
                           peak_same_stamp_output_rad=0.,peak_joint_error_rad=0.,held=[],app_changes=0)
    h=hashlib.sha256()
    count=total=0
    previous=None
    full=Counter()
    with gzip.open(folder/'samples.jsonl.gz','rb') as frames,gzip.open(folder/'ros2_control_trace.jsonl.gz','rb') as ros:
        for event in schedule:
            name=event['token']
            verify(event['test']==(name in jobs),'schedule phase')
            for rel in range(-29,event['frames']+60):
                count+=1
                row=json.loads(next(frames))
                trace=json.loads(next(ros))
                verify(row['frame']==trace['frame']==count==event['start']+rel and row['relative']==rel
                       and row['token']==trace['token']==name and row['step']==origin+count and
                       row['test']==event['test'] and row['sim_s']==trace['sim_s'] and
                       abs(row['sim_s']-(origin+count)/120)<1e-7,'frame alignment')
                verify(row['reference']==trace['reference'] and row['after']==trace['target'],'raw trace mismatch')
                if previous:
                    verify(row['before']==previous['after'],'target changed between frames')
                kind=classify(row,previous)
                skip=row.get('skipped_app_update',False)
                verify(skip==(scheduled.get(name)==rel+1),'unplanned timing change')
                if skip:
                    skipped.append(count)
                if (name in scheduled and abs(rel-scheduled[name])<=2) or kind!='within_limit':
                    windows.append(dict(frame=count,token=name,index=rel,physics_step=row['step'],
                                        clock=count in clocks,state=count in states,kind=kind,
                                        previous_equal=previous is not None and previous['after']==row['after'],
                                        before_post_rad=diff(row['before'],row['post']),
                                        post_error_rad=diff(row['post'],row['reference']),
                                        error_rad=diff(row['after'],row['reference'])))
                full[kind]+=1
                previous=row
                if name not in jobs:
                    continue
                job=jobs[name]
                pts=job['points']
                verify(len(pts)==event['frames'] and row['reference']==pts[max(0,min(rel,len(pts)-1))],'archived points differ')
                index,rate=ros2_velocity_feedforward(job,event['start'],name,False,count,1/120,6)
                verify(index==row['index'] and diff(rate,row['feedforward'])<1e-12,'feedforward mismatch')
                if rel<len(pts):
                    verify(row['sample']==(job['start_frame']+rel)//12 and row['cap_ns']>0,'capper sampling mismatch')
                    total+=row['cap_ns']
                if not 0<=rel<len(pts):
                    continue
                rec=results[name]
                rec['points']+=1
                rec['clocks']+=int(count in clocks)
                rec['peak_post_rad']=max(rec['peak_post_rad'],diff(row['post'],pts[rel]))
                rec['peak_after_rad']=max(rec['peak_after_rad'],diff(row['after'],pts[rel]))
                rec['peak_joint_error_rad']=max(rec['peak_joint_error_rad'],diff(row['q'],pts[rel]))
                rec['app_changes']+=int(row['post']!=row['after'])
                if kind!='within_limit':
                    rec['held'].append([rel,kind])
                if count in states and count not in ambiguous:
                    rec['states']+=1
                    st=states[count]
                    verify(st['joints']==client[name][0]['joint_names'],'unexpected joint order')
                    rec['peak_state_reference_rad']=max(rec['peak_state_reference_rad'],diff(st['reference'],pts[rel]))
                    rec['peak_same_stamp_output_rad']=max(rec['peak_same_stamp_output_rad'],diff(st['output'],pts[rel]))
                if count-1 in states and count-1 not in ambiguous:
                    rec['previous_output_messages']+=1
                    rec['peak_prior_output_rad']=max(rec['peak_prior_output_rad'],diff(states[count-1]['output'],pts[rel]))
                h.update(json.dumps([name,rel,row['reference'],row['after'],row['feedforward'],row['sample']]).encode())
        verify(next(frames,None) is None and next(ros,None) is None and count==receipt['frames'],'trace coverage')
    samples=sum(v['points'] for v in results.values())
    verify(samples==sum(len(job['points']) for job in jobs.values()),'incomplete replay')
    verify(all(v['states'] and v['previous_output_messages'] and v['clocks'] for v in results.values()),'missing observation channel')
    return dict(arm=m['arm'],sources=m['sources'],fixture=m['fixture'],frames=count,archived_points=samples,
                timing_test=bool(m.get('timing_test')),omitted_updates=skipped,windows=windows,
                duplicate_state_stamps=duplicates,conflicting_stamps=sorted(ambiguous),
                missing_state_stamps=sorted(set(range(1,count+1))-set(states)),
                missing_clock_stamps=sorted(set(range(1,count+1))-set(clocks)),
                geometry=receipt['geometry_sha256'],commands=h.hexdigest(),per_job=results,all_frames=full,
                pass_at_original_limit=full['within_limit']==count,mean_cap_work_ms=total/(samples+29*len(jobs))*1e-6,
                observers={k:sum(r[k] for r in results.values()) for k in ('clocks','states','previous_output_messages')},
                peaks={k:max(r[k] for r in results.values()) for k in next(iter(results.values())) if k.startswith('peak_')})


def compare(cases,left,right):
    a,b=[audit(d,cases) for d in (left,right)]
    verify((a['arm'],b['arm'])==('reference','optimized'),'wrong arms')
    for name in ('sources','fixture','geometry','frames','archived_points','timing_test','omitted_updates'):
        verify(a[name]==b[name],'noncomparable '+name)
    return dict(reference=a,optimized=b,identical_command_digest=a['commands']==b['commands'],
                original_tolerance_rad=LIMIT,whole_plant_admitted=False)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ('cases','left','right','output'):
        ap.add_argument(name,type=Path)
    args=ap.parse_args()
    result=compare(args.cases,args.left,args.right)
    write(args.output,result)
    for k in ('reference','optimized'):
        v=result[k]
        print(k,v['all_frames'],v['observers'],v['peaks'])
    print('command equality',result['identical_command_digest'])
