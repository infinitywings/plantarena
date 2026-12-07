"""Offline original-body fill/closure/Q502/unload/supported-export audit.

All primary streams keep their complete original horizons. Control messages,
reservations and order counts are compared with physics, never substituted for
it. This finite commissioning audit cannot qualify upstream/CIP or the goal.
"""
import argparse
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
import numpy as np
from setup.audit_arm_mount import pose,turn,urdf_records,forward,difference
from setup.audit_capping import load,local,world,seated,matrix
from setup.audit_native_filling import supplied_body_ids
from setup.audit_native_filling import world_bounds
from setup.audit_native_packaging import audit as packaging_audit
from setup.audit_cycle_q502 import audit as proof_audit, expected_verdict
from setup.run_result import RunRefused,refused,load_run_result,both,stream_end_ok,nested_verdict,finish  # M1e-a process change B
from setup.robot_motion_readback import RobotMotionReadback

# S0-2N reader revision v2: the forced release is applied at the scan of its start event, so the actuator-open force
# limit appears in the stream from the next frame through the frame of the controller's own OPEN command.
RELEASE_LAG = 1


def records(path):
    with gzip.open(path,'rt',encoding='utf-8') as stream:
        for line in stream:yield json.loads(line)


def outbound_geometry(plan):
    """Interpret saved engineering datums independently of online transport."""
    zones={};paths={}
    lengths=plan['internal_zone_lengths_m']+[plan['zone_length_m']]*(1+plan['external_storage_slots_per_route'])
    if len(plan['internal_zone_lengths_m'])!=plan['zone_count_before_export']:raise ValueError('Invalid external dock index')
    if abs(plan['entry_y0_m']+sum(plan['internal_zone_lengths_m'])-plan['supported_export_plane_y_m'])>1e-9:raise ValueError('Unsupported export boundary')
    for route,datum in plan['routes'].items():
        start=plan['entry_y0_m'];paths[route]=[]
        for i,length in enumerate(lengths):
            if not math.isfinite(length) or length<=0:raise ValueError('Invalid supported zone length')
            name=f'{route}_{i:02d}';paths[route].append(name)
            zones[name]={'route':route,'x':datum['world_x_m'],'y0':start,'y1':start+length,
                         'width':plan['transport_width_m'],'z':plan['deck_z_m']};start+=length
    return zones,paths


def inside(body,zone):
    lo,hi=body['aabb_min_world_m'],body['aabb_max_world_m']
    return (lo[0]>=zone['x']-zone['width']/2 and hi[0]<=zone['x']+zone['width']/2
            and lo[1]>zone['y0'] and hi[1]<zone['y1'] and abs(lo[2]-zone['z'])<.005)


def support(body,name):
    return sum(body[group].get(name,[0,0,0])[2] for group in ('handling_contact_forces_N','friction_forces_N'))


def entry_measurement(items,robot_bounds,robot,zone,plan):
    present=[]
    for uid,body in items.items():
        lo,hi=body['aabb_min_world_m'],body['aabb_max_world_m']
        if (lo[0]>=zone['x']-zone['width']/2 and hi[0]<=zone['x']+zone['width']/2 and abs(lo[2]-zone['z'])<.005
                and hi[1]>zone['y0'] and lo[1]<zone['y1']):present.append(uid)
    uid=present[0] if len(present)==1 else None
    c=[zone['x'],(zone['y0']+zone['y1'])/2,zone['z']+.20];size=[.36,.36,.40]
    clear=bool(robot_bounds) and not any(all(b['max_m'][k]>c[k]-size[k]/2 and b['min_m'][k]<c[k]+size[k]/2 for k in range(3)) for b in robot_bounds.values())
    return {'tag':uid,'load_kg':support(items[uid],'OUTBOUND:'+zone['name'])/plan['gravity_m_s2'] if uid else 0.,
            'robot_clear':clear,'gripper_released':bool(robot['jaws_open'] and abs(robot['grip_load_kg'])<.1),
            'stopped':bool(uid and math.sqrt(sum(v*v for v in items[uid]['velocity'][:3]))<=plan['minimum_stationary_speed_m_s'])}


def handoff_condition(tx,kind,body,robot,mass,manifest,grip,zones):
    """Reconstruct a witness from primary geometry and actual contact forces."""
    p=manifest['robot_transfer_plan'];uid=tx['item_id'];weight=mass*p['gravity_m_s2']
    foot=sum(body['handling_contact_forces_N'].get(k,[0,0,0])[2] for k in ('ROBOT_JAW_MINUS','ROBOT_JAW_PLUS'))
    grip_z=sum(support(body,k) for k in ('ROBOT_JAW_MINUS','ROBOT_JAW_PLUS'));q=support(body,'Q502')
    if tx['receiver']=='ROBOT':
        source=sum(v[2] for v in body['support_forces_N'].values()) if tx['sender'].startswith('PICK_') else q
        center=p['pickup_centers_m'][uid[0]] if tx['sender'].startswith('PICK_') else p['q502_body_center_m']
        lift=body['aabb_min_world_m'][2]-(center[2]-manifest['body_size_m'][2]/2)
        valid=foot>=p['physical_ledge_min_weight_fraction']*weight and abs(source)<p['physical_source_support_max_weight_fraction']*weight and lift>.005
        if kind=='arrival':
            relative=local(body['position_world_m'],robot['tool']['carrier']);b={'p':body['position_world_m'],'q':body['orientation_wxyz']};errors=[]
            for j,sign in enumerate((-1,1)):
                point=[0,-sign*(grip['jaw_stem_size_m'][1]+grip['ledge_size_m'][1])/2,grip['ledge_center_z_m']+grip['ledge_size_m'][2]/2]
                errors.append(abs(local(world(point,robot['tool']['jaws'][j]),b)[2]+manifest['body_size_m'][2]/2))
            valid &= lift>=p['minimum_observed_robot_lift_m'] and abs(relative[0])<.025 and abs(relative[1])<.008 and abs(relative[2]+.005)<.004 and max(errors)<.002
        return bool(valid)
    if tx['receiver']=='Q502':
        c=p['q502_body_center_m'];v=p['q502_acceptance_volume_m']
        located=all(body['aabb_min_world_m'][k]>=c[k]-v[k]/2 and body['aabb_max_world_m'][k]<=c[k]+v[k]/2 for k in range(3));load=q
    elif tx['receiver'] in zones:
        located=inside(body,zones[tx['receiver']]);load=support(body,'OUTBOUND:'+tx['receiver'])
    elif (manifest.get('drop_recovery') or {}).get('plan') and tx['receiver']==manifest['drop_recovery']['plan']['drop_tray']['zone'] and tx['sender']=='ROBOT':
        # S0-2N declared revision: a forced-release body received by the drop tray (docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md).
        t=manifest['drop_recovery']['plan']['drop_tray'];rc=manifest['drop_recovery']['plan']['tray_receipt'];lo,hi=body['aabb_min_world_m'],body['aabb_max_world_m']
        located=(all(lo[k]>=t['inner_min_xy_m'][k] and hi[k]<=t['inner_max_xy_m'][k] for k in range(2))
            and lo[2]>=t['floor_top_z_m']-.003 and hi[2]<=t['floor_top_z_m']+t['wall_height_m']+.1)
        load=sum(v[2] for g in ('handling_contact_forces_N','friction_forces_N') for k,v in body[g].items() if k.startswith(t['zone']+':'))
        return bool(located and load>=rc['support_weight_fraction']*weight and abs(grip_z)<p['q502_unloaded_grip_max_weight_fraction']*weight
            and robot['jaws_open'] and math.sqrt(sum(v*v for v in body['velocity'][:3]))<rc['stationary_speed_m_s'])
    else:return False
    valid=located and load>=p['q502_support_min_weight_fraction']*weight
    if tx['sender']=='ROBOT':
        valid &= abs(grip_z)<p['q502_unloaded_grip_max_weight_fraction']*weight and robot['jaws_open'] and math.sqrt(sum(v*v for v in body['velocity'][:3]))<p['stationary_speed_m_s']
    elif kind=='departure':
        # Conveyor departure crosses the sender boundary before full reception.
        return bool(body['aabb_max_world_m'][1]>zones[tx['sender']]['y1'])
    return bool(valid)


def lid_on_body(body,lid,p,s,limit):
    """S0-1N v3 reader revision (v9 flagged jobs; v4: every REJECT-route body under a v9 profile): the loose lid stays on its own body - upright, the body's top
    edge at the lid underside within the seat tolerance, its centre within the profile's recoverable lateral offset - but
    need not be inside the seated domain (by definition it is not)."""
    sx,sy,sz=p['body_size_m'];lx,ly,lz=p['lid_size_m'];underside=lz/2-p['lid_membrane_m']
    c=[local(world([a*sx/2,b*sy/2,sz/2],body),lid) for a in (-1,1) for b in (-1,1)]
    rb=matrix(body['q']);rl=matrix(lid['q']);up=sum(rb[i][2]*rl[i][2] for i in range(3));offset=local(lid['p'],body)
    return up>.9999 and all(abs(v[2]-underside)<s['seat_z_tolerance_m'] for v in c) and abs(offset[0])<=limit and abs(offset[1])<=limit


def flagged_loose_lids(manifest,result):
    """Bodies whose Q502 v9 job raised lid_outside_seated_domain; empty for profiles without the v9 key."""
    if manifest.get('q502_proof_plan',{}).get('maximum_recoverable_lid_offset_y_m') is None:return set()
    return {uid for uid,h in (result.get('inspection_history') or {}).items() if any(e.get('event')=='lid_outside_seated_domain' for e in h.get('events',[]))}


def audit(folder):
    folder=Path(folder);m=load(folder/'manifest.json');r,partial=load_run_result(folder);p=m['robot_transfer_plan'];op=m['outbound_plan'];dt=m['plan']['physics_dt_s']
    if (not m.get('continuous_same_body_cycle_requested') or r['unloaded_robot_path_preflight']
            or m['case'] not in ('nominal','weak_closure') or m['case']=='weak_closure' and not m['q502_proof_plan'].get('reject_recovery')):
        raise ValueError('Full fresh nominal or declared reject-recovery cycle required; unloaded/reference scopes cannot substitute')
    completed=r['handling']['completed_receiving_orders'];exports=r['supported_exports'];ids=list(m['initial_locations'])+supplied_body_ids(m);zones,paths=outbound_geometry(op)  # + D4 supplied bodies (W2)
    txs=load(folder/'physical_transfers.json')
    # A receiving claim may precede export, and a later job may stop halfway.
    # Audit every actually handled original body without inventing missing
    # handoffs or requiring a fake successful endpoint just to read failures.
    uids={tx['item_id'] for tx in txs.values() if tx['sender']=='ROBOT' or tx['receiver']=='ROBOT'}
    # S0-2N declared revision: a body whose order closed as dropped (forced release, reconciled into the drop tray) is
    # excluded from the export and four-handoff requirements and judged on its pick and tray handoffs instead. Without a
    # drop-recovery profile nothing changes.
    drop_plan=(m.get('drop_recovery') or {}).get('plan');dropped=set(r.get('dropped_orders') or []) if drop_plan else set()
    handled=set(uids);uids=uids-dropped
    # M1e-a process change B: in a partial run a handled body neither exported nor dropped by the fault is in flight; it is
    # excluded from the per-order expectations, and its existing robot handoffs follow the declared route (below).
    inflight=uids-set(exports) if partial is not None else set();uids=uids-inflight
    core=packaging_audit(folder,robot_loading=True,robot_cycle=True)
    proof=proof_audit(folder,uids)
    checks={'conservative_fill_closure_and_global_custody':nested_verdict(core),'independent_every_body_Q502_proof':nested_verdict(proof),
            'original_both_lane_order_set':(partial is not None or len(completed)==m['order_count']-len(dropped)) and len(uids)==len(completed) and handled<=set(ids) and {u[0] for u in handled}=={'A','B'} and dropped<=handled,
            'reported_orders_and_actual_exports_agree':uids==set(exports) and (partial is not None or r['component_expectation_met']) and r['actual_supported_export_observed'],
            'explicit_limited_scope':r['whole_testbed_qualified'] is False and r['actual_ROS2_control'] is (m['robot_transfer_plan'].get('robot_control')=='ros2_control') and m['post_start_payload_pose_velocity_assignments']==0 and m['prescribed_payload_force_boundaries']==[],
            'canonical_complete_primary_streams':True,'primary_body_census_and_geometry':True,'all_required_body_rows_present':True,
            'independent_robot_FK_and_mount':True,'actual_jaw_force_commands':True,'grip_load_instrument_reconstructed':True,
            'body_jaw_action_reaction':True,'continuous_original_body_motion':True,'same_original_lid_through_export':True,
            'every_handoff_matches_primary_bytes':True,'every_handoff_physically_qualified':True,
            'continuous_stable_robot_receipts':True,'supported_original_body_export':True,
            'finite_receiving_obligation_survives_TTL':True,'entry_conveyor_interlocked':True,
            'entry_load_tag_release_and_actual_clearance_reconstructed':True,'actual_entry_belt_stopped_under_interlock':True}
    # A development episode that skipped the source-matched Q502 preflight gates can be read but never passes.
    checks['admitted_not_development_run']=m.get('development_unadmitted') is not True
    if partial is not None:  # the endpoint conjuncts, reported apart by finish()
        checks['order_count_reached']=len(completed)==m['order_count']-len(dropped);checks['component_expectation_met']=r['component_expectation_met'] is True
    arm=load(folder/'source'/p['arm_profile']);grip=load(folder/'source'/p['gripper_plan']);spec=load(folder/'source'/arm['robot_spec'])
    c=load(folder/'robot_frame_calibration.json');urdf=urdf_records((folder/'robot.urdf').read_text());mount=np.eye(4)
    mount[:3,:3]=turn([0,1,0],grip['robot_mount_candidate']['grasp_rotation_about_flange_Y_rad']);mount[:3,3]=grip['robot_mount_candidate']['flange_local_translation_m']
    root=pose(c['base'])@np.linalg.inv(forward(urdf,arm['base_link'],{}));q=dict(zip(spec['joints'],c['joints']))
    correction=np.linalg.inv(forward(urdf,arm['flange_link'],q))@np.linalg.inv(root)@pose(c['flange'])
    checks['frame_calibration_reconstructed']=np.max(np.abs(root-np.array(c['world_root'])))<1e-8 and np.max(np.abs(correction-np.array(c['correction'])))<1e-8
    selected={tid:tx for tid,tx in txs.items() if tx['sender'] in ('ROBOT','Q502') or tx['receiver']=='ROBOT' or tx['sender'] in zones or tx['receiver'] in zones}
    ticks={};expected={};carry_start={};export_ticks={};body_lids={};lid_until={}
    # Route by the declared fault profile, not by the controller: REJECT for weak_closure lane-A bodies, GOOD otherwise.
    route_of={uid:'REJECT' if expected_verdict(m,uid)=='REJECT' else 'GOOD' for uid in handled}
    loose=flagged_loose_lids(m,r)
    # S0-1N v4 reader revision: under a Q502 v9 profile every REJECT-route body (its weak retainer must be broken, checked
    # below) keeps the lid-on-own-body rule over its carry window, not only the v9-flagged jobs: a free lid within the
    # recoverable offset is on its body but need not be inside the seated domain (acceptance_v3, A002: 1.50 mm, unflagged).
    recoverable=m.get('q502_proof_plan',{}).get('maximum_recoverable_lid_offset_y_m')
    on_body_rule={uid for uid in handled if recoverable is not None and route_of[uid]=='REJECT'}|{uid for uid in loose if route_of.get(uid)=='REJECT'}
    if drop_plan:
        releases=[e for e in (load(folder/'forced_release_events.json') if (folder/'forced_release_events.json').exists() else []) if e['event']=='forced_release_start']
        recs=[e for e in load(folder/'handling_reservation_events.json')['q502'] if e['event']=='held_transfer_reconciled']
        checks['dropped_orders_reconciled_into_tray']=all(any(e['item_id']==uid and e['outcome']=='diverted' and e['witnessed_zone']==drop_plan['drop_tray']['zone'] for e in recs)
            and r['physical_items'][uid]['owner']==drop_plan['drop_tray']['zone'] and any(e['item_id']==uid for e in releases) for uid in dropped)
    for uid in dropped:
        # Pick and tray receipt only; the lid-on-body rule holds until the forced release (the drop itself is read by
        # setup/audit_filled_grip.py).
        body_lids[uid]=r['capper_claims'][uid[0]][uid]['lid_id']
        expected.update({'physical_robot_pick_'+uid:('PICK_'+uid[0],'ROBOT'),'physical_robot_drop_'+uid:('ROBOT',drop_plan['drop_tray']['zone'])})
        carry_start[uid]=txs['physical_robot_pick_'+uid]['departed_tick'];export_ticks[uid]=None
        lid_until[uid]=min((e['tick'] for e in releases if e['item_id']==uid),default=None)
        checks['dropped_orders_reconciled_into_tray'] &= lid_until[uid] is not None
    for uid in uids:
        body_lids[uid]=r['capper_claims'][uid[0]][uid]['lid_id']
        expected.update({'physical_robot_pick_'+uid:('PICK_'+uid[0],'ROBOT'),'physical_robot_place_'+uid:('ROBOT','Q502'),
                         'physical_robot_q_pick_'+uid:('Q502','ROBOT'),'physical_robot_outbound_place_'+uid:('ROBOT',route_of[uid]+'_00')})
        carry_start[uid]=txs['physical_robot_pick_'+uid]['departed_tick'];export_ticks[uid]=exports.get(uid,{}).get('tick')
        record=r['physical_retainers'][uid[0]][body_lids[uid]]
        if route_of[uid]=='GOOD':
            lid_until[uid]=None
            checks['same_original_lid_through_export'] &= record['body_id']==uid and not record['broken']
        else:
            # A rejected body keeps its original lid seated only until the supported Q502 receipt; the proof audit then
            # reconstructs the separation and the lid's custody into the scrap tray.
            lid_until[uid]=txs['physical_robot_place_'+uid]['received_tick']
            checks['same_original_lid_through_export'] &= record['body_id']==uid and record['broken'] is True
    open_handoffs=set();route_order_ok=True
    for uid in sorted(inflight):  # partial only: the handoffs that exist before the fault, in the declared order
        body_lids[uid]=r['capper_claims'][uid[0]][uid]['lid_id']
        route=[('physical_robot_pick_'+uid,('PICK_'+uid[0],'ROBOT')),('physical_robot_place_'+uid,('ROBOT','Q502')),
               ('physical_robot_q_pick_'+uid,('Q502','ROBOT')),('physical_robot_outbound_place_'+uid,('ROBOT',route_of[uid]+'_00'))]
        present=[tid for tid,_ in route if tid in txs];route_order_ok &= present==[tid for tid,_ in route][:len(present)]
        expected.update({tid:rt for tid,rt in route if tid in txs})
        if present and txs[present[-1]]['received_tick'] is None:open_handoffs.add(present[-1])
        carry_start[uid]=txs['physical_robot_pick_'+uid]['departed_tick'];export_ticks[uid]=None
        lid_until[uid]=None if route_of[uid]=='GOOD' else (txs.get('physical_robot_place_'+uid) or {}).get('received_tick')
    checks['all_four_robot_handoffs_per_original']=route_order_ok and all(tid in selected and (selected[tid]['sender'],selected[tid]['receiver'])==route and (selected[tid]['received_tick'] is not None or tid in open_handoffs) for tid,route in expected.items())
    checks['no_unrequested_robot_handoff']={tid for tid,tx in selected.items() if tx['sender']=='ROBOT' or tx['receiver']=='ROBOT'}<=set(expected)
    checks['all_supported_outbound_stages_before_export']=True
    for uid in uids:
        if uid not in exports:
            checks['all_supported_outbound_stages_before_export']=False;continue
        path=paths[exports[uid]['route']]
        for sender,receiver in zip(path[:op['zone_count_before_export']],path[1:op['zone_count_before_export']+1]):
            hops=[tx for tx in selected.values() if tx['item_id']==uid and tx['sender']==sender and tx['receiver']==receiver]
            checks['all_supported_outbound_stages_before_export'] &= len(hops)==1 and hops[0]['received_tick'] is not None and hops[0]['received_tick']<=export_ticks[uid]
    for tid,tx in selected.items():
        for kind,key in (('departure','departed_tick'),('arrival','received_tick')):
            if tx[key] is not None:ticks.setdefault(tx[key],[]).append((tid,kind,tx))
    checked={};seen_export=set();previous={};stable={};expired_rows=0;frame=0;previous_mode='OPEN';max_motion=max_reaction=max_load=max_bounds=0.;max_fk=[0.,0.];max_mount=[0.,0.];cap=records(folder/'capper_physics_witnesses.jsonl.gz')
    scan_frames=round(p['control_period_s']/dt)
    motion_readback=RobotMotionReadback(folder)
    # S0-2N reader revision v2 (declared in docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md before any re-read): the declared
    # self-locking hold and the declared forced-release window; the dropped body is not judged for frame-to-frame motion
    # continuity after its release (setup/audit_filled_grip.py reads the fall and the rest in the tray).
    hold_lock=(m.get('grip_hold_lock') or {}).get('plan');release_windows=[];dropped_from={}
    if drop_plan:
        fr=load(folder/'forced_release_events.json');ends=[e['frame'] for e in fr if e['event']=='forced_release_end_controller_commands_open']
        for e in fr:
            if e['event']=='forced_release_start' and e['item_id'] in dropped:
                release_windows.append((e['frame']+RELEASE_LAG,min([x for x in ends if x>=e['frame']],default=e['frame'])+RELEASE_LAG));dropped_from[e['item_id']]=e['frame']
    exit_ticks={uid:v['tick'] for uid,v in (r.get('boundary_removals') or {}).items()} if op.get('boundary_collection') is not None else {}
    for a,b,qrow in itertools.zip_longest(records(folder/'handling_physics_witnesses.jsonl.gz'),records(folder/'outbound_physics_witnesses.jsonl.gz'),records(folder/'q502_physics_witnesses.jsonl.gz')):
        if a is None or b is None or qrow is None:raise ValueError('Primary robot/outbound/fixture streams have different horizons')
        frame+=1;tick=round(frame*dt*600);raw=a['robot'];rows={**a['bodies'],**b['items']};caps={}
        motion_readback.step(frame,raw)
        checks['canonical_complete_primary_streams'] &= a['frame']==b['frame']==qrow['frame']==frame and abs(a['sim_s']-frame*dt)<1e-7 and abs(b['sim_s']-frame*dt)<1e-7 and b['tick']==qrow['tick']==tick
        checks['primary_body_census_and_geometry'] &= a['body_ids']==b['body_ids']==ids
        for name in set(a['bodies'])&set(b['items']):checks['primary_body_census_and_geometry'] &= a['bodies'][name]==b['items'][name]
        for _ in m['plan']['lanes']:
            row=next(cap);checks['canonical_complete_primary_streams'] &= row['frame']==frame and abs(row['sim_s']-frame*dt)<1e-7 and row['lane'] not in caps;caps[row['lane']]=row
        if frame>=c['frame']:
            predicted=root@forward(urdf,arm['flange_link'],dict(zip(spec['joints'],raw['joints'])))@correction@mount
            max_fk=[max(x,y) for x,y in zip(max_fk,difference(predicted,pose(raw['tool']['carrier'])))];max_mount=[max(x,y) for x,y in zip(max_mount,difference(pose(raw['tool']['carrier']),pose(raw['flange'])@mount))]
        force=grip['jaw_open_force_limit_N'] if previous_mode=='OPEN' else p['q502_soft_closing_force_N'] if previous_mode=='SOFT' else grip['jaw_force_limit_N']
        # S0-2N reader revision v2: a HOLD under the declared self-locking hold carries the lock force limit while the tool
        # reports itself locked; inside the declared forced-release window the actuator is open whatever the controller says.
        if hold_lock and previous_mode=='HOLD' and raw['tool'].get('hold_locked') is True:force=hold_lock['lock_force_limit_N']
        if any(s<=frame<e for s,e in release_windows):force=grip['jaw_open_force_limit_N']
        checks['actual_jaw_force_commands'] &= all(abs(v-force)<1e-6 for v in raw['tool']['jaw_force_limits_N'])
        if a['command'] and not a['command']['fault']:previous_mode=a['command']['grip_mode']
        normal=np.array(raw['jaw_normal_forces_N'],dtype=np.float32);friction=np.array(raw['jaw_friction_forces_N'],dtype=np.float32)
        sensed=float(np.float32(-np.sum((normal+friction)[:,:,2],dtype=np.float32))/np.float32(p['gravity_m_s2']));max_load=max(max_load,abs(sensed-raw['grip_load_kg']))
        for uid,owner in b['physical_items'].items():
            if owner['owner'] in ('ROBOT','Q502') or owner['owner'] in zones or owner['owner'].startswith(('transit:physical_robot_','transit:physical_outbound_')):
                checks['all_required_body_rows_present'] &= uid in rows
        for uid,body in rows.items():
            if uid in exit_ticks and tick>exit_ticks[uid]:continue  # S0-1N: left the model at the boundary
            checks['primary_body_census_and_geometry'] &= uid in ids and body['body_path']=='/World/Bodies/'+uid
            lo,hi=world_bounds(body,m['body_size_m']);max_bounds=max(max_bounds,*[abs(x-y) for x,y in zip(lo+hi,body['aabb_min_world_m']+body['aabb_max_world_m'])])
            if uid in previous and previous[uid][0]==frame-1 and not (uid in dropped_from and frame>=dropped_from[uid]):
                delta=[x-y for x,y in zip(body['position_world_m'],previous[uid][1]['position_world_m'])]
                max_motion=max(max_motion,math.dist(delta,[v*dt for v in body['velocity'][:3]]))
            previous[uid]=(frame,body)
            for j,name in enumerate(('ROBOT_JAW_MINUS','ROBOT_JAW_PLUS')):
                contact=body['handling_contact_forces_N'].get(name,[0,0,0]);other=raw['jaw_normal_forces_N'][j][ids.index(uid)]
                max_reaction=max(max_reaction,*[abs(x+y) for x,y in zip(contact,other)])
            if uid in handled and tick>=carry_start[uid] and (lid_until[uid] is None or tick<=lid_until[uid]):
                lid=caps[uid[0]]['lid_states'][body_lids[uid]]
                pose_now={'p':body['position_world_m'],'q':body['orientation_wxyz']}
                checks['same_original_lid_through_export'] &= (lid_on_body(pose_now,lid,m['package'],m['capper_plan'],m['q502_proof_plan']['maximum_recoverable_lid_offset_y_m'])
                    if uid in on_body_rule else seated(pose_now,lid,m['package'],m['capper_plan']))
            for tid,tx in selected.items():
                if tx['item_id']!=uid or tx['sender']!='ROBOT' and tx['receiver']!='ROBOT':continue
                condition=handoff_condition(tx,'arrival',body,raw,a['body_masses_kg'][uid],m,grip,zones)
                stable[tid]=(tick if stable.get(tid) is None else stable[tid]) if condition else None
        for tid,kind,tx in ticks.get(tick,[]):
            uid=tx['item_id'];body=rows.get(uid);key=tid+':'+kind
            if body is None:checked[key]=False;checks['every_handoff_matches_primary_bytes']=False;continue
            witness=tx[kind+'_witness'];checks['every_handoff_matches_primary_bytes'] &= all(witness[k]==body[k] for k in ('body_path','position_world_m','orientation_wxyz','aabb_min_world_m','aabb_max_world_m','support_forces_N','handling_contact_forces_N','friction_forces_N'))
            checked[key]=handoff_condition(tx,kind,body,raw,a['body_masses_kg'][uid],m,grip,zones)
            if kind=='arrival' and (tx['sender']=='ROBOT' or tx['receiver']=='ROBOT'):
                checks['continuous_stable_robot_receipts'] &= stable.get(tid) is not None and tick-stable[tid]>=round(p['physical_receipt_stability_s']*600)
        for uid in uids:
            if tick!=export_ticks[uid]:continue
            seen_export.add(uid);body=rows.get(uid);record=exports[uid];dest=paths[record['route']][op['zone_count_before_export']]
            checks['supported_original_body_export'] &= bool(body and record['route']==route_of[uid] and record['receiver']==dest and record['actor_retired'] is False and record['body_path']==body['body_path'] and inside(body,zones[dest]) and body['aabb_min_world_m'][1]>op['supported_export_plane_y_m'] and abs(record['body_trailing_edge_y_m']-body['aabb_min_world_m'][1])<1e-8 and support(body,'OUTBOUND:'+dest)>=p['q502_support_min_weight_fraction']*a['body_masses_kg'][uid]*p['gravity_m_s2'])
        books=[a['control'].get(k,{}) for k in ('grip_reservations','q502_reservations')]+[(a['control'].get('unloading') or {}).get('grip_reservations',{}),b['control']['robot_receiving']]
        for book in books:
            for res in book.get('records',[]):
                if res['departed_tick'] is not None and tick>res['ready_until_tick'] and res['claimed_received_tick'] is None:
                    expired_rows+=1;checks['finite_receiving_obligation_survives_TTL'] &= res['state'] in ('IN_TRANSIT','FAULT_HELD') or res['item_id'] in dropped and res['state']=='RECONCILED_DIVERTED'
        for route in paths:
            entry=paths[route][0];image=b['entry_images'].get(route)
            if image:
                reserved=any(v['receiver']==entry and v['state'] in ('RESERVED','IN_TRANSIT','FAULT_HELD') for v in b['control']['robot_receiving']['records'])
                if not image['robot_clear'] or reserved:checks['entry_conveyor_interlocked'] &= b['commands'].get(entry,0.)==0.
                if frame%scan_frames==0:
                    measured=entry_measurement(rows,qrow['raw']['robot_bounds'],raw,{**zones[entry],'name':entry},op)
                    checks['entry_load_tag_release_and_actual_clearance_reconstructed'] &= all(image[k]==measured[k] for k in ('tag','robot_clear','gripper_released','stopped')) and abs(image['load_kg']-measured['load_kg'])<1e-9
                    if not measured['robot_clear'] or reserved:checks['actual_entry_belt_stopped_under_interlock'] &= abs(b['images'][entry]['belt_speed_m_s'])<1e-7
    if partial is None:
        if next(cap,None) is not None:checks['canonical_complete_primary_streams']=False
    else:  # partial: capper rows past the common end only at the fault frame, at most one per lane
        rest=list(cap);checks['canonical_complete_primary_streams'] &= all(row['frame']==frame+1 for row in rest) and len({row['lane'] for row in rest})==len(rest)
    checks['canonical_complete_primary_streams'] &= stream_end_ok(frame,r,dt,partial)
    motion_report=motion_readback.summary();checks['selected_motion_instrument_and_dwell_reconstructed']=motion_report['passed']
    checks['primary_body_census_and_geometry'] &= max_bounds<2e-6
    checks['independent_robot_FK_and_mount'] &= max_fk[0]<arm['fk_position_tolerance_m'] and max_fk[1]<arm['fk_rotation_tolerance_rad'] and max_mount[0]<arm['mount_position_tolerance_m'] and max_mount[1]<arm['mount_rotation_tolerance_rad']
    checks['continuous_original_body_motion']=both(checks['continuous_original_body_motion'],lambda:max_motion<.002 and r['maximum_mass_mirror_pose_change_m']<1e-6)
    checks['body_jaw_action_reaction'] &= max_reaction<.001;checks['grip_load_instrument_reconstructed'] &= max_load<1e-9
    checks['every_handoff_physically_qualified'] &= bool(checked) and len(checked)==sum(1+(tx['received_tick'] is not None) for tx in selected.values()) and all(checked.values())
    checks['supported_original_body_export'] &= seen_export==uids
    checks['finite_receiving_obligation_survives_TTL'] &= expired_rows>0
    messages=load(folder/'outbound_message_events.json');sequence=0;cache={};bindings={uid:[] for uid in uids};message_ok=True
    # Declared revision S0-1N (docs/scenarios/S0_1_BOUNDARY_SINK_20261201_EN.md): with a boundary-collection profile, a
    # reserve_original_body refused for dock_full may precede a body's accepted reserve/commit pair (back-pressure hold).
    sink=(m.get('outbound_plan') or {}).get('boundary_collection') is not None;dock_refusals={uid:[] for uid in uids}
    for event in messages:
        request,reply=event['request'],event['reply'];seq=request['sequence'];payload=request['payload'];uid=payload['item_id']
        refused=sink and request['operation']=='reserve_original_body' and reply.get('accepted') is False and reply.get('reason')=='dock_full'
        message_ok &= event['layer']=='reported_control_bus_not_physical_custody' and (reply.get('accepted') is True or refused) and reply.get('sequence')==seq and reply.get('epoch')==request['epoch']
        message_ok &= 0<=event['tick']-payload['tick']<round(op['ready_validity_s']*600) and uid in uids and payload['route']==route_of[uid]
        if seq in cache:
            message_ok &= cache[seq]==(request,reply);continue
        message_ok &= seq==sequence+1;sequence=seq;cache[seq]=(request,reply)
        if refused:
            if uid in dock_refusals:dock_refusals[uid].append((event['tick'],payload['transfer_id']))
            continue
        if uid in bindings:bindings[uid].append((request['operation'],event['tick'],payload['transfer_id']))
    for uid,events in bindings.items():
        message_ok &= len(events)==2 and [e[0] for e in events]==['reserve_original_body','commit_robot_delivery']
        if len(events)==2:message_ok &= all(t<events[0][1] and tid==events[0][2] for t,tid in dock_refusals[uid])
        if len(events)==2:
            pickup=selected.get('physical_robot_q_pick_'+uid)
            message_ok &= bool(pickup and events[0][2]==events[1][2] and events[1][1]<=pickup['departed_tick'])
    checks['sequenced_receiver_binding_precedes_physical_Q_departure']=message_ok
    timing={}
    for uid in sorted(uids):
        stamps={key:selected[prefix+uid][field]/600 if prefix+uid in selected and selected[prefix+uid][field] is not None else None for key,prefix,field in (
            ('PICK_departure_s','physical_robot_pick_','departed_tick'),('first_robot_receipt_s','physical_robot_pick_','received_tick'),
            ('Q502_supported_receipt_s','physical_robot_place_','received_tick'),('Q502_departure_s','physical_robot_q_pick_','departed_tick'),
            ('second_robot_receipt_s','physical_robot_q_pick_','received_tick'),('outbound_entry_receipt_s','physical_robot_outbound_place_','received_tick'))}
        job=proof['jobs'].get(uid,{})
        stamps.update(proof_hold_start_s=job['start_tick']/600 if job.get('start_tick') is not None else None,proof_verdict_s=job['end_tick']/600 if job.get('end_tick') is not None else None,actual_supported_export_s=export_ticks[uid]/600 if export_ticks[uid] is not None else None)
        for name,end,start in (('Q502_occupied_s','Q502_departure_s','Q502_supported_receipt_s'),('actual_PICK_to_export_s','actual_supported_export_s','PICK_departure_s')):
            stamps[name]=stamps[end]-stamps[start] if stamps[end] is not None and stamps[start] is not None else None
        timing[uid]=stamps
    checks={k:None if partial is not None and v is None else bool(v) for k,v in checks.items()}
    return finish({'passed':all(checks.values()),'scope':'Finite original-body dual-line fill/closure/Q502/unload/supported-export commissioning only; upstream/shared utilities/CIP/actual PLC/ROS2/sustained campaigns/recovery not qualified.',
            'checks':checks,'packaging':core,'proof':proof,'handoff_checks':checked,'original_ids':sorted(uids),'lid_on_body_rule_ids':sorted(on_body_rule),'physics_frames':frame,
            'maximum_body_motion_residual_m':max_motion,'maximum_bounds_reconstruction_error_m':max_bounds,'maximum_FK_error_m_rad':max_fk,'maximum_mount_error_m_rad':max_mount,
            'jaw_load_error_kg':max_load,**({'dock_full_refusals':{u:len(v) for u,v in dock_refusals.items() if v}} if sink else {}),'body_jaw_reaction_error_N':max_reaction,'inflight_after_TTL_rows':expired_rows,
            'event_derived_stage_times':timing,'steady_state_capacity_qualified':False,
            'motion_instrument_readback':motion_report,
            'reported_receiving_order_ids':completed,'physically_exported_ids':sorted(exports),
            'missing_physical_exports':sorted(uids-set(exports)),
            'missing_required_robot_handoffs':sorted(set(expected)-set(selected)),
            'source_sha256':m['source_sha256'],'whole_testbed_qualified':False,
            **({'in_flight_at_fault':sorted(inflight)} if partial is not None else {}),
            'auditor_sha256':{name:hashlib.sha256((Path(__file__).parent/name).read_bytes()).hexdigest() for name in ('audit_robot_cycle.py','audit_cycle_q502.py','audit_native_packaging.py','audit_native_filling.py')}},
        partial,endpoint=('order_count_reached','component_expectation_met'))


def main():
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);parser.add_argument('--output',type=Path,required=True);a=parser.parse_args()
    try:result=audit(a.folder)
    except RunRefused as exc:result=refused(exc)  # M1e-a process change B: neither result file, no criteria
    except Exception as exc:result={'passed':False,'error':repr(exc),'whole_testbed_qualified':False}
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('packaging','proof','source_sha256')},indent=2));raise SystemExit(0 if result['passed'] else 1)


if __name__=='__main__':main()
