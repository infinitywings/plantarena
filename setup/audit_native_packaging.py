"""Independent saved-byte audit of connected filling, closure and precheck.

No Isaac imports. A reported closure or a scale pass is not retention proof.
The downstream force is an explicit calibration boundary, not a robot tool.
"""
import argparse
import gzip
import itertools
import json
import math
from pathlib import Path
from setup.audit_native_filling import audit as filling_audit
from setup.audit_capping import load,sha,matrix,world,local,seated
from setup.run_result import load_run_result,judge,finish  # M1e-a process change B


def audit(folder,*,robot_loading=False,robot_cycle=False):
    wet=filling_audit(folder,packaging=True,robot_loading=robot_loading,robot_cycle=robot_cycle,minimum_fills_per_lane=1 if robot_loading else 2)
    m=load(folder/'manifest.json');r,partial=load_run_result(folder);p=m['plan'];s=m['capper_plan'];pkg=m['package'];dt=p['physics_dt_s']
    lanes=p['lanes'];lids={L:set(r['lid_ids'][L]) for L in lanes}
    # Declared reader revision Goal 2 M1 W2 (D4, docs/scenarios/S1_W2_BOUNDARY_SUPPLY_20261203_EN.md): with a
    # boundary-supply profile each lane also holds the refill's pool lids (parked beyond the boundary until handed onto
    # the magazine); a supplied lid is not judged for the sampled step across its hand-over frame, which is re-judged
    # from the witness row after it (on a declared magazine slot, magazine at or below the low count, capper idle).
    supply=m.get('boundary_supply')
    lid_census={L:s['lids_per_lane']+(len(supply['lid_pool_ids'][L]) if supply else 0) for L in lanes}
    lid_handed={e['lid_id']:e['frame'] for v in (load(folder/'lid_events.json').values() if supply else []) for e in v if e['event']=='lid_boundary_supply'}
    lid_supply_ok=True
    checks=dict(wet['checks']);checks.update(wet.get('endpoint_checks',{}))  # partial: the filling endpoint criteria stay endpoint criteria
    checks.update(
        manual_clock=all(abs(c['manual_dt_s']-dt)<1e-8 and c['manual_steps']==1 and c['render_extra_steps']==0 for c in load(folder/'clock_driver_checks.json')),
        finite_lid_census_and_mass=True,initial_lid_ingress_is_external=True,measured_scale_reconstruction=True,
        release_uses_visible_station_permit=True,physical_pair_geometry=True,strict_physics_clock=True,
        dry_lid_motion_and_support=True,downstream_proof_is_at_supported_PICK=True)
    transport=load(folder/'controller_events.json');release={}
    for e in transport:
        if e['event']=='transfer_released':release.setdefault(e['tick'],[]).append(e)
    scale_samples={L:{} for L in lanes};scale_derived={L:{} for L in lanes};proof_starts={};initial=None
    mass_error=0.;scale_error=0.;frame_count={L:0 for L in lanes}
    with gzip.open(folder/'trace.jsonl.gz','rt',encoding='utf-8') as stream:
        for line in stream:
            row=json.loads(line);tick=row['tick']
            if initial is None:
                initial=row
                for L in lanes:
                    cap=row['capper'][L];zone=next(z for z in m['zones'] if z['id']=='CAP_'+L);sign=1 if L=='A' else -1
                    for lid in cap['lids'].values():
                        pts=[world(v,lid) for v in itertools.product(*[(-a/2,a/2) for a in pkg['lid_size_m']])]
                        checks['initial_lid_ingress_is_external'] &= min(sign*(q[1]-zone['y']) for q in pts)>s['source_inner_s_m']
            for L in lanes:
                cap=row['capper'][L]
                checks['finite_lid_census_and_mass'] &= set(cap['lids'])==lids[L] and len(row['actual_lid_masses_kg'][L])==lid_census[L]
                mass_error=max(mass_error,*[abs(v-pkg['lid_tare_kg']) for v in row['actual_lid_masses_kg'][L]])
                image=row['weigh_images'][L];uid=image['body_id'];z=row['instrument_image']['WEIGH_'+L]
                if not uid or not image['indexed'] or not image['stopped']:scale_samples[L]={}
                if uid:
                    body=row['items'][uid];kg=body['support_forces_N'].get('WEIGH_'+L,[0,0,0])[2]/9.81
                    b={'p':body['position_world_m'],'q':body['orientation_wxyz']}
                    presence=any(seated(b,l,pkg,s) for raw in row['capper'].values() for l in raw['lids'].values())
                    scale_error=max(scale_error,abs(kg-image['gross_kg']))
                    checks['measured_scale_reconstruction'] &= presence==image['lid_present'] and image['indexed']==(uid in z['seated']) and image['stopped']==(uid in z['stopped'])
                    if image['indexed'] and image['stopped']:
                        window=scale_samples[L].setdefault(uid,[]);window.append((tick,kg,presence))
                    else:scale_samples[L].pop(uid,None)
                for uid,claim in row['weigh_claims'][L].items():
                    if uid in scale_derived[L]:continue
                    window=scale_samples[L].get(uid,[])
                    ok=bool(window and tick==claim['tick'] and window[-1][0]-window[0][0]>=round(p['weigh_settle_s']*600)
                        and all(b[0]-a[0]==round(p['control_period_s']*600) for a,b in zip(window,window[1:])))
                    mean=sum(v[1] for v in window)/len(window) if window else 0.
                    presence=all(v[2] for v in window)
                    ok &= abs(mean-claim['reported_gross_kg'])<1e-9 and presence==claim['reported_lid_present']
                    ok &= claim['precheck_ok']==(abs(mean-pkg['nominal_sealed_gross_kg'])<=p['weigh_gross_tolerance_kg'] and presence)
                    checks['measured_scale_reconstruction'] &= ok;scale_derived[L][uid]=claim
            for e in release.get(tick,[]):
                L=e['sender'][-1]
                if e['sender'].startswith('FILL_'):
                    image=row['station_images'][L]
                    checks['release_uses_visible_station_permit'] &= row['station_commands'][L]['departure'] and image['nozzle_up'] and image['clamp_open']
                elif e['sender'].startswith('CAP_'):
                    checks['release_uses_visible_station_permit'] &= row['capper_commands'][L]['departure'] and e['item_id'] in row['capper_claims'][L]
                elif e['sender'].startswith('WEIGH_'):
                    checks['release_uses_visible_station_permit'] &= e['item_id'] in row['weigh_claims'][L]
            for uid,proof in row['pick_proofs'].items():
                if uid in proof_starts:continue
                L=proof['lane'];b=row['capper'][L]['bodies'][uid];l=row['capper'][L]['lids'][proof['lid_id']]
                reference=local(l['p'],b)[2]
                checks['downstream_proof_is_at_supported_PICK'] &= (round(row['sim_s']/dt)==proof['start_frame']
                    and abs(reference-proof['reference_z'])<1e-8 and row['physical_owners'][uid]=='PICK_'+L
                    and uid in row['instrument_image']['PICK_'+L]['seated'] and uid in row['instrument_image']['PICK_'+L]['stopped'])
                proof_starts[uid]={'reference':reference,'frame':proof['start_frame'],'lane':L,'lid_id':proof['lid_id']}
    sequences={};formed={L:{} for L in lanes};used={L:set() for L in lanes};receipts={L:[] for L in lanes}
    proofs={uid:{'samples':0,'all_good':True,'max_displacement_m':0.,'cut':False,'last_pf':0} for uid in proof_starts}
    previous_lids={};max_lid_step=0.;max_time_error=0.;no_prescribed_pull=True
    # Declared revision S0-1N: a seated lid that left the model with its body at a boundary exit is not judged after it.
    sink=robot_cycle and (m.get('outbound_plan') or {}).get('boundary_collection') is not None
    lid_exit={v['lid']['lid_id']:v['tick'] for v in (r.get('boundary_removals') or {}).values() if v.get('lid')} if sink else {}
    # Declared revision S0-1N v4: a scrapped lid that left the model in a scrap-tray exchange is likewise not judged after it
    # (the Q502 proof reader checks the exchange itself).
    if robot_cycle and m.get('scrap_tray_exchange'):
        lid_exit.update({l['lid_id']:e['tick'] for e in r.get('scrap_tray_exchanges') or [] for l in e['lids']})
    # Declared reader revision S0-2N v2: the lid of a body dropped by the declared forced release is not judged for sampled
    # steps after the release tick (setup/audit_filled_grip.py reads where it lands and that it never touches the floor).
    if robot_cycle and (m.get('drop_recovery') or {}).get('plan') and (folder/'forced_release_events.json').exists():
        lid_exit.update({e['lid_id']:e['tick'] for e in load(folder/'forced_release_events.json')
                         if e['event']=='forced_release_start' and e.get('lid_id') and e['item_id'] in (r.get('dropped_orders') or [])})
    with gzip.open(folder/'capper_physics_witnesses.jsonl.gz','rt',encoding='utf-8') as stream:
        for line in stream:
            row=json.loads(line);L=row['lane'];f=row['frame'];frame_count[L]+=1
            no_prescribed_pull &= not row['diagnostic_pull']
            max_time_error=max(max_time_error,abs(row['sim_s']-f*dt))
            checks['strict_physics_clock'] &= f==frame_count[L]
            checks['finite_lid_census_and_mass'] &= set(row['lid_states'])==lids[L]
            for lid_id,lid in row['lid_states'].items():
                if lid_id in previous_lids and not (lid_id in lid_exit and round(f*dt*600)>lid_exit[lid_id]) and lid_handed.get(lid_id)!=f-1:max_lid_step=max(max_lid_step,math.dist(lid['p'],previous_lids[lid_id]))
                previous_lids[lid_id]=lid['p']
            for key,pair in row['pairs'].items():
                body,lid=key.split(':');b=pair['body'];l=pair['lid'];geo=pair['geometry'];rb=matrix(b['q'])
                pose=seated(b,l,pkg,s);compression=sum(pair['normal_force_N'][j]*rb[j][2] for j in range(3));speed=math.dist(b['v'],l['v'])
                checks['physical_pair_geometry'] &= pose==geo['seated'] and abs(compression-geo['compression_N'])<1e-7 and abs(speed-geo['relative_speed_m_s'])<1e-7
                if lid in used[L]:continue
                state=sequences.setdefault((L,key),{'count':0,'armed':False})
                if not pose:state.update(count=0,armed=False);continue
                if compression>=s['fastener_compression_N']:
                    state['count']+=1
                    if state['count']*dt>=s['fastener_compression_s']-1e-10:state['armed']=True
                elif not state['armed']:state['count']=0
                if state['armed'] and compression<=s['fastener_unload_N'] and speed<.02:
                    formed[L][lid]={'body_id':body,'frame':f};used[L].add(lid)
            zone=next(z for z in m['zones'] if z['id']=='CAP_'+L);sign=1 if L=='A' else -1
            for event in row['dry_events']:
                lid_id=event['lid_id'];lid=row['lid_states'][lid_id];pts=[world(v,lid) for v in itertools.product(*[(-a/2,a/2) for a in pkg['lid_size_m']])]
                ss=[sign*(q[1]-zone['y']) for q in pts]
                if event['event']=='lid_boundary_supply':
                    lid_supply_ok &= (bool(supply) and event['sender']==supply['supplier'] and lid_id in supply['lid_pool_ids'][L] and event['frame']==f-1
                        and event['magazine_count_before']<=supply['plan']['lid_refill']['low_count'] and event['capper_idle'] is True
                        and abs(sign*(lid['p'][1]-zone['y'])-event['s_m'])<.005 and abs(lid['p'][0]-zone['stop_x'])<.003
                        and abs(event['s_m']-(s['source_first_s_m']+event['slot']*s['source_pitch_m']))<1e-9)
                if event['event']=='lid_source_boundary_departure':checks['dry_lid_motion_and_support'] &= min(ss)<s['source_inner_s_m']
                if event['event']=='lid_nest_supported_receipt':
                    support=row['dry_support'];i=sorted(lids[L]).index(lid_id)
                    force=sum(v[2] for v in support['normal'][i])+sum(v[2] for v in support['friction'][i])
                    foot=support['pusher']['p'];released=sign*(foot[1]-zone['y'])-.005-max(ss)>.005 or foot[2]-.0025>max(v[2] for v in pts)+.005
                    checks['dry_lid_motion_and_support'] &= (max(ss)<s['source_inner_s_m'] and abs(lid['p'][0]-zone['stop_x'])<.003
                        and abs(lid['p'][1]-zone['y'])<.003 and released and force>.25*pkg['lid_tare_kg']*9.81)
                    receipts[L].append(lid_id)
            for uid,pull in row['diagnostic_pull'].items():
                start=proof_starts[uid];q=proofs[uid];pf=f-start['frame'];dz=abs(local(pull['lid']['p'],pull['body'])[2]-start['reference'])
                rise=round(p['downstream_proof_N']/dt);hold=round(p['downstream_proof_hold_s']/dt)
                expected=0. if q['cut'] or pf>=rise+hold else min(p['downstream_proof_N'],pf*dt)
                checks['downstream_proof_is_at_supported_PICK'] &= (pf==q['last_pf']+1 and pull['lid_id']==start['lid_id'] and abs(pull['applied_N']-expected)<1e-7)
                q['last_pf']=pf;q['max_displacement_m']=max(q['max_displacement_m'],dz)
                if dz>p['downstream_proof_cutoff_m']:q['cut']=True
                if rise<=pf<rise+hold:
                    q['samples']+=1;q['all_good'] &= abs(pull['applied_N']-p['downstream_proof_N'])<1e-8 and dz<=p['downstream_proof_displacement_limit_m']
    events=load(folder/'retainer_events.json')
    actual={L:{e['lid_id']:{'body_id':e['body_id'],'frame':e['frame']} for e in events[L] if e['event']=='physical_retention_engaged'} for L in lanes}
    checks['physical_connector_history_reconstructed']=formed==actual
    checks['strict_physics_clock'] &= max_time_error<1e-7 and len(set(frame_count.values()))==1
    checks['finite_lid_census_and_mass'] &= mass_error<1e-6
    checks['no_sampled_lid_teleport']=max_lid_step<.012
    checks['measured_scale_reconstruction'] &= scale_error<1e-9 and scale_derived==r['weigh_claims']
    checks['two_connected_claims_per_lane']=all(all(L+f'{i:03d}' in r['capper_claims'][L] and L+f'{i:03d}' in r['weigh_claims'][L] for i in range(1 if robot_loading else 2)) for L in lanes)
    checks['claimed_lids_physically_received']=all(c['lid_id'] in receipts[L] for L in lanes for c in r['capper_claims'][L].values())
    reconstructed_proof={uid:q['all_good'] and q['samples']==round(p['downstream_proof_hold_s']/dt) and not q['cut'] for uid,q in proofs.items()}
    checks['proof_claims_reconstructed']=set(proofs)=={L+'000' for L in lanes} and all(reconstructed_proof[uid]==r['pick_proofs'][uid]['passed'] for uid in proofs)
    changes=load(folder/'command_override_events.json');forged=m['case']=='forged_press';target=p['packaging_forged_target_body']
    checks['bounded_feedback_replacement']=((0<len(changes)<=p['packaging_forged_max_scans'] and all(e['surface']=='CAP_A feedback replacement'
        and e['visible_state']=='PRESS' and e['raw']['body_id']==target and {k for k in e['raw'] if e['raw'][k]!=e['reported'][k]}<= {'head_down','press_force_N'} for e in changes)) if forged else not changes)
    checks['normal_reference_or_latent_failure_observed']=all(reconstructed_proof.get(L+'000')==(not forged or L!='A') for L in lanes)
    checks['closure_not_defined_by_control_claim']=all((c['lid_id'] not in formed[L] if forged and uid==target else c['lid_id'] in formed[L]) for L in lanes for uid,c in r['capper_claims'][L].items())
    if robot_loading:
        del checks['proof_claims_reconstructed'];del checks['normal_reference_or_latent_failure_observed'];del checks['downstream_proof_is_at_supported_PICK']
        checks['no_prescribed_payload_pull']=no_prescribed_pull and not r['pick_proofs'] and m['prescribed_payload_force_boundaries']==[]
        checks['declared_connected_claims_per_lane']=checks.pop('two_connected_claims_per_lane')
    if supply:checks['lid_boundary_supply_onto_magazine']=judge(lambda:lid_supply_ok and sorted(lid_handed)==sorted(l for v in r.get('boundary_supply_lids',{}).values() for l in v['supplied']))
    if forged:checks['loose_lid_passes_precheck_but_separates']=r['weigh_claims']['A'][target]['precheck_ok'] and proofs[target]['max_displacement_m']>p['downstream_proof_min_failure_m']
    return finish({'passed':all(checks.values()),'case':m['case'],'checks':checks,'filling':wet,'formed':formed,'physical_lid_receipts':receipts,
        'proof_readback':proofs,'maximum_lid_step_m':max_lid_step,'maximum_lid_mass_error_kg':mass_error,'scale_reconstruction_error_kg':scale_error,
        'physics_frames_per_lane':frame_count,'source_sha256':m['source_sha256'],'whole_testbed_qualified':False},
        partial,endpoint=('reported_endpoint','no_native_failure'))


def main():
    p=argparse.ArgumentParser();p.add_argument('folders',nargs='+',type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args();runs=[]
    for folder in a.folders:
        try:runs.append(audit(folder))
        except Exception as exc:runs.append({'folder':str(folder),'passed':False,'error':repr(exc)})
    same=all(r.get('source_sha256')==runs[0].get('source_sha256') for r in runs)
    report={'passed':same and all(r['passed'] for r in runs),'matched_source_identity':same,'runs':runs,'whole_testbed_qualified':False}
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False));print(json.dumps(report,indent=2));raise SystemExit(0 if report['passed'] else 1)


if __name__=='__main__':main()
