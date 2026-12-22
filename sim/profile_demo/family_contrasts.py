"""Descriptive contrasts for the registered four water panels and reverse control.

Summary-only analysis. No solver, monitor, fitting, ranking or sampling model.
The organizer is responsible for authenticating the run and its native inputs.
"""
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import product
import json
import math
import re

PANELS = (('4',12.), ('3.97137',11.5), ('5',8.), ('3',16.))
LAYOUTS = tuple(product(('downstream','upstream'),(1,2),(1,2)))
MONITORS = ('rolling','inventory','candidate')
FACTORS = ('join','filters','outlets')
DIRECTIONS = {'join':'upstream minus downstream', 'filters':'two parallel filters minus one',
              'outlets':'two equal outlets minus one'}
METRICS = ('reference_l','case_l','excess_l','qualifying_s','onset_s','recovery_s')
MONITOR_FIELDS = ('eligible','timely','false_starts','occupied_clean_s','clean_s','silent_s','lead_s','reasons')
STATES = ('verified','withheld','failed')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def numeric(x):
    return type(x) in (int,float) and math.isfinite(x)


def integer(x,limit):
    return type(x) is int and 0 <= x <= limit


def validate(summary):
    require(summary['version']=='plantarena.water_family.report.v1' and summary['admitted'] is False and
            summary['formal_rank'] is None and re.fullmatch('[a-fA-F0-9]{64}',summary['plan_sha256']),
            'Missing unranked study identity')
    require(summary['roster']==list(MONITORS) and type(summary['rows']) is list and len(summary['rows'])==40,
            'Expected three registered rules, 32 layouts and eight controls')
    rows = summary['rows']
    for i,r in enumerate(rows):
        j = i if i<32 else 39-i
        flow,capacity = PANELS[j//8]
        spec = r['spec']
        require(r['id']==f'case_{i+1:03}' and r['status'] in STATES and spec['split']=='equal' and
                type(spec['filters']) is type(spec['outlets']) is int and
                tuple(spec[k] for k in FACTORS)==LAYOUTS[j%8] and numeric(spec['capacity_m3']) and
                spec['capacity_m3']==capacity and type(spec['demand_lps']) is str and
                re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,12})?',spec['demand_lps']) and
                Decimal(spec['demand_lps'])==Decimal(flow),'Unexpected panel, order or control')
        require(type(r['reasons']) is list and all(type(x) is str for x in r['reasons']),
                'Expected explicit dispositions')
        if r['status']!='verified':
            require(not r.get('monitors') and not r.get('series') and
                    all(r.get(k) is None for k in METRICS),'Unverified pair carries scores')
            continue
        require(r.get('public_group') is None or (type(r['public_group']) is str and r['public_group'].strip()),
                'Malformed public group')
        require(all(numeric(r[k]) for k in METRICS[:3]) and min(r['reference_l'],r['case_l'])>=0 and
                math.isclose(r['case_l']-r['reference_l'],r['excess_l'],rel_tol=1e-10,abs_tol=1e-8),
                'Inconsistent reported litres')
        require(integer(r['qualifying_s'],3540) and r['qualifying_s']%10==0 and
                (r['onset_s'] is not None)==bool(r['qualifying_s']) and
                (r['onset_s'] is None or (integer(r['onset_s'],3590) and r['onset_s']>=360)) and
                (r['recovery_s'] is None or (r['onset_s'] is not None and integer(r['recovery_s'],3580)
                 and r['recovery_s']>=max(1800,r['onset_s']))),'Invalid onset or recovery')
        require(set(r['monitors'])==set(MONITORS),'Missing monitor')
        for m in r['monitors'].values():
            require(type(m['eligible']) is bool and type(m['reasons']) is list and
                    all(type(reason) is str for reason in m['reasons']) and
                    m['eligible'] is (not m['reasons']) and integer(m['clean_s'],7080) and
                    integer(m['false_starts'],m['clean_s']) and integer(m['occupied_clean_s'],m['clean_s']) and
                    integer(m['silent_s'],r['qualifying_s']) and
                    (m['lead_s'] is None or numeric(m['lead_s'])) and
                    (m['timely'] is None or type(m['timely']) is bool),'Invalid monitor counts')
            if r['qualifying_s']:
                require(m['timely'] is (m['lead_s'] is not None and m['lead_s']>0),'Lead disagrees with timely flag')
            else:
                require(m['timely'] is None and m['lead_s'] is None and not m['eligible'],
                        'No qualifying event can earn credit')
        if 'series' in r:
            require(len(r['series'])==120 and all(len(v)==4 and v[0]==i*30 and all(map(numeric,v))
                    for i,v in enumerate(r['series'])),'Incomplete time series')
    coverage = summary.get('coverage',{})
    if 'scheduled' in coverage:
        counts = Counter(r['status'] for r in rows)
        require(coverage['scheduled']==40 and all(coverage.get(k,0)==counts[k] for k in STATES),
                'Coverage differs from registered rows')
    return rows


def recovery(row):
    if row['status']!='verified':
        return row['status']
    if row['onset_s'] is None:
        return 'no_event'
    return 'right_censored' if row['recovery_s'] is None else 'confirmed'


def warning(m):
    if m['timely'] is None:
        return 'no_event'
    lead = m['lead_s']
    if lead is None:
        return 'no_matched_alarm'
    return 'early' if lead>0 else ('at_onset' if lead==0 else 'late')


def delta(a,b):
    return None if a is None or b is None else b-a


def edges(rows):
    """Toggle one coordinate only. The order fixes the physical direction."""
    index = dict(zip(LAYOUTS,rows,strict=True))
    for axis,name in enumerate(FACTORS):
        for layout,a in index.items():
            if layout[axis]!=LAYOUTS[0][axis]:
                continue
            mate = list(layout)
            mate[axis] = LAYOUTS[-1][axis]
            b = index[tuple(mate)]
            verified = a['status']==b['status']=='verified'
            groups = [a.get('public_group'),b.get('public_group')]
            evidence = dict(factor=name,left=a['id'],right=b['id'],status=[a['status'],b['status']],
                            reasons=[a['reasons'],b['reasons']],recovery=[recovery(a),recovery(b)],
                            public_groups=groups,matched=verified,
                            public_changed=groups[0]!=groups[1] if verified and all(groups) else None,
                            delta=None,monitors={})
            if verified:
                changes = {key:delta(a[key],b[key]) for key in METRICS}
                changes['onset_to_recovery_s'] = (changes['recovery_s']-changes['onset_s']
                                                   if changes['recovery_s'] is not None else None)
                evidence['delta']=changes
                for rule in MONITORS:
                    x,y = a['monitors'][rule],b['monitors'][rule]
                    joint = x['eligible'] and y['eligible']
                    both = bool(a['qualifying_s'] and b['qualifying_s'])
                    evidence['monitors'][rule] = dict(
                        joint_eligible=joint,both_affected=both,
                        eligible=[x['eligible'],y['eligible']], timing=[warning(x),warning(y)],
                        timely=[x['timely'],y['timely']], reasons=[x['reasons'],y['reasons']],
                        timely_and_eligible=[v['eligible'] and v['timely'] is True for v in (x,y)],
                        delta_false_starts=y['false_starts']-x['false_starts'],
                        delta_clean_s=y['clean_s']-x['clean_s'],
                        delta_occupied_clean_s=y['occupied_clean_s']-x['occupied_clean_s'],
                        delta_lead_s=delta(x['lead_s'],y['lead_s']),
                        delta_silent_s=y['silent_s']-x['silent_s'] if both else None,
                        delta_silent_share=(y['silent_s']/b['qualifying_s']-x['silent_s']/a['qualifying_s']
                                            if both else None))
            yield evidence


def signs(items,get):
    """Retain raw edge counts and count unique ordered public group pairs once.

    Public equality does not imply identical private service. Distinct layout
    effects within a public pair may disagree, so record mixed signs explicitly.
    """
    raw = Counter()
    grouped = defaultdict(set)
    unknown = 0
    for edge in items:
        value = get(edge)
        if value is None:
            continue
        sign = 'positive' if value>0 else ('negative' if value<0 else 'zero')
        raw[sign]+=1
        key = tuple(edge['public_groups'])
        if all(key):
            grouped[key].add(sign)
        else:
            unknown+=1
    by_group = Counter(next(iter(v)) if len(v)==1 else 'mixed' for v in grouped.values())
    return dict(observed=sum(raw.values()),missing=len(items)-sum(raw.values()),
                layout_signs={k:raw[k] for k in ('negative','zero','positive')},
                ordered_public_pairs=len(grouped),same_input_groups=sum(a==b for a,b in grouped),
                ungrouped=unknown,public_pair_signs={k:by_group[k] for k in ('negative','zero','positive','mixed')})


def pair_counts(all_edges,factor):
    selected = [e for e in all_edges if e['factor']==factor]
    good = [e for e in selected if e['matched']]
    result = dict(direction=DIRECTIONS[factor],planned=len(selected),matched=len(good),
                  unavailable=len(selected)-len(good),
                  status_transitions=dict(Counter('/'.join(e['status']) for e in selected)),
                  recovery_transitions=dict(Counter('/'.join(e['recovery']) for e in good)),
                  equal_public_input=sum(e['public_changed'] is False for e in good),
                  unknown_public_input=sum(e['public_changed'] is None for e in good),
                  physical={k:signs(selected,lambda e:e['delta'][k] if e['matched'] else None)
                            for k in (*METRICS,'onset_to_recovery_s')},monitors={})
    for key in MONITORS:
        rows = [e['monitors'][key] for e in good]
        joint = [r for r in rows if r['joint_eligible']]
        comparable = [e for e in good if e['monitors'][key]['joint_eligible'] and e['public_changed'] is True]
        qualified = [x['monitors'][key] for x in comparable]
        turns = Counter('/'.join(r['timing']) for r in rows)
        result['monitors'][key] = dict(
            matched=len(rows),both_affected=sum(r['both_affected'] for r in rows),
            joint_eligible=len(joint),eligible_left_only=sum(r['eligible']==[True,False] for r in rows),
            eligible_right_only=sum(r['eligible']==[False,True] for r in rows),
            neither_eligible=sum(r['eligible']==[False,False] for r in rows),
            warning_transitions=dict(turns),eligible_distinct_input_edges=len(comparable),
            timely_both=sum(r['timely']==[True,True] for r in qualified),
            timely_left_only=sum(r['timely']==[True,False] for r in qualified),
            timely_right_only=sum(r['timely']==[False,True] for r in qualified),
            timely_neither=sum(r['timely']==[False,False] for r in qualified),
            exact_signs={k:signs(comparable,lambda e:e['monitors'][key]['delta_'+k]) for k in
                         ('lead_s','silent_s','silent_share','false_starts','occupied_clean_s','clean_s')})
    return result


def exposure(rows):
    good = [r for r in rows if r['status']=='verified']
    groups = Counter(r['public_group'] for r in good if r.get('public_group'))
    counts = Counter(r['status'] for r in rows)
    summary = dict(planned=len(rows),status={k:counts[k] for k in STATES},verified=len(good),
                   public_groups=len(groups),unidentified_public=len(good)-sum(groups.values()),
                   duplicate_public_rows=sum(groups.values())-len(groups),
                   recovery=dict(Counter(recovery(r) for r in good)),
                   affected=sum(r['onset_s'] is not None for r in good),monitors={})
    for name in MONITORS:
        all_m = [r['monitors'][name] for r in good]
        counts = Counter(warning(m) for m in all_m)
        summary['monitors'][name] = dict(eligible=sum(m['eligible'] for m in all_m),
            timely_eligible=sum(m['eligible'] and m['timely'] is True for m in all_m),
            warning=dict(counts),
            early_with_silent_seconds=sum(m['timely'] is True and m['silent_s']>0 for m in all_m),
            early_but_ineligible=sum(m['timely'] is True and not m['eligible'] for m in all_m),
            eligible_without_early_warning=sum(m['eligible'] and m['timely'] is not True for m in all_m))
    return summary


def repeat(a,b):
    comparable = a['status']==b['status']=='verified'
    same_inputs = (a.get('public_group')==b.get('public_group')
                   if comparable and a.get('public_group') and b.get('public_group') else None)
    outcomes = {k:a.get(k)==b.get(k) for k in (*METRICS,'series','electric_kwh','by_customer')
                if k in a or k in b} if comparable else None
    rules = {}
    if comparable:
        for key in MONITORS:
            x,y = a['monitors'][key],b['monitors'][key]
            fields = (*MONITOR_FIELDS,'scored','score_sha256')
            rules[key] = [k for k in fields if (k in x or k in y) and x.get(k)!=y.get(k)]
    return dict(initial=a['id'],reverse=b['id'],statuses=[a['status'],b['status']],
                status_match=a['status']==b['status'],reasons_match=a['reasons']==b['reasons'],
                comparable=comparable,public_group_match=same_inputs,outcome_fields_match=outcomes,
                changed_monitor_fields=rules if comparable else None,
                observed_match=(same_inputs is True and all(outcomes.values()) and not any(rules.values())
                                and a['reasons']==b['reasons']) if comparable and same_inputs is not None else None)


def analyze(summary: dict) -> dict:
    """Return structural sensitivity in native units and separate repeat diagnostics."""
    try:
        rows = validate(summary)
        panels = []
        all_edges = []
        for i,(flow,capacity) in enumerate(PANELS):
            panel = rows[i*8:i*8+8]
            matched = list(edges(panel))
            all_edges.extend(matched)
            panels.append(dict(panel=i+1,demand_lps=flow,capacity_m3=capacity,
                               ids=[r['id'] for r in panel],coverage=exposure(panel),contrasts=matched,
                               factors={k:pair_counts(matched,k) for k in FACTORS}))
        control = [repeat(rows[7-i],r) for i,r in enumerate(rows[32:])]
        result = dict(version='plantarena.water_family.contrasts.v1',plan_sha256=summary['plan_sha256'],
                      registered_rows=40,primary_coverage=exposure(rows[:32]),panels=panels,
                      pooled={k:pair_counts(all_edges,k) for k in FACTORS},
                      repeats=dict(planned=8,compared=sum(r['comparable'] for r in control),
                                   status_matches=sum(r['status_match'] for r in control),
                                   matches=sum(r['observed_match'] is True for r in control),
                                   disagreements=sum(r['observed_match'] is False for r in control),
                                   unavailable=sum(r['observed_match'] is None for r in control),rows=control),
                      scope=[
                          'Each contrast changes a single factor within a panel. A new path also changes conductance.',
                          'Planned counts include vetoes. Signs use exact reported differences, including numerical noise.',
                          'The pooled counts describe layouts. Shared public inputs and reused endpoints are not independent trials.',
                          'Each ordered input-group pair is counted once in public_pair_signs. Mixed signs remain explicit.',
                          'Warning categories include all matched layouts. Timely comparisons and rule signs require '
                          'eligibility on both sides and known, distinct public inputs. These counts confer no credit.',
                          'A positive lead is early, zero is at onset and negative is late. A missing matched alarm '
                          'does not establish that no later or already-active alarm existed.',
                          'Silent seconds are total duration in qualifying intervals without an active alarm. '
                          'A timely warning can precede substantial silence.',
                          'No-event and right-censored recovery times are undefined. Differences use observed endpoints only.',
                          'Reverse controls compare summary fields and never contribute to primary counts. '
                          'The organizer checks original files, runtime and receipt digests separately.'],
                      admitted=False,formal_rank=None)
        json.dumps(result,allow_nan=False)
        return result
    except (KeyError,TypeError,IndexError,OverflowError,AttributeError) as exc:
        raise ValueError('Malformed registered comparison') from exc
