"""Offline S1 A016/LA015 loaded-window audit. No producer or simulator imports.

This reader reconstructs load paths, custody and support from measured poses,
forces, contact points and joint targets. It does not certify full-plant
production, the upstream fill, the Q502 proof operation or controller clocks.
The separate clock reader must also pass before a run is eligible.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from setup.audit_arm_mount import difference, forward, pose, turn, urdf_records
from setup.audit_capping import local, seated, world
from setup.audit_filled_grip import ledge_point

UID, LID = 'A016', 'LA015'
BODY_PATH = '/World/Bodies/' + UID
PICK, TRANSIT = 'PICK_A', 'physical_robot_pick_' + UID
JAWS = ('ROBOT_JAW_MINUS', 'ROBOT_JAW_PLUS')
DT = 1 / 120
BODY_MASS = .1120608 + 1.002512593052419  # S1 run02 A016 shell and metered contents
GRAVITY = 9.81
LIMIT = 1e-6
ZERO = (0., 0., 0.)
HANDLING = 'handling_physics_witnesses.jsonl.gz'
STREAMS = (HANDLING, 'lid.jsonl.gz', 'samples.jsonl.gz')
PHASES = ('HOME', 'IDLE', 'PICK_HOVER', 'PICK_LOW', 'CLOSE', 'PICK_CONTACT',
          'PICK_CLEAR', 'Q_HOVER', 'Q_LOW', 'SOFT_Q', 'OPEN_Q', 'Q_RETRACT',
          'Q_SAFE', 'WAIT_PROOF')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def number(value):
    require(type(value) in (float, int) and math.isfinite(value), 'invalid numeric reading')
    return value


def vector(values, n=3):
    require(len(values) == n, 'vector dimension')
    return tuple(number(x) for x in values)


def delta(x, y):
    return max(abs(a - b) for a, b in zip(x, y, strict=True))


def sha(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def records(path):
    with gzip.open(path, 'rb') as f:
        for line in f:
            require(line.endswith(b'\n'), 'unterminated row')
            yield json.loads(line)


def metadata(folder):
    for name in ('failure.json', 'result_partial.json', 'rejected_step.json'):
        require(not (folder/name).exists(), 'invalid or partial acquisition: '+name)
    m, result = load(folder/'manifest.json'), load(folder/'result.json')
    require(m['case'] in ('normal', 'no_close'), 'undeclared case')
    require((m['body_id'], m['lid_id'], m['body_path']) == (UID, LID, BODY_PATH), 'fixture identity')
    require(m['physics_dt_s'] == DT and m['actual_ROS2_control'] is True and
            m['whole_testbed_qualified'] is result['whole_testbed_qualified'] is False, 'scope or clock')
    require(m['payload_constraints_to_tool'] == m['post_start_payload_pose_velocity_assignments'] == 0
            and not m.get('prescribed_payload_force_boundaries'), 'imposed payload motion')
    require(result['grip_hold_lock'] is True and result['grip_load_instruments'] is True, 'instrument declaration')
    require(type(result['frames']) is int and 0 < result['frames'] <= 90*120 and
            abs(number(result['final_sim_s']) - result['frames']*DT) < 1e-7, 'invalid result horizon')
    launcher = load(folder/'launch.json')
    require(launcher['loaded'] is True and launcher['no_close'] is (m['case']=='no_close')
            and launcher['timing_test'] is False and m['case']==result['case'],
            'case differs from launch or intentional clock interruption')
    require(load(folder/'exit.json')['exit_code'] == 0, 'unsuccessful launch')
    require(result['clock_frames']==result['frames'],'uncertified controller prefix')
    payload=m['prepared']
    require(payload['body_id']==UID and payload['lid_id']==LID and payload['source_frame']==592104
            and abs(payload['body_kg']-BODY_MASS)<1e-9
            and abs(payload['contents_kg']-1.002512593052419)<1e-9
            and abs(payload['density']-994.5613828884693)<1e-8
            and abs(payload['lid_kg']-.01395846)<1e-9,'prepared A016 source')
    require(abs(number(payload['prior_gross']['reported_gross_kg'])-1.1284534112149534)<1e-9,
            'wrong historical mass observation')
    source = (folder/'source').resolve()
    for name, digest in m['source_sha256'].items():
        f = (source/name).resolve()
        require(f.is_relative_to(source) and f.is_file() and sha(f)==digest, 'invalid source snapshot: '+name)
    plan = m['robot_transfer_plan']
    design = ROOT/'configs/design'
    pinned = load(design/'robot_transfer_v2.json')
    for key in ('arm_profile','gripper_plan','pickup_centers_m','q502_body_center_m','q502_acceptance_volume_m',
                'gravity_m_s2','control_period_s','jaw_closed_stroke_m','jaw_open_stroke_m',
                'minimum_observed_robot_lift_m','physical_ledge_min_weight_fraction',
                'physical_source_support_max_weight_fraction','physical_receipt_stability_s',
                'q502_support_min_weight_fraction','q502_unloaded_grip_max_weight_fraction',
                'stationary_speed_m_s','close_hold_s'):
        require(plan[key]==pinned[key], 'changed transfer setting '+key)
    require(plan['target_body_id']==UID and plan['robot_control']=='ros2_control', 'wrong transfer binding')
    require(m['package']==load(design/'reference_package_v3.json') and
            m['capper_plan']==load(design/'capping_commissioning_v3.json'), 'changed physical profile')
    for field, filename in [('grip_hold_lock','grip_hold_lock_v2.json'),
                            ('grip_load_instruments','grip_load_instruments_v1.json')]:
        spec=m[field]
        require(spec['path'] in m['source_sha256'] and spec['path']=='configs/design/'+filename and
                spec['plan']==load(source/spec['path'])==load(design/filename), 'invalid '+field)
    grip=load(design/'body_gripper_v4.json')
    require(plan['gripper_plan'] in m['source_sha256'] and load(source/plan['gripper_plan'])==grip,
            'gripper snapshot')
    return m, result, grip


def rigid(row):
    point=vector(row['p'])
    quat=vector(row['q'],4)
    require(abs(math.hypot(*quat)-1)<1e-5, 'non-unit orientation')
    return dict(p=point,q=quat)


def body_geometry(body,size):
    require(body['body_path']==BODY_PATH, 'body replacement')
    b=rigid(dict(p=body['position_world_m'],q=body['orientation_wxyz']))
    corners=[world([a*size[0]/2,c*size[1]/2,d*size[2]/2],b)
             for a in (-1,1) for c in (-1,1) for d in (-1,1)]
    lo=list(map(min,zip(*corners)))
    hi=list(map(max,zip(*corners)))
    require(delta(vector(body['aabb_min_world_m']),lo)<1e-6 and
            delta(vector(body['aabb_max_world_m']),hi)<1e-6,'body extent mismatch')
    return b,lo,hi


def check_lid(m, lid, body, signals):
    require(lid['body_id']==UID and lid['lid_id']==LID, 'lid identity')
    part=rigid(lid)
    vector(lid['v'])
    vector(lid['w'])
    require(lid['joint_present'] is True and lid['seated'] is True and
            seated(body,part,m['package'],m['capper_plan']),'lid joint or seat lost')
    require(set(signals)<={LID}, 'unexpected lid')
    peak=0.
    for name,pair in signals.get(LID,{}).items():
        require(name in (*JAWS,'ROBOT_CARRIER'), 'floor or foreign lid contact')
        force=[a+b for a,b in zip(vector(pair['normal_N']),vector(pair['friction_N']))]
        peak=max(peak,math.hypot(*force))
    require(abs(peak-number(lid['tool_contact_N']))<1e-5 and
            peak<m['grip_load_instruments']['plan']['load_path']['tool_lid_contact_max_N'], 'lid carries tool load')
    return peak


def check_sample(row, lid, sample, frame, origin, previous):
    r=row['robot']
    require(row['frame']==r['frame']==lid['frame']==sample['frame']==frame and
            type(sample['step']) is int and sample['step']==origin+frame and
            abs(number(row['sim_s'])-frame*DT)<1e-7 and
            abs(number(sample['sim_s'])-sample['step']*DT)<1e-7, 'inconsistent frame or clock')
    require(r['actual_ROS2_control'] is True, 'wrong arm controller')
    for key,raw in [('q','joints'),('after','joint_targets'),('reference','ros2_reference_targets')]:
        require(vector(sample[key],6)==vector(r[raw],6), 'inconsistent handling and sample '+key)
    before=vector(sample['before'],6)
    if previous is not None:
        require(before==vector(previous['after'],6),'pre-step command discontinuity')
    require(delta(vector(sample['post'],6),sample['reference'])<=LIMIT and
            delta(sample['after'],sample['reference'])<=LIMIT and
            delta(sample['post'],sample['after'])<=LIMIT,'stale or different target')


class Mount:
    """Independent URDF forward kinematics using only measured home calibration."""
    def __init__(self,folder,plan,grip):
        self.arm=load(ROOT/plan['arm_profile'])
        self.names=load(ROOT/self.arm['robot_spec'])['joints']
        self.cal=load(folder/'robot_frame_calibration.json')
        self.records=urdf_records((folder/'robot.urdf').read_text(encoding='utf-8'))
        self.mount=np.eye(4)
        params=grip['robot_mount_candidate']
        self.mount[:3,:3]=turn([0,1,0],params['grasp_rotation_about_flange_Y_rad'])
        self.mount[:3,3]=params['flange_local_translation_m']
        self.root=pose(self.cal['base'])@np.linalg.inv(forward(self.records,self.arm['base_link'],{}))
        self.correction=np.linalg.inv(self.fk(self.cal['joints']))@pose(self.cal['flange'])
        self.maximum=[0.,0.]
        self.count=0

    def fk(self,q):
        return self.root@forward(self.records,self.arm['flange_link'],dict(zip(self.names,q,strict=True)))

    def step(self,raw):
        frame=raw['frame']
        if frame<self.cal['frame']:
            return
        if self.count==0:
            require(self.cal['frame']==frame and all(self.cal[k]==raw[k] for k in ('base','flange','joints')),
                    'calibration pose differs from trace')
        self.count+=1
        carrier=pose(raw['tool']['carrier'])
        fk=difference(self.fk(raw['joints'])@self.correction@self.mount,carrier)
        mount=difference(pose(raw['flange'])@self.mount,carrier)
        for k,error in [('fk',fk),('mount',mount)]:
            require(error[0]<self.arm[k+'_position_tolerance_m'] and error[1]<self.arm[k+'_rotation_tolerance_rad'],
                    k+' error')
        self.maximum=list(map(max,self.maximum,fk))


def grip_forces(raw,body,previous,grip,size,tolerance):
    """Reconcile both sides of each jaw contact and classify the prior-pose points."""
    normals=raw['jaw_normal_forces_N']
    friction=raw['jaw_friction_forces_N']
    require(len(normals)==len(friction)==2 and all(len(x)==1 for x in normals+friction),
            'unexpected jaw contact matrix')
    sums=[[0.,0.,0.] for _ in JAWS]
    ledge=0.
    seen=set()
    for pair in raw['jaw_contact_points']:
        index=pair['jaw']
        require(type(index) is int and index in (0,1) and index not in seen and
                pair['item_id']==UID and pair['points'],'invalid contact pair')
        seen.add(index)
        for c in pair['points']:
            force=number(c['force_N'])
            normal=vector(c['normal'])
            require(force>=0 and abs(math.hypot(*normal)-1)<1e-4, 'invalid contact normal')
            point=vector(c['point_world_m'])
            for k in range(3):
                sums[index][k]+=force*normal[k]
            if previous is not None:
                last,tool=previous
                on,_=ledge_point(point,index,tool['jaws'][index],last,grip,size,tolerance)
                if on:
                    ledge-=force*normal[2]
    for j,name in enumerate(JAWS):
        normal=vector(normals[j][0])
        tangent=vector(friction[j][0])
        require(delta(sums[j],normal)<.001, 'point forces do not reconstruct jaw load')
        for group,r in (('handling_contact_forces_N',normal),('friction_forces_N',tangent)):
            reaction=vector(body[group].get(name,ZERO))
            require(max(abs(a+b) for a,b in zip(r,reaction))<.001,'jaw action and reaction differ')
    loads=np.asarray(normals,dtype=np.float32)+np.asarray(friction,dtype=np.float32)
    sensed=float(-loads[:,:,2].sum(dtype=np.float32)/np.float32(GRAVITY))
    require(abs(sensed-number(raw['grip_load_kg'])) < 1e-9,'gripper load channel mismatch')
    return ledge


def check_block(ledge,total,weight,profile):
    n=profile['block_frames']
    require(total>0 and ledge/total>=profile['ledge_vertical_impulse_share_min']
            and ledge/n>=weight*profile['ledge_block_mean_weight_fraction_min'],'insufficient ledge impulse')


def completion(negative,custody,phases,held,locks,blocks,closed_while_inhibited):
    expected=PHASES[:5] if negative else PHASES
    require(tuple(phases)==expected,'incomplete or reordered control sequence '+repr(tuple(phases)))
    require(phases['CLOSE']>=round(custody.plan['close_hold_s']/DT),'insufficient closing command duration')
    if negative:
        require(not held and not closed_while_inhibited and not locks and not custody.events and
                custody.highest<custody.grip['maximum_no_grip_lift_m'] and custody.last_supported,
                'no-close control failed')
    else:
        require(phases['WAIT_PROOF']>=1+round(custody.plan['physical_receipt_stability_s']/DT),
                'shortened final support dwell')
        require(held and locks==['lock','unlock'] and blocks>0 and custody.owner=='Q502' and
                len(custody.events)==3,'missing locked carry or supported placement')


def verify_ledger(ledger,custody,changes):
    """No ledger entry may confer custody before measured contact confirms it."""
    require(set(ledger['items'])=={UID},'wrong final census')
    custody.compare(ledger['items'][UID])
    events=[('external_body_admission',0,None)]
    routes={}
    if custody.events:
        depart,arrive,place=(e['tick'] for e in custody.events)
        routes={TRANSIT:(PICK,'ROBOT',depart,arrive),'physical_robot_place_'+UID:('ROBOT','Q502',place,place)}
    require(set(ledger['transfers'])==set(routes),'missing or extra custody transfers')
    for name,(src,dst,start,end) in routes.items():
        record=ledger['transfers'][name]
        require((record['item_id'],record['sender'],record['receiver'],record['departed_tick'],
                 record['received_tick'])==(UID,src,dst,start,end),'transfer identity or time')
        for action,key,zone,tick in [('physical_departure','departure',src,start),
                                      ('physical_receipt','arrival',dst,end)]:
            events.append((action,tick,name))
            witness=record[key+'_witness']
            body=changes[tick]
            require(witness['tick']==tick and witness['zone']==zone and witness['kind']==key and
                    witness['observer']=='native.robot_contact' and witness['body_path']==BODY_PATH and
                    all(witness[k]==body[k] for k in ('position_world_m','orientation_wxyz','aabb_min_world_m',
                        'aabb_max_world_m','support_forces_N','handling_contact_forces_N','friction_forces_N')),
                    'transfer witness differs from primary frames')
    require([(e['event'],e['tick'],e.get('transfer_id')) for e in ledger['events']]==events and
            all(e['item_id']==UID and e['body_path']==BODY_PATH for e in ledger['events']) and
            ledger['events'][0]['source']==PICK,'discontinuous custody events')


class Custody:
    """Reconstruct the independent PICK_A → ROBOT → Q502 ownership transitions."""
    def __init__(self,plan,grip,size):
        self.plan,self.grip,self.size=plan,grip,size
        self.owner=PICK
        self.since={}
        self.events=[]
        self.highest=0.
        self.initially_supported=False
        self.last_supported=False

    def stable(self,name,ok,frame):
        if not ok:
            self.since.pop(name,None)
            return False
        return frame-self.since.setdefault(name,frame)>=round(self.plan['physical_receipt_stability_s']/DT)

    def change(self,owner,frame):
        self.owner=owner
        self.events.append(dict(frame=frame,tick=frame*5,owner=owner))

    def update(self,frame,b,lo,hi,velocity,tool,opened,source,foot,vertical,qforce,weight):
        p=self.plan
        center=p['pickup_centers_m']['A']
        lift=lo[2]-(center[2]-self.size[2]/2)
        self.highest=max(lift,self.highest)
        rest=math.hypot(*velocity[:3])<p['stationary_speed_m_s']
        self.last_supported=(abs(lift)<.002 and abs(b['p'][0]-center[0])<p['pickup_x_tolerance_m']
                             and abs(b['p'][1]-center[1])<p['pickup_y_tolerance_m'] and
                             source>=weight*.8 and opened and rest)
        if self.owner==PICK and self.stable('source',self.last_supported,frame):
            self.initially_supported=True
        supported=(foot>=weight*p['physical_ledge_min_weight_fraction']
                   and abs(source)<weight*p['physical_source_support_max_weight_fraction'])
        if self.owner==PICK and lift>.005 and supported:
            require(self.initially_supported,'no initial stable pickup support')
            self.change('transit:'+TRANSIT,frame)
        rel=local(b['p'],tool['carrier'])
        if self.owner=='transit:'+TRANSIT:
            g=self.grip
            errors=[]
            for sign,jaw in zip((-1,1),tool['jaws'],strict=True):
                toe=[0,-sign*(g['jaw_stem_size_m'][1]+g['ledge_size_m'][1])/2,
                     g['ledge_center_z_m']+g['ledge_size_m'][2]/2]
                errors.append(abs(local(world(toe,jaw),b)[2]+self.size[2]/2))
            inside=abs(rel[0])<.025 and abs(rel[1])<.008 and abs(rel[2]+.005)<.004 and max(errors)<.002
            if self.stable('robot',supported and inside and lift>=p['minimum_observed_robot_lift_m'],frame):
                self.change('ROBOT',frame)
        center=p['q502_body_center_m']
        bounds=p['q502_acceptance_volume_m']
        inside=all(lo[i]>=center[i]-bounds[i]/2 and hi[i]<=center[i]+bounds[i]/2 for i in range(3))
        q_rest=(inside and qforce>=weight*p['q502_support_min_weight_fraction'] and
                abs(vertical)<weight*p['q502_unloaded_grip_max_weight_fraction'] and opened and rest)
        if self.owner=='ROBOT' and self.stable('receive',q_rest,frame):
            self.change('Q502',frame)
        if self.owner=='Q502':
            require(q_rest,'support lost after Q502 receipt')
        return rel

    def compare(self,record):
        require(record['owner']==self.owner and record['body_path']==BODY_PATH and
                record['in_transit']==(TRANSIT if self.owner=='transit:'+TRANSIT else None),
                'recorded custody disagrees with physical measurements')


def run(folder):
    m,result,grip=metadata(folder)
    plan=m['robot_transfer_plan']
    lp=m['grip_load_instruments']['plan']['load_path']
    size=m['package']['body_size_m']
    negative=m['case']=='no_close'
    custody=Custody(plan,grip,size)
    release=load(folder/'weigh_release.json')
    require(release['reported']==m['prepared']['prior_gross'] and
            0<release['first_stable']<=release['frame']-60<result['frames']-60,'unverified scale release')
    changes={}
    mount=Mount(folder,plan,grip)
    previous_sample=previous_body=None
    peak_motion=peak_lid=peak_slip=0.
    active_block=None
    blocks=free_count=0
    initial_carry=None
    closed_while_inhibited=False
    held=False
    previous_mode='OPEN'
    sequence=[]
    phases=Counter()
    n=0
    for n,(row,lid,sample) in enumerate(zip(*(records(folder/name) for name in STREAMS),strict=True),1):
        if n==1:
            origin=sample['step']-1
            require(origin>=0, 'negative frame origin')
            if 'origin_step' in result:
                require(result['origin_step']==origin,'different origin')
        check_sample(row,lid,sample,n,origin,previous_sample)
        previous_sample=sample
        require(row['body_ids']==[UID] and set(row['bodies'])==set(row['physical_owners'])==
                set(row['body_masses_kg'])=={UID},'changing body census')
        mass=number(row['body_masses_kg'][UID])
        require(abs(mass-BODY_MASS)<1e-6,'incorrect loaded mass')
        weight=mass*GRAVITY
        body=row['bodies'][UID]
        b,lo,hi=body_geometry(body,size)
        vel=vector(body['velocity'],6)
        if previous_body:
            err=math.dist([a-c for a,c in zip(b['p'],previous_body[0]['p'])],[x*DT for x in vel[:3]])
            peak_motion=max(peak_motion,err)
            require(err<.002,'body motion discontinuity')
        peak_lid=max(peak_lid,check_lid(m,lid,b,row['lid_contacts_N']))
        rb=row['robot']
        tool=rb['tool']
        mount.step(rb)
        carrier=rigid(tool['carrier'])
        strokes=[abs(abs(local(rigid(j)['p'],carrier)[1])-grip['jaw_open_center_m']) for j in tool['jaws']]
        require(len(strokes)==2 and delta(strokes,vector(rb['jaw_strokes_m'],2))<1e-6,'jaw geometry')
        opened=max(strokes)<plan['jaw_open_stroke_m']
        closed=min(strokes)>=plan['jaw_closed_stroke_m']
        require(rb['jaws_open'] is opened and rb['jaws_closed'] is closed,'jaw state disagrees with stroke')
        mode=rb['mode']
        lock=tool['hold_locked']
        require(type(lock) is bool and (not lock or mode=='HOLD'),'invalid lock state')
        held|=lock
        expected_mode='OPEN' if negative else previous_mode
        require(mode==expected_mode,'gripper actuation does not match declared case')
        force=(grip['jaw_open_force_limit_N'] if mode=='OPEN' else
               plan['q502_soft_closing_force_N'] if mode=='SOFT' else
               m['grip_hold_lock']['plan']['lock_force_limit_N'] if lock else grip['jaw_force_limit_N'])
        require(delta(vector(tool['jaw_force_limits_N'],2),[force,force])<1e-6,'jaw force limit')
        command=row['command']
        state=row['control']['state']
        if not sequence or state!=sequence[-1]:
            require(state not in phases,'re-entered a completed phase')
            sequence.append(state)
        phases[state]+=1
        if command is not None:
            require(not command['fault'] and command['state']==state and command['item_id'] in (None,UID),
                    'invalid command or fault')
            previous_mode=command['grip_mode']
        if state=='CLOSE':
            require(math.dist(carrier['p'],plan['pickup_centers_m']['A'])<plan['cartesian_position_tolerance_m'],
                    'closing command outside pickup')
            require(previous_mode=='HOLD','no closing command')
            closed_while_inhibited|=not opened
        ledge=grip_forces(rb,body,previous_body,grip,size,lp['ledge_contact_point_tolerance_m'])
        normal=body['handling_contact_forces_N']
        friction=body['friction_forces_N']
        support=body['support_forces_N']
        for group,names in ((normal,(*JAWS,'Q502')),(friction,(*JAWS,'Q502',PICK)),
                            (support,(PICK,)),(body['mechanism_contact_forces_N'],())):
            for name,value in group.items():
                norm=math.hypot(*vector(value))
                require(name in names or norm<=1e-6,'foreign payload contact')
        source=sum(vector(x)[2] for x in support.values())
        foot=sum(vector(normal.get(k,ZERO))[2] for k in JAWS)
        vertical=foot+sum(vector(friction.get(k,ZERO))[2] for k in JAWS)
        qforce=sum(vector(group.get('Q502',ZERO))[2] for group in (normal,friction))
        previous_owner=custody.owner
        rel=custody.update(n,b,lo,hi,vel,tool,opened,source,foot,vertical,qforce,weight)
        if previous_owner!=custody.owner:
            changes[n*5]=body
        custody.compare(row['physical_owners'][UID])
        if release['first_stable']<=n<=release['frame']:
            require(custody.last_supported,'initial scale release without support')
        if state=='PICK_HOVER':
            require(custody.initially_supported and n>=release['frame'],'motion before stable source support')
        if state=='WAIT_PROOF':
            require(custody.owner=='Q502','inspection wait without physical receipt')
        if negative:
            require(custody.owner==PICK and not lock and abs(vertical)<.1*weight and not closed,
                    'negative control picked or loaded a package')
            if state=='CLOSE':
                require(custody.last_supported,'no-close lost source support')
        free=(custody.owner=='ROBOT' and closed and mode==previous_mode=='HOLD'
              and abs(source)<=1e-6 and abs(qforce)<=1e-6)
        if free:
            free_count+=1
            if initial_carry is None:
                initial_carry=rel
            peak_slip=max(peak_slip,math.dist(rel,initial_carry))
            require(peak_slip<=lp['body_in_tool_motion_max_m'],'excessive slip during free carry')
            group=n//lp['block_frames']
            if active_block is None or active_block[0]!=group:
                active_block=[group,0,0.,0.]
            active_block[1]+=1
            active_block[2]+=ledge
            active_block[3]+=vertical
            if active_block[1]==lp['block_frames']:
                check_block(active_block[2],active_block[3],weight,lp)
                blocks+=1
        previous_body=(b,tool)
    require(n==result['frames'] and mount.count>0,'missing horizon or calibration')
    require(abs(peak_lid-number(result['maximum_tool_lid_contact_N']))<1e-5,'lid maximum mismatch')
    require(custody.initially_supported,'missing initial stable support')
    locks=[e['event'] for e in result['grip_hold_lock_events']]
    completion(negative,custody,phases,held,locks,blocks,closed_while_inhibited)
    require(result['owner']==custody.owner and result['final_state']==sequence[-1], 'wrong terminal claim')
    verify_ledger(load(folder/'ledger.json'),custody,changes)
    return dict(passed=True,case=m['case'],transfer_completed=not negative,frames=n,peak_lift_m=custody.highest,
                custody_events=custody.events,final_owner=custody.owner,phase_frames=dict(phases),
                free_carry_frames=free_count,judged_blocks=blocks,peak_slip_m=peak_slip,
                maximum_motion_residual_m=peak_motion,maximum_tool_lid_contact_N=peak_lid,
                maximum_fk_error_m_rad=mount.maximum,origin_step=origin)


def audit(folder):
    folder=Path(folder)
    try:
        result=run(folder)
    except Exception as exc:
        result=dict(passed=False,transfer_completed=False,error=type(exc).__name__+': '+str(exc))
    result.update(scope='Local A016 physical transfer or declared no-close control only',
                  whole_testbed_qualified=False,clock_review_required=True,
                  reader_sha256=sha(Path(__file__)),evidence_sha256={name:sha(folder/name)
                  for name in (*STREAMS,'manifest.json','result.json','robot.urdf','robot_frame_calibration.json',
                               'ledger.json','weigh_release.json','launch.json','exit.json')
                  if (folder/name).is_file()})
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    output=audit(args.folder)
    with args.output.open('x',encoding='utf-8') as stream:
        json.dump(output,stream,indent=2,allow_nan=False)
    print(json.dumps(output,allow_nan=False))
    sys.exit(0 if output['passed'] else 1)
