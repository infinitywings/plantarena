"""S0-2N reader: filled ledge-grip load path, lid contact, and forced-release drop recovery.

Declared in docs/scenarios/S0_2_FILLED_GRIP_20261203_EN.md (verdict items 1, 2 and 4) with parameters in
configs/design/drop_recovery_v1.json. It reads only stored primary streams of a native_robot_cycle run made with
--drop-recovery; it imports no Isaac code and substitutes no controller claim for physics.

Load path (item 1). A free-carry frame of a body is a handling-stream frame in which physical custody holds the body
with the robot, the jaws are closed, both the actuator and the controller hold, and the body touches nothing but the two
jaws. Frames are grouped into the 0.05 s control blocks (frame // block_frames); only complete blocks of six free-carry
frames are judged. In each block the ledge points must carry at least the declared share of the body's total upward
contact impulse, and their mean upward force must reach the declared fraction of the body weight. A point is on a ledge
when it lies within the declared tolerance of the ledge box in the jaw frame and of the body floor plane (the
classification of setup/audit_body_grip.py). Amendment 3: the points of frame f are classified against the jaw and
body poses recorded with frame f-1, the start-of-step poses the PhysX narrow phase used; a frame without its
predecessor is not a free-carry frame. Within each carry (a contiguous run of robot custody) the body may move at
most the declared distance in the tool-carrier frame. The point data of each jaw-body pair must sum to the recorded jaw
force within 1 mN. Coverage guard: every lifted body needs at least one judged block, so the checks cannot pass empty.
"""
import argparse
import gzip
import json
import math
from pathlib import Path
from setup.audit_capping import load,sha,local,world
from setup.run_result import FieldUnavailable,RunRefused,refused,load_run_result,judge,finish  # M1e-a process change B

JAWS=('ROBOT_JAW_MINUS','ROBOT_JAW_PLUS')
TOOL=('ROBOT_JAW_MINUS','ROBOT_JAW_PLUS','ROBOT_CARRIER')
GROUPS=('support_forces_N','handling_contact_forces_N','friction_forces_N')
EPS_N=1e-6


def rows(path):
    with gzip.open(path,'rt',encoding='utf-8') as stream:
        for line in stream:yield json.loads(line)


def norm(v):return math.sqrt(sum(x*x for x in v))


def contacts(body):
    """Every nonzero filtered contact on a body row: name -> vector (support, normal and friction summed)."""
    out={}
    for group in GROUPS:
        for name,v in body.get(group,{}).items():
            if norm(v)>EPS_N:out[name]=[a+b for a,b in zip(out.get(name,[0.,0.,0.]),v)]
    return out


def ledge_point(point,jaw_index,jaw_pose,body_pose,grip,size,tol):
    """(on_ledge, distance outside the ledge box): within tol of jaw jaw_index's ledge box and of the body floor plane."""
    sign=-1 if jaw_index==0 else 1;center=[0,-sign*(grip['jaw_stem_size_m'][1]/2+grip['ledge_size_m'][1]/2),grip['ledge_center_z_m']]
    jp=local(point,jaw_pose);bp=local(point,body_pose)
    error=max(max(abs(jp[k]-center[k])-grip['ledge_size_m'][k]/2,0.) for k in range(3))
    return error<tol and abs(bp[2]+size[2]/2)<tol,error


def tray_rest(body,weight,tray,receipt):
    lo,hi=body['aabb_min_world_m'],body['aabb_max_world_m'];top=tray['floor_top_z_m']
    inside=(all(lo[k]>=tray['inner_min_xy_m'][k] and hi[k]<=tray['inner_max_xy_m'][k] for k in range(2))
        and lo[2]>=top-.003 and hi[2]<=top+tray['wall_height_m']+.1)
    support=sum(v[2] for g in ('handling_contact_forces_N','friction_forces_N') for k,v in body[g].items() if k.startswith(tray['zone']+':'))
    speed=norm(body['velocity'][:3])
    return inside,support,speed,bool(inside and support>=receipt['support_weight_fraction']*weight and speed<receipt['stationary_speed_m_s'])


def lid_inside(lid,size,tray):
    top=tray['floor_top_z_m'];corners=[world([a*size[0]/2,b*size[1]/2,c*size[2]/2],lid) for a in (-1,1) for b in (-1,1) for c in (-1,1)]
    return all(tray['inner_min_xy_m'][k]<=p[k]<=tray['inner_max_xy_m'][k] for p in corners for k in range(2)) and all(top-.003<=p[2]<=top+tray['wall_height_m']+.1 for p in corners)


def audit(folder):
    folder=Path(folder);m=load(folder/'manifest.json')
    # M1e-a revision 11: an incomplete run (no result.json) is judged, never passed; the load path is still computed.
    # M1e-a process change B: that judging now reads result_partial.json; with neither result file the reader refuses.
    try:r,partial=load_run_result(folder)
    except RunRefused as exc:return refused(exc,folder=str(folder),checks={})
    complete=partial is None
    # Goal 2 M1e-a reader revision (docs/scenarios/S1_M1EA_SMOKE_20261204_EN.md): a run made with --grip-load-instruments
    # and no drop recovery is judged on verdict items 1 (load path) and 2 (lids) only; a drop-recovery run is unchanged.
    instruments_only='drop_recovery' not in m
    if instruments_only and 'grip_load_instruments' not in m:raise ValueError('The run recorded neither drop recovery nor grip-load instruments')
    drop=None if instruments_only else m['drop_recovery']['plan']
    lp=(m['grip_load_instruments']['plan'] if instruments_only else drop)['load_path']
    if drop:tray=drop['drop_tray'];receipt=drop['tray_receipt'];fr=drop['forced_release']
    transfer=m['robot_transfer_plan'];grip=json.loads((folder/'source'/transfer['gripper_plan']).read_text());package=m['package'];g=transfer['gravity_m_s2']
    dt=None
    block=lp['block_frames'];tol=lp['ledge_contact_point_tolerance_m'];size=package['body_size_m']
    checks={'source_snapshots':all(sha(folder/'source'/n)==h for n,h in m['source_sha256'].items()),
        'run_complete':complete,'no_native_failure':not(folder/'failure.json').exists(),
        **({'instrument_profile_snapshot':m['grip_load_instruments']['path'] in m['source_sha256']} if instruments_only
           else {'drop_profile_snapshot':m['drop_recovery']['path'] in m['source_sha256']}),'contiguous_frames':True,
        # Amendment 2: the acceptance run declares the self-locking hold.
        'hold_lock_profile_snapshot':'grip_hold_lock' in m and m['grip_hold_lock']['path'] in m['source_sha256'] and bool(r.get('grip_hold_lock'))}
    events=load(folder/'forced_release_events.json') if (folder/'forced_release_events.json').exists() else []
    starts=[e for e in events if e['event']=='forced_release_start']
    release=starts[0] if len(starts)==1 else None
    if instruments_only:checks['no_forced_release']=not events
    uid_drop=None if instruments_only else fr['item_id']
    # --- streaming pass -------------------------------------------------------------------------------------------
    point_error=0.;missing_points=0;points_frames=0;maximum_lid=0.;maximum_lid_all=0.;dropped_lid_contact=0.;lid_floor=set();robot_tray=0.
    blocks={};carry={};carries=[];frame_share=[];side_friction=[]
    last=None;grip_after=[];drop_rows=[];previous_frame=None;previous_row=None;ledge_pairing_offset=0.
    for v in rows(folder/'handling_physics_witnesses.jsonl.gz'):
        f=v['frame'];rb=v['robot'];ids=v['body_ids'];masses=v['body_masses_kg']
        if dt is None and f>0:dt=v['sim_s']/f
        if previous_frame is not None and f!=previous_frame+1:checks['contiguous_frames']=False
        # Amendment 3: PhysX reports the contact points of a step from the narrow phase, which runs on the poses at the
        # start of that step, i.e. the poses recorded with the previous frame. Points are classified against those poses.
        before=previous_row if previous_row is not None and previous_frame==f-1 else None
        previous_frame=f;last=v;previous_row=v
        # contact points against the jaw force matrix (action on the jaws)
        pts=rb.get('jaw_contact_points')
        seen=set()
        if pts is not None:
            points_frames+=1
            for pair in pts:
                j=ids.index(pair['item_id']);i=pair['jaw'];seen.add((i,j))
                s=[sum(c['force_N']*c['normal'][k] for c in pair['points']) for k in range(3)]
                point_error=max(point_error,*[abs(s[k]-rb['jaw_normal_forces_N'][i][j][k]) for k in range(3)])
        for i,row in enumerate(rb['jaw_normal_forces_N']):
            for j,vec in enumerate(row):
                if norm(vec)>1e-3 and (i,j) not in seen:missing_points+=1
        # lids
        for lid,names in v.get('lid_contacts_N',{}).items():
            for name,c in names.items():
                total=[a+b for a,b in zip(c['normal_N'],c['friction_N'])]
                if name.startswith('ROBOT_'):
                    # Amendment 2: the bound covers every lid in controlled handling; the dropped body's own lid is
                    # reported, not bounded, from the forced release on (the drop has its own checks below).
                    maximum_lid_all=max(maximum_lid_all,norm(total))
                    if release and lid==release.get('lid_id') and f>=release['frame']:dropped_lid_contact=max(dropped_lid_contact,norm(total))
                    else:maximum_lid=max(maximum_lid,norm(total))
                if name=='FLOOR':lid_floor.add(lid)
        robot_tray=max(robot_tray,v.get('robot_tray_contact_max_N',0.))
        # free-carry frames
        for uid,body in v['bodies'].items():
            owner=v['physical_owners'][uid]['owner']
            key=uid
            if owner!='ROBOT':
                if key in carry:carries.append(carry.pop(key))
                continue
            cmd=v.get('command') or {}
            touching=contacts(body)
            free=(rb['jaws_closed'] and rb.get('mode')=='HOLD' and cmd.get('grip_mode')=='HOLD' and set(touching)<=set(JAWS) and pts is not None
                and before is not None and uid in before['bodies'])
            if not free:continue
            start=before['bodies'][uid];bpose={'p':start['position_world_m'],'q':start['orientation_wxyz']};weight=masses[uid]*g
            total_up=sum(touching.get(n,[0,0,0])[2] for n in JAWS)
            ledge_up=0.;j=ids.index(uid)
            for pair in pts:
                if pair['item_id']!=uid:continue
                i=pair['jaw'];jaw=before['robot']['tool']['jaws'][i]
                for c in pair['points']:
                    on,ledge_error=ledge_point(c['point_world_m'],i,jaw,bpose,grip,size,tol)
                    if on:ledge_up+=-c['force_N']*c['normal'][2];ledge_pairing_offset=max(ledge_pairing_offset,ledge_error)
            friction_up=sum(body['friction_forces_N'].get(n,[0,0,0])[2] for n in JAWS)
            frame_share.append(ledge_up/total_up if total_up>1e-9 else float('nan'));side_friction.append(friction_up/weight)
            b=blocks.setdefault((uid,f//block),{'uid':uid,'frames':0,'ledge':0.,'total':0.,'weight':weight})
            b['frames']+=1;b['ledge']+=ledge_up;b['total']+=total_up
            rel=local(body['position_world_m'],rb['tool']['carrier'])
            c=carry.setdefault(key,{'uid':uid,'start_frame':f,'first':rel,'maximum_motion_m':0.,'frames':0})
            c['frames']+=1;c['maximum_motion_m']=max(c['maximum_motion_m'],math.dist(rel,c['first']));c['end_frame']=f
        if release and f>=release['frame']:
            if f<=release['frame']+round(1/dt):grip_after.append((f,rb['grip_load_kg']))
            if 'drop_item' in v:drop_rows.append((f,v['drop_item']))
    carries+=list(carry.values())
    judged=[b for b in blocks.values() if b['frames']==block]
    bad=[{'uid':b['uid'],'share':b['ledge']/b['total'] if b['total']>0 else None,'mean_ledge_weight_fraction':b['ledge']/block/b['weight']}
        for b in judged if not(b['total']>0 and b['ledge']/b['total']>=lp['ledge_vertical_impulse_share_min'] and b['ledge']/block>=lp['ledge_block_mean_weight_fraction_min']*b['weight'])]
    lifted=sorted({b['uid'] for b in blocks.values()}|{c['uid'] for c in carries})
    coverage={uid:sum(1 for b in judged if b['uid']==uid) for uid in lifted}
    checks['contact_points_recorded']=points_frames>0 and missing_points==0
    checks['contact_points_sum_to_jaw_forces']=point_error<1e-3
    checks['ledge_block_impulse_share_and_mean']=bool(judged) and not bad
    checks['judged_blocks_for_every_lifted_body']=bool(lifted) and all(coverage.values())
    checks['body_in_tool_motion_bound']=all(c['maximum_motion_m']<=lp['body_in_tool_motion_max_m'] for c in carries)
    checks['tool_lid_contact_bound']=judge(lambda:maximum_lid<lp['tool_lid_contact_max_N'] and abs(maximum_lid_all-r.get('maximum_tool_lid_contact_N',maximum_lid_all))<1e-5)
    try:hold_lock_events=sum(1 for e in r.get('grip_hold_lock_events',[]) if e['event']=='lock')
    except FieldUnavailable:hold_lock_events=None
    if instruments_only:
        # M1e-a: lid contacts must have been recorded as declared (the producer's maximum is present to cross-check).
        checks['lid_contact_instrument_recorded']=judge(lambda:(r.get('maximum_tool_lid_contact_N') is not None or 'maximum_tool_lid_contact_N' in r) and bool(r.get('grip_load_instruments')))
        return finish({'folder':str(folder),'passed':all(checks.values()),'complete':complete,
            'checks':checks,'scope':'grip_load_instruments: S0-2N verdict items 1 and 2 only',
            'judged_blocks':len(judged),'failing_blocks':bad[:20],'failing_block_count':len(bad),'judged_blocks_per_body':coverage,
            'maximum_ledge_point_offset_from_start_of_step_poses_m':ledge_pairing_offset,
            'per_frame_ledge_share_min_max':[min((x for x in frame_share if x==x),default=None),max((x for x in frame_share if x==x),default=None)],
            'per_frame_side_friction_weight_fraction_min_max':[min(side_friction,default=None),max(side_friction,default=None)],
            'carries':[{k:c[k] for k in ('uid','start_frame','end_frame','frames','maximum_motion_m')} for c in carries],
            'maximum_contact_point_sum_error_N':point_error,'missing_point_pairs':missing_points,'contact_point_frames':points_frames,
            'maximum_tool_lid_contact_N':maximum_lid,'maximum_tool_lid_contact_all_frames_N':maximum_lid_all,'lids_touching_floor':sorted(lid_floor),
            'hold_lock_events':hold_lock_events,'robot_or_production_performed':True,'whole_testbed_qualified':False},
            partial,endpoint=('run_complete','no_native_failure'))
    # --- drop and recovery -----------------------------------------------------------------------------------------
    mass=last['body_masses_kg'][uid_drop];weight=mass*g
    checks['exactly_one_forced_release_as_declared']=bool(release and release['item_id']==uid_drop and release['controller_state']==fr['controller_state']
        and release['controller_grip_mode']=='HOLD' and release['predicted_grasp_world'][1][3]>=fr['trigger_predicted_grasp_y_m'])
    checks['grip_load_below_tenth_within_1_s']=any(load_kg<.1*mass for _,load_kg in grip_after)
    allowed=lambda name:name in TOOL or name.startswith(tray['zone']+':')
    foreign=sorted({n for _,d in drop_rows for n in contacts(d['body']) if not allowed(n)})
    checks['dropped_body_touches_only_tool_and_tray']=bool(drop_rows) and not foreign and uid_drop not in r.get('falls',[])
    rest_from=None;peak_speed=0.;peak_tray=0.
    for f,d in drop_rows:
        inside,support,speed,resting=tray_rest(d['body'],weight,tray,receipt)
        peak_speed=max(peak_speed,-d['body']['velocity'][2]);peak_tray=max(peak_tray,support)
        if resting:rest_from=f if rest_from is None else rest_from
        else:rest_from=None
    frames_per_s=round(1/dt)
    # Strict: the declared 1 s of rest is complete within 10 s of the release, and rest holds on every frame to the end.
    checks['rests_in_tray_within_10_s_and_stays']=bool(release and rest_from is not None
        and rest_from+receipt['stability_s']*frames_per_s<=release['frame']+10*frames_per_s and drop_rows[-1][0]-rest_from>=receipt['stability_s']*frames_per_s)
    final=drop_rows[-1][1] if drop_rows else None
    lid_id=final and final.get('lid_id')
    checks['lid_in_tray_never_on_floor']=bool(final and final.get('lid') and lid_inside(final['lid'],package['lid_size_m'],tray)
        and lid_id not in lid_floor and lid_id not in r.get('lid_floor_contacts',[]))
    loading=load(folder/'loading_controller_events.json')
    detected=[e for e in loading if e.get('event')=='grip_loss_detected' and e.get('item_id')==uid_drop]
    checks['detected_within_1_s']=bool(release and len(detected)==1 and release['tick']<detected[0]['tick']<=release['tick']+600)
    reservations=load(folder/'handling_reservation_events.json')['q502']
    rec=[e for e in reservations if e['event']=='held_transfer_reconciled' and e.get('item_id')==uid_drop]
    closed=[e for e in loading if e.get('event')=='dropped_body_reconciled' and e.get('item_id')==uid_drop]
    checks['q502_transfer_reconciled_diverted_to_tray']=(len(rec)==1 and rec[0]['outcome']=='diverted' and rec[0]['witnessed_zone']==tray['zone']
        and len(closed)==1 and closed[0]['destination']==tray['zone'])
    transfers=load(folder/'physical_transfers.json');tx=transfers.get('physical_robot_drop_'+uid_drop)
    checks['custody_robot_to_tray']=bool(tx and tx['sender']=='ROBOT' and tx['receiver']==tray['zone'] and tx['received_tick'] is not None
        and r.get('drop_tray_custody',{}).get(uid_drop)==tray['zone'])
    checks['robot_never_touches_tray']=robot_tray<EPS_N and abs(robot_tray-r.get('maximum_robot_tray_contact_N',robot_tray))<1e-9
    checks['order_closed_as_dropped']=r.get('dropped_orders')==[uid_drop] and r.get('tray_descents')==[uid_drop] and not r.get('falls')
    owners=r.get('physical_items',{})
    # Amendment 3: a body moving between two upstream zones when the run stops is accounted for by its open transfer
    # record (smoke_v2 stopped with A005/B005 on FILL->CAP); robot custody or a transfer touching ROBOT is not.
    def accounted(v):
        o=str(v['owner'])
        if o=='ROBOT':return False
        if not o.startswith('transit:'):return True
        t=transfers.get(o.split(':',1)[1]);return bool(t and 'ROBOT' not in (t['sender'],t['receiver']) and t['received_tick'] is None)
    checks['every_original_body_accounted']=bool(owners) and all(accounted(v) for v in owners.values()) and owners.get(uid_drop,{}).get('owner')==tray['zone']
    picks=[t['departed_tick'] for k,t in transfers.items() if k.startswith('physical_robot_pick_') and release and t['departed_tick']>release['tick']]
    return finish({'folder':str(folder),'passed':all(checks.values()),'checks':checks,
        'judged_blocks':len(judged),'failing_blocks':bad[:20],'failing_block_count':len(bad),'judged_blocks_per_body':coverage,
        'maximum_ledge_point_offset_from_start_of_step_poses_m':ledge_pairing_offset,
        'per_frame_ledge_share_min_max':[min((x for x in frame_share if x==x),default=None),max((x for x in frame_share if x==x),default=None)],
        'per_frame_side_friction_weight_fraction_min_max':[min(side_friction,default=None),max(side_friction,default=None)],
        'carries':[{k:c[k] for k in ('uid','start_frame','end_frame','frames','maximum_motion_m')} for c in carries],
        'maximum_contact_point_sum_error_N':point_error,'missing_point_pairs':missing_points,'maximum_tool_lid_contact_N':maximum_lid,'maximum_tool_lid_contact_all_frames_N':maximum_lid_all,'dropped_lid_tool_contact_after_release_N':dropped_lid_contact,
        'lids_touching_floor':sorted(lid_floor),'maximum_robot_tray_contact_N':robot_tray,'forced_release':release,'foreign_contacts_of_dropped_body':foreign,
        'tray_rest_from_frame':rest_from,'peak_drop_speed_m_s':peak_speed,'peak_tray_support_N':peak_tray,
        'dropped_body_final':final and final['body']['position_world_m'],'lid_id':lid_id,'lid_final':final and final.get('lid'),
        'detection':detected,'reconciliation':rec,'recovery_to_next_pick_s':(min(picks)-release['tick'])/600 if picks and release else None,
        'hold_lock_events':hold_lock_events,'robot_or_production_performed':True,'whole_testbed_qualified':False},
        partial,endpoint=('run_complete','no_native_failure'))


def audit_preflight(folder):
    """Unloaded path preflight with the drop tray present: the robot and tool never touch the tray in any frame.

    Report only: the lowest jaw centre above the tray rim while a jaw is over the tray footprint (5 cm margin)."""
    folder=Path(folder);m=load(folder/'manifest.json');r=load(folder/'result.json');tray=m['drop_recovery']['plan']['drop_tray']
    rim=tray['floor_top_z_m']+tray['wall_height_m'];frames=0;contact=0.;lowest=None;previous=None;contiguous=True
    for v in rows(folder/'handling_physics_witnesses.jsonl.gz'):
        frames+=1;contiguous &= previous is None or v['frame']==previous+1;previous=v['frame']
        contact=max(contact,v.get('robot_tray_contact_max_N',float('inf')))
        for jaw in v['robot']['tool']['jaws']:
            x,y,z=jaw['p']
            if all(tray['inner_min_xy_m'][k]-.05<=(x,y)[k]<=tray['inner_max_xy_m'][k]+.05 for k in range(2)):
                lowest=z-rim if lowest is None else min(lowest,z-rim)
    checks={'source_snapshots':all(sha(folder/'source'/n)==h for n,h in m['source_sha256'].items()),'no_native_failure':not(folder/'failure.json').exists(),
        'unloaded_path_preflight':r.get('unloaded_robot_path_preflight') is True,'drop_profile_snapshot':m['drop_recovery']['path'] in m['source_sha256'],
        'contiguous_frames':contiguous and frames>0,'robot_never_touches_tray':contact<EPS_N and abs(contact-r.get('maximum_robot_tray_contact_N',contact))<1e-9}
    return {'folder':str(folder),'passed':all(checks.values()),'checks':checks,'frames':frames,'maximum_robot_tray_contact_N':contact,
        'lowest_jaw_centre_above_rim_over_tray_m':lowest,'whole_testbed_qualified':False}


def main():
    a=argparse.ArgumentParser(description=__doc__.split('\n')[0]);a.add_argument('folder',type=Path);a.add_argument('--output',type=Path)
    a.add_argument('--preflight',action='store_true',help='unloaded path preflight with the tray: no robot/tray contact')
    args=a.parse_args();result=(audit_preflight if args.preflight else audit)(args.folder);text=json.dumps(result,indent=2,allow_nan=False,default=str)
    if args.output:args.output.write_text(text+'\n')
    print(json.dumps({'passed':result['passed'],'checks':result['checks']},indent=2))
    raise SystemExit(0 if result['passed'] else 1)


if __name__=='__main__':main()
