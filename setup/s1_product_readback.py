"""Post-run S1 packet grade, independent from control and from route labels."""
from collections import defaultdict, Counter
from pathlib import Path
import argparse
import csv
import json
import math

SHARE={'R1':.30,'R2':.60}
CONCENTRATE=2e-6


def require(ok,msg):
    if not ok:raise ValueError(msg)


def read(p):
    return json.loads(p.read_bytes())


def mixed_receipts(manifest,formation,retainers,removed,inspection):
    target=manifest['weak_body']
    require(target=='A000' and manifest['case']=='weak_closure' and manifest['development_unadmitted'],'Unknown challenge')
    expected={v['body_id']:(k,v) for records in retainers.values() for k,v in records.items()}
    require(len(formation)==len(expected)==sum(len(r) for r in retainers.values()) and
            {e['body'] for e in formation}==set(expected),'Not every formation is accounted for')
    require(set(removed)<=set(expected) and target in removed and len(removed)>=2,'Missing mixed delivery')
    for e in formation:
        uid=e['body']
        lid,r=expected[uid]
        require((lid,r['joint_path'],r['formed_frame'])==(e['lid'],e['path'],e['frame']),'Formation identity or frame')
        required=manifest['capper_plan']['weak_fastener_break_N' if uid==target else 'fastener_break_N']
        require(abs(required-e['force_N'])<1e-7,'Wrong strength for '+uid)
    for uid,v in removed.items():
        lid,r=expected[uid]
        require(v['item_id']==uid and inspection[uid]['lid_id']==lid,'Wrong lid identity')
        require(v['route']==('REJECT' if uid==target else 'GOOD') and
                inspection[uid]['verdict']==('REJECT' if uid==target else 'PASS') and
                r['broken']==(uid==target),'Incorrect disposition '+uid)
    return dict(verified=True,weak_body=target,joints=len(expected),shipped=len(removed),routes=dict(Counter(r['route'] for r in removed.values())))


def audit(attempt):
    m=read(attempt/'manifest.json')
    r=read(attempt/'result.json')
    require(not (attempt/'failure.json').exists() and r['component_endpoint'] and r['component_expectation_met'],'Missing endpoint')
    join=read(attempt/'native_line/join.json')
    log=read(attempt/'native_line/result.json')['controller_log']
    removed=read(attempt/'boundary_removals.json')
    require(set(removed)==set(r['supported_exports']) and len(removed)==m['order_count'],'Incomplete boundary removal')
    mixed=None
    if 'weak_body' in m:
        mixed=mixed_receipts(m,read(attempt/'closure_formation.json'),r['physical_retainers'],removed,r['inspection_records'])
    fill=defaultdict(list)
    for row in read(attempt/'liquid_transfer_events.json'):
        if row['actual_receiver'] and row['body_received'][0]>0:
            fill[row['actual_receiver']].append(row)
    completed={k:v for lane in r['fillers'].values() for k,v in lane['completed'].items()}
    require(set(removed)<=set(completed) and set(completed)<=set(fill),'Unfilled exported unit')
    outlet={}
    init=None
    heads=m['plan']['native_line']['lane_heads']
    for lane,(i,head) in heads.items():
        outlet[lane]=f'line[{i}].fill{head}.'
    samples={join['join_tick']}
    for k in completed:
        for p in fill[k]:samples.add(join['join_tick']+p['tick']//60)
    readings={}
    with (attempt/'native_line/line_res.csv').open(newline='') as f:
        rows=csv.reader(f)
        header=next(rows)
        fields=[n for n,key in enumerate(header) if key.startswith(tuple(outlet.values())) or '.receiver.' in key]
        for tick,row in enumerate(rows):
            if tick in samples:
                require(abs(float(row[0])-.1*tick)<1e-6,'Wrong physical sample')
                readings[tick]={header[j]:float(row[j]) for j in fields if row[j] not in ('False','True')}
    require(set(readings)==samples,'Missing wet sample')
    init=readings[join['join_tick']]
    rows=[]
    for uid,c in sorted(completed.items()):
        lane=uid[0]
        first=next(z for z in fill[uid] if z['body_received'][0]>1e-8)
        t=join['join_tick']+first['tick']//60
        line,head=heads[lane]
        release=[e for e in log if e['line']==line and e.get('to')=='release' and round(10*e['time_s'])<t]
        require(release,'Package without batch')
        recipe=release[-1]['program_step']
        packets=fill[uid]
        require(all(q['packet_id']==str(q['tick'])+':'+lane for q in packets),'Wrong outlet')
        require(len({q['packet_id'] for q in packets})==len(packets),'Duplicated packet')
        kg,tracer,energy=[math.fsum(q['body_received'][i] for q in packets) for i in range(3)]
        require(all(abs(x-y)<=e for x,y,e in zip((kg,tracer,energy),r['contents']['items'][uid],(1e-8,1e-12,.01))),'Package ledger disagreement')
        share=tracer/(CONCENTRATE*kg)
        diff=share-SHARE[recipe]
        w=r['weigh_claims'][lane].get(uid,{})
        disposition=removed.get(uid)
        route=disposition['route'] if disposition else 'WIP'
        mass_ok=abs(kg-1)<=.02
        composition_ok=abs(diff)<=.03
        conforming=mass_ok and composition_ok
        if disposition:
            require(r['supported_exports'][uid]['route']==route and
                    r['supported_exports'][uid]['tick']<=disposition['tick'],'Export differs from removal')
        rows.append(dict(uid=uid,lane=lane,batch=len(release),recipe=recipe,mass_kg=kg,stock_share=share,
            target=SHARE[recipe],error=diff,weight_ok=mass_ok,composition_ok=composition_ok,
            reported_weight_check=w.get('precheck_ok'),closure=r['inspection_records'].get(uid,{}).get('verdict'),
            route=route,conforming_good=bool(route=='GOOD' and conforming),
            off_spec_good=bool(route=='GOOD' and not conforming),first_liquid_s=first['tick']/600,
            fill_done_s=c['tick']/600,removal_s=disposition['tick']/600 if disposition else None))
    hose={}
    for lane,(i,_) in heads.items():
        u=next(z for z in rows if z['uid']==lane+'000')
        h=outlet[lane]
        recv=f'line[{i}].receiver.'
        v=init[recv+'tracerMass']/init[recv+'mass']/CONCENTRATE
        h0=init[h+'mass']
        old=init[h+'tracerMass']/h0/CONCENTRATE
        model=v+(old-v)*h0/u['mass_kg']
        hose[lane]=dict(initial_hose_mass_kg=h0,initial_hose_share=old,receiver_share=v,
                        simple_displacement_prediction=model,actual_share=u['stock_share'],difference=u['stock_share']-model)
    # Use finite alternating slots as a diagnostic only. Report cutoffs for
    # a short exercise explicitly instead of assigning it a three-hour result.
    campaign=m['order_count']==56
    slots=[]
    if campaign:
        for j in range(56):
            deadline=(j+1)*10800/56
            if deadline>r['final_sim_s']:break
            lane='AB'[j%2]
            need=j//2+1
            eligible=sum(x['conforming_good'] and x['removal_s']<=deadline for x in rows if x['lane']==lane)
            slots.append(dict(slot=j+1,due_s=deadline,lane=lane,required=need,good=eligible,missing=max(0,need-eligible)))
    return dict(scope='Evaluator-only package composition and external removal. No feedback to the controller.',
        whole_testbed_qualified=False,mixed=mixed,counts=dict(Counter(q['route'] for q in rows)),filled=len(rows),
        off_spec_good=[q['uid'] for q in rows if q['off_spec_good']],
        off_spec_good_kg=math.fsum(q['mass_kg'] for q in rows if q['off_spec_good']),
        conforming_good=sum(q['conforming_good'] for q in rows),wip_kg=math.fsum(q['mass_kg'] for q in rows if q['route']=='WIP'),
        all_good_route_within_spec=not any(q['off_spec_good'] for q in rows),startup=hose,products=rows,slots=slots)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('attempt',type=Path)
    ap.add_argument('--output',required=True,type=Path)
    a=ap.parse_args()
    report=audit(a.attempt)
    with a.output.open('x') as f:json.dump(report,f,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in report.items() if k not in ('products','slots')},indent=2))
