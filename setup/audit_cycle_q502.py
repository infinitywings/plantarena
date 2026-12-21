"""Independent per-original-body Q502 proof reconstruction for repeated jobs.

Reads primary physics bytes and each retained controller history. It neither
imports the proof controller nor rewrites a cycle into a single-body episode.
A job whose declared fault profile expects REJECT (weak_closure, lane A) is
judged instead by actual separation under a bounded pull and by the physical
custody of the separated lid into the finite scrap tray.
"""
import collections
import gzip
import itertools
import json
import math
import struct
import numpy as np
from pathlib import Path
from setup.audit_capping import load, local, world
from setup.run_result import load_run_result,both,stream_end_ok,finish  # M1e-a process change B

SCRAP_SEQUENCE = ['PROOF', 'SCRAP_LIFT', 'SCRAP_TRAVEL', 'SCRAP_LOWER', 'SCRAP_RELEASE', 'SCRAP_RAISE', 'UNCLAMP', 'READY_UNLOAD']


def expected_verdict(manifest, uid):
    if 'weak_body' in manifest:
        if manifest['case']!='weak_closure' or manifest['weak_body']!='A000' or not manifest.get('development_unadmitted'):
            raise ValueError('Undeclared mixed-route variant')
        return 'REJECT' if uid==manifest['weak_body'] else 'PASS'
    return 'REJECT' if manifest['case'] == 'weak_closure' and uid.startswith('A') else 'PASS'


def in_tray_volume(lid, plan, package, center_x, home_y):
    sx, sy = plan['scrap_outer_size_m']; p = lid['p']
    return (abs(p[0]-center_x) < (sx-package['lid_size_m'][0])/2-.005 and abs(p[1]-home_y) < (sy-package['lid_size_m'][1])/2-.005
            and plan['scrap_floor_z_m']-.003 < p[2] < plan['scrap_floor_z_m']+.04)


def tray_lids(raw, plan, package, center_x, home_y):
    """Lids the scrap tray carries, recomputed from the raw contact rows (gate C reader revision, after gc_v2): the lids
    inside the tray volume, counted lowest first up to the tray's total vertical support load / (0.8 lid weight). A lid
    resting on another scrapped lid loads the tray through it; for a single lid this is the earlier per-lid rule."""
    total, inside = 0., []
    for i, uid in enumerate(raw['lid_states']):
        lid = raw['lid_states'][uid]
        total += sum(raw['lid_normal_forces_N'][i][j][2]+raw['lid_friction_forces_N'][i][j][2] for j in range(2, len(raw['lid_normal_forces_N'][i])))
        if in_tray_volume(lid, plan, package, center_x, home_y):
            inside.append((lid['p'][2], uid))
    supported = int(total//(.8*package['lid_tare_kg']*plan['gravity_m_s2'])) if total > 0 else 0
    return {uid for _, uid in sorted(inside)[:min(len(inside), supported)]}


def reject_row(job, tick, raw, body, body_row, lid, sensed, plan, package, r, uid, center):
    """One physics row of a REJECT job: bounded pull and separation, held body, then lid custody into the tray."""
    jc = job['checks']; jc['primary_body_identity'] &= body_row['body_path'] == '/World/Bodies/'+uid
    proof, verdict, scrap, unclamp = job['proof_tick'], job['verdict_tick'], job['scrap_tick'], job['unclamp_tick']
    if None in (proof, verdict, scrap, unclamp) or job['baseline'] is None:
        return  # rows before the CLAMP->DOCK baseline; missing ticks or baseline fail in the final job check
    if proof <= tick <= unclamp:
        shift = math.dist(body['p'], job['baseline'][0]); job['maximum_body_shift_m'] = max(job['maximum_body_shift_m'], shift)
        deck = sum(body_row[group].get('Q502', [0, 0, 0])[2] for group in ('handling_contact_forces_N', 'friction_forces_N'))/plan['gravity_m_s2']
        gross = r['weigh_claims'][uid[0]][uid]['reported_gross_kg']
        jc['body_held_and_supported_until_unclamp'] &= deck >= plan['minimum_deck_weight_fraction']*gross and shift <= plan['maximum_body_displacement_m']
    if tick == proof:
        ok = True
        for sign, suffix in ((-1, 'Minus'), (1, 'Plus')):
            hook = raw['axis_states']['Hook'+suffix]; inward = -sign*(plan['hook_stem_size_m'][1]+plan['hook_foot_size_m'][1])/2
            point = local(world([0, inward, plan['hook_foot_center_z_m']+plan['hook_foot_size_m'][2]/2], hook), lid)
            ok &= (package['lid_size_m'][1]/2-package['lid_skirt_width_m']-.0003 <= abs(point[1]) <= package['lid_size_m'][1]/2+.0003
                   and abs(point[2]+package['lid_size_m'][2]/2) <= .0005)
        jc['under_skirt_at_proof_start'] = ok
    if proof <= tick <= verdict:
        job['pull_max_N'] = max(job['pull_max_N'], sensed)
        jc['separation_under_bounded_pull'] &= sensed <= plan['proof_force_N']+plan['proof_force_tolerance_N']
    if tick == verdict:
        relative = abs(local(lid['p'], body)[2]-job['baseline'][1])
        gap = max(abs(local(world([a*package['body_size_m'][0]/2, b*package['body_size_m'][1]/2, package['body_size_m'][2]/2], body), lid)[2]
                      -(package['lid_size_m'][2]/2-package['lid_membrane_m'])) for a in (-1, 1) for b in (-1, 1))
        job['relative_at_verdict_m'], job['gap_at_verdict_m'], job['lid_z_at_verdict_m'] = relative, gap, lid['p'][2]
        jc['separation_under_bounded_pull'] &= max(relative, gap) > plan['maximum_relative_displacement_m']
    if tick >= verdict:
        job['minimum_lid_z_after_verdict_m'] = min(job['minimum_lid_z_after_verdict_m'], lid['p'][2])
        jc['lid_not_dropped'] &= lid['p'][2] >= job['lid_z_at_verdict_m']-.01
    inside = job['lid_id'] in tray_lids(raw, plan, package, center[0], center[1])
    if tick == scrap: jc['lid_in_tray_at_reported_scrap'] = inside and job['lid_id'] in raw['scrap_lid_ids']
    if tick >= scrap:
        job['final_lid_in_tray'] = inside; jc['lid_in_tray_at_end'] = inside and job['lid_id'] in raw['scrap_lid_ids']


def audit(folder, original_ids):
    folder=Path(folder);m=load(folder/'manifest.json');r,partial=load_run_result(folder)
    plan=m['q502_proof_plan'];package=m['package'];hardware=load(folder/'q502_hardware.json')
    history_path=folder/'inspection_history.json'
    if m.get('continuous_same_body_cycle_requested') and not history_path.exists():raise ValueError('Cycle inspection histories missing')
    histories=load(history_path) if history_path.exists() else {}
    current=load(folder/'q502_control_checkpoint.json');events=load(folder/'q502_controller_events.json')
    if current['item_id']:
        if current['item_id'] in histories:raise ValueError('Inspection job duplicated across retained histories')
        histories[current['item_id']]={'summary':current,'events':events}
    checks={'exact_original_body_job_set':set(histories)==set(original_ids),
            'no_payload_actuator':hardware['payload_constraints']==0 and hardware['payload_force_targets']==[],
            'canonical_complete_physics':True,'all_lid_contact_action_reaction':True,
            'actual_internal_effort_reaction':True,'public_force_reconstructed':True,
            'encoder_velocity_reconstructed':True,'robot_clearance_reconstructed':True,
            'active_fixture_robot_interlock':True,'all_jobs_have_independent_proof':True,
            'no_unintended_robot_fixture_contact':True}
    # S0-1N v4 reader revision: with the scrap-tray exchange, every scrapped lid stays inside the tray volume from its reported
    # scrap until its exchange; an exchange happens only on a full tray, Q502 idle and robot-clear, and takes exactly the
    # counted lids; afterwards each exchanged lid stays at its parking pose with no contact. Without the flag: unchanged.
    # M1e-a process change B: the driver writes scrap_tray_exchanges.json with result.json (and with result_partial.json from
    # the change on). A partial result without the file (the complete_v1 reconstruction) carries the list as its result field.
    exchanges=(load(folder/'scrap_tray_exchanges.json') if partial is None or (folder/'scrap_tray_exchanges.json').exists()
        else r['scrap_tray_exchanges']) if m.get('scrap_tray_exchange') else None
    exchanged={l['lid_id']:{'tick':e['tick'],'after':l['position_after_m']} for e in (exchanges or []) for l in e['lids']}
    exchange_at={e['tick']:e for e in (exchanges or [])}
    scrap_ticks={e['lid_id']:e['tick'] for h in histories.values() for e in h['events'] if e.get('event')=='reported_lid_scrapped'}
    if exchanges is not None:
        checks.update(scrap_lids_stay_in_tray_until_exchange=True,exchange_only_on_full_idle_clear_tray=True,
                      exchanged_lids_parked_without_contact=True,every_exchanged_lid_was_scrapped=set(exchanged)<=set(scrap_ticks),
                      exchange_ledger_matches_result=exchanges==r.get('scrap_tray_exchanges'),exchanged_lids_at_rest_for_1s=True)
    recent=collections.deque(maxlen=round(1/m['plan']['physics_dt_s'])+1)  # lid positions over the last 1 s of frames
    jobs={};frame=0;last_encoder=None;force_error=reaction_error=encoder_error=0.;effort_frames=0;maximum_contact=0.
    for uid,h in histories.items():
        summary=h['summary'];verdicts=[e for e in h['events'] if e.get('event')=='proof_verdict']
        baseline_ticks=[e['tick'] for e in h['events'] if e.get('from')=='CLAMP' and e.get('to')=='DOCK']
        lid=r['capper_claims'][uid[0]][uid]['lid_id']
        if expected_verdict(m,uid)=='REJECT':
            moves=[e for e in h['events'] if 'to' in e];ticks={e['to']:e['tick'] for e in moves}
            sequence=[e['to'] for e in moves];i=sequence.index('PROOF') if 'PROOF' in sequence else None
            jobs[uid]={'lid_id':lid,'expected_verdict':'REJECT','baseline_tick':baseline_ticks[0] if len(baseline_ticks)==1 else None,
                       'proof_tick':ticks.get('PROOF'),'verdict_tick':verdicts[0]['tick'] if len(verdicts)==1 else None,
                       'scrap_tick':next((e['tick'] for e in h['events'] if e.get('event')=='reported_lid_scrapped'),None),
                       'unclamp_tick':ticks.get('UNCLAMP'),'baseline':None,'pull_max_N':0.,'relative_at_verdict_m':None,
                       'gap_at_verdict_m':None,'lid_z_at_verdict_m':None,'minimum_lid_z_after_verdict_m':math.inf,
                       'maximum_body_shift_m':0.,'final_lid_in_tray':None,
                       'checks':{'single_reject_verdict_and_declared_recovery':len(verdicts)==1 and verdicts[0]['verdict']=='REJECT'
                           and summary['verdict']=='REJECT' and summary['state']=='READY_UNLOAD' and plan.get('reject_recovery') is True
                           and summary['item_id']==uid and summary['lid_id']==lid and i is not None and sequence[i:]==SCRAP_SEQUENCE,
                           'separation_under_bounded_pull':True,'under_skirt_at_proof_start':False,
                           'body_held_and_supported_until_unclamp':True,'lid_not_dropped':True,
                           'lid_in_tray_at_reported_scrap':False,'lid_in_tray_at_end':False,'primary_body_identity':True}}
            continue
        proof_ticks=[e['tick'] for e in h['events'] if e.get('to')=='PROOF']
        jobs[uid]={'lid_id':lid,'baseline_tick':baseline_ticks[0] if len(baseline_ticks)==1 else None,
                   'proof_tick':proof_ticks[0] if len(proof_ticks)==1 else None,'proof_window_max_pull_N':0.,
                   'start_tick':summary.get('qualified_since_tick'),
                   'end_tick':verdicts[0]['tick'] if len(verdicts)==1 else None,
                   'baseline':None,'samples':0,'first_tick':None,'last_tick':None,
                   'force_min_N':math.inf,'force_max_N':-math.inf,'maximum_relative_lid_motion_m':0.,
                   'maximum_rim_gap_m':0.,'maximum_body_shift_m':0.,
                   'checks':{'single_normal_verdict_and_cleanup':len(verdicts)==1 and verdicts[0]['verdict']=='PASS'
                       and summary['verdict']=='PASS' and summary['state']=='READY_UNLOAD'
                       and summary['item_id']==uid and summary['lid_id']==lid,
                       'force_hold':True,'stable_supported_original_body':True,'under_skirt_geometry':True,
                       'continuous_hold':True,'relative_lid_motion':True,'primary_body_identity':True,
                       'pull_never_exceeds_bound_in_proof':True}}
    dt=m['plan']['physics_dt_s'];f32=lambda x:struct.unpack('f',struct.pack('f',x))[0]
    center=tuple(hardware['axes']['GantryY']['reference_m'][:2])  # gantry home = scrap tray centre (saved fixture hardware)
    with gzip.open(folder/'q502_physics_witnesses.jsonl.gz','rt',encoding='utf-8') as stream:
        for line in stream:
            row=json.loads(line);frame+=1;tick=row['tick'];raw=row['raw'];uid=row['control']['item_id']
            contact=np.array(raw['robot_fixture_normal_forces_N'])+np.array(raw['robot_fixture_friction_forces_N'])
            maximum_contact=max(maximum_contact,float(np.max(np.linalg.norm(contact,axis=2))))
            checks['canonical_complete_physics'] &= row['frame']==frame and tick==round(frame*dt*600) and abs(row['sim_s']-frame*dt)<1e-7
            encoder=raw['encoders_m']['FineZ'];velocity=(encoder-last_encoder)/dt if last_encoder is not None else 0.;last_encoder=encoder
            encoder_error=max(encoder_error,abs(velocity-raw['fine_encoder_velocity_m_s']))
            n,f=raw['hook_normal_forces_N'],raw['hook_friction_forces_N'];ln,lf=raw['lid_normal_forces_N'],raw['lid_friction_forces_N']
            sensed=-sum(f32(n[i][j][2]+f[i][j][2]) for i in range(2) for j in range(len(raw['lid_states'])))
            force_error=max(force_error,abs(sensed-raw['lid_pull_N']))
            for i in range(2):
                for j in range(len(raw['lid_states'])):
                    for k in range(3):reaction_error=max(reaction_error,abs(n[i][j][k]+ln[j][i][k]),abs(f[i][j][k]+lf[j][i][k]))
            effort=raw['fine_actuator_head_force_N'];effort_frames+=effort!=0.
            checks['actual_internal_effort_reaction'] &= abs(effort+raw['fine_actuator_carrier_force_N'])<1e-9
            clear=True;c=plan['robot_work_volume_center_m'];size=plan['robot_work_volume_size_m']
            for path,b in raw['robot_bounds'].items():
                bounds=hardware['robot_link_local_bounds'][path]
                corners=[world(v,b['pose']) for v in itertools.product(*zip(bounds['min'],bounds['max']))]
                lo=[min(v[k] for v in corners) for k in range(3)];hi=[max(v[k] for v in corners) for k in range(3)]
                overlap=all(hi[k]>c[k]-size[k]/2 and lo[k]<c[k]+size[k]/2 for k in range(3));clear &= not overlap
                checks['robot_clearance_reconstructed'] &= overlap==b['intersects_work_volume'] and math.dist(lo,b['min_m'])<1e-7 and math.dist(hi,b['max_m'])<1e-7
            checks['robot_clearance_reconstructed'] &= clear==raw['robot_clear']
            if row['control']['state'] not in ('IDLE','FAULT_HELD','READY_UNLOAD'):checks['active_fixture_robot_interlock'] &= clear
            if exchanges is not None:
                tray=tray_lids(raw,plan,package,center[0],center[1]);names=list(raw['lid_states'])
                recent.append({k:v['p'] for k,v in raw['lid_states'].items()})
                for lid_id,st in scrap_ticks.items():
                    x=exchanged.get(lid_id)
                    # Geometric custody: the load-cell count dips while a fresh lid settles on the stack (smoke_v4b,
                    # 858.6-861.0 s, all three lids inside the tray volume), so in-between rows use the tray volume.
                    if tick>st and (x is None or tick<=x['tick']):checks['scrap_lids_stay_in_tray_until_exchange'] &= in_tray_volume(raw['lid_states'][lid_id],plan,package,center[0],center[1])
                    if x is not None and tick>x['tick']:
                        i=names.index(lid_id);forces=[abs(v) for row3 in raw['lid_normal_forces_N'][i]+raw['lid_friction_forces_N'][i] for v in row3]
                        checks['exchanged_lids_parked_without_contact'] &= math.dist(raw['lid_states'][lid_id]['p'],x['after'])<1e-6 and max(forces)<1e-9
                e=exchange_at.get(tick)
                if e is not None:
                    checks['exchange_only_on_full_idle_clear_tray'] &= (row['control']['state']=='IDLE' and row['control']['item_id'] is None
                        and raw['robot_clear'] and {l['lid_id'] for l in e['lids']}==tray==set(raw['scrap_lid_ids']) and len(tray)>=plan['scrap_capacity_lids'])
                    checks['exchanged_lids_at_rest_for_1s'] &= len(recent)==recent.maxlen and all(
                        math.dist(snap[l['lid_id']],raw['lid_states'][l['lid_id']]['p'])<5e-4 for snap in recent for l in e['lids'])
            if uid not in jobs:continue
            job=jobs[uid];body_row=row['body'];body={'p':body_row['position_world_m'],'q':body_row['orientation_wxyz']};lid=raw['lid_states'][job['lid_id']]
            if tick==job['baseline_tick']:job['baseline']=(list(body['p']),local(lid['p'],body)[2])
            if job.get('expected_verdict')=='REJECT':
                reject_row(job,tick,raw,body,body_row,lid,sensed,plan,package,r,uid,center);continue
            start,end=job['start_tick'],job['end_tick']
            if job['proof_tick'] is not None and end is not None and job['proof_tick']<=tick<=end:
                # From the SEEK->PROOF switch to the verdict, including the mode-change frame, not only the hold window.
                job['proof_window_max_pull_N']=max(job['proof_window_max_pull_N'],sensed)
                job['checks']['pull_never_exceeds_bound_in_proof'] &= sensed<=plan['proof_force_N']+plan['proof_force_tolerance_N']
            if start is None or end is None or not start<=tick<=end:continue
            jc=job['checks'];jc['primary_body_identity'] &= body_row['body_path']=='/World/Bodies/'+uid
            jc['continuous_hold'] &= job['last_tick'] is None or tick-job['last_tick']==round(dt*600)
            if job['first_tick'] is None:job['first_tick']=tick
            job['last_tick']=tick;job['samples']+=1;job['force_min_N']=min(job['force_min_N'],sensed);job['force_max_N']=max(job['force_max_N'],sensed)
            jc['force_hold'] &= abs(sensed-plan['proof_force_N'])<=plan['proof_force_tolerance_N'] and abs(velocity)<=.001
            if job['baseline'] is None:jc['relative_lid_motion']=False;continue
            relative=abs(local(lid['p'],body)[2]-job['baseline'][1]);shift=math.dist(body['p'],job['baseline'][0])
            gap=max(abs(local(world([a*package['body_size_m'][0]/2,b*package['body_size_m'][1]/2,package['body_size_m'][2]/2],body),lid)[2]-(package['lid_size_m'][2]/2-package['lid_membrane_m'])) for a in (-1,1) for b in (-1,1))
            job['maximum_relative_lid_motion_m']=max(job['maximum_relative_lid_motion_m'],relative);job['maximum_body_shift_m']=max(job['maximum_body_shift_m'],shift);job['maximum_rim_gap_m']=max(job['maximum_rim_gap_m'],gap)
            jc['relative_lid_motion'] &= relative<=plan['maximum_relative_displacement_m'] and gap<=plan['maximum_relative_displacement_m']
            deck=sum(body_row[group].get('Q502',[0,0,0])[2] for group in ('handling_contact_forces_N','friction_forces_N'))/plan['gravity_m_s2']
            gross=r['weigh_claims'][uid[0]][uid]['reported_gross_kg']
            jc['stable_supported_original_body'] &= deck>=plan['minimum_deck_weight_fraction']*gross and shift<=plan['maximum_body_displacement_m']
            for sign,suffix in ((-1,'Minus'),(1,'Plus')):
                hook=raw['axis_states']['Hook'+suffix];inward=-sign*(plan['hook_stem_size_m'][1]+plan['hook_foot_size_m'][1])/2
                point=local(world([0,inward,plan['hook_foot_center_z_m']+plan['hook_foot_size_m'][2]/2],hook),lid)
                jc['under_skirt_geometry'] &= package['lid_size_m'][1]/2-package['lid_skirt_width_m']-.0003<=abs(point[1])<=package['lid_size_m'][1]/2+.0003 and abs(point[2]+package['lid_size_m'][2]/2)<=.0005
    checks['canonical_complete_physics'] &= stream_end_ok(frame,r,dt,partial)  # partial: the fault frame F or F-1
    checks['all_lid_contact_action_reaction'] &= reaction_error<.001;checks['public_force_reconstructed'] &= force_error<1e-7
    checks['encoder_velocity_reconstructed'] &= encoder_error<1e-9;checks['actual_internal_effort_reaction'] &= effort_frames>0
    checks['no_unintended_robot_fixture_contact']=both(checks['no_unintended_robot_fixture_contact'],lambda:maximum_contact<=plan['maximum_unintended_robot_fixture_contact_N'] and abs(maximum_contact-r['maximum_robot_fixture_contact_N'])<1e-7)
    for job in jobs.values():
        if job.get('expected_verdict')=='REJECT':
            jc=job['checks']
            jc['separation_under_bounded_pull'] &= (None not in (job['proof_tick'],job['verdict_tick'],job['scrap_tick'],job['unclamp_tick'])
                and job['baseline'] is not None and job['relative_at_verdict_m'] is not None)
            job.pop('baseline');job['checks']={k:bool(v) for k,v in job['checks'].items()}
            # S0-1N v4: a job still running at the horizon has no post-verdict row; report null, not inf (JSON-safe).
            if not math.isfinite(job['minimum_lid_z_after_verdict_m']):job['minimum_lid_z_after_verdict_m']=None
            job['passed']=all(job['checks'].values());checks['all_jobs_have_independent_proof'] &= job['passed']
            continue
        start,end=job['start_tick'],job['end_tick']
        job['checks']['pull_never_exceeds_bound_in_proof'] &= job['proof_tick'] is not None
        job['checks']['continuous_hold'] &= start is not None and end is not None and end-start>=round(plan['proof_hold_s']*600) and job['first_tick']==start and job['last_tick']==end and job['samples']==round((end-start)/600/dt)+1
        job.pop('baseline');job['force_range_N']=[job.pop('force_min_N'),job.pop('force_max_N')] if job['samples'] else None
        if not job['samples']:job.pop('force_min_N',None);job.pop('force_max_N',None)
        job['checks']={k:bool(v) for k,v in job['checks'].items()};job['passed']=all(job['checks'].values());checks['all_jobs_have_independent_proof'] &= job['passed']
    checks={k:None if partial is not None and v is None else bool(v) for k,v in checks.items()}
    return finish({'passed':all(checks.values()),'checks':checks,'jobs':jobs,'physics_frames':frame,
            'maximum_force_reconstruction_error_N':force_error,'maximum_contact_reaction_error_N':reaction_error,
            'maximum_encoder_velocity_reconstruction_error_m_s':encoder_error,'actual_fine_effort_frames':effort_frames,
            'maximum_robot_fixture_contact_N':maximum_contact,'scrap_tray_exchanges':exchanges,
            'whole_testbed_qualified':False},partial)
