"""Independent account of service below an essential storage tank.

The physical reader supplies the checked one-second observations and the
binary32 m3/s flow values, already converted from the native L/s report.
No solver, acquisition, controller or detector runs here. Meter k supplies
[k,k+1). Volume k is the state before that interval, including at k=360.
"""
from decimal import Decimal, localcontext
import math
import re

from .family_service_review import _labels, _litres, _samples, require


ROLES=('reference','case')
BACKEND='water.epanet23_gravity@0.1.0'


def _pair(spec,arms):
    require(type(spec) is dict and set(spec)=={'layout','outlets','capacity_m3','demand_lps','split'}
            and type(spec['outlets']) is int and spec['outlets'] in (1,2)
            and spec['layout'] in ('direct','trunk') and spec['split']=='equal'
            and (spec['layout']=='direct' or spec['outlets']==2)
            and type(spec['capacity_m3']) is float and 10.<=spec['capacity_m3']<=16.,
            'Unsupported essential-storage layout or capacity')
    text=spec['demand_lps']
    require(type(text) is str and len(text)<=8 and re.fullmatch(r'[0-9]+(?:\.[0-9]{0,6})?',text)
            and Decimal('3.75')<=Decimal(text)<=5,'Invalid total flow in L/s')
    names=('CUSTOMER','CUSTOMER2')[:spec['outlets']]
    with localcontext() as ctx:
        ctx.prec=32
        per_outlet=Decimal(text)/len(names)
        demand=float(per_outlet/1000)
    nodes=3+len(names)+int(spec['layout']=='trunk')
    counts=dict(node_count=nodes,link_count=nodes-1,endpoints=3601,observations=3600,scored_seconds=3540)
    require(type(arms) is dict and set(arms)==set(ROLES),'Expected exactly two reviewed arms')
    for name in ROLES:
        arm=arms[name]
        require(type(arm) is dict and arm['valid'] is True and arm['reasons']==[]
                and arm['standby'] is (name=='case') and arm.get('backend',BACKEND)==BACKEND
                and arm.get('status','verified')=='verified','Withheld, invalid or reversed hydraulic arm')
        metrics=arm['metrics']
        require(type(metrics) is dict and all(type(metrics[k]) is int and metrics[k]==n for k,n in counts.items())
                and metrics['layout']==spec['layout'] and metrics['capacity_m3']==spec['capacity_m3']
                and metrics['demand_lps']==float(text),'Unexpected equipment, clock or total demand')
        flows=arm['delivery_m3_s']
        require(type(flows) is dict and type(metrics['customers']) is dict
                and set(flows)==set(metrics['customers'])==set(names),'Changed customer set')
        storage=arm['observations_m3']
        _samples(storage)
        require(0<=min(storage) and max(storage)<=spec['capacity_m3'],'Storage outside vessel')
        for key in names:
            _samples(flows[key])
            require(metrics['customers'][key]['demand_lps']==float(per_outlet),
                    'Incorrect customer demand split')
            # This gross units check catches an L/s stream supplied in place of m³/s.
            # The independent hydraulic reader enforces tighter per-branch limits.
            require(0<=min(flows[key]) and max(flows[key])<=.005001,
                    'Expected a nonnegative m3/s stream within the total service envelope')
    ref,case=(arms[k] for k in ROLES)
    prefix=ref['metrics']['pre_standby_sha256']
    require(type(prefix) is str and re.fullmatch(r'[0-9a-f]{64}',prefix)
            and case['metrics']['pre_standby_sha256']==prefix,'Unmatched hydraulic prefix')
    require(ref['observations_m3'][:361]==case['observations_m3'][:361]
            and all(ref['delivery_m3_s'][k][:360]==case['delivery_m3_s'][k][:360] for k in names),
            'Storage or outlet service differed before standby')
    return names,demand


def outcome(spec,arms):
    """Return private matched service metrics. The caller binds receipts and raw files."""
    try:
        names,rate=_pair(spec,arms)
        target=math.fsum([rate]*10)
        # First integrate at one outlet, then clip. A surplus at a different
        # customer or in a different bin cannot compensate the shortage.
        components={name:([],[]) for name in names}
        totals=[]
        for t in range(60,3600,10):
            pair=[]
            for i,role in enumerate(ROLES):
                streams=arms[role]['delivery_m3_s']
                for key in names:
                    received=math.fsum(streams[key][t:t+10])
                    components[key][i].append(max(0.,target-received))
                pair.append(math.fsum(components[key][i][-1] for key in names))
            totals.append(pair)
        delta=[0.]*6+[y-x for x,y in totals]
        series=[]
        for t in range(0,3600,30):
            mean=[math.fsum(arms[k]['observations_m3'][t:t+30])/30 for k in ROLES]
            series.append([t,*mean,1000*math.fsum(delta[t//10:t//10+3])])
        return dict(**_litres(*zip(*totals)),**_labels(totals),series=series,
                    by_customer={key:_litres(*parts) for key,parts in components.items()})
    except (ArithmeticError,TypeError,KeyError,IndexError) as exc:
        raise ValueError('Malformed gravity service evidence: '+str(exc)) from exc
