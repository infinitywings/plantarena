"""Independent readback for the intended single omitted /clock on a loaded PICK_CLEAR.

A passing control means the guard stopped credit under measured jaw load.
Neither a delivered package nor a complete episode is credited.
"""
import argparse
from collections import deque
import json
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from setup import audit_s1_guard_loaded as physical
from setup.audit_s1_guard_loaded import (UID,LID,BODY_PATH,DT,BODY_MASS,GRAVITY,JAWS,LIMIT,
                                       PICK,TRANSIT,ZERO,vector,number,delta,load,sha,require)

TOKEN='PICK_CLEAR:'+UID
INDEX=120
CHANNELS=physical.STREAMS+('ros2_control_trace.jsonl.gz','ros2_velocity_feedforward.jsonl.gz')
TOKENS=['HOME:startup']+[name+':'+UID for name in ('PICK_HOVER','PICK_LOW','PICK_CONTACT','PICK_CLEAR')]


def lines(path):
    with path.open('rb') as f:
        for row in f:
            require(row.endswith(b'\n'),'partial evidence record')
            yield json.loads(row)


def refused(folder):
    require(not any((folder/name).exists() for name in ('result.json','result_partial.json','ledger.json')),
            'rejection cannot be a completed run')
    failure=load(folder/'failure.json')
    rejection=load(folder/'rejected_step.json')
    require(load(folder/'exit.json')['exit_code']==1 and
            failure['message']=="RejectedStep('evidence timeout: clock')" and
            rejection['reason']=='evidence timeout: clock' and rejection['admission'] is False and
            rejection['waited_ns']>=2_000_000_000,'not a clock timeout')
    frame=rejection['frame']
    require(type(frame) is int and 120<frame<=90*120 and rejection['verified_prefix']==frame-1,
            'exactly one uncredited frame required')
    sample=rejection['sample']
    require(sample['frame']==frame and sample['token']==TOKEN and sample['relative']==INDEX and
            sample['skipped_app_update'] is True,'wrong motion or missing-update index')
    return rejection


def raw_observations(folder,origin,last,rejection):
    states=[]
    clocks=[]
    with (folder/'observer.jsonl').open('rb') as f:
        for line in f:
            require(line.endswith(b'\n'),'incomplete observer event')
            item=json.loads(line)
            if item.get('ready') is True:
                require(not states and not clocks,'observer restarted')
                continue
            require(('state_ns' in item)!=('clock_ns' in item) and item['received_ns']>0,'invalid observer event')
            active='state_ns' in item
            stamp=item['state_ns' if active else 'clock_ns']
            tick=round(stamp*120/1e9)-origin
            if tick<(0 if active else 1):
                require(not states and not clocks,'late pre-origin message')
                continue
            require(abs(stamp*120-(tick+origin)*10**9)<240,'off-grid observation')
            if active:
                require(tick==len(states),'missing, stale or repeated controller stamp')
                states.append((item,f.tell()))
            else:
                require(tick==len(clocks)+1,'missing or repeated clock before refusal')
                clocks.append((stamp,f.tell()))
        require(f.tell()==rejection['observer_offset'],'additional observer data after rejection')
    require(len(states)==last and len(clocks)==last-1,'unexpected observer horizon')
    return states,clocks


def check_terminal(row,frame,final,guard):
    require(frame<=final and row['frame']==frame,'unexpected motion after refusal')
    require(row['skipped_app_update'] is (frame==final),'wrong app update sequence')
    if frame==final:
        require(guard is None,'rejected frame or suffix was credited')
    else:
        require(guard is not None and guard['frame']==frame and guard['step']==row['step']
                and guard['sim_s']==row['sim_s'] and 0<=guard['wait_ns']<=2_000_000_000,'invalid prefix receipt')


def action_start(folder,origin,last,joints):
    r=load(folder/'ros2_requests.json')
    jobs=r['requests']
    require(r['lead_frames']==30 and [v['token'] for v in jobs]==TOKENS and set(r['acks'])==set(TOKENS)
            and set(r['results'])==set(TOKENS[:-1]),'wrong ROS2 action prefix')
    client={key:[] for key in TOKENS}
    for msg in lines(folder/'client.jsonl'):
        if msg['event'] in ('request','ack','result'):
            client[msg['token']].append(msg)
    previous=-1
    starts={}
    for job in jobs:
        token=job['token']
        events=client[token]
        expected=['request','ack']+(['result'] if token!=TOKEN else [])
        require([e['event'] for e in events]==expected,'client action order')
        require(job['frame']>previous and job['frame']%6==0 and job['acknowledged'] and
                r['acks'][token]['accepted'] and events[1]['accepted'] and events[0]['joint_names']==joints
                and events[0]['points']==job['points'] and events[0]['start_s']==job['start_s']
                and abs(events[0]['dt_s']-DT)<1e-12,'invalid trajectory activation')
        if token!=TOKEN:
            require(events[2]['status']==r['results'][token]['status']==4 and
                    events[2]['error_code']==0,'incomplete approach')
        previous=job['frame']
        starts[token]=job['frame']+30
        require(abs(job['start_s']-(origin+starts[token])*DT)<1e-7,'changed lead')
    require(starts[TOKEN]+INDEX==last and jobs[-1]['points']==601,'wrong rejected step')
    return starts


def load_path(tail,limits,weight):
    """A complete six-step trailing block must be supported at both ledges."""
    require(len(tail)==limits['block_frames'],'incomplete support block')
    for row in tail:
        require(row['lift']>.005 and abs(row['source'])<.1*weight and row['locked'] and row['closed'] and
                row['foot']>=.8*weight and row['reaction']>=.75*weight and
                row['outside']<1e-6 and row['both'],'rejection without a loaded free carry')
    ledge=sum(e['ledge'] for e in tail)
    support=sum(e['reaction'] for e in tail)
    physical.check_block(ledge,support,weight,limits)
    return dict(minimum_lift_m=min(e['lift'] for e in tail),final_lift_m=tail[-1]['lift'],
                minimum_vertical_reaction_N=min(e['reaction'] for e in tail),ledge_impulse_share=ledge/support,
                mean_ledge_weight_fraction=ledge/len(tail)/weight,final_grip_kg=tail[-1]['reaction']/GRAVITY)


def run(folder):
    rejection=refused(folder)
    last=rejection['frame']
    launch=load(folder/'launch.json')
    m=load(folder/'manifest.json')
    require(launch['loaded'] is True and launch['timing_test'] is True and launch['no_close'] is False
            and m['case']=='normal' and m['actual_ROS2_control'] is True and
            m['whole_testbed_qualified'] is False and m['physics_dt_s']==DT,'wrong condition')
    require(m['body_id']==UID and m['lid_id']==LID and m['body_path']==BODY_PATH and
            m['payload_constraints_to_tool']==0 and m['post_start_payload_pose_velocity_assignments']==0
            and not m.get('prescribed_payload_force_boundaries'),'attachment or imposed payload motion')
    source=(folder/'source').resolve()
    for name,h in m['source_sha256'].items():
        file=(source/name).resolve()
        require(file.is_relative_to(source) and sha(file)==h,'changed source '+name)
    require(launch['guard']==m['source_sha256']['sim/materialflow/controller_clock.py'] and
            launch['sources']['s1_guard_loaded.py']==m['source_sha256']['setup/s1_guard_loaded.py'],
            'source provenance conflict')
    cfg=physical.ROOT/'configs/design'
    grip=load(cfg/'body_gripper_v4.json')
    plan=m['robot_transfer_plan']
    declared=load(cfg/'robot_transfer_v2.json')
    require(all(plan[k]==v for k,v in declared.items() if k not in ('target_body_id','motion_durations_s')) and
            plan['target_body_id']==UID and plan['robot_control']=='ros2_control' and
            m['package']==load(cfg/'reference_package_v3.json') and
            m['capper_plan']==load(cfg/'capping_commissioning_v3.json') and
            m['grip_hold_lock']['plan']==load(cfg/'grip_hold_lock_v2.json') and
            m['grip_load_instruments']['plan']==load(cfg/'grip_load_instruments_v1.json') and
            grip==load(source/plan['gripper_plan']),'altered fixture')
    limits=m['grip_load_instruments']['plan']['load_path']
    size=m['package']['body_size_m']
    initial=load(folder/'origin.json')
    origin=initial['origin_step']
    joints=load(physical.ROOT/'configs/robot/ur10_cell.json')['joints']
    require(joints==initial['joints'] and abs(initial['origin_s']-origin*DT)<1e-7,'incorrect clock anchor')
    starts=action_start(folder,origin,last,joints)
    states,clocks=raw_observations(folder,origin,last,rejection)
    guards=lines(folder/'guard.jsonl')
    mount=physical.Mount(folder,plan,grip)
    custody=physical.Custody(plan,grip,size)
    previous={'after':initial['initial_target']}
    prior_body=None
    tail=deque(maxlen=limits['block_frames'])
    phases=[]
    changes=[]
    peak=0.
    n=0
    for n,(row,lid,sample,trace,ff) in enumerate(zip(*(physical.records(folder/k) for k in CHANNELS),strict=True),1):
        g=next(guards,None)
        check_terminal(sample,n,last,g)
        physical.check_sample(row,lid,sample,n,origin,previous)
        previous=sample
        state,offset=states[n-1]
        require(state['joints']==joints and delta(vector(state['output'],6),sample['post'])<=LIMIT,
                'inconsistent controller output')
        vector(state['reference'],6)
        if g:
            clock,c_offset=clocks[n-1]
            require(clock==g['clock_ns'] and g['state_ns']==state['state_ns'] and g['offset']==max(offset,c_offset),
                    'guard and raw stream alignment')
        token=sample['token']
        if not changes or changes[-1]!=token:
            changes.append(token)
        require(trace['frame']==ff['frame']==n and trace['token']==ff['token']==token and
                trace['reference']==sample['reference'] and trace['target']==sample['after']
                and trace['sim_s']==sample['sim_s'] and sample['relative']==n-starts[token]
                and ff['index']==sample['relative']-1,'inconsistent raw wrist timing')
        require(row['body_ids']==[UID] and set(row['bodies'])==set(row['physical_owners'])==
                set(row['body_masses_kg'])=={UID},'body census')
        body=row['bodies'][UID]
        rb=row['robot']
        tool=rb['tool']
        mass=number(row['body_masses_kg'][UID])
        require(abs(mass-BODY_MASS)<1e-6,'wrong mass')
        weight=mass*GRAVITY
        b,lo,hi=physical.body_geometry(body,size)
        vel=vector(body['velocity'],6)
        if prior_body:
            require(math.dist([a-c for a,c in zip(b['p'],prior_body[0]['p'])],[x*DT for x in vel[:3]])<.002,
                    'discontinuous body pose')
        peak=max(peak,physical.check_lid(m,lid,b,row['lid_contacts_N']))
        mount.step(rb)
        strokes=[abs(abs(physical.local(physical.rigid(j)['p'],tool['carrier'])[1])-grip['jaw_open_center_m'])
                 for j in tool['jaws']]
        require(len(strokes)==2 and delta(strokes,vector(rb['jaw_strokes_m'],2))<1e-6,'jaw geometry')
        opened=max(strokes)<plan['jaw_open_stroke_m']
        closed=min(strokes)>=plan['jaw_closed_stroke_m']
        require(rb['jaws_open'] is opened and rb['jaws_closed'] is closed,'jaw-state mismatch')
        ledge=physical.grip_forces(rb,body,prior_body,grip,size,limits['ledge_contact_point_tolerance_m'])
        prior_body=(b,tool)
        normal=body['handling_contact_forces_N']
        friction=body['friction_forces_N']
        source_force=sum(vector(v)[2] for v in body['support_forces_N'].values())
        foot=sum(vector(normal.get(k,ZERO))[2] for k in JAWS)
        reaction=foot+sum(vector(friction.get(k,ZERO))[2] for k in JAWS)
        other=sum(math.hypot(*vector(value)) for group in
                  (body['support_forces_N'],normal,friction,body['mechanism_contact_forces_N'])
                  for name,value in group.items() if name not in JAWS)
        custody.update(n,b,lo,hi,vel,tool,opened,source_force,foot,reaction,0.,weight)
        custody.compare(row['physical_owners'][UID])
        phase=row['control']['state']
        if not phases or phase!=phases[-1]:
            phases.append(phase)
        if n>last-limits['block_frames']:
            require(phase=='PICK_CLEAR' and rb['mode']==row['command']['grip_mode']=='HOLD' and
                    row['command']['motion_token']==rb['motion_token']==token==TOKEN and
                    row['command']['item_id']==UID and not row['command']['fault'],'incorrect loaded motion')
            tail.append(dict(lift=lo[2]-.8,source=source_force,foot=foot,ledge=ledge,reaction=reaction,
                             outside=other,closed=closed,locked=tool['hold_locked'] is True,
                             both=all(vector(normal.get(k,ZERO))[2]>.001 for k in JAWS)))
    require(n==last and next(guards,None) is None and previous==rejection['sample'],'post-rejection motion or partial samples')
    require(tuple(phases)==physical.PHASES[:7] and changes==TOKENS and custody.initially_supported and
            mount.count>0 and custody.owner=='transit:'+TRANSIT and len(custody.events)==1,
            'wrong phase or physical custody')
    return dict(passed=True,verified_prefix=last-1,raw_frames=n,rejected_frame=last,
                motion=TOKEN,point=INDEX,owner_at_refusal=custody.owner,
                maximum_tool_lid_contact_N=peak,**load_path(tail,limits,weight))


def audit(folder):
    folder=Path(folder)
    try:
        report=run(folder)
    except Exception as exc:
        report=dict(passed=False,error=type(exc).__name__+': '+str(exc))
    report.update(scope='Loaded clock-refusal negative control only',admission=False,transfer_completed=False,
                  whole_testbed_qualified=False,reader_sha256=sha(Path(__file__)),
                  physical_reader_sha256=sha(Path(physical.__file__)),
                  evidence_sha256={k:sha(folder/k) for k in (*CHANNELS,'observer.jsonl','guard.jsonl','launch.json',
                      'manifest.json','origin.json','client.jsonl','ros2_requests.json','rejected_step.json',
                      'failure.json','exit.json','robot.urdf','robot_frame_calibration.json') if (folder/k).is_file()})
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    report=audit(args.folder)
    with args.output.open('x',encoding='utf-8') as f:
        json.dump(report,f,indent=2,allow_nan=False)
    print(json.dumps(report,allow_nan=False))
    sys.exit(0 if report['passed'] else 1)
