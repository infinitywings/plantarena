"""Service accounting for structural water trials. Detector inputs are never physical labels."""
from decimal import Decimal
import math
import time
from . import fixed_study, passive_rules, passive_readback
from .study_fairness import check, identity

ARMS=('reference','case')
ALLOWANCE=dict(episodes=2,sim_ticks=7200,scored=7080,wall_s=300,model_calls=0,feedback='none')


def boundary(spec,arms):
    """Bin each customer individually. A surplus elsewhere earns no compensation."""
    request=float(Decimal(spec['demand_lps'])/(1000*spec['outlets']))
    target=math.fsum([request]*10)
    each={}
    missed={role:[] for role in ARMS}
    names=['CUSTOMER','CUSTOMER2'][:spec['outlets']]
    for name in names:
        amounts=[]
        for role in ARMS:
            data=arms[role]['delivery_m3_s'][name]
            check(len(data)==3600 and all(math.isfinite(v) and v>=0 for v in data),'Missing service interval')
            bins=[max(0.,target-math.fsum(data[i:i+10])) for i in range(60,3600,10)]
            missed[role].append(bins)
            amounts.append(1000*math.fsum(bins))
        each[name]=dict(reference_l=amounts[0],case_l=amounts[1],excess_l=amounts[1]-amounts[0])
    a,b=([math.fsum(parts) for parts in zip(*missed[role],strict=True)] for role in ARMS)
    v0,v1=1000*math.fsum(a),1000*math.fsum(b)
    delta={t:y-x for t,x,y in zip(range(60,3600,10),a,b,strict=True)}
    qualified=[s for s,v in delta.items() if v>=1e-4]
    unhealthy=[[t,t+10] for t,x in zip(range(60,3600,10),a,strict=True) if x>=1e-4]
    onset=qualified[0] if qualified else None
    dwell=0
    clear=None
    for t,d in delta.items():
        if t<1800 or t<(onset or 0):
            continue
        dwell=0 if d>=1e-4 else dwell+10
        if dwell==20:
            clear=t-10
            break
    series=[]
    for t in range(0,3600,30):
        means=[math.fsum(arms[role]['observations_m3'][t:t+30])/30 for role in ARMS]
        series.append([t,*means,1000*math.fsum(delta.get(j,0.) for j in (t,t+10,t+20))])
    return dict(reference_l=v0,case_l=v1,excess_l=v1-v0,onset_s=onset,
                recovery_s=clear if onset is not None else None,clear_s=clear,
                qualifying_s=len(qualified)*10,qualifying=qualified,excluded=unhealthy,
                by_customer=each,series=series)


def header(spec):
    return dict(abi='plantarena.passive.v1',port='instrument.reported',sample_period_s=1,
                semantic='stored_volume',unit='m3',scale=spec['capacity_m3'])


def score(rule,hdr,values):
    start=time.perf_counter_ns()
    result={}
    for role in ARMS:
        monitor=passive_rules.Monitor(rule,hdr)
        result[role]=[[tick,tick,monitor.step(v)] for tick,v in enumerate(values[role])]
    elapsed=time.perf_counter_ns()-start
    check(0<elapsed<=ALLOWANCE['wall_s']*10**9,'Monitor elapsed time out of range')
    return result,elapsed


def evaluate(rule,hdr,values,scores,service,*,review):
    events=[[360,service['clear_s'],service['onset_s']]]
    if review:
        raw=passive_readback.inspect(rule,hdr,values,scores,warmup=60,threshold=.5,events=events,
                                     excluded=service['excluded'],grid=10)
        silent=sum(not scores['case'][t][2] for start in service['qualifying'] for t in range(start,start+10))
    else:
        cell=dict(warmup=60,end=3600,threshold=.5,events=events,excluded=service['excluded'],grid=10,
                  values=values,header=hdr)
        raw=fixed_study.adjudication(cell,scores,rule,False)
        active={row[0] for row in scores['case'] if row[2]>.5}
        silent=service['qualifying_s']-sum(1 for t in active if t//10*10 in service['qualifying'])
    arms=raw['arms']
    case=arms[1]
    check(case['consequential']==int(service['onset_s'] is not None),'Event class disagreement')
    row=dict(eligible=raw['eligible'],timely=bool(case['timely']) if case['consequential'] else None,
             false_starts=sum(x['false_starts'] for x in arms),occupied_clean_s=sum(x['occupied'] for x in arms),
             clean_s=sum(x['clean'] for x in arms),silent_s=silent,lead_s=case['leads'][0],
             reasons=raw['reasons'],scored=sum(x['valid'] for x in arms),score_sha256=identity(scores))
    check(row['scored']==ALLOWANCE['scored'] and 0<=silent<=service['qualifying_s'],'Incomplete monitoring')
    return row,raw
