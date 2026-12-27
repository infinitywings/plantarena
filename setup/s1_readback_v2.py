"""S1 diagnostic reader v2. Evaluate held production, boundary drainage and fill properties.

This independent evaluator consumes saved data only. It never rewrites a legacy
verdict and cannot grant admission. Durations on the dry clock are in 1/600 s ticks.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.materialflow import dry_io, wet_plc, planned_stop, s1_delta
from setup import audit_s1_grants, s1_product_readback
from setup.audit_native_filling import expected_properties, local_point, supplied_body_ids
from setup.s1_stop_readback import wet_balances, digest

VERSION='S1-diagnostics-v2'
LIMITS=(1e-6,1e-6,1e-7)
TOL=(1e-8,1e-12,.01)
ZERO=(0.,0.,0.)
COUNTERS=('outletMass','outletTracer','outletEnergy')


def check(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_bytes())


def close(a,b,eps):
    return all(abs(x-y)<=e for x,y,e in zip(a,b,eps,strict=True))


def error(a,b):
    check(len(a)==len(b) and all(math.isfinite(t) for t in a+b),'nonfinite or truncated properties')
    return max(abs(x-y) for x,y in zip(a,b))


def disposition(folder,start,end):
    """Only items physically supported downstream before the hold can drain."""
    physical=read(folder/'outbound_physical_events.json')
    control=read(folder/'outbound_control_events.json')
    previously={e['item_id'] for e in physical if e['event']=='original_body_supported_outbound_receipt'
                and e['tick']<start}
    shipped={e['item_id'] for e in control if e['operation']=='boundary_shipped' and e['tick']<start}
    eligible=previously-shipped
    held=lambda e:start<=e['tick']<end
    masks=set()
    active={}
    deliveries={}
    for e in read(folder/'outbound_transport_events.json'):
        if not held(e):
            continue
        uid=e.get('item_id')
        check(uid is None or uid in eligible,'new outbound unit during hold')
        if e['event']=='transfer_released':
            check(uid in eligible and e['transfer_id'] not in active,'unexpected release')
            active[e['transfer_id']]=e
        if e['event']=='control_receipt_committed':
            release=active.pop(e['transfer_id'],None)
            check(release and release['item_id']==uid and release['receiver']==e['receiver']
                  and release['tick']<e['tick'],'discontinuous transfer')
            for t in range(release['tick'],e['tick'],30):
                masks.add(t)
    check(not active,'cannot certify unresolved outbound transfer')
    for e in physical:
        if held(e):
            uid=e['item_id']
            check(uid in eligible and e['event']=='supported_external_body_export' and uid not in deliveries
                  and e['receiving_support_N']>0 and e['body_trailing_edge_y_m']>=e['export_plane_y_m'],
                  'unsupported or new export')
            deliveries[uid]=e['tick']
    exits=[]
    removals=read(folder/'boundary_removals.json')
    for e in control:
        if held(e):
            uid=e['item_id']
            check(e['operation'] in ('boundary_collection_requested','boundary_shipped') and uid in eligible,
                  'unexpected new outbound order')
            if e['operation']=='boundary_shipped':
                r=removals[uid]
                check(uid not in exits and r['tick']+30==e['tick'] and r['route']==e['route'] and
                      r['simulation_disabled'] and r['fully_inside'] and r['receiving_support_N']>0,'invalid dispatch')
                exits.append(uid)
    for name in ('controller_events','boundary_supply_events','cell_order_events'):
        check(not any(held(e) for e in read(folder/(name+'.json'))),'production event during hold '+name)
    return eligible,masks,deliveries,exits


def verify_mask(t,mask,expected):
    check(mask==(planned_stop.BIT_OUTBOUND if t in expected else 0),'unexplained motion or lost outbound transfer at '+str(t))


def dry(folder,plan):
    cfg=plan['planned_stop']
    seq=[]
    held={}
    state=0
    samples={}
    with gzip.open(folder/'dry_plc_trace.jsonl.gz','rb') as f:
        for i,line in enumerate(f):
            r=json.loads(line)
            check(r['seq']==i%65535+1 and not r['mismatch'] and r['rebuilt_ok'],'invalid dry sequence or twin')
            if r['block']!='C':
                continue
            t=r['tick']
            check(t==30*(len(samples)+1) and r['frame']*5==t,'dry clock')
            w=dry_io.unpack_outputs(r['qw'],r['ql'])
            mode=w['PStopState'][0]
            mask=w['PStopInFlight'][0]
            ack=0 if t<round(cfg['stop_at_s']*600) else 1
            if len(seq)>=2 and t>=seq[1][0]+round(cfg['hold_s']*600):
                ack=2
            check(w['PStopRefused'][0]==0 and w['PStopAck'][0]==ack and
                  all(r['written'][dry_io.IN[k][2]]==ack for k in ('PStopCmd','PStopSeq')),'stop handshake')
            if mode!=state:
                seq.append((t,mode))
                if mode==2:
                    check(not mask and w['PStopWet'][0]&1,'stop without consent')
                state=mode
            if state==2:
                held[t]=mask
            samples[t]=mode
    check([x for _,x in seq]==[1,2,3,0],'stop sequence')
    issue,start,end,running=[t for t,_ in seq]
    check(issue==round(cfg['stop_at_s']*600) and end-start==round(cfg['hold_s']*600) and
          max(start-issue,running-end)<=cfg['stop_timeout_s']*600,'stop duration')
    eligible,masks,exports,exits=disposition(folder,start,end)
    for t,mask in held.items():
        verify_mask(t,mask,masks)
    check(masks<=set(held),'mask clock mismatch')
    restart=read(folder/'planned_stop_restart.json')
    replay=restart['restored']['redrive']
    jt=read(folder/'native_line/join.json')['join_tick']
    frame=restart['frame']
    check(restart['state_before']==2 and start<=restart['tick']<end and restart['tick']==5*frame
          and replay['frame']==frame and not restart['before']['connected']
          and restart['after']=={**restart['before'],'connected':True}
          and not replay['mismatches'] and replay['re_driven']=={'dry':frame//12*5,'wet':jt+frame//12-1}
          and restart['before']['tick']==jt+frame//12,'journal restore')
    return samples,dict(issue=issue,start=start,end=end,running=running,ready_at_stop=sorted(eligible),
                        masks=dict(Counter(held.values())),exports=exports,shipments=exits,
                        strict_quiet=not (masks or exports or exits),journal=replay['re_driven'])


def wet(folder,m,states,stop,jt):
    plan=m['plan']
    plant=folder/'native_line'
    cfg=wet_plc.config({'n_lines':2,'lines':plan['native_line']['lines'],'purge':False})
    counts=set()
    held=0
    with (plant/'wet_plc_trace.jsonl').open() as trace,(plant/'line_res.csv').open(newline='') as source:
        rows=csv.DictReader(source)
        next(rows)
        for i,line in enumerate(trace,1):
            r=json.loads(line)
            row=next(rows)
            words=r['qw']
            check(i==r['tick'] and r['seq']==(i-1)%65535+1 and abs(float(row['time'])-i/10)<1e-6
                  and not r['diff'] and len(words)==122 and words[118]==1,'wet transaction')
            inputs={k:float(row[k]) for k in wet_plc.input_names() if k in row}
            check(wet_plc.input_image(r['seq'],i,cfg,inputs)==r['written'],'wet input image')
            t=(i-jt+1)*60
            state=states[t] if t>0 else 0
            check(words[121]==int(state in (1,2)),'desynchronized hold')
            if state in (1,2):
                counts.add((words[50],words[74]))
            if state==2:
                held+=1
                for b,ix,j in ((48,119,0),(72,120,1)):
                    check(words[ix] in (1,8,10) and words[ix]==words[b]+1 and not words[b+5] and
                          words[b+18+j] not in (2,4),'wet operation while held')
    native=read(plant/'result.json')
    check(len(counts)==1 and held>0 and native['last_tick']==i+1 and native['native_process_exit_code']==0,'wet coverage')
    log=native['controller_log']
    for ev in log:
        t=(round(ev['time_s']*10)-jt+1)*60
        if stop['issue']<=t<stop['end']:
            check(ev.get('event')!='charge_plan' and ev.get('to')!='release' and
                  not (ev.get('to')=='cip_fill' and ev.get('from')=='wait'),'new charge or release')
    if m['order_count']==2:
        for lane in (1,2):
            check(any(e['line']==lane and e['event']=='charge_plan' and (round(e['time_s']*10)-jt+1)*60>=stop['end']
                      for e in log if 'event' in e),'no production after short stop')
    bal=wet_balances(plant,[plan[k+'_residual_tolerance_'+u] for k,u in
                    [('mass','kg'),('tracer','kg'),('energy','J')]]+[1e-5])
    check(bal['passed'],'wet balance')
    return dict(held=held,transactions=i,balances=bal)


def verify_properties(row,i,expected):
    kg,c,I=expected
    errors=[abs(row['body_masses_kg'][i]-kg),error(c,row['body_com_m'][i]),error(I,row['body_inertias_kg_m2'][i])]
    check(all(a<limit for a,limit in zip(errors,LIMITS)),f'property deviation at {row["tick"]} index {i}: {errors}')
    return errors


def located(row,lane,size,wall):
    tip=list(row['mechanism_positions_m']['Nozzle_'+lane])
    tip[2]-=.02
    found=None
    for uid,pose in row['items'].items():
        x,y,z=local_point(tip,pose)
        q=pose['orientation_wxyz']
        if (abs(x)<(size[0]-2*wall)/2-.004 and abs(y)<(size[1]-2*wall)/2-.004
                and size[2]/2<=z<size[2]/2+.15 and 1-2*(q[1]**2+q[2]**2)>.999):
            check(found is None,'ambiguous nozzle geometry')
            found=uid
    return found


def advance(kg, density, increment, nozzle, capacity):
    check(math.isfinite(nozzle) and nozzle>0 and all(map(math.isfinite,increment)),'invalid fluid state')
    check(min(increment)>=0,'unclassified negative outlet increment')
    fraction=min(1.,max(0.,capacity-kg)/increment[0]) if increment[0] else 0.
    accepted=[x*fraction for x in increment]
    return accepted,nozzle if increment[0]>1e-10 else density


def scan(folder,m,stop,jt,wet_info):
    ids=list(m['initial_locations'])+supplied_body_ids(m)
    plan=m['plan']
    initial=read(folder/'wet_initial.json')
    capacity=plan['cavity_volume_m3']*min(initial[k]['nozzleDensity'] for k in 'AB')
    size,t,tare=m['body_size_m'],plan['body_wall_m'],m['body_tare_kg']
    levels={x:[0.]*3 for x in ids}
    rho={x:initial[x[0]]['nozzleDensity'] for x in ids}
    properties={x:expected_properties(size,t,tare,0.,rho[x]) for x in ids}
    packets=iter(read(folder/'liquid_transfer_events.json'))
    prior=initial
    peak=[0.]*3
    updates=held=0
    exported=set()
    account=[0.]*3
    for n,row in enumerate(s1_delta.records(folder/'trace.jsonl.gz'),1):
        tick=row['tick']
        clock=row['wet']
        check(tick==60*n and abs(clock['native_time_s']-(jt+n)*.1)<1e-6 and
              abs(row['sim_s']-n*.1)<1e-7 and abs(clock['time']-n*.1)<1e-7,'macro clock')
        check(set(row['items'])==set(ids) and set(row['contents']['items'])==set(ids),'identity change')
        for k in ('body_masses_kg','body_com_m','body_inertias_kg_m2'):
            check(len(row[k])==len(ids),'property count')
        if stop['start']<=tick<stop['end']:
            held+=1
            check(not row['active_transfers'],'inbound transfer during stop')
            current=set(row['supported_exports'])
            check(current==exported|{u for u,t0 in stop['exports'].items() if t0<=tick},'unexplained export')
        exported=set(row['supported_exports'])
        for lane in 'AB':
            event=next(packets)
            raw=[clock[lane][k]-prior[lane][k] for k in COUNTERS]
            check(event['packet_id']==f'{tick}:{lane}' and event['tick']==tick and raw==event['outlet_packet'],
                  'outlet counters, clock or ID changed')
            uid=event['actual_receiver']
            if uid is not None or raw[0]>1e-10:
                check(uid==located(row,lane,size,t),'outlet geometry disagrees')
            if min(raw)<0:
                check(event['classification']=='numerical_roundoff' and close(raw,ZERO,plan['numerical_packet_limits_kg_kg_J'])
                      and event['numerical_received']==raw and not any(event['body_received']+event['tray_received']+event['floor_received']),
                      'roundoff classification')
                account=[x+y for x,y in zip(account,raw)]
                check(close(account,ZERO,plan['numerical_total_limits_kg_kg_J']),'numerical balance')
                continue
            check(event['classification']=='physical','invalid classification')
            accepted=ZERO
            if uid is not None:
                check(uid.startswith(lane),'receiver lane mismatch')
                accepted,rho[uid]=advance(levels[uid][0],rho[uid],raw,clock[lane]['nozzleDensity'],capacity)
                levels[uid]=[a+b for a,b in zip(levels[uid],accepted)]
                if raw[0]>1e-10:
                    properties[uid]=expected_properties(size,t,tare,levels[uid][0],rho[uid])
                    updates+=1
            check(close(event['body_received'],accepted,TOL) and
                  close(raw,[sum(triple) for triple in zip(accepted,event['tray_received'],event['floor_received'],strict=True)],TOL),
                  'packet conservation')
        for i,uid in enumerate(ids):
            check(close(levels[uid],row['contents']['items'][uid],TOL),'stock ledger mismatch')
            residual=verify_properties(row,i,properties[uid])
            peak=[max(x,y) for x,y in zip(peak,residual)]
        prior=clock
    result=read(folder/'result.json')
    check(n==result['samples']==wet_info['transactions']-jt+1 and updates==result['mass_updates'] and
          next(packets,None) is None and held==wet_info['held'],'incomplete macro coverage')
    return dict(scans=n,body_samples=n*len(ids),mass_updates=updates,held_samples=held,limits=LIMITS,
                maximum_mass_com_inertia_error=peak,packet_count=n*2)


def inspect(folder,legacy):
    m=read(folder/'manifest.json')
    old=read(legacy/'verdict.json')
    check(Path(old['attempt']).resolve()==folder and Path(old['readers']).resolve()==legacy,'wrong original verdict')
    result=read(folder/'result.json')
    check(m['development_unadmitted'] and m['weak_body']=='A000' and m['order_count'] in (2,56)
          and result['component_endpoint'] and result['component_expectation_met'] and result['full_stability_s']>=1
          and not (folder/'failure.json').exists() and not (folder/'result_partial.json').exists(),'not a completed mixed S1')
    check(all(digest(folder/'source'/name)==h for name,h in m['source_sha256'].items()),'producer source changed')
    join=read(folder/'native_line/join.json')
    check(join['released']==[1,1] and join['join_rule']=='first_batch','wrong join')
    states,stop=dry(folder,m['plan'])
    print('dry',stop,flush=True)
    check(result['planned_stop']['restart']==read(folder/'planned_stop_restart.json'),'restart receipt')
    info=wet(folder,m,states,stop,join['join_tick'])
    print('wet',info,flush=True)
    grants=audit_s1_grants.audit(folder)
    products=s1_product_readback.audit(folder)
    check(products==read(legacy/'products.json'),'different product readback')
    for lane,diagnostic in grants['lines'].items():
        check(diagnostic['completed']==len(result['fillers'][lane]['completed']),'grant and fill count differ')
    print('grants',grants['immediate_request_rule'],flush=True)
    geometry=scan(folder,m,stop,join['join_tick'],info)
    changed={x['name']:x['detail'] for x in old['lines'] if not x['passed']}
    return dict(version=VERSION,admitted=False,original_passed=old['passed'],original_failed=changed,
                source={p.name:digest(p) for p in (Path(__file__),ROOT/'setup/audit_s1_grants.py',ROOT/'setup/audit_native_filling.py',
                         ROOT/'setup/s1_stop_readback.py',ROOT/'setup/s1_product_readback.py',ROOT/'sim/materialflow/s1_delta.py')},
                original_sha256=digest(legacy/'verdict.json'),attempt=str(folder),production_hold=True,stop=stop,
                physical_properties=geometry,wet=info,request_grant_response=grants,
                actual={k:products[k] for k in ('conforming_good','off_spec_good','counts','startup','mixed')})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('attempt',type=Path)
    parser.add_argument('legacy',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    with args.output.open('x') as out:
        try:
            report=inspect(args.attempt.resolve(),args.legacy.resolve())
        except Exception as exc:
            json.dump(dict(version=VERSION,admitted=False,error=repr(exc)),out)
            raise
        json.dump(report,out,indent=2,allow_nan=False)
        print(report['physical_properties'],flush=True)
