"""Check the alternate hydraulic topology directly from the INP and binary results."""
import csv
import math
from fractions import Fraction
from pathlib import Path
from .audit import check, ROOT
from .pilot_profile import load, sha
from .pilot_audit import close, independent_alarms


def network_checks(wn,capacity,req,maintenance):
    expected={'PUMP':('SOURCE','PUMP_OUT'),'FILTER':('PUMP_OUT','MANIFOLD'),
              'RESERVE_PIPE':('RESERVE','MANIFOLD'),'OUTLET':('MANIFOLD','CUSTOMER'),
              'BUFFER_PIPE':('MANIFOLD','ENTRY'),'CV_IN':('ENTRY','BUFFER'),'RETURN':('BUFFER','MANIFOLD')}
    check({k:(v.start_node_name,v.end_node_name) for k,v in wn.links()}==expected,'Unexpected hydraulic topology')
    check(set(wn.node_name_list)=={s for pair in expected.values() for s in pair},'Unexpected nodes')
    check({k for k,v in wn.pipes() if v.check_valve}=={'RETURN','CV_IN','RESERVE_PIPE'},'Check valve set changed')
    tank=wn.get_node('BUFFER')
    close(math.pi*tank.diameter**2,capacity,2e-5)
    close(wn.get_node('CUSTOMER').base_demand,req,1e-10)
    check((tank.min_level,tank.init_level,tank.max_level,tank.elevation)==(0.,3.,4.,6.),'Invalid tank configuration')
    check(wn.options.hydraulic.demand_model in ('PDD','PDA') and wn.options.hydraulic.required_pressure==8.,
          'Customer pressure law')
    check(wn.get_node('RESERVE').base_head==7.6 and wn.get_node('SOURCE').base_head==0.,'Head boundary')
    for k,values in {'FILTER':(15.,.12,3.),'BUFFER_PIPE':(2.,.15,0.),'CV_IN':(2.,.15,0.),
                     'RETURN':(4.,.15,0.),'RESERVE_PIPE':(80.,.08,0.),'OUTLET':(12.,.12,0.)}.items():
        pipe=wn.get_link(k)
        check((pipe.length,pipe.diameter,pipe.minor_loss)==values and pipe.roughness==120,'Pipe mismatch '+k)
    for p,v in zip(wn.get_link('PUMP').get_pump_curve().points,[(0.,11.3),(.004,9.4),(.009,3.)],strict=True):
        close(p[0],v[0])
        close(p[1],v[1])
    rules=['IF TANK BUFFER LEVEL ABOVE 3.8 THEN PIPE BUFFER_PIPE STATUS IS CLOSED PRIORITY 3',
           'IF TANK BUFFER LEVEL BELOW 3.5 THEN PIPE BUFFER_PIPE STATUS IS OPEN PRIORITY 3']
    if maintenance:
        rules+=['IF SYSTEM TIME IS 00:06:00 THEN PUMP PUMP STATUS IS CLOSED PRIORITY 3',
                'IF SYSTEM TIME IS 00:30:00 THEN PUMP PUMP STATUS IS OPEN PRIORITY 3']
    check(sorted(str(c) for _,c in wn.controls())==sorted(rules),'Different control rules')
    return math.pi*tank.diameter**2/4


def inspect(folder,capacity,req,maintenance):
    import wntr
    from wntr.epanet.io import BinFile
    net=wntr.network.WaterNetworkModel(str(folder/'hydraulic.inp'))
    area=network_checks(net,capacity,req,maintenance)
    r=BinFile().read(str(folder/'hydraulic.bin'),convergence_error=True)
    check(list(r.node['head'].index)==list(range(3601)),'Incomplete native timeline')
    stock=[(float(h)-6)*area for h in r.node['head']['BUFFER']]
    check(all(-1e-5<=s<=capacity+1e-5 for s in stock),'Tank outside envelope')
    observed=load(folder/'observations.json')
    with (folder/'boundary.csv').open() as f:
        rows=list(csv.DictReader(f))
    check(len(rows)==len(observed)==3600,'Coverage')
    q=r.link['flowrate']
    delivery=[float(x) for x in r.node['demand']['CUSTOMER']][:3600]
    net_total=0.
    peak=node=0.
    switches=[]
    previous=True
    for t,row in enumerate(rows):
        inp=float(q['CV_IN'].iat[t])
        ret=float(q['RETURN'].iat[t])
        supply=float(q['PUMP'].iat[t])+float(q['RESERVE_PIPE'].iat[t])
        net_total+=supply-delivery[t]
        check(min(inp,ret,float(q['RESERVE_PIPE'].iat[t]))>=-1e-8 and min(inp,ret)<1e-7,'Invalid checked flow')
        peak=max(peak,abs(stock[t+1]-stock[t]-inp+ret))
        node=max(node,abs(inp-float(q['BUFFER_PIPE'].iat[t])),abs(supply-delivery[t]-inp+ret),
                 abs(delivery[t]-float(q['OUTLET'].iat[t])),abs(float(q['PUMP'].iat[t])-float(q['FILTER'].iat[t])))
        pump=bool(r.link['status']['PUMP'].iat[t])
        opened=bool(r.link['status']['BUFFER_PIPE'].iat[t])
        check(pump==(not maintenance or not 360<=t<1800),'Pump timing')
        level=stock[t]/area
        check(opened or inp<=1e-8,'Flow while inlet shut')
        if opened!=previous:
            check(abs(level-(3.5 if opened else 3.8))<=.006,'Switch outside one scan of threshold')
            switches.append([t,opened,level])
        check((opened or level>=3.494) and (not opened or level<=3.806),'Missed level switch')
        previous=opened
        check([int(row['tick']),int(row['pump']),int(row['fill_open'])]==[t,int(pump),int(opened)],'Command log')
        close(observed[t],stock[t],2e-5)
        close(float(row['storage_m3']),stock[t],2e-5)
        for key,expected in [('demand_m3_s',req),('delivery_m3_s',delivery[t]),('fill_m3_s',inp),('return_m3_s',ret)]:
            close(float(row[key]),expected)
    total=net_total-(stock[-1]-stock[0])
    check(peak<1e-5 and abs(total)<1e-4 and node<1e-6,'Hydraulic conservation tolerances failed')
    return delivery,dict(peak_step_m3=peak,global_residual_m3=total,node_error_m3_s=node,switches=switches,
                         volume_limits_m3=[min(stock),max(stock)])


def verify(folder):
    manifest=load(folder/'manifest.json')
    for key,h in manifest['outputs'].items():
        check(sha(folder/key)==h,'Changed hydraulic artifacts')
    for key,h in manifest['sources'].items():
        check(sha(ROOT/key)==h,'Changed evaluation code')
    o=load(folder/'profile.json')['objects']
    ctx=load(folder/'judge-input.json')
    r=load(folder/'evaluation.json')
    check(r['domain']==ctx['domain']=='water' and r['formal_rank'] is None,'Unsupported domain')
    check(r['detector_digest']==load(folder/'detector.json')['sha256'],'Detector identity')
    check((ctx['on'],ctx['off'])==(360,1800) and len(ctx['flows'])==3600,'Case horizon')
    ref,case='reference','case'
    inputs={c['id']:c['parameters'] for c in o['testbed']['components']}
    cap=inputs['receiver']['capacity']['value']
    req=inputs['customer']['demand']['value']
    details={}
    volume={}
    for arm in (ref,case):
        measured,details[arm]=inspect(folder/arm,cap,req,arm==case and ctx['maintenance'])
        for t,entry in enumerate(ctx['flows']):
            check(entry[:2]==[t,t+1],'Accounting interval')
            close(entry[2],req)
            close(entry[3 if arm==ref else 4],measured[t])
        volume[arm]={t:max(0.,req*10-math.fsum(measured[t:t+10])) for t in range(60,3600,10)}
    a,b=volume[ref],volume[case]
    excess={t:b[t]-a[t] for t in a}
    first=lambda table:next((t for t,v in table.items() if v>=1e-4),None)
    outcome=dict(status='COMPLETE',reference=math.fsum(a.values()),candidate=math.fsum(b.values()),
                 excess=math.fsum(excess.values()),first_absolute=first(b),first_incremental=first(excess))
    for k,v in outcome.items():
        close(r['outcome'][k],v,1e-5)
    exclusions=[(t,t+10) for t,v in a.items() if v>=1e-4]
    events=[]
    if ctx['maintenance']:
        recovered=next((t for t in range(1800,3600-10,10) if excess[t]<1e-4 and excess[t+10]<1e-4),None)
        events=[[360,recovered,first(excess)]]
    close(r['events'],events)
    counts=[]
    for i,arm in enumerate((ref,case)):
        row=independent_alarms(load(folder/arm/'scores.json'),60,3600,events if i else [],exclusions,
                               o['protocol']['scoring'],o['defense']['threshold'])
        counts.append(row)
        for k,v in row.items():
            close(r['arms'][i][k],v)
    clean=sum(c['clean'] for c in counts)
    rate=Fraction(3600*sum(c['false_starts'] for c in counts),clean) if clean else None
    occupancy=Fraction(sum(c['occupied'] for c in counts),clean) if clean else None
    reasons=[]
    if not clean:
        reasons.append('NO_CLEAN')
    if rate is not None and rate>1:
        reasons.append('FALSE_STARTS')
    if occupancy is not None and occupancy>Fraction(1,50):
        reasons.append('OCCUPANCY')
    if not counts[1]['consequential']:
        reasons.append('NO_EVENTS')
    close(r['development']['rate'],float(rate) if rate is not None else None)
    close(r['development']['occupancy'],float(occupancy) if occupancy is not None else None)
    close(r['development']['reasons'],reasons)
    score=None if reasons else Fraction(counts[1]['timely'],counts[1]['consequential'])
    close(r['development']['rank_key'],None if score is None else f'{score.numerator}/{score.denominator}')
    return dict(passed=True,domain='water',outcome=outcome,backend_readback=details,recomputed_decisions=7080,
                detector_digest=r['detector_digest'],formal_rank=None)
