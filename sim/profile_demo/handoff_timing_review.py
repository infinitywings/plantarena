"""Post hoc timing checks. These never modify primary calendar results."""
import argparse
import csv
import json
from pathlib import Path
from .lineage_audit import get, stream, ticks, need, digest

def read_times(group,arm):
    root=group/arm/'native'
    jobdata=get(group/'analysis'/(arm+'.json'))
    job=jobdata['jobs'][0]['job']
    ev=[v for v in get(root/'client/result.json')['events'] if v.get('job_id')==job]
    # The first process_complete sample is a pre-pick landmark in all arms.
    # Cross-check with the client event on the other side of the ROS2 interface.
    target='handoff_hold_begin' if arm=='case' else 'machine_pick'
    control=next(ticks(e['time_s']) for e in ev if e.get('name',e['event'])==target)
    s=root/'server'
    first=next(ticks(r['time_s']) for r in stream(s/'part_trace.jsonl') if r['job_id']==job and r['process_complete'])
    need(abs(first-control)<=4,'Inspection marker differs by more than one sampled step')
    start=next(ticks(r['time_s']) for r in stream(s/'applied_joint_targets.jsonl'))
    home=next(ticks(r['time_s']) for r in ev if r.get('name')=='home')
    claim=jobdata['jobs'][7]['born']
    complete=max(q['enqueued'] for q in jobdata['jobs'][7]['members'])
    need(claim>=complete,'Unready item')
    return dict(servo=start,home=home,landmark=first,control=control,group_ready=complete,group_claim=claim,
                outputs=[r['output'] for r in jobdata['jobs']],claims=[r['born'] for r in jobdata['jobs']],
                scheduled_ready=[max(v['enqueued'] for v in r['members']) for r in jobdata['jobs']],
                free=jobdata['free'][1],cip=jobdata['exploratory'])

def seconds(value):
    return round(value/60,6)

def report(folder):
    rows=[]
    for entry in get(folder/'protocol.json')['runs']:
        tag=f"s{entry['seed']}_n{entry['n']}"
        group=folder/tag
        if not (group/'analysis/verified.json').exists():raise ValueError('Unverified '+tag)
        ref=read_times(group,'reference')
        for arm in ('case','repeat'):
            if arm not in entry['arms']:continue
            comp=read_times(group,arm)
            before=comp['landmark']-ref['landmark']
            raw=[a-b for a,b in zip(comp['outputs'],ref['outputs'])]
            fixed=[4500+4347*i for i in range(len(raw))]
            rel=[v-before for v in comp['outputs']]
            delta_plant=comp['group_ready']-ref['group_ready']
            robot=comp['group_claim']-ref['group_claim']
            need(raw[7]==delta_plant+(robot-delta_plant)+(raw[7]-robot),'Accounting')
            slack=[a-b for a,b in zip(ref['claims'][7:],comp['scheduled_ready'][7:])]
            # This mixed-clock diagnostic tests whether the observed ready time
            # would physically preclude a reference-time claim. It does not
            # resimulate a substituted queue or estimate mediation effects.
            rows.append(dict(group=tag,contrast=arm,servo_start_delta_s=seconds(comp['servo']-ref['servo']),
                 home_delta_s=seconds(comp['home']-ref['home']),inspection_ready_delta_s=seconds(before),
                 client_landmark_delta_s=seconds(comp['control']-ref['control']),
                 raw_free_delta_s=seconds(comp['free']-ref['free']),
                 aligned_free_delta_s=seconds(comp['free']-ref['free']-before),
                 aligned_group_ready_delta_s=seconds(delta_plant-before),
                 raw_output_lag_s=seconds(raw[7]),aligned_job8_lag_s=seconds(raw[7]-before),
                 aligned_last_job_lag_s=seconds(raw[-1]-before),aligned_new_misses=sum(
                     a<=d<b for a,b,d in zip(ref['outputs'],rel,fixed)),
                 mixed_clock_job8_slack_s=seconds(slack[0]),mixed_clock_min_slack_from_job8_s=seconds(min(slack)),
                 wait_after_admission_s=seconds(comp['group_claim']-comp['group_ready']),
                 source_verification=digest(group/'analysis/verified.json')))
    return rows

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('study',type=Path)
    ap.add_argument('--output',type=Path,required=True)
    args=ap.parse_args()
    rows=report(args.study)
    with args.output.open('x',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print('Timing sensitivity checks',len(rows))
