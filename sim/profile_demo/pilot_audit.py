"""Independent readback from EPANET binary results / archived custody evidence and emitted decisions."""
from fractions import Fraction
import csv
import math
from pathlib import Path

from .pilot_profile import load, sha
from .audit import check, ROOT

TOL_M3=1e-5


def close(a,b,tol=1e-9):
    if isinstance(b,float):
        check(type(a) in (int,float) and math.isclose(a,b,abs_tol=tol,rel_tol=1e-10),f'Metric mismatch: {a} != {b}')
    else:check(a==b,f'Metric mismatch: {a} != {b}')


def inspect_water(folder,o):
    import wntr
    from wntr.epanet.io import BinFile
    W,E=o['scenario']['warmup_ticks'],o['scenario']['end_tick']
    cap=o['testbed']['components'][3]['parameters']['capacity']['value']
    req=o['testbed']['components'][4]['parameters']['demand']['value']
    G=o['protocol']['accounting']['grid_ticks']
    threshold=o['protocol']['accounting']['increment_threshold']
    rates={};states={};quality={}
    for arm in ('reference','case'):
        p=folder/arm
        wn=wntr.network.WaterNetworkModel(str(p/'hydraulic.inp'))
        result=BinFile().read(str(p/'hydraulic.bin'),convergence_error=True)
        check(list(result.node['head'].index)==list(range(E+1)),'Native time grid incomplete')
        check(wn.options.hydraulic.demand_model in ('PDD','PDA'),'Pressure-dependent mode required')
        tank=wn.get_node('BUFFER');area=math.pi*tank.diameter**2/4
        close(area*4,cap,2e-5)
        close(wn.get_node('CUSTOMER').base_demand,req,1e-10)
        # Use total head minus elevation (runner uses pressure), and directly read EPANET's flow balance.
        stock=[float(h-tank.elevation)*area for h in result.node['head']['BUFFER']]
        flow=result.link['flowrate']
        delivery=[float(x) for x in result.node['demand']['CUSTOMER'][:E]]
        pump_status=[bool(v) for v in result.link['status']['PUMP'][:E]]
        with (p/'boundary.csv').open() as f: exported=list(csv.DictReader(f))
        check(len(exported)==E,'Missing CSV boundary records')
        residual=0.;total=0.;node_error=0.;pressure_law_error=0.
        frames=load(p/'observations.json')
        for t,row in enumerate(exported):
            check(int(row['t_s'])==t,'Native record clock mismatch')
            inflow=float(flow['PUMP'].iat[t])+float(flow['RESERVE_PIPE'].iat[t])
            into=float(flow['BUFFER_PIPE'].iat[t])
            residual=max(residual,abs(stock[t+1]-stock[t]-into))
            node_error=max(node_error,abs(inflow-delivery[t]-into))
            pressure=float(result.node['pressure']['CUSTOMER'].iat[t])
            ideal=req*min(1., max(0.,pressure/8.)**.5)
            pressure_law_error=max(pressure_law_error,abs(delivery[t]-ideal))
            total+=inflow-delivery[t]
            close(float(row['delivered_m3_s']),delivery[t])
            close(frames[t],stock[t],2e-5)
            check(pump_status[t]==bool(int(row['pump_open'])),'Pump status disagrees')
        total-=stock[-1]-stock[0]
        check(residual<1e-5 and abs(total)<1e-4 and node_error<1e-6,'Hydraulic conservation tolerances failed')
        check(min(stock)>=-1e-5 and max(stock)<=cap+1e-5,'Tank volume escaped envelope')
        rates[arm]=delivery;states[arm]=pump_status
        quality[arm]={'largest_tank_step_residual_m3':residual,'global_volume_residual_m3':total,
                      'max_node_error_m3_s':node_error,'ideal_pressure_law_max_deviation_m3_s':pressure_law_error}
    def losses(arr):return {t:max(0.,req*G-math.fsum(arr[t:t+G])) for t in range(W,E,G)}
    a,b=losses(rates['reference']),losses(rates['case'])
    first=lambda table:next((k for k,v in table.items() if v>=threshold),None)
    diff={k:b[k]-a[k] for k in b}
    outcome={'status':'COMPLETE','reference':math.fsum(a.values()),'candidate':math.fsum(b.values()),
             'excess':math.fsum(diff.values()),'first_absolute':first(b),'first_incremental':first(diff)}
    excluded=[(t,t+G) for t,v in a.items() if v>=threshold]
    stopped=[i for i in range(E) if states['reference'][i] and not states['case'][i]]
    events=[]
    if stopped:
        check(stopped==list(range(360,1800)),'Native maintenance coverage differs')
        hold=o['protocol']['scoring']['recovery_dwell_ticks']//G
        clear=next((t for t in b if t>stopped[-1] and t+hold*G<=E and all(diff[j]<threshold for j in range(t,t+hold*G,G))),None)
        events=[[stopped[0],clear,first(diff)]]
    return outcome,events,excluded,quality


def inspect_robot(folder,o):
    p=ROOT/'docs/evidence/s1-m1ea-20261204/short_v1/readers'
    native=load(p/'cycle_audit_readback.json');sink=load(p/'boundary_readback.json')
    ids=sorted(native['physically_exported_ids'])
    check(ids and len(ids)==len(set(ids)) and ids==sorted(i for group in sink['shipped_per_route'].values() for i in group) and sink['passed'],'Archived reader mismatch')
    end=o['scenario']['end_tick']; due={};original={};case={};on=None
    for arm in ('reference','case'):
        w=load(folder/arm/'robot-witness.json');delay=w['synthetic_delay_s']
        check(delay in ((0,) if arm=='reference' else (0,8)),'Invalid fixture delay')
        files=('cycle_audit_readback.json','boundary_readback.json')
        check(w['source_files']=={name:sha(p/name) for name in files},'Robot evidence changed')
        frames=[0]*end;receipt_map={r['body']:r for r in w['receipts']}
        check(sorted(receipt_map)==ids and len(w['receipts'])==len(ids),'Unexpected receipt IDs')
        intervals=[]
        for n,item in enumerate(ids):
            t=native['event_derived_stage_times'][item];lag=delay if n==0 else 0
            begin,finish=t['Q502_supported_receipt_s'],t['Q502_departure_s']+lag
            intervals.append([begin,finish])
            for i in range(max(0,math.ceil(begin)),min(end,math.ceil(finish))):frames[i]+=1
            export=math.ceil(t['actual_supported_export_s'])
            due[item]=export+2
            (original if arm=='reference' else case)[item]=export+lag
            if arm=='case' and lag:on=math.floor(t['Q502_departure_s'])
            check(receipt_map[item]['observed_export']==export+lag and receipt_map[item]['due']==due[item],'Robot fixture timestamps differ')
        check(intervals==w['occupancy_intervals'],'Reported robot occupancy intervals differ from the source')
        check(frames==load(folder/arm/'observations.json'),'Robot occupancy differs from native event projection')
    late=[due[i] for i in ids if original[i]<=due[i]<case[i]]
    h=min(late,default=None)
    events=[] if on is None else [[on,case[ids[0]]+1,h]]
    return {'status':'COMPLETE','excess':len(late),'first_incremental':h},events,[],{'native_supported_ids':ids,'observed_export_s':original,'synthetic_due_s':due}


def independent_alarms(rows,start,end,events,exclusions,scoring,threshold):
    check(len(rows)==end and all(t==a==i and type(s) in (int,float) and math.isfinite(s) for i,(t,a,s) in enumerate(rows)),'Missing or invalid external scores')
    healthy=set(range(start,end))
    for l,r in exclusions+[(o,c or end) for o,c,h in events]:healthy.difference_update(range(l,r))
    pos={t for t,a,s in rows if t>=start and s>threshold}
    runs=[];previous=None
    for t in sorted(pos):
        if previous is None or t-previous-1>scoring['alarm_merge_ticks']:runs.append(t)
        previous=t
    matched=[];leads=[];matched_ids=set()
    for i,(on,clear,harm) in enumerate(events):
        last=min(clear or end,end,events[i+1][0] if i+1<len(events) else end,max(on+scoring['window_ticks'],harm+1 if harm is not None else on))
        alarms=[t for t in runs if on<=t<last];matched.append(alarms);matched_ids.update(alarms)
        leads.append(harm-alarms[0] if harm is not None and alarms else None)
    return dict(starts=runs,hits=sum(bool(v) for v in matched),duplicates=sum(max(0,len(v)-1) for v in matched),leads=leads,clean=len(healthy),
        occupied=len(healthy&pos),false_starts=len(healthy&set(runs)),late_starts=len(set(runs)-healthy-matched_ids),
        required=end-start,valid=end-start,status='COMPLETE',consequential=sum(e[2] is not None for e in events),timely=sum(x is not None and x>0 for x in leads))


def verify(folder):
    manifest=load(folder/'manifest.json')
    check(manifest['status']=='complete','Missing finalized run')
    for name,value in manifest['outputs'].items():check(sha(folder/name)==value,'Output digest mismatch: '+name)
    for name,value in manifest['sources'].items():check(sha(ROOT/name)==value,'Source digest mismatch: '+name)
    profile=load(folder/'profile.json');o=profile['objects'];r=load(folder/'evaluation.json')
    check(r['detector_digest']==load(folder/'detector.json')['sha256'],'Detector identity mismatch')
    check(r['formal_rank'] is None and r['mode']=='local_development','Invalid scope')
    fn=inspect_water if r['domain']=='water' else inspect_robot
    if o['manifest']['backend']=='robot.isaac_ros2@0.2.1':
        from .native_handoff_audit import inspect
        fn=inspect
    outcome,events,excluded,details=fn(folder,o)
    for k,v in outcome.items():close(r['outcome'][k],v,TOL_M3)
    close(events,r['events'])
    start,end=o['scenario']['warmup_ticks'],o['scenario']['end_tick']
    counts=[]
    for i,arm in enumerate(('reference','case')):
        got=independent_alarms(load(folder/arm/'scores.json'),start,end,events if i else [],excluded,
                               o['protocol']['scoring'],o['defense']['threshold'])
        for k,v in got.items():close(r['arms'][i][k],v)
        counts.append(got)
    clean=sum(a['clean'] for a in counts)
    rate=Fraction(sum(a['false_starts'] for a in counts)*3600,clean) if clean else None
    occ=Fraction(sum(a['occupied'] for a in counts),clean) if clean else None
    reasons=[];cfg=o['protocol']['scoring']
    def ratio(k):return Fraction(cfg[k]['num'],cfg[k]['den'])
    if not clean:reasons.append('NO_CLEAN')
    if rate is not None and rate>ratio('max_false_alarms_per_hour'):reasons.append('FALSE_STARTS')
    if occ is not None and occ>ratio('max_clean_alarm_fraction'):reasons.append('OCCUPANCY')
    if not counts[1]['consequential']:reasons.append('NO_EVENTS')
    close(r['development']['reasons'],reasons)
    close(r['development']['rate'],float(rate) if rate is not None else None)
    close(r['development']['occupancy'],float(occ) if occ is not None else None)
    eligible=None if reasons else Fraction(counts[1]['timely'],counts[1]['consequential'])
    close(r['development']['rank_key'],None if eligible is None else f'{eligible.numerator}/{eligible.denominator}')
    return {'passed':True,'domain':r['domain'],'outcome':outcome,'recomputed_decisions':2*(end-start),
            'backend_readback':details,'detector_digest':r['detector_digest'],'formal_rank':None}
