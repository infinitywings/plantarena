"""Independent fixed-grid water service readback from verified hydraulic arms.

No solver, actor or producer is used. Flow samples describe [t,t+1). The
tank reading at t=360 is still the common state before the first outage
interval. Credited demand and shortage begin at t=60, including both arms.
"""
from __future__ import annotations

from decimal import Decimal, localcontext
import math
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _samples(values):
    require(type(values) is list and len(values)==3600 and
            all(type(x) in (float,int) and math.isfinite(x) for x in values),
            'Expected 3,600 finite samples')


def _controls(spec, arms):
    require(type(spec) is dict and set(spec)=={'filters','outlets','join','capacity_m3','demand_lps','split'}
            and type(spec['outlets']) is int and spec['outlets'] in (1,2)
            and type(spec['filters']) is int and spec['filters'] in (1,2)
            and spec['join'] in ('downstream','upstream') and spec['split']=='equal'
            and type(spec['capacity_m3']) is float and 8<=spec['capacity_m3']<=16,
            'Invalid service specification')
    text=spec['demand_lps']
    require(type(text) is str and len(text)<=16 and re.fullmatch(r'[0-9]+(?:\.[0-9]*)?',text)
            and 2<=Decimal(text)<=6,'Invalid total service demand')
    names=('CUSTOMER','CUSTOMER2')[:spec['outlets']]
    with localcontext() as ctx:
        ctx.prec=32
        rate=Decimal(text)
        require(rate*10**10==(rate*10**10).to_integral_value(),'Excess demand precision')
        request=float(rate/(1000*len(names)))
    require(type(arms) is dict and set(arms)=={'reference','case'},'Expected the matched pair')
    for key in ('reference','case'):
        arm=arms[key]
        require(type(arm) is dict and arm.get('valid') is True and arm.get('reasons')==[]
                and arm.get('standby') is (key=='case'),'Invalid, withheld or reversed arm')
        metrics=arm['metrics']
        require(metrics['endpoints']==3601 and metrics['observations']==3600
                and metrics['capacity_m3']==spec['capacity_m3'] and metrics['demand_lps']==float(rate)
                and metrics['node_count']==6+len(names) and metrics['link_count']==5+spec['filters']+len(names),
                'Mismatched hydraulic design or time base')
        require(set(arm['delivery_m3_s'])==set(names) and set(metrics['customers'])==set(names),
                'Missing or additional customer')
        _samples(arm['observations_m3'])
        for name in names:
            data=arm['delivery_m3_s'][name]
            _samples(data)
            require(min(data)>=0 and metrics['customers'][name]['demand_lps']==float(rate/len(names)),
                    'Negative delivery or unregistered demand split')
    a,b=arms['reference'],arms['case']
    prefix=a['metrics']['pre_standby_sha256']
    require(type(prefix) is str and re.fullmatch('[0-9a-f]{64}',prefix)
            and prefix==b['metrics']['pre_standby_sha256'],'Unmatched binary hydraulic prefix')
    require(a['observations_m3'][:361]==b['observations_m3'][:361]
            and all(a['delivery_m3_s'][k][:360]==b['delivery_m3_s'][k][:360] for k in names),
            'Storage or service changed before the first treatment interval')
    return names,request


def _litres(a,b):
    ref=1000*math.fsum(a)
    case=1000*math.fsum(b)
    return dict(reference_l=ref,case_l=case,excess_l=case-ref)


def _labels(totals):
    """Qualify whole bins at 0.1 L and retain the first two-bin clear dwell."""
    excluded=[]
    qualified=[]
    for t,(a,b) in zip(range(60,3600,10),totals,strict=True):
        if a>=.0001:
            excluded.append([t,t+10])
        if b-a>=.0001:
            qualified.append(t)
    onset=qualified[0] if qualified else None
    impaired=set(qualified)
    clear=next((t for t in range(max(1800,onset or 1800),3590,10)
                if t not in impaired and t+10 not in impaired),None)
    return dict(onset_s=onset,recovery_s=clear if onset is not None else None,clear_s=clear,
                qualifying_s=10*len(qualified),qualifying=qualified,excluded=excluded)


def outcome(spec, arms):
    """Recompute private service labels and a 30-second storage summary.

    Preconditions: the organizer has bound each reviewed hydraulic receipt to
    this spec. No alarm scores, eligibility, ranking or source files enter here.
    """
    try:
        names,request=_controls(spec,arms)
        expected=math.fsum([request]*10)
        totals=[]
        components={k:([],[]) for k in names}
        for t in range(60,3600,10):
            pair=[]
            for index,arm in enumerate(('reference','case')):
                flows=arms[arm]['delivery_m3_s']
                deficits=[]
                for name in names:
                    # A surplus at one tap cannot offset a shortage at another.
                    missing=max(0.,expected-math.fsum(flows[name][t:t+10]))
                    components[name][index].append(missing)
                    deficits.append(missing)
                pair.append(math.fsum(deficits))
            totals.append(pair)
        ref,case=zip(*totals)
        by_customer={k:_litres(*pair) for k,pair in components.items()}
        deltas=[0.]*6+[b-a for a,b in totals]
        summary=[]
        for t in range(0,3600,30):
            stock=[math.fsum(arms[k]['observations_m3'][t:t+30])/30 for k in ('reference','case')]
            summary.append([t,*stock,1000*math.fsum(deltas[t//10:t//10+3])])
        return dict(**_litres(ref,case),**_labels(totals),by_customer=by_customer,series=summary)
    except (ArithmeticError,KeyError,TypeError,IndexError) as exc:
        raise ValueError('Malformed paired hydraulic readback: '+str(exc)) from exc
