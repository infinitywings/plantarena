"""Cross-lineage and matched outlet comparisons on reviewed records only.

The cross-lineage comparison uses equal-demand, equal-capacity siblings.
No claim of isolation, field safety, or causal effects across lineages.
"""
from __future__ import annotations

from collections import Counter
import math
from pathlib import Path
from . import gravity_cells, boundary_sources, boundary_policy
from .study_fairness import check, read, digest, identity
from .guided_handoff import same

NEW=('6f6ed33c223ce075b331f09582196fc6ee837e55e1cf22aec741a0aa70748356',
     '13c47fbc98d49dd926b16c8be18087867d4946dda8fd5fd51871210ea2c59aa9')
SPLIT=('63399698e2d6ae053e87a6b54c40019725a5391f758f3f9c9e57b892f52eb893',
       '2c71fa4e666ab19ed648a33e2e19dc6e0ad33b01fc0f7a51c5416c6a0e67db81')


def topology(graph):
    """A required vertex on every source-to-tap path survives relabeling."""
    nodes={v['id']:v for v in graph['nodes']}
    sources={k for k,v in nodes.items() if v['kind']=='reservoir'}
    taps={k for k,v in nodes.items() if v['kind']=='customer'}
    stores={k for k,v in nodes.items() if v['kind']=='tank'}
    check(sources and taps and len(stores)==1 and len(nodes)==len(graph['nodes']),'Ambiguous material roles')
    def connected(omit):
        reached=sources.copy()
        for _ in nodes:
            active={link['to'] for link in graph['links'] if link['from'] in reached and link['to'] not in omit}
            if active<=reached:
                break
            reached.update(active)
        return reached & taps
    check(connected(set())==taps,'Unreachable customer')
    remaining=connected(stores)
    return dict(sources=len(sources),customers=len(taps),edges=len(graph['links']),nodes=len(nodes),
                reachable_without_tank=len(remaining),tank_required=not remaining)


def monitor_summary(rows,tag):
    entries=[v['monitors'][tag] for v in rows]
    affected=[v for v in entries if v['timely'] is not None]
    return dict(scored=sum(v['scored'] for v in entries),affected=len(affected),
                eligible=sum(v['eligible'] for v in entries),timely=sum(v['timely'] for v in affected),
                timely_eligible=sum(v['eligible'] and v['timely'] for v in affected),
                clean_seconds=sum(v['clean_s'] for v in entries),
                occupied_clean_seconds=sum(v['occupied_clean_s'] for v in entries),
                false_starts=sum(v['false_starts'] for v in entries),
                silent_seconds=sum(v['silent_s'] for v in entries),
                qualifying_seconds=sum(v['qualifying_s'] for v in rows))


def mechanism(values,scale,onset):
    check(type(scale) is float and len(values)==3600 and 60<=onset<3600,'Invalid measurement horizon')
    threshold=.005*scale
    deltas=[(t,values[t-20]-values[t]) for t in range(20,3600)]
    large=next((t for t,delta in deltas if delta>threshold),None)
    low=next((t for t,v in enumerate(values) if v<.45*scale),None)
    first=min([v for v in (large,low) if v is not None],default=None)
    return dict(drop_threshold_m3=threshold,max_pre_onset_drop_m3=max(d for t,d in deltas if t<onset),
                first_drop_s=large,first_below_s=low,first_alarm_s=first,
                delay_after_onset_s=None if first is None else first-onset)


def pairs(rows):
    contrasts=[]
    check(len(rows)==24,'Full primary panel required')
    for idx in range(0,len(rows),3):
        a,b,d=rows[idx:idx+3]
        check([(r['spec']['layout'],r['spec']['outlets']) for r in (a,b,d)]==
              [('direct',1),('direct',2),('trunk',2)],'Unexpected panel order')
        check(len({(r['spec']['capacity_m3'],r['spec']['demand_lps']) for r in (a,b,d)})==1,
              'Unmatched operating point')
        row=dict(ids=[r['id'] for r in (a,b,d)],capacity_m3=a['spec']['capacity_m3'],
                 demand_lps=a['spec']['demand_lps'],statuses=[r['status'] for r in (a,b,d)])
        def delta(x,y,key):
            return y[key]-x[key] if all(v['status']=='verified' and v[key] is not None for v in (x,y)) else None
        row.update(second_outlet_minus_one_l=delta(a,b,'excess_l'),trunk_minus_direct_l=delta(b,d,'excess_l'),
                   onset_shift_s=delta(b,d,'onset_s'),recovery_shift_s=delta(b,d,'recovery_s'),
                   confirmed=[v.get('recovery_s') is not None for v in (a,b,d)])
        contrasts.append(row)
    return contrasts


def compare(folder,prior):
    folder,prior=Path(folder),Path(prior)
    new=gravity_cells.load(folder,*NEW)
    old=boundary_sources.load(prior,*SPLIT)
    check(len(old)==32 and len(new)==24,'Needed original primary rows')
    separate=boundary_policy.partition(old,new)
    check(not separate['shared_lineages'],'Two physical lineages required')
    current=read(folder/'plan.json')
    legacy=read(prior/'plan.json')
    rows=read(folder/'summary.json')['rows'][:24]
    fixed=read(prior/'summary.json')['rows'][:32]
    common_rules=[k for k,v in current['rules'].items() if legacy['rules'].get(k)==v]
    check(common_rules==['rolling','inventory'],'The prior guest is a different detector')
    mechanisms=[]
    contrast=[]
    hold=[]
    ids=set()
    valid=[]
    repeats=0
    for i,(r,source) in enumerate(zip(rows,new,strict=True)):
        a,b=current['order'][i]
        cell=current['panels'][a]['cells'][b]
        check(topology(cell['graph'])['tank_required'],'Bypass in gravity network')
        check(source['status']==r['status'],'Different disposition')
        if r['status']!='verified':
            continue
        valid.append(r)
        same(source['physical'],{k:r[k] for k in source['physical']},'recorded service')
        check(r['public_group']==identity([source['header'],source['values']]),'Changed observation')
        repeats+=int(r['public_group'] in ids)
        ids.add(r['public_group'])
        m=read(folder/r['id']/'physics.json')
        for role in ('reference','case'):
            hold.append(m[role])
        if r['onset_s'] is not None:
            example=mechanism(source['values']['case'],r['spec']['capacity_m3'],r['onset_s'])
            starts=read(folder/r['id']/'candidate.json')['metrics']['arms'][1]['starts']
            check((starts[0] if starts else None)==example['first_alarm_s'],'Participant timing disagreement')
            mechanisms.append(dict(id=r['id'],**example))
    for prior_no in (2,10,26):
        a,b=legacy['order'][prior_no-1]
        original=legacy['panels'][a]['cells'][b]
        r=fixed[prior_no-1]
        control=topology(original['graph'])
        check(not control['tank_required'] and control['reachable_without_tank']==2,
              'Original bypass incorrectly identified')
        candidates=[v for v in valid if v['spec']['outlets']==2 and v['spec']['layout']=='direct'
                    and all(v['spec'][k]==r['spec'][k] for k in ('capacity_m3','demand_lps'))]
        check(len(candidates)<=1,'Ambiguous equal-load match')
        row=dict(prior=r['id'],scope='Descriptive only. Reserve, control and storage path differ.',
                 original=control,matched=bool(candidates))
        if candidates:
            other=candidates[0]
            row.update(current=other['id'],prior_excess_l=r['excess_l'],current_excess_l=other['excess_l'],
                       prior_recovery_s=r['recovery_s'],current_recovery_s=other['recovery_s'],
                       common_rule_evidence={k:[v['monitors'][k] for v in (r,other)] for k in common_rules})
        else:
            row['reason']='No same-load primary direct pair'
        contrast.append(row)
    check(all(digest(d/n)==v for d,pins in [(folder,NEW),(prior,SPLIT)]
              for n,v in zip(('plan.json','receipt.json'),pins,strict=True)),'Receipts changed')
    return dict(version='plantarena.gravity.comparison.v1',sources=[list(NEW),list(SPLIT)],common_rules=common_rules,
                coverage=dict(Counter(r['status'] for r in rows)),distinct_public_pairs=len(ids),
                repeated_primary_observations=repeats,structural_separation=separate,
                configurations=pairs(rows),controls=contrast,guest_mechanism=mechanisms,
                monitors={k:monitor_summary(valid,k) for k in current['rules']},
                peak_physics={k:max(abs(v[k]) for v in hold) for k in
                              ['direct_peak_lps','binary_peak_lps','tank_residual_m3','global_residual_m3',
                               'velocity_m_s','pump_curve_m','pipe_law_m']},
                levels_m=[min(v['level_limits_m'][0] for v in hold),max(v['level_limits_m'][1] for v in hold)],
                confirmed_recovery=sum(v['recovery_s'] is not None for v in valid),
                admitted=False,formal_rank=None,held_out=False,field_validated=False)
