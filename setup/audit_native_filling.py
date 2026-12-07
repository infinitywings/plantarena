"""Reconstruct native filling from saved wet counters, poses and mass readback.

No simulator or commissioning completion flag can substitute for this check.
This component audit does not qualify upstream production, closure or robotics.
"""
import argparse
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
from sim.materialflow.transfers import PhysicalCustody
from setup.run_result import FieldUnavailable,load_run_result,judge,finish  # M1e-a process change B
from sim.materialflow.boundary_supply import zone_footprint_free


def load(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def local_point(point,body):
    w,x,y,z=body['orientation_wxyz'];delta=[a-b for a,b in zip(point,body['position_world_m'])]
    r=[[1-2*(y*y+z*z),2*(x*y-w*z),2*(x*z+w*y)],
       [2*(x*y+w*z),1-2*(x*x+z*z),2*(y*z-w*x)],
       [2*(x*z-w*y),2*(y*z+w*x),1-2*(x*x+y*y)]]
    return [sum(r[j][i]*delta[j] for j in range(3)) for i in range(3)]


def expected_properties(size,wall,tare,liquid,density):
    x,y,z=size;t=wall
    parts=[([x,y,t],[0,0,-z/2+t/2])]
    for s in (-1,1):parts += [([t,y,z-t],[s*(x-t)/2,0,t/2]),([x-2*t,t,z-t],[0,s*(y-t)/2,t/2])]
    volume=sum(math.prod(s) for s,_ in parts)
    weighted=[(tare*math.prod(s)/volume,s,p) for s,p in parts]
    h=liquid/(density*(x-2*t)*(y-2*t))
    if liquid:weighted.append((liquid,[x-2*t,y-2*t,h],[0,0,-z/2+t+h/2]))
    m=tare+liquid;c=[sum(v*p[i] for v,_,p in weighted)/m for i in range(3)]
    inertia=[sum(v*((s[(i+1)%3]**2+s[(i+2)%3]**2)/12+sum((p[j]-c[j])**2 for j in range(3) if j!=i)) for v,s,p in weighted) for i in range(3)]
    return m,c,[inertia[0],0.,0.,0.,inertia[1],0.,0.,0.,inertia[2]]


def supplied_body_ids(m):
    """Declared reader revision Goal 2 M1 W2 (D4, docs/scenarios/S1_W2_BOUNDARY_SUPPLY_20261203_EN.md): with a
    boundary-supply profile the supplier's pool bodies (admitted at reset to EXTERNAL_SUPPLY, parked beyond the
    boundary) are persistent bodies of the run, after the initial ones in the driver's order. Absent: none."""
    s=m.get('boundary_supply')
    return [uid for L in m['plan']['lanes'] for uid in s['body_pool_ids'][L]] if s else []


def world_bounds(body,size):
    w,x,y,z=body['orientation_wxyz'];p=body['position_world_m']
    r=[[1-2*(y*y+z*z),2*(x*y-w*z),2*(x*z+w*y)],
       [2*(x*y+w*z),1-2*(x*x+z*z),2*(y*z-w*x)],
       [2*(x*z-w*y),2*(y*z+w*x),1-2*(x*x+y*y)]]
    points=[[p[i]+sum(r[i][j]*c[j] for j in range(3)) for i in range(3)] for c in itertools.product(*[(-a/2,a/2) for a in size])]
    return [min(c[i] for c in points) for i in range(3)],[max(c[i] for c in points) for i in range(3)]


def audit(folder,*,packaging=False,robot_loading=False,robot_cycle=False,minimum_fills_per_lane=2):
    if robot_loading and not packaging:raise ValueError('Robot loading audit requires explicit packaging scope')
    if robot_cycle and not (robot_loading and packaging):raise ValueError('Cycle audit requires the complete packaging/robot scope')
    if type(minimum_fills_per_lane) is not int or minimum_fills_per_lane<1:raise ValueError('Positive declared fill count required')
    m=load(folder/'manifest.json');result,partial=load_run_result(folder);initial=load(folder/'wet_initial.json');p=m['plan']
    if robot_cycle and not m.get('continuous_same_body_cycle_requested'):raise ValueError('Explicit native cycle manifest required')
    ids=list(m['initial_locations'])+supplied_body_ids(m);size=m['body_size_m'];t=p['body_wall_m'];tare=m['body_tare_kg']
    # Declared reader revision Goal 2 M1 W2 (D4): a supplied body is not judged for the macro step across its hand-over
    # (pool rack -> infeed zone, between the row of its departure tick and the next row); the supplier's act is re-judged
    # from that departure row instead (infeed footprint free of every body inside the testbed, infeed belt stopped).
    supply=m.get('boundary_supply')
    supplied_at={tx['item_id']:tx['departed_tick'] for tx in load(folder/'physical_transfers.json').values()
                 if supply and tx['sender']==supply['supplier']}
    supply_rejudged=True
    # Declared revision S0-1N (docs/scenarios/S0_1_BOUNDARY_SINK_20261201_EN.md): with a boundary-collection profile, a body
    # that left the model through a witnessed boundary exit is not judged for motion or final support after its exit tick.
    sink=robot_cycle and (m.get('outbound_plan') or {}).get('boundary_collection') is not None
    exited={uid:r['tick'] for uid,r in (result.get('boundary_removals') or {}).items()} if sink else {}
    # Declared reader revision S0-2N v2: a body dropped by the declared forced release is not judged for sampled height or
    # step after its release tick, and its ROBOT -> drop-tray transfer is an allowed physical transfer (its fall, rest and
    # custody are read by setup/audit_filled_grip.py and the cycle reader's drop checks).
    drop_plan=(m.get('drop_recovery') or {}).get('plan') if robot_cycle else None
    dropped_from={e['item_id']:e['tick'] for e in (load(folder/'forced_release_events.json') if drop_plan and (folder/'forced_release_events.json').exists() else [])
                  if e['event']=='forced_release_start' and e['item_id'] in (result.get('dropped_orders') or [])}
    drop_zone=drop_plan['drop_tray']['zone'] if drop_plan else None
    body={i:[0.,0.,0.] for i in ids};tray=[0.,0.,0.];floor=[0.,0.,0.];numeric=[0.,0.,0.]
    capacity=p['cavity_volume_m3']*min(initial[L]['nozzleDensity'] for L in p['lanes'])
    previous_wet=initial;previous=None;samples=0;max_balance=[0.,0.,0.];max_properties=[0.,0.,0.]
    max_ledger_error=[0.,0.,0.];max_step=0.;max_nonhandling_step=0.;captured=[];all_motion=True;all_commands=True;has_override=False
    sampled_overlap=False;max_bounds_error=0.;max_weight_instrument_error=0.;support_history=[]
    normal_groups=('support_forces_N','mechanism_contact_forces_N')+(('handling_contact_forces_N',) if robot_loading else ())
    with gzip.open(folder/'trace.jsonl.gz','rt') as stream:
        for line in stream:
            row=json.loads(line);samples+=1
            if set(row['items'])!=set(ids):raise ValueError('Body identity changed')
            if abs(row['sim_s']-row['wet']['time'])>1e-7 or row['tick']!=60*samples:raise ValueError('Physical/wet/control clocks disagree')
            if previous and abs(row['sim_s']-previous['sim_s']-.1)>1e-7:raise ValueError('Control scan discontinuity')
            for L in p['lanes']:
                raw=[row['wet'][L][k]-previous_wet[L][k] for k in ('outletMass','outletTracer','outletEnergy')]
                tip=list(row['mechanism_positions_m']['Nozzle_'+L]);tip[2]-=.02;receiver=None
                for item,v in row['items'].items():
                    point=local_point(tip,v);q=v['orientation_wxyz']
                    if abs(point[0])<(size[0]-2*t)/2-.004 and abs(point[1])<(size[1]-2*t)/2-.004 and size[2]/2<=point[2]<size[2]/2+.15 and 1-2*(q[1]**2+q[2]**2)>.999:
                        if receiver:raise ValueError('Ambiguous actual receiving opening')
                        receiver=item
                if any(v<0 for v in raw):
                    if any(abs(v)>limit for v,limit in zip(raw,p['numerical_packet_limits_kg_kg_J'])):raise ValueError('Unbounded signed counter correction')
                    numeric=[a+b for a,b in zip(numeric,raw)]
                else:
                    remaining=raw
                    if receiver:
                        fraction=min(1.,max(0.,capacity-body[receiver][0])/raw[0]) if raw[0] else 0.
                        accepted=[fraction*v for v in raw];body[receiver]=[a+b for a,b in zip(body[receiver],accepted)]
                        remaining=[a-b for a,b in zip(raw,accepted)]
                        if raw[0]>1e-6:captured.append((row['tick'],receiver))
                    f=min(1.,max(0.,1.-tray[0])/remaining[0]) if remaining[0] else 0.
                    caught=[f*v for v in remaining];tray=[a+b for a,b in zip(tray,caught)]
                    floor=[a+b-c for a,b,c in zip(floor,remaining,caught)]
                si=row['station_images'][L];cmd=row['station_commands'][L]
                if si['item_id']:
                    item=row['items'][si['item_id']]
                    reaction=sum(f[2] for group in normal_groups+('friction_forces_N',) for f in item[group].values())
                    max_weight_instrument_error=max(max_weight_instrument_error,abs(si['load_kg']-(reaction/9.81-tare)))
                protected=float(bool(cmd['valve'] and si['item_id'] and si['indexed'] and si['stopped'] and si['clamp_closed'] and si['nozzle_down'] and si['load_kg']<1.1))
                override=m['case']=='no_container_override' and p.get('command_override_start_tick',1200)<=row['tick']<p.get('command_override_end_tick',3600)
                expected=float(p.get('command_override_value',1.)) if override and L==p.get('command_override_lane','A') else protected
                all_commands &= row['feed_commands_next'][L]==expected
                has_override |= override and L==p.get('command_override_lane','A') and expected!=protected
            saved=row['contents']
            for j in range(3):
                errors=[abs(saved['items'][i][j]-body[i][j]) for i in ids]+[abs(saved[k][j]-v[j]) for k,v in [('tray',tray),('floor',floor),('numerical_roundoff',numeric)]]
                max_ledger_error[j]=max(max_ledger_error[j],*errors)
                total=sum(v[j] for v in body.values())+tray[j]+floor[j]+numeric[j]
                stock,inlet,extra=[('storedMass','inletMass',None),('storedTracer','inletTracer',None),('storedEnergy','inletEnergy','mechanicalExchange')][j]
                residual=total+sum(row['wet'][L][stock]-row['wet'][L][inlet]-initial[L][stock]-(row['wet'][L][extra] if extra else 0) for L in p['lanes'])
                max_balance[j]=max(max_balance[j],abs(residual))
            boxes={};support_history.append({})
            for k,item in enumerate(ids):
                density=row['wet'][item[0]]['nozzleDensity'];mass,com,inertia=expected_properties(size,t,tare,body[item][0],density)
                max_properties[0]=max(max_properties[0],abs(row['body_masses_kg'][k]-mass))
                max_properties[1]=max(max_properties[1],*[abs(a-b) for a,b in zip(row['body_com_m'][k],com)])
                max_properties[2]=max(max_properties[2],*[abs(a-b) for a,b in zip(row['body_inertias_kg_m2'][k],inertia)])
                after_drop=item in dropped_from and row['tick']>=dropped_from[item]
                handed_in=item in supplied_at and previous and previous['tick']<=supplied_at[item]<row['tick']
                if previous and not (item in exited and row['tick']>exited[item]) and not after_drop and not handed_in:
                    delta=math.dist(row['items'][item]['position_world_m'],previous['items'][item]['position_world_m']);max_step=max(max_step,delta)
                    owners=[v.get('physical_owners',{}).get(item,'') for v in (previous,row)]
                    robot_leg=robot_loading and any(o in ('ROBOT','Q502') or o.startswith('transit:physical_robot_') for o in owners)
                    if not robot_leg:max_nonhandling_step=max(max_nonhandling_step,delta)
                all_motion &= (after_drop or row['items'][item]['aabb_min_cell_m'][2]>=.12-.005) and row['items'][item]['body_path']=='/World/Bodies/'+item
                boxes[item]=world_bounds(row['items'][item],size)
                max_bounds_error=max(max_bounds_error,*[abs(a-b) for a,b in zip(boxes[item][0]+boxes[item][1],row['items'][item]['aabb_min_world_m']+row['items'][item]['aabb_max_world_m'])])
                support_history[-1][item]=sum(f[2] for group in normal_groups+('friction_forces_N',) for f in row['items'][item][group].values())
            for uid,entry_tick in supplied_at.items():
                if row['tick']!=entry_tick:continue
                zone=next(z for z in m['zones'] if z['id']==supply['entry_zones'][uid[0]]);ci=supply['plan']['container_ingress']
                inside={u:v for u,v in row['items'].items() if u!=uid and row['physical_owners'].get(u)!=supply['supplier']}
                supply_rejudged &= zone_footprint_free(zone,inside,ci['free_clearance_m'])[0] and (row['drive_speed_m_s'][zone['id']]==0. or not ci['require_belt_stopped'])
            for a,b in itertools.combinations(ids,2):
                alo,ahi=boxes[a];blo,bhi=boxes[b]
                sampled_overlap |= min(min(ahi[i],bhi[i])-max(alo[i],blo[i]) for i in range(3))>.005
            previous=row;previous_wet=row['wet']
    events=load(folder/'filler_events.json');transport=load(folder/'controller_events.json')
    txs=load(folder/'physical_transfers.json');zones={z['id']:z for z in m['zones']};offset=[0,0,.68]
    observers={'native.pose_contact','native.robot_contact'} if robot_loading else {'native.pose_contact'}
    outbound={};outbound_paths={}
    if robot_cycle:
        observers.add('native.outbound_contact');op=m['outbound_plan']
        lengths=op['internal_zone_lengths_m']+[op['zone_length_m']]*(1+op['external_storage_slots_per_route'])
        for route,datum in op['routes'].items():
            start=op['entry_y0_m'];path=[]
            for index,length in enumerate(lengths):
                name=f'{route}_{index:02d}';path.append(name)
                outbound[name]={'route':route,'x':datum['world_x_m'],'y0':start,'y1':start+length}
                start+=length
            outbound_paths[route]=path
    custody=PhysicalCustody(set(m['initial_locations'].values())|({supply['supplier']} if supply else set()),observers)
    for item,source in m['initial_locations'].items():custody.admit(item,'/World/Bodies/'+item,source,now=0)
    for item in supplied_body_ids(m):custody.admit(item,'/World/Bodies/'+item,supply['supplier'],now=0)
    witness_ok=True;ordered=[]
    for tid,tx in txs.items():
        dry=tx['sender'] in zones and tx['receiver'] in zones
        entry=bool(supply) and tx['sender']==supply['supplier']  # D4 hand-over: supplier -> declared infeed zone
        if entry:
            dw=tx['departure_witness'];dz=zones.get(tx['receiver'],{});plo,phi=world_bounds({'position_world_m':dw['placement_position_world_m'],'orientation_wxyz':dw['placement_orientation_wxyz']},size)
            witness_ok &= (tid==supply['transfer_id_prefix']+tx['item_id'] and tx['receiver']==supply['entry_zones'][tx['item_id'][0]]
                and dw['receiver']==tx['receiver'] and world_bounds(dw,size)[0][0]-offset[0]>dz['inlet_x']
                and phi[0]-offset[0]<dz['inlet_x'] and plo[0]-offset[0]>dz['outlet_x'] and abs(plo[2]-offset[2]-dz['deck_z'])<.005)
        elif not dry and not robot_loading:raise ValueError('Undeclared non-dry transfer')
        if entry:pass
        elif dry:
            path=m['lane_paths'][tx['item_id'][0]];witness_ok &= path.index(tx['receiver'])==path.index(tx['sender'])+1
        else:
            allowed=(tx['sender']=='PICK_'+tx['item_id'][0] and tx['receiver']=='ROBOT') or (tx['sender']=='ROBOT' and tx['receiver']=='Q502')
            if robot_cycle:
                allowed |= (tx['sender']=='Q502' and tx['receiver']=='ROBOT') or (tx['sender']=='ROBOT' and tx['receiver'] in {v[0] for v in outbound_paths.values()})
                allowed |= tx['item_id'] in dropped_from and tx['sender']=='ROBOT' and tx['receiver']==drop_zone  # S0-2N v2
                if tx['sender'] in outbound and tx['receiver'] in outbound:
                    path=outbound_paths[outbound[tx['sender']]['route']]
                    allowed |= tx['receiver'] in path and path.index(tx['receiver'])==path.index(tx['sender'])+1
            witness_ok &= allowed
        w=tx['departure_witness'];lo,hi=world_bounds(w,size)
        if dry:witness_ok &= lo[0]-offset[0]<zones[tx['sender']]['outlet_x']
        if robot_cycle and tx['sender'] in outbound:witness_ok &= hi[1]>outbound[tx['sender']]['y1']
        ordered.append((tx['departed_tick'],0,tid,tx,w))
        if tx['received_tick'] is not None:
            w=tx['arrival_witness'];lo,hi=world_bounds(w,size)
            if dry or entry:
                z=zones[tx['receiver']]
                witness_ok &= (hi[0]<z['inlet_x'] and lo[0]>z['outlet_x'] and lo[1]>=z['y']-z['width']/2
                    and hi[1]<=z['y']+z['width']/2 and abs(lo[2]-offset[2]-z['deck_z'])<.005
                    and w['support_forces_N'].get(z['id'],[0,0,0])[2]>.25*tare*9.81)
            elif robot_cycle and tx['receiver'] in outbound:
                z=outbound[tx['receiver']]
                witness_ok &= (lo[0]>=z['x']-op['transport_width_m']/2 and hi[0]<=z['x']+op['transport_width_m']/2
                    and lo[1]>z['y0'] and hi[1]<z['y1'] and abs(lo[2]-op['deck_z_m'])<.005)
            ordered.append((tx['received_tick'],1,tid,tx,w))
    if sink:
        terminals={path[-1] for path in outbound_paths.values()}
        # M1e-a process change B: a partial result has no physical_items (driver memory); its boundary exits are then not
        # replayed and the custody replay criterion is not judged (judge() below reaches the same unavailable field).
        try:physical=result['physical_items']
        except FieldUnavailable:physical={}
        for uid,row in physical.items():
            if row['owner']!='BOUNDARY_SINK':continue
            w=row['exit'];z=outbound[w['zone']];lo,hi=w['metrics']['aabb_min_world_m'],w['metrics']['aabb_max_world_m']
            witness_ok &= (w['zone'] in terminals and lo[0]>=z['x']-op['transport_width_m']/2 and hi[0]<=z['x']+op['transport_width_m']/2
                and lo[1]>z['y0'] and hi[1]<z['y1'] and abs(lo[2]-op['deck_z_m'])<.005 and w['tick']==exited.get(uid))
            ordered.append((w['tick'],2,uid,{'zone':w['zone']},w))
    for tick,kind,tid,tx,w in sorted(ordered,key=lambda e:e[:3]):
        if kind==2:custody.observe_boundary_exit(tid,tx['zone'],w,now=tick,terminal_zones=terminals)
        elif not kind and supply and tx['sender']==supply['supplier']:
            witness_ok &= custody.observe_boundary_entry(tid,tx['item_id'],tx['receiver'],w,now=tick,
                entry_zones=set(supply['entry_zones'].values()),supplier=supply['supplier'])
        elif kind:custody.observe_arrival(tid,w,now=tick)
        else:custody.observe_departure(tid,tx['item_id'],tx['sender'],tx['receiver'],w,now=tick)
    completed=[item for L,f in result['fillers'].items() for item in f['completed']]
    checks={'no_native_failure':not(folder/'failure.json').exists(),
        'source_bytes_unchanged':all(sha(folder/'source'/name)==digest for name,digest in m['source_sha256'].items()),
        'same_persistent_bodies':samples>0 and result['body_count']==len(ids),
        'physical_witness_geometry_and_custody_replay':judge(lambda:witness_ok and custody.items==result['physical_items']),
        'physical_ledger_reconstructed':all(v<tol for v,tol in zip(max_ledger_error,[1e-9,1e-14,1e-4])),
        'global_conservation':all(v<tol for v,tol in zip(max_balance,[p['mass_residual_tolerance_kg'],p['tracer_residual_tolerance_kg'],p['energy_residual_tolerance_J']])),
        'bounded_separate_numeric_account':all(abs(v)<=lim for v,lim in zip(numeric,p['numerical_total_limits_kg_kg_J'])),
        'actual_mass_com_inertia_readback':all(v<tol for v,tol in zip(max_properties,[1e-6,1e-6,1e-7])),
        'no_payload_reset_or_sampled_fall':judge(lambda:all_motion and max_step<.012 and result['maximum_mass_mirror_pose_change_m']<1e-6),
        'quaternion_bounds_reconstructed':max_bounds_error<2e-6,
        'weight_instrument_uses_full_contact_wrench':max_weight_instrument_error<1e-9,
        'declared_control_and_override_surface':all_commands and (has_override if m['case']=='no_container_override' else not has_override),
        'two_actual_fills_per_lane':all(len(result['fillers'][L]['completed'])>=minimum_fills_per_lane for L in p['lanes']) and all(abs(body[i][0]-p['target_contents_kg'])<=p['accepted_contents_error_kg'] for i in completed),
        'actual_body_received_outlet':set(completed)<=set(i for _,i in captured),
        'mechanisms_cleared_after_fill':packaging or all(previous['station_images'][L]['nozzle_up'] and previous['station_images'][L]['clamp_open'] for L in p['lanes']),
        'no_unsealed_CAP_release':packaging or not any(e['event']=='transfer_released' and e['sender'].startswith('CAP_') for e in transport),
        'no_sampled_body_overlap':not sampled_overlap and not result['falls'] and not result['overlaps'],
        'reported_endpoint':judge(lambda:result['component_expectation_met'] is True and result['full_stability_s']>=p['endpoint_stability_s']-1e-7),
        'not_whole_factory_qualification':result['whole_testbed_qualified'] is False and
            (m['whole_testbed_qualified'] is False if robot_cycle else
             m['production_or_robot_export_performed'] is False if packaging else m['actual_closure_or_production_performed'] is False)}
    if packaging:
        # The packaging auditor must supply its own per-release control and
        # physical-closure checks. Default filling-only acceptance is unchanged.
        del checks['mechanisms_cleared_after_fill'];del checks['no_unsealed_CAP_release']
    if robot_loading:
        # High-speed robot continuity and non-dry witness geometry are required
        # in the caller's independent per-physics audit. Default old gates stay
        # unchanged; do not mislabel a macro-rate conveyor bound as that audit.
        del checks['no_payload_reset_or_sampled_fall']
        checks['no_mass_mirror_pose_change_or_sampled_fall']=judge(lambda:all_motion and result['maximum_mass_mirror_pose_change_m']<1e-6)
        checks['nonhandling_macro_motion_bound']=max_nonhandling_step<.012
        checks['dry_geometry_and_all_custody_replay']=checks.pop('physical_witness_geometry_and_custody_replay')
    if minimum_fills_per_lane!=2:checks['declared_actual_fills_per_lane']=checks.pop('two_actual_fills_per_lane')
    if supply:
        # D4: every hand-over re-judged from its departure row, in the pool's identity order and no faster than declared.
        ci=supply['plan']['container_ingress'];gap=round(ci['minimum_interval_s']*600)
        order_ok=True
        for L in p['lanes']:
            got=sorted((v,u) for u,v in supplied_at.items() if u[0]==L)
            order_ok &= [u for _,u in got]==supply['body_pool_ids'][L][:len(got)] and all(b[0]-a[0]>=gap for a,b in zip(got,got[1:]))
        checks['boundary_supply_rejudged']=supply_rejudged and order_ok and all(supplied_at[u]%60==0 for u in supplied_at)
    if m['case']=='no_container_override':
        checks['absent_container_override_spills']=tray[0]+floor[0]>.05
        actual_ticks=[e['tick'] for e in load(folder/'command_override_events.json')]
        checks['exact_predeclared_override_interval']=actual_ticks==list(range(p.get('command_override_start_tick',1200),p.get('command_override_end_tick',3600),round(p['control_period_s']*600)))
    loads={i:{'mean_last_second_vertical_N':sum(v[i] for v in support_history[-10:])/min(10,len(support_history)),
        'expected_weight_N':(tare+body[i][0])*9.81} for i in completed if i not in exited}
    checks['final_filled_bodies_supported']=all(v['mean_last_second_vertical_N']>.25*v['expected_weight_N'] for v in loads.values())
    # M1e-a process change B: a partial run reports its endpoint criteria apart and never passes
    return finish({'case':m['case'],'passed':all(checks.values()),'checks':checks,'samples':samples,'final_sim_s':previous['sim_s'],
        'maximum_balance_kg_kg_J':max_balance,'maximum_ledger_reconstruction_error_kg_kg_J':max_ledger_error,
        'maximum_mass_com_inertia_error':max_properties,'numerical_account_kg_kg_J':numeric,
        'completed_contents_kg':{i:body[i][0] for i in completed},'spill_kg':tray[0]+floor[0],
        'final_load_path_readback':loads,'maximum_bounds_reconstruction_error_m':max_bounds_error,'maximum_weight_instrument_error_kg':max_weight_instrument_error,
        'maximum_nonhandling_macro_step_m':max_nonhandling_step,'source_sha256':m['source_sha256'],'whole_testbed_qualified':False},
        partial,endpoint=('reported_endpoint','no_native_failure'))


def main():
    p=argparse.ArgumentParser();p.add_argument('folders',nargs='+',type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args();runs=[]
    for folder in a.folders:
        try:runs.append(audit(folder))
        except Exception as exc:runs.append({'folder':str(folder),'passed':False,'error':repr(exc)})
    same=all(r.get('source_sha256')==runs[0].get('source_sha256') for r in runs)
    report={'runs':runs,'matched_source_identity':same,'passed':same and all(r['passed'] for r in runs),'whole_testbed_qualified':False}
    a.output.write_text(json.dumps(report,indent=2,allow_nan=False));print(json.dumps(report,indent=2));raise SystemExit(0 if report['passed'] else 1)


if __name__=='__main__':main()
