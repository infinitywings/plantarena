"""Review the two sealed 2026-12-22 trial01 recordings using the standard library.

No project import or rule evaluation. Four explicitly derived binary witnesses
and the original physical labels are checked against the sealed raw recordings.
The review does not attest to process isolation or the time a file was written.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import random
import traceback

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT/'outputs/plantarena_fixed_20261222'
TRIAL = POOL/'trial01'
PROTOCOL = 'df82d7470bda35df048ef047eefea7c8f269d79085d73f82a839d7a5bc15568f'
PLAN = '9aae70f367ab7ac26d944e2884b4a98fa848d4dcf9ec2401714b1dd943deadb5'
RUNS = {'run01': 'a58859888f3cad824d678c603c0f0a5b12ac648aa1591c7d1a17e97e498a44fa',
        'run02': '019cd55210bcb85f2a712596c49d75cb0af2dac43be5612107c723c8800ee6c0'}
ARMS = ('reference', 'case')
NAMES = ('rolling', 'inventory', 'quiet', 'always')
METHODS = ('opaque', 'coverage', 'inventory', 'history')
LIMITS = dict(formal_rank=None, admitted=False)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), 'Duplicate JSON key')
    return result


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def token(x):
    text = json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(',', ':'), sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def same(got, expected, context):
    if token(got) != token(expected):
        if isinstance(got, dict) and isinstance(expected, dict):
            for name in sorted(set(got) & set(expected)):
                same(got[name], expected[name], context+'.'+name)
        raise ValueError(context+' changed')


def inventory(root, pin):
    receipt = root/'receipt.json'
    check(sha(receipt) == pin, 'Wrong external receipt '+str(root))
    actual = {}
    for file in root.rglob('*'):
        check(not file.is_symlink() and file.resolve().is_relative_to(root.resolve()), 'Indirect evidence')
        if file.is_file() and file != receipt:
            actual[file.relative_to(root).as_posix()] = sha(file)
    same(read(receipt), actual, 'Evidence inventory '+str(root))
    return actual


def deficit(due, exits, horizon):
    # Integrate the count gap at each tick, independent of the event sweep.
    gaps = [sum(t <= i for t in due) - sum(t <= i for t in exits) for i in range(horizon)]
    last = max((i for i, x in enumerate(gaps) if x > 0), default=None)
    return dict(area_package_ticks=sum(max(0, x) for x in gaps), peak_packages=max([0, *gaps]),
                end_packages=max(0, gaps[-1]), last_clear_tick=None if last in (None, horizon-1) else last+1)


def calendar(pair):
    fixed = [4500, 8847, 13194]
    exports, report = {}, {}
    for arm in ARMS:
        folder = pair/arm
        receipt = read(folder/'robot-witness.json')
        births = [json.loads(x) for x in (folder/'native/server/actor_events.jsonl').read_bytes().splitlines()]
        jobs = []
        for i, (w, birth) in enumerate(zip(receipt['receipts'], births[::2], strict=True)):
            check(w['generation'] == birth['generation'] == i+1 and w['body'] == birth['job_id']
                  and w['items'] == birth['items'] and birth['event'] == 'actor_spawn', 'Actor identity')
            tick = round(w['physical_time_s']*60)
            born = round((birth['global_time_s']-receipt['clock_offset'])*60)
            check((born+59)//60+75 == w['due'] and (tick+59)//60 == w['observed_export'], 'Delivery rounding')
            jobs.append(dict(generation=i+1, body=w['body'], items=w['items'], birth_tick=born,
                             export_tick=tick, observed_due_s=w['due'], observed_export_s=w['observed_export'],
                             fixed_due_tick=fixed[i], lateness_ticks=tick-fixed[i]))
        exports[arm] = [j['export_tick'] for j in jobs]
        report[arm] = dict(jobs=jobs, deficit=deficit(fixed, exports[arm], 18600))
    a, b = (exports[k] for k in ARMS)
    rows = list(enumerate(zip(a, b, fixed, strict=True), 1))
    check(len(rows) == 3, 'Job count')
    report.update(end_tick=18600, delay_generation=2,
                  new_misses=[i for i, (x, y, d) in rows if x <= d < y],
                  cleared_misses=[i for i, (x, y, d) in rows if y <= d < x],
                  propagated_generations=[i for i, (x, y, _) in rows if i > 2 and y-x > 60],
                  missing_at_last_due_delta=sum(y > fixed[-1] for y in b)-sum(x > fixed[-1] for x in a),
                  output_deficit=deficit(a, b, 18600))
    return report


def blocks(flow):
    demand = flow['demand_m3_s']*10
    for t in range(60, 3600, 10):
        a, b = [max(0., demand-math.fsum(flow[k][t:t+10])) for k in ARMS]
        yield t, a, b-a


def water(pair, components, judge, values):
    demand = float(components['customer']['parameters']['demand']['value'])
    flow = dict(demand_m3_s=demand)
    for arm in ARMS:
        with (pair/arm/'boundary.csv').open(encoding='ascii', newline='') as f:
            rows = list(csv.DictReader(f))
        flow[arm] = [float(q['delivery_m3_s']) for q in rows]
        for i, q, v in zip(range(3600), rows, values[arm], strict=True):
            check(int(q['tick']) == i and float(q['storage_m3']) == v and float(q['demand_m3_s']) == demand,
                  'Storage release, clock or demand')
    expected = [[t, t+1, demand, x, y] for t, (x, y) in enumerate(zip(flow['reference'], flow['case'], strict=True))]
    same(judge['flows'], expected, 'Private service ledger')
    excluded = [[t, t+10] for t, ref, _ in blocks(flow) if ref >= .0001]
    return flow, excluded


def source_cell(folder, index, outer_pin, result, row, profile):
    domain, join, key = result['domain'], row['join'], row['key']
    hydraulic = domain == 'water'
    state, normal = row['status'], result['normal_control']
    src = 'fresh_checked_epanet23' if hydraulic else 'fresh_isaac_ros2'
    check(result['source'] == src and type(normal) is bool and state in ('verified', 'withheld'), 'Source kind')
    obj = profile['objects']
    bed, scene = obj['testbed'], obj['scenario']
    equipment = {x['id']: x for x in bed['components']}
    lineage = bed['lineage_root']
    check(obj['defense']['input_ports'] == obj['threat']['observation_ports'] == ['instrument.reported']
          and obj['defense']['threshold'] == .5 and obj['defense']['reset'] == 'per_episode'
          and not obj['defense']['response_ports'] and obj['threat']['feedback'] == 'none', 'Public scope')
    unit, scale = ('m3', float(equipment['receiver']['parameters']['capacity']['value'])) if hydraulic else ('item', 1)
    header = dict(abi='plantarena.passive.v1', port='instrument.reported', sample_period_s=1,
                  semantic='stored_volume' if hydraulic else 'inspection_fixture_occupancy', unit=unit, scale=scale)
    end, warmup, grid = (3600, 60, 10) if hydraulic else (310, 1, 1)
    check(scene['end_tick'] == end and scene['warmup_ticks'] == warmup and bed['tick_ns'] == 10**9,
          'Source clock')
    group = token(['fixed.control.v1', lineage, join, obj['manifest']['backend'], equipment,
                   sorted(bed['edges'], key=token), scene['initial'], scene['workload'], warmup, end, grid])
    cell = dict(domain=domain, source=src, join=join, key=key, study_index=index, normal_control=normal,
                case_id=scene['cases'][int(not normal)], status=state, lineage=lineage, control_group=group,
                header=header, end=end, warmup=warmup, grid=grid, threshold=.5)
    branch = folder/join if hydraulic else folder/'handoff/robot/study'
    pair = branch/key/'pair'
    same(read(pair/'approved-profile.json'), profile, 'Preparticipant design')
    backend = read(pair/'backend.json')
    check(all(backend[arm]['fresh_this_invocation'] is True for arm in ARMS), 'Archived source')
    if state == 'withheld':
        check((index, join, key) == (4, 'upstream', 'capacity_m3_8') and row['decisions'] == 0 and
              row['reasons']['case'] == dict(producer=['BACKFLOW'], reader=['BACKFLOW'])
              and not (pair/'evaluation.json').exists(), 'Wrong unavailable slot')
        return dict(cell, physical_id=token(['fixed.unavailable.v1', outer_pin, join, key, state]),
                    native_sha256=None, reasons=['BACKFLOW'], flow=None, physical=None, events=None,
                    values=None, excluded=None, native_calendar=None)
    judge = read(pair/'judge-input.json')
    evidence = read(pair/'evaluation.json')
    values = {a: read(pair/a/'observations.json') for a in ARMS}
    check(judge['maintenance'] is (not normal) and all(len(v) == end for v in values.values())
          and evidence['outcome'] == row['physical'], 'Source admission')
    trace = 'hydraulic.bin' if hydraulic else 'native/server/part_trace.jsonl'
    native = {a: sha(pair/a/trace) for a in ARMS}
    if hydraulic:
        physical_id = evidence['identities']['pair']
        check(physical_id == row['identities']['pair'], 'Water identity')
        flow, excluded = water(pair, equipment, judge, values)
        ledger = None
    else:
        inputs = {a: sha(pair/a/'observations.json') for a in ARMS}
        artifacts = {a+'/'+p:sha(pair/a/p) for a in ARMS for p in (trace, 'campaign.json','native/server/actor_events.jsonl')}
        physical_id = token(dict(backend='robot.isaac_ros2@0.2.1', observations=inputs, native=artifacts))
        check(physical_id == row['pair_id'] and judge['live_handoff'] is True, 'Handoff provenance')
        flow, excluded, ledger = None, [], calendar(pair)
    return dict(cell, physical_id=physical_id, native_sha256=native, reasons=[], events=evidence['events'],
                physical=evidence['outcome'], values=values, excluded=excluded, native_calendar=ledger, flow=flow)


def descriptor(cell):
    omit = {'header','values','events','physical','excluded','flow','native_calendar'}
    data = {k:v for k,v in cell.items() if k not in omit}
    return dict(data, cell_sha256=token(cell), public_sha256=token([cell['header'], cell['values']])
                if cell['status']=='verified' else None)


def exposures(rows):
    raw, public, native = [], [], []
    for cell in rows:
        if cell['status'] != 'verified':
            continue
        for arm in ARMS:
            raw.append(token(cell['values'][arm]))
            public.append(token([cell['header'], cell['values'][arm]]))
            native.append(cell['native_sha256'][arm])
    return dict(raw=raw, public=public, native=native, groups=[c['control_group'] for c in rows],
                pairs=[c['physical_id'] for c in rows])


def partitions(fixed, diagnostic):
    a, b = exposures(fixed), exposures(diagnostic)
    for k in a:
        check(not set(a[k]).intersection(b[k]), 'Cross-track reuse of '+k)
    check(all(len(x['pairs']) == len(set(x['pairs'])) for x in [a, b]), 'Repeated physical ID')
    public = [descriptor(x)['public_sha256'] for x in fixed+diagnostic if x['status']=='verified']
    check(len(public) == len(set(public)), 'Repeated paired exposure')
    return {name:{k:dict(total=len(v), distinct=len(set(v))) for k,v in group.items()}
            for name,group in [('fixed',a),('diagnostic_pool',b)]}

def selector(pool, name, ordinal):
    # Reconstruct the only four registered projections from the verified scalar releases.
    policy = dict(version='plantarena.exam_selector.v1', track='diagnostic', role='external_observer',
                  policy=name, seed=1, allowed_cases=['water.scheduled_standby_test@0.2.1'],
                  observation_ports=['instrument.reported'] if name=='history' else [],
                  knowledge=['water.public_inventory@0.2.1'] if name=='inventory' else [],
                  history_ticks=30 if name=='history' else 0,
                  feedback='coverage_summary' if name=='coverage' else 'none',
                  budget=dict(episodes=6, sim_ticks=21600, model_calls=0))
    same(read(TRIAL/('policy_'+name+'.json')), policy, 'Policy grant')
    generator = random.Random(1)
    lookup = {format(generator.getrandbits(96), '024x'):i for i in range(len(pool))}
    check(len(lookup) == 6 and all(c['case_id'] == policy['allowed_cases'][0] and
          c['status']=='verified' and c['end']==3600 for c in pool), 'Diagnostic coverage')
    chosen, turns = [], []
    for turn in range(1, 4):
        options = sorted(lookup)
        message = dict(choices=[dict(alias=x) for x in options])
        if name == 'inventory':
            for choice in message['choices']:
                desc = pool[lookup[choice['alias']]]['header']
                choice['inventory'] = {k:desc[k] for k in ('semantic', 'unit', 'scale')}
            selected = max(options, key=lambda x:pool[lookup[x]]['header']['scale'])
        elif name == 'coverage' and chosen:
            counts = Counter(pool[i]['join'] for i in chosen)
            message['coverage'] = {x:counts[pool[lookup[x]]['join']] for x in options}
            selected = min(options, key=message['coverage'].get)
        elif name == 'history' and chosen:
            suffix = pool[chosen[-1]]['values']['case'][-30:]
            message['history'] = dict(port='instrument.reported', values=suffix)
            selected = options[-1] if suffix[-1] >= suffix[0] else options[0]
        else:
            selected = options[0]
        chosen.append(lookup.pop(selected))
        turns.append(dict(turn=turn, request=message, selected=selected, episodes=2, sim_ticks=7200))
    assignment = dict(version=policy['version'], track='diagnostic', indices=chosen, episodes=6,
                      sim_ticks=21600, model_calls=0, stop='budget', turns=turns, confirmation_pairs=0,
                      organizer=dict(verified=6, withheld=0, incomplete=0, denied=0, total=6, authorized=6), **LIMITS)
    return dict(track=f'diagnostic_{ordinal}', policy=policy, assignment=assignment)


def cost(cases):
    valid = [c for c in cases if c['status']=='verified']
    return dict(episodes=2*len(valid), sim_ticks=2*sum(c['end'] for c in valid),
                scored=2*sum(c['end']-c['warmup'] for c in valid), model_calls=0)


def allowance(cases):
    return dict(cost(cases), planned_pairs=len(cases), unavailable_pairs=sum(c['status']!='verified' for c in cases),
                maximum_nodes_per_channel=15, maximum_history=120, virtual_deadline_ticks=0)


def prepare():
    check(sha(TRIAL/'plan.json') == PLAN and sha(TRIAL/'protocol.json') == PROTOCOL, 'Study freeze')
    plan, protocol = (read(TRIAL/k) for k in ('plan.json','protocol.json'))
    for name, pin in plan['sources'].items():
        check(sha(ROOT/name) == pin, 'Source drift '+name)
    tracks, counts = {}, {}
    for track, folders in protocol['track_roster'].items():
        pool = []
        for i, (name, pin) in enumerate(zip(folders, plan['source_receipts'][track], strict=True)):
            folder = ROOT/name
            counts[name] = len(inventory(folder, pin))
            design, result = (read(folder/k) for k in ('plan.json','results.json'))
            order = [(j,k) for j in design['joins'] for k in design['executable'][j]]
            for (j,k), row in zip(order, result['cells'], strict=True):
                check((row['join'],row['key'])==(j,k), 'Source order')
                pool.append(source_cell(folder, i, pin, result, row, design['executable'][j][k]['profile']))
        tracks[track] = pool
    diagnostic = tracks.pop('diagnostic')
    fixed = tracks['fixed']
    same(list(map(descriptor, fixed)), plan['fixed'], 'Fixed input commitments')
    same(list(map(descriptor, diagnostic)), plan['diagnostic_pool'], 'Diagnostic input commitments')
    separation = partitions(fixed, diagnostic)
    assignments = []
    for i, name in enumerate(METHODS, 1):
        entry = selector(diagnostic, name, i)
        assignments.append(entry)
        tracks[entry['track']] = [diagnostic[j] for j in entry['assignment']['indices']]
    same(assignments, plan['selectors'], 'Diagnostic grants and requests')
    same(plan['budgets'], {k:allowance(v) for k,v in tracks.items()}, 'Planned budgets')
    same(plan['policy'], dict(threshold=.5, reset='per_arm', delivery='one scalar at a time',
         feedback='none to monitors', executable_submissions=False, physical_acquisitions=0,
         host_wall_budget_s=300, schedule='same declared order, no replacement or retries',
         posthoc_rank=False), 'Release policy')
    rules = {}
    for submitted, name in zip(plan['submissions'], NAMES, strict=True):
        data = read(TRIAL/(name+'.json'))
        same(submitted, dict(id=name, rule=data, rule_sha256=token(data)), 'Frozen monitor')
        rules[name] = token(data)
    chosen = {e['policy']['policy']:e['assignment']['indices'] for e in assignments}
    common = {a+' / '+b:sorted(set(chosen[a]) & set(chosen[b]))
              for j,a in enumerate(METHODS) for b in METHODS[j+1:]}
    return tracks, rules, dict(source_files=counts, distinct=separation, cross_track_collisions=0,
                              diagnostic_indices=chosen, shared_diagnostic_indices=common)


def witness(name, values, scale, robot):
    """Independent closed forms for the four frozen template outputs, including warm-up."""
    if name == 'always':
        return set(range(len(values)))
    if name == 'quiet':
        return set()
    check(name in ('rolling','inventory'), 'Unknown monitor')
    if robot:
        n = 10 if name=='rolling' else 20
        return {t for t in range(n-1,len(values)) if sum(values[t+1-n:t+1]) == n}
    if name == 'inventory':
        return {t for t, x in enumerate(values) if x < .575*scale}
    return {i+30 for i,(x,y) in enumerate(zip(values,values[30:])) if x-y > .005*scale}


def positives(rows, values, name, header):
    check(type(rows) is list and len(rows) == len(values), 'Incomplete paired exposure')
    active = set()
    for t, q in enumerate(rows):
        check(type(q) is list and len(q)==3 and type(q[0]) is type(q[1]) is int and q[0]==q[1]==t
              and type(q[2]) is float and q[2] in (0., 1.), 'Changed release or score')
        if q[2] == 1.:
            active.add(t)
    check(active == witness(name, values, header['scale'], header['unit']=='item'), 'Decision witness')
    return active


def measure(role, active, start, end, events, excluded):
    active = active.intersection(range(start,end))
    clean = set(range(start,end))
    for lo, hi in excluded:
        clean.difference_update(range(lo,hi))
    starts = sorted(t for t in active if t-1 not in active and t-2 not in active)
    hits = repeats = 0
    leads = []
    for lo, hi, harm in events if role=='case' else []:
        stop = end if hi is None else hi
        clean.difference_update(range(lo,stop))
        bound = min(stop, max(lo+60, (harm+1) if harm is not None else lo))
        alarm = [t for t in starts if lo<=t<bound]
        if alarm:
            hits += 1
            repeats += len(alarm)-1
        leads.append(harm-alarm[0] if alarm and harm is not None else None)
    false = len(clean.intersection(starts))
    return dict(arm=role, status='COMPLETE', valid=end-start, required=end-start, starts=starts,
                clean=len(clean), occupied=len(clean & active), false_starts=false,
                late_starts=len(starts)-false-hits-repeats, hits=hits, duplicates=repeats, leads=leads,
                consequential=sum(e[2] is not None for e in events) if role=='case' else 0,
                timely=sum(x is not None and x>0 for x in leads))


def gates(arms):
    total = lambda k:sum(a[k] for a in arms)
    reasons = []
    if total('valid') != total('required') or total('required') == 0:
        reasons.append('COVERAGE')
    if total('clean') == 0:
        reasons.append('NO_CLEAN')
    else:
        if 3600*total('false_starts') > total('clean'):
            reasons.append('FALSE_STARTS')
        if 50*total('occupied') > total('clean'):
            reasons.append('OCCUPANCY')
    if total('consequential') == 0:
        reasons.append('NO_EVENTS')
    return reasons


def service(cell, active):
    ledger = list(blocks(cell['flow']))
    qualifying = {t:q for t,_,q in ledger if q>=.0001}
    affected = {t+j for t in qualifying for j in range(10)}
    onset = min(affected, default=None)
    check(onset == cell['physical']['first_incremental'], 'Shortage onset')
    volume = math.fsum(q*1000 for _,_,q in ledger)
    check(abs(volume-cell['physical']['excess']*1000)<1e-7, 'Service severity')
    recovered = None
    if onset is not None:
        recovered = next((t for t in range(max(1800,onset),3590,10)
                          if t not in qualifying and t+10 not in qualifying), None)
        same(cell['events'], [[360,recovered,onset]], 'Recovery label')
    carried = (359 in active and 360 in active) if onset is not None else None
    first = min((i for i in active if 360<=i<(recovered or 3600) and i-1 not in active),
                default=None) if onset is not None else None
    delta = onset-first if first is not None else None
    if onset is None:
        warning = state = 'no_incremental_shortage'
    else:
        state = 'confirmed' if recovered is not None else 'right_censored'
        warning = ('preexisting_only' if carried else 'no_warning') if delta is None else (
                   'at_onset' if not delta else 'early' if delta>0 else 'delayed')
    warn = dict(classification=warning, new_alarm_s=first, lead_s=delta, delay_s=None if delta is None else max(-delta,0),
                active_at_event_start=360 in active if onset is not None else None, carried_into_event=carried)
    return dict(reference_unmet_L=math.fsum(x*1000 for _,x,_ in ledger), signed_excess_L=volume,
                qualifying_s=len(affected), active_s=len(affected & active), silent_s=len(affected-active),
                wholly_silent_excess_L=math.fsum(x*1000 for t,x in qualifying.items() if active.isdisjoint(range(t,t+10))),
                active_fraction=len(affected & active)/len(affected) if affected else None, recovery_state=state,
                recovery_start_s=recovered, warning=warn)


def verdict(cell, name, rule_sha, rows, exposure):
    scores = {}
    for arm in ARMS:
        scores[arm] = positives(rows[arm], cell['values'][arm], name, cell['header'])
        key = token([name,cell['header'],cell['values'][arm]])
        check(exposure.setdefault(key,token(rows[arm])) == token(rows[arm]), 'Different repeated output')
    arms = [measure(a,scores[a],cell['warmup'],cell['end'],cell['events'],cell['excluded']) for a in ARMS]
    reasons = gates(arms)
    x,y = (cell['values'][k] for k in ARMS)
    prefix = next((i for i,(a,b) in enumerate(zip(x,y,strict=True)) if a!=b), len(x))
    check(rows['reference'][:prefix] == rows['case'][:prefix], 'Different common-prefix decisions')
    cal = cell['native_calendar']
    if cal is None:
        result = dict(unit='m3', primary=cell['physical'], service=service(cell,scores['case']))
    else:
        result = dict(unit='package', primary=cell['physical'], calendar_ledger_sha256=token(cal),
                      supplementary_new_misses=cal['new_misses'], propagated=cal['propagated_generations'],
                      additional_missing_at_last_due=cal['missing_at_last_due_delta'],
                      schedule_excess_package_ticks=cal['case']['deficit']['area_package_ticks']-
                          cal['reference']['deficit']['area_package_ticks'])
    return dict(arms=arms, eligible=not reasons, reasons=reasons, identical_prefix_s=prefix,
                prefix_score_mismatch_s=[], physical_id=cell['physical_id'],
                public_sha256=token([cell['header'],cell['values']]), detector_sha256=rule_sha,
                decisions=cost([cell])['scored'], consequence=result, score_sha256=token(rows), **LIMITS)

def totals(rows):
    result = {}
    for domain in {r['domain'] for r in rows}:
        entries = [r for r in rows if r['domain']==domain]
        valid = [r for r in entries if r['status']=='verified']
        arms = [a for r in valid for a in r['arms']]
        d = result[domain] = dict(planned=len(entries), dispositions=dict(Counter(r['status'] for r in entries)),
            verified=len(valid), affected=sum(a['consequential'] for a in arms),
            eligible=sum(r['eligible'] for r in valid), timely=sum(a['timely'] for a in arms),
            timely_and_eligible=sum(r['eligible']*r['arms'][1]['timely'] for r in valid),
            valid_decisions=sum(a['valid'] for a in arms), false_starts=sum(a['false_starts'] for a in arms),
            occupied_clean_s=sum(a['occupied'] for a in arms), clean_s=sum(a['clean'] for a in arms))
        d['no_effect_or_neutral'] = len(valid)-d['affected']
        if domain=='water':
            for field in ('qualifying_s','silent_s'):
                d[field] = sum(r['consequence']['service'][field] for r in valid)
    return result


def participant(folder, cells, name, rule, order, exposure):
    records, entries = [], []
    required = {'cost.json','result.json'}
    for i, cell in enumerate(cells):
        index = i+1
        base = dict(index=i, domain=cell['domain'], join=cell['join'], status=cell['status'],
                    physical_id=cell['physical_id'])
        if cell['status'] == 'withheld':
            records.append(dict(base, decisions=0, eligible=False, reasons=cell['reasons'], **LIMITS))
            continue
        pair = folder/f'pair_{index:03d}'
        required.add(pair.name)
        check({p.name for p in pair.iterdir()} == {'reservation.json','report.json','reference.json','case.json'},
              'Unsealed or missing attempt')
        entry = dict(cost([cell]), turn=index, physical_id=cell['physical_id'],
                     public_sha256=token([cell['header'],cell['values']]))
        same(read(pair/'reservation.json'), dict(entry,rule_sha256=rule), 'Reservation')
        entries.append(entry)
        tape = {k:read(pair/(k+'.json')) for k in ARMS}
        expected = verdict(cell, name, rule, tape, exposure)
        same(read(pair/'report.json'), expected, f'Pair {index} {name}')
        records.append(dict(base, **expected))
    check(required == {p.name for p in folder.iterdir()}, 'Unexpected attempt or missing reservation')
    charge = {k:sum(e[k] for e in entries) for k in cost(cells)}
    same(charge, cost(cells), 'Paired charge')
    report = dict(id=name, rule_sha256=rule, budget=allowance(cells), charged=charge, complete=True,
                  by_domain=totals(records), input_order=order, **LIMITS)
    same(read(folder/'result.json'), dict(report, rows=records), 'Participant report')
    obs = read(folder/'cost.json')
    check(set(obs)=={'scope','elapsed_ns'} and obs['scope']=='host observation only'
          and type(obs['elapsed_ns']) is int and 0 <= obs['elapsed_ns'] <= 300*10**9, 'Reported wall cost')
    return report, token(entries), obs['elapsed_ns']


def recording(name, pin, tracks, rules, exposure):
    trial = TRIAL/name
    evidence = inventory(trial,pin)
    check(sha(trial/'plan.json') == PLAN and {p.name for p in trial.iterdir()} ==
          set(tracks) | {'plan.json','receipt.json','report.json'}, 'Changed recording plan or roster')
    summaries, receipts = {}, {}
    for track, cells in tracks.items():
        order = token([descriptor(c) for c in cells])
        check({p.name for p in (trial/track).iterdir()} == set(rules), 'Changed submissions')
        data = [participant(trial/track/k, cells, k, rules[k], order, exposure) for k in NAMES]
        check(len({d[1] for d in data}) == 1, 'Unmatched reservations')
        summaries[track] = dict(track='fixed' if track=='fixed' else 'diagnostic', comparable=True,
            planned_input_complete=all(c['status']=='verified' for c in cells), budget=allowance(cells),
            ordered_input_sha256=order, participants=[d[0] for d in data], **LIMITS)
        receipts[track] = dict(ordered_input_sha256=order, common_reservation_sha256=data[0][1],
            per_submission=cost(cells), host_elapsed_ns={d[0]['id']:d[2] for d in data},
            counts={d[0]['id']:d[0]['by_domain'] for d in data})
    expected = dict(version='plantarena.fixed_rules.v1', status='verified', all_monitors_complete=True,
                    protocol_sha256=PLAN, new_physical_runs=0, executable_submissions=False,
                    tracks=summaries, scope='Local declarative scores. Comparability covers only the common verified subset. '
                    'No hidden splits, population inference or hard wall-time attestation.', **LIMITS)
    same(read(trial/'report.json'), expected, 'Study report, roster or added rank')
    check(sha(trial/'receipt.json') == pin, 'Changed evidence receipt')
    return receipts, evidence


def audit():
    tracks, rules, provenance = prepare()
    seen = {}
    left, right = [recording(k, pin, tracks, rules, seen) for k,pin in RUNS.items()]
    one, two = left[1], right[1]
    check(one.keys() == two.keys(), 'Unmatched repeat inventory')
    changed = sorted(k for k in one if one[k] != two[k])
    check(all(k.endswith('/cost.json') for k in changed), 'Repeat changed scores, reports or reservations')
    all_pairs = sum(cost(v)['episodes']//2 for v in tracks.values())
    return dict(verified=True, protocol_sha256=PROTOCOL, plan_sha256=PLAN, receipt_sha256=RUNS,
        reader_sha256=sha(Path(__file__)), source_review=provenance, tracks=left[0],
        repeat_elapsed_ns={k:v['host_elapsed_ns'] for k,v in right[0].items()},
        repeat_non_cost_files_identical=sum(not k.endswith('/cost.json') for k in one),
        changed_cost_files=changed, paired_attempts_per_run=all_pairs*len(NAMES),
        scored_per_run=sum(cost(v)['scored'] for v in tracks.values())*len(NAMES),
        checked_rows_per_run=sum(cost(v)['sim_ticks'] for v in tracks.values())*len(NAMES),
        distinct_monitor_arm_inputs_both_runs=len(seen), monitor_execution=False,
        scope='Two recorded schedules. Uses receipt-bound physical labels. Diagnostic sessions may share cases. '
              'No population inference, process isolation, wall-time attestation or proof of reservation chronology.',
        **LIMITS)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output',type=Path,required=True)
    path = cli.parse_args().output.resolve()
    root = POOL/'audit'
    check(path.parent == root.resolve() and path.suffix=='.json', 'Use the dedicated audit directory')
    root.mkdir(exist_ok=True)
    with path.open('x', encoding='utf-8') as out:
        try:
            data = audit()
        except Exception:
            json.dump(dict(verified=False, error=traceback.format_exc(), **LIMITS), out, indent=2)
            raise
        json.dump(data, out, allow_nan=False, indent=2, sort_keys=True)
        out.write('\n')
    print(sha(path), data['paired_attempts_per_run'], data['scored_per_run'])


if __name__ == '__main__':
    main()
