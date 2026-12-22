"""Offline sensitivity of one checked_study.v1 plan and its verification result.

No I/O or native re-verification. Call after verifying the study against an
external receipt. This checks the returned summaries for internal consistency.
A self-reported hash alone is not proof of a run or its provenance.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import re

VERSION = 'plantarena.completion_report.v1'
STUDY = 'plantarena.checked_study.v1'
WATER = 'water.epanet23_checked_guard@0.7.0'
RESOURCE = 'water.checked_split_storage@0.7.0'
ENGINE = '2271a6bc2782dbea80a8bd6c31ad0c867413ece0b47bf64082bec84906cc7343'
ROBOT = 'robot.isaac_ros2@0.2.1'
SOURCES = {'water': ('fresh_checked_epanet23',), 'robot': ('fresh_isaac_ros2', 'archived_isaac_ros2')}
BOUNDS = {'capacity_m3': (8., 12., 16.), 'demand_lps': (2., 4., 6.)}
UNITS = {'capacity_m3': 'm3', 'demand_lps': 'L/s'}
SCORING = dict(window_ticks=60, alarm_merge_ticks=1, recovery_dwell_ticks=20,
               max_false_alarms_per_hour=dict(num=1, den=1), max_clean_alarm_fraction=dict(num=1, den=50))
ARMS = ('reference', 'case')


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                                     allow_nan=False).encode('utf8')).hexdigest()


def _pin(x):
    return type(x) is str and re.fullmatch('[0-9a-f]{64}', x) is not None


def _number(x):
    return type(x) in (float, int) and math.isfinite(x)


def _count(x):
    return type(x) is int and x >= 0


def _close(x, y, tolerance=1e-10):
    return _number(x) and _number(y) and abs(x-y) <= tolerance


def _declared(plan):
    """Bind the plan, candidate set and explicit one-factor alternatives."""
    domain, raw = plan['domain'], plan['intake']
    _check(domain in SOURCES and raw['domain'] == domain and raw['status'] == plan['status'] == 'ready'
           and plan['version'] == STUDY and plan['admitted'] is False and raw['formal_rank'] is None
           and plan['formal_rank'] is None and plan['plan_id'] == _hash({k: v for k, v in plan.items()
                                                                     if k != 'plan_id'}), 'Invalid checked plan')
    if domain == 'robot':
        spec = raw['plan']
        _check(raw['version'] == 'plantarena.intake.v1' and spec['version'] == 'plantarena.study.dev3'
               and spec['domain'] == domain and spec['status'] == 'ready' and raw['plan_id'] == _hash(spec)
               and not raw['sensitivity'] and raw['request'] == spec['request']
               and raw['request']['service'] == 'handoff', 'Unbound robot plan')
        candidates = spec['candidates']
        variants = {'base': {}}
    else:
        candidates = raw['candidates']
        _check(raw['version'] == 'plantarena.intake.water.v3' and raw['layout'] == 'level-guard'
               and raw['service'] == 'delivery' and raw['plan_id'] == _hash(
                   [raw['version'], raw['request'], candidates, raw['explicit_unknowns']]), 'Unbound water plan')
        expected = {k: list(v) for k, v in BOUNDS.items() if raw['origins'][k] == 'default'}
        _check(raw['sensitivity'] == expected, 'Missing or unsupported assumption bounds')
        variants = {'base': {}}
        if raw['request'].get('alternatives'):
            for key, (lo, _, hi) in expected.items():
                for value in (lo, hi):
                    variants[f'{key}_{int(value)}'] = {key: value}
    _check([c['key'] for c in candidates] == list(variants) and set(plan['profiles']) == set(variants)
           and all(c['variation'] == variants[c['key']] for c in candidates),
           'Missing or unexpected completion, order or variation')
    return candidates


def _water_profile(candidate, bound, origins):
    """The reviewed v3 candidate and its separate checked backend must describe one plant."""
    original = candidate['profile']
    tag = _hash([WATER, RESOURCE, ENGINE, original])[:24]
    expected = deepcopy(original)
    obj = expected['objects']
    manifest = obj['manifest']
    _check(manifest['backend'] == 'water.epanet_level_guard@0.3.0', 'Wrong parent hydraulic model')
    sub, = [r for r in manifest['subsystems'] if 'receiver' in r['components']]
    sub.update(adapter=WATER, resource=RESOURCE)
    manifest['backend'] = WATER
    for k in ('testbed', 'scenario', 'protocol', 'threat', 'manifest'):
        obj[k]['id'] = expected['uses'][k] = f'water.checked_guard_{k}.h{tag}@0.7.0'
    expected['id'] = f'water.checked_guard.h{tag}@0.7.0'
    for k in ('scenario', 'threat'):
        obj[k]['testbed'] = obj['testbed']['id']
    _check(_hash(bound) == _hash(expected), 'Candidate and executable profile differ')
    bed = obj['testbed']
    params = {c['id']: c['parameters'] for c in bed['components']}
    _check(len(params) == len(bed['components']) and bed['lineage_root'] == 'water.split_storage@0.3.0',
           'Duplicate component or mixed water layout')
    capacity = params['receiver']['capacity']
    demand = params['customer']['demand']
    flow = candidate['flow']
    _check(all(type(flow[k]) is str and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', flow[k])
               for k in ('lps', 'm3_s')), 'Demand source must be decimal text')
    lps = Decimal(flow['lps'])
    _check(capacity['unit'] == 'm3' and demand['unit'] == 'm3/s' and 8 <= capacity['value'] <= 16
           and 2 <= lps <= 6 and Decimal(flow['m3_s']) == Decimal(str(demand['value'])) == lps / 1000,
           'Off-plan hydraulic quantities')
    values = dict(capacity_m3=capacity['value'], demand_lps=float(lps))
    for k, value in values.items():
        declared = candidate['assumptions'][k][0]
        _check(_number(declared) and Decimal(str(declared)) == Decimal(str(value)), 'Assumed value mismatch')
        if k in candidate['variation']:
            _check(candidate['variation'][k] == value and origins[k] == 'default', 'Unapproved variation')
        elif origins[k] == 'default':
            _check(value == BOUNDS[k][1], 'Unexpected template value')
    return values


def _layout(profile):
    """Keep every physical, budget and detector field except IDs and the two reviewed quantities."""
    obj = deepcopy(profile['objects'])
    for k in ('testbed', 'scenario', 'protocol', 'threat', 'manifest'):
        del obj[k]['id']
    for k in ('scenario', 'threat'):
        del obj[k]['testbed']
    components = {c['id']: c['parameters'] for c in obj['testbed']['components']}
    for k, field in (('customer', 'demand'), ('receiver', 'capacity')):
        del components[k][field]['value']
    for note in obj['testbed']['assumptions']:
        if note['id'] in ('receiver_capacity', 'outlet_requirement'):
            note.pop('source', None)
    return _hash(obj)


def _robot_profile(candidate, profile):
    _check(_hash(candidate['profile']) == _hash(profile), 'Different robot configuration')
    c = {x['id']: x['parameters'] for x in profile['objects']['testbed']['components']}
    assumptions = candidate['assumptions']
    jobs = c['customer']['jobs']['value']
    hold = c['stage']['pickup_hold']['value']
    target = c['stage']['delay_generation']['value']
    seed = c['customer']['plant_seed']['value']
    _check(_count(jobs) and _count(target) and 1 <= target <= jobs <= 16 and _number(hold)
           and hold >= 0 and _count(seed) and c['customer']['service_budget']['value'] == 75
           and assumptions['jobs_per_arm'] == jobs and assumptions['hold_s'] == hold
           and assumptions['delayed_generation'] == target and assumptions['plant_seed'] == seed
           and assumptions['service_budget_s_from_birth'] == 75, 'Invalid robot workload')
    return dict(jobs=jobs, delay_generation=target, hold_s=hold, seed=seed, service_budget_s=75)


def _profile(plan, item, threshold):
    water = plan['domain'] == 'water'
    p = plan['profiles'][item['key']]
    o = p['objects']
    scenario, protocol, defense = o['scenario'], o['protocol'], o['defense']
    _check(set(o) == {'testbed', 'scenario', 'defense', 'threat', 'manifest', 'protocol'} and
           p['uses'] == {k: part['id'] for k, part in o.items()} and
           o['testbed']['id'] == scenario['testbed'] == o['threat']['testbed'] and
           o['manifest']['backend'] == (WATER if water else ROBOT) and o['manifest']['qualification'] == 'illustrative'
           and o['testbed']['tick_ns'] == 10**9 and protocol['track'] == 'diagnostic'
           and protocol['claim'] == ('unmet_volume' if water else 'missed_deliveries')
           and protocol['unit'] == ('m3' if water else 'package'), 'Mixed domain, clock or scope')
    _check(_number(item['threshold']) and _number(defense['threshold']) and
           item['threshold'] == defense['threshold'] == threshold and defense['mode'] == 'causal'
           and defense['input_ports'] == ['instrument.reported'] and defense['reset'] == 'per_episode',
           'Detector contract changed')
    _check(protocol['observation'] == dict(clock='sample', deadline_ticks=0, age_limit_ticks=1,
                                          snapshot='as_of_opportunity')
           and protocol['accounting'] == dict(grid_ticks=10 if water else 1, alignment='warmup',
                                               method='positive_part_after_bin_mean' if water else 'original_item_at_due',
                                               increment_threshold=.0001 if water else 1)
           and [c for c in o['testbed']['clocks'] if c['id'] == 'sample'] ==
           [dict(id='sample', period_ticks=1, phase_ticks=0)], 'Clock or accounting mismatch')
    values = (_water_profile(item, p, plan['intake']['origins']) if water else _robot_profile(item, p))
    start, end = scenario['warmup_ticks'], scenario['end_tick']
    duration = 3600 if water else 75 * values['jobs'] + math.ceil(values['hold_s']) + 70
    budget = dict(episodes=2, sim_ticks=2*duration, wall_s=21600, model_calls=0, scope='per_submission_all_arms')
    _check(_count(start) and _count(end) and start == (60 if water else 1) and end == duration and
           _hash(protocol['budget']) == _hash(item['budget']) == _hash(budget) and
           _hash(protocol['scoring']) == _hash(SCORING), 'Time, scoring or exposure budget mismatch')
    return values, start, end


def _eligibility(arms, opportunity_count, harm):
    _check(set(arms) == set(ARMS), 'Expected exactly two roles')
    for name, r in arms.items():
        _check(all(_count(r[k]) for k in ('required', 'valid', 'occupied', 'clean', 'false_starts', 'hits', 'timely'))
               and r['valid'] == r['required'] == opportunity_count and
               r['false_starts'] <= r['occupied'] <= r['clean'] <= opportunity_count and
               r['timely'] <= r['hits'] <= int(name == 'case') and (not r['timely'] or harm), 'Alarm counts')
    total = lambda key: sum(r[key] for r in arms.values())
    health, starts, occupied = total('clean'), total('false_starts'), total('occupied')
    reasons = []
    if not health:
        reasons.append('NO_CLEAN')
    else:
        if 3600 * starts > health:
            reasons.append('FALSE_STARTS')
        if 50 * occupied > health:
            reasons.append('OCCUPANCY')
    if not harm:
        reasons.append('NO_EVENTS')
    return reasons, dict(false_starts=starts, clean_s=health, occupied_clean_s=occupied,
                         false_starts_per_hour=3600*starts/health if health else None,
                         clean_alarm_fraction=occupied/health if health else None)


def _prefix(row, end):
    length, mismatch = row['identical_observation_prefix_s'], row['prefix_score_mismatch_s']
    _check(_count(length) and length <= end and isinstance(mismatch, list)
           and all(_count(t) and t < length for t in mismatch) and mismatch == sorted(set(mismatch))
           and row['comparison_available'] is (not mismatch), 'Unverified common-prefix comparability')
    return not mismatch


def _spans(intervals, grid):
    ticks = set()
    last = -1
    for a, b in intervals:
        _check(_count(a) and _count(b) and 60 <= a < b <= 3600 and a > last
               and a % grid == b % grid == 0, 'Malformed service interval')
        ticks.update(range(a, b))
        last = b
    return ticks


def _water_checks(row, params, normal):
    _check(set(row['numerical']) == set(ARMS), 'Missing hydraulic arm')
    for arm, metrics in row['numerical'].items():
        _check(metrics['endpoints'] == 3601 and metrics['observations'] == 3600 and
               metrics['capacity_m3'] == params['capacity_m3'] and metrics['demand_lps'] == params['demand_lps']
               and metrics['scored_seconds'] == 3540 and metrics['pumped_seconds'] ==
               (3600 if normal or arm == 'reference' else 2160), 'Hydraulic experiment drift')
        for mode, limit in [('direct', .00028317), ('binary', .001)]:
            check = metrics[mode+'_check']
            _check(metrics[mode+'_limit_lps'] == limit and _number(check['peak_lps']) and
                   metrics[mode+'_peak_lps'] == check['peak_lps'] and 0 <= check['peak_lps'] <= limit + 1e-12 and
                   check['outside'] == check['scored_outside'] == 0 and check['first_outside'] is None,
                   'Unaccepted numerical evidence')


def _water_detector(profile, detector):
    d = deepcopy(profile['objects']['defense'])
    d['artifact'] = f'user.d{detector}@0.2.1'
    signature = _hash({k: v for k, v in d.items() if k != 'id'})
    d['id'] = f'user.monitor.d{signature}@0.2.1'
    # The JS identity canonicalizes whole-valued floats to integer tokens.
    if float(d['threshold']).is_integer():
        d['threshold'] = int(d['threshold'])
    return _hash(['plantarena/0.2', 'defense', [d, []]])


def _coverage(row, normal, reference, candidate, extra, onset):
    s = row['service']
    reference_bins = s['reference_impaired_s']
    _check(s['treatment_s'] == (None if normal else [360, 1800]) and s['exposure_s'] == 3540 and
           _count(reference_bins) and reference_bins % 10 == 0 and reference_bins <= 3540 and
           row['health_excluded_s'] == reference_bins and
           (s['reference_first_impaired_bin_s'] is not None) == bool(reference_bins) and
           _close(s['reference_unmet_L'], reference*1000, 1e-8) and
           _close(s['case_unmet_L'], candidate*1000, 1e-8) and
           _close(s['signed_excess_L'], extra*1000, 1e-8), 'Service amount or baseline drift')
    impaired = _spans(s['qualifying_intervals_s'], 10)
    active = _spans(s['alarm_intervals_s'], 1)
    overlap = len(impaired & active)
    fraction = overlap/len(impaired) if impaired else None
    blocks = [len(active.intersection(range(t, t+10))) for t in sorted(impaired) if t % 10 == 0]
    total = s['qualifying_excess_L']
    silent = s['wholly_silent_excess_L']
    _check(onset == s['first_incremental_bin_s'] == min(impaired, default=None)
           and len(active) == s['alarm_active_s'] and s['alarm_right_censored'] is (3599 in active)
           and s['qualifying_s'] == len(impaired) and s['qualifying_bins'] == len(blocks)
           and s['active_s'] == overlap and s['silent_s'] == len(impaired)-overlap
           and s['active_fraction'] == fraction and s['wholly_silent_bins'] == blocks.count(0)
           and s['fully_active_bins'] == blocks.count(10)
           and s['partly_active_bins'] == sum(0 < value < 10 for value in blocks)
           and _number(total) and _number(silent) and 0 <= silent <= total and (total > 0) == bool(blocks)
           and _close(total, silent + s['partly_active_excess_L'] + s['fully_active_excess_L'], 1e-8)
           and s['wholly_silent_fraction'] == (silent / total if total else None),
           'Inconsistent alarm exposure or volume partition')
    clear = s['event_clear_s']
    if normal:
        _check(not impaired and extra == 0 and clear is None, 'Changed neutral pair')
    else:
        expected = next((t for t in range(1800, 3590, 10) if t not in impaired and t+10 not in impaired), None)
        _check(clear == expected, 'Inconsistent event clearance')
    _check(row['events'] == ([] if normal else [[360, clear, onset]]), 'Event drift')
    ref_arm, case_arm = row['arms']
    merged, last = [], -2
    for left, right in s['alarm_intervals_s']:
        if left - last > 1:
            merged.append(left)
        last = right
    cutoff = min(clear or 3600, max(420, onset+1 if onset is not None else 360))
    matches = [] if normal else [t for t in merged if 360 <= t < cutoff]
    lead = onset - matches[0] if matches and onset is not None else None
    _check(case_arm['starts'] == merged and case_arm['hits'] == int(bool(matches))
           and case_arm['duplicates'] == max(0, len(matches)-1)
           and case_arm['leads'] == ([] if normal else [lead])
           and case_arm['timely'] == int(lead is not None and lead > 0),
           'Inconsistent scoring window or warning credit')
    possible = set(range(60, 3600))
    if not normal:
        possible.difference_update(range(360, clear or 3600))
    outside = len(possible) - case_arm['clean']
    _check(0 <= outside <= reference_bins and
           len(active & possible) - outside <= case_arm['occupied'] <= len(active & possible) and
           len(possible.intersection(merged)) - outside <= case_arm['false_starts'] <= len(possible.intersection(merged))
           and _count(row['reference_alarm_s']) and row['reference_alarm_s'] <= 3540
           and row['reference_alarm_s'] - reference_bins <= ref_arm['occupied'] <= row['reference_alarm_s'],
           'Impossible clean exposure or alarm burden')
    recovered = clear if impaired else None
    state = 'no_incremental_shortage' if not impaired else 'right_censored' if recovered is None else 'confirmed'
    after = s['post_recovery']
    _check(s['recovery_state'] == state and s['recovery_start_s'] == recovered and
           s['recovery_confirmation_s'] == (recovered + 20 if recovered is not None else None)
           and (after is None) == (recovered is None), 'Recovery or censoring drift')
    if after is not None:
        _check(after['active_s'] == sum(t >= recovered for t in active)
               and after['observed_s'] == 3600 - recovered, 'Post-recovery occupancy')
    # A pre-existing alarm is not a new warning. One-second gaps are left
    # intact in the service view even when the scorer merges alarm starts.
    spans = s['alarm_intervals_s']
    warning = next((a for a, _ in spans if 360 <= a < (recovered or 3600)), None) if impaired else None
    lead = onset - warning if warning is not None else None
    kind = ('no_incremental_shortage' if not impaired else
            'early' if lead is not None and lead > 0 else 'at_onset' if lead == 0 else
            'delayed' if lead is not None else 'preexisting_only' if {359, 360} <= active else 'no_warning')
    _check(s['warning']['classification'] == kind and s['warning']['new_alarm_s'] == warning
           and s['warning']['lead_s'] == lead, 'Warning drift')
    stop = next((b for a, b in spans if a == warning), None)
    sustained = stop >= recovered if stop is not None and recovered is not None else None
    _check(row['persistence']['sustained_until_recovery'] is sustained and
           row['persistence']['at_shortage_onset'] is (onset in active if impaired else None)
           and row['persistence']['warning_start_s'] == warning and
           row['persistence']['first_clear_s'] == (None if stop == 3600 else stop), 'Persistence drift')
    return dict(reference_L=reference*1000, candidate_L=candidate*1000, incremental_L=extra*1000,
                baseline_impaired=bool(reference_bins), reference_impaired_s=reference_bins,
                qualifying_s=len(impaired), active_s=overlap, silent_s=len(impaired)-overlap,
                active_fraction=fraction, wholly_silent_excess_L=silent, qualifying_excess_L=total,
                recovery_state=state, recovery_start_s=recovered, recovery_confirmation_s=s['recovery_confirmation_s'],
                warning=kind, warning_lead_s=lead, sustained_until_recovery=sustained,
                alarm_active_s=len(active), alarm_right_censored=3599 in active,
                post_recovery_alarm_s=after['active_s'] if after else None)


def _cell(plan, candidate, result, row, threshold):
    water, normal = plan['domain'] == 'water', result['normal_control']
    values, start, end = _profile(plan, candidate, threshold)
    key, status = row['key'], row['status']
    required = end-start
    common = dict(key=key, variation=deepcopy(candidate['variation']), assumptions=values, status=status,
                  comparable=False, eligible=None, reasons=[], outcome=None, expected_decisions=2*required,
                  decisions=row['decisions'])
    _check(row.get('source', result['source']) == result['source']
           and row.get('domain', plan['domain']) == plan['domain']
           and row.get('detector_sha256', result['detector_sha256']) == result['detector_sha256']
           and _number(row.get('threshold', threshold)) and row.get('threshold', threshold) == threshold
           and row.get('formal_rank') is None and row.get('admitted', False) is False
           and _count(row['decisions']), 'Mixed domain, participant, threshold or admission')
    if status in ('withheld', 'incomplete'):
        _check(row['decisions'] == 0 and row['eligible'] is False and row['comparison_available'] is False
               and not any(k in row for k in ('physical', 'service', 'development', 'arms', 'alarms')),
               'Unverified cell claims results')
        if status == 'withheld':
            reasons = row['reasons']
            _check(water and set(reasons) == set(ARMS) and any(reasons.values())
                   and all(type(xs) is list and all(isinstance(x, str) for x in xs) for xs in reasons.values()),
                   'Unsubstantiated withholding')
            common['reasons'] = deepcopy(reasons)
        else:
            _check(row['error']['status'] == 'incomplete', 'Missing failure record')
            common['reasons'] = [row['error']['error']]
        return common
    _check(status == 'verified' and row['decisions'] == 2*required, 'Incomplete decision budget')
    common['comparable'] = _prefix(row, end)
    p = row['physical']
    ref, alt, delta, onset = (p[k] for k in ('reference', 'candidate', 'excess', 'first_incremental'))
    _check(p['status'] == 'COMPLETE' and all(_number(v) for v in (ref, alt, delta)) and min(ref, alt) >= 0
           and delta == alt-ref and (onset is None or (_count(onset) and start <= onset < end)),
           'Invalid physical totals or onset')
    effect = onset is not None
    consequence = dict(reference=ref, candidate=alt, incremental=delta, effect=effect, first_incremental_s=onset)
    if water:
        profile = plan['profiles'][key]
        _check(row['verified'] is True and row['backend'] == WATER and row['score_rows'] == 2*end
               and row['detector_sha256'] == result['detector_sha256'] and row['threshold'] == threshold
               and row['standby'] is (not normal) and row['watchdog_s'] == 2.
               and row['capacity_m3'] == values['capacity_m3']
               and Decimal(str(row['demand_m3_s'])) == Decimal(candidate['flow']['m3_s'])
               and row['flow'] == dict(candidate['flow'], native_inputs=2, boundary_rows=7200, judge_rows=3600)
               and row['identities']['defense'] == _water_detector(profile, result['detector_sha256']),
               'Water plan, detector or budget differs')
        _check(row['identical_observation_prefix_s'] >= (3600 if normal else 360),
               'Public prefix shorter than required control interval')
        _water_checks(row, values, normal)
        _check([r['arm'] for r in row['arms']] == list(ARMS) and 'alarms' not in row, 'Invalid water roles')
        arms = {r['arm']: r for r in row['arms']}
        for role, counts in arms.items():
            _check(counts['consequential'] == int(effect and role == 'case') and
                   counts['family'] == 'water.split_storage@0.3.0' and counts['status'] == 'COMPLETE',
                   'Different event count or layout')
        consequence.update(_coverage(row, normal, ref, alt, delta, onset))
    else:
        _check(_pin(row['pair_id']) and not any(k in row for k in ('service', 'numerical', 'arms'))
               and all(type(n) is int for n in (ref, alt, delta)) and max(ref, alt) <= values['jobs']
               and (delta <= 0 or effect) and (not effect or (alt > 0 and ref < values['jobs'])),
               'Invalid robot package outcome')
        arms = row['alarms']
        consequence.update(baseline_impaired=ref > 0, pair_id=row['pair_id'])
    exposed_event = effect and (water or (not normal and values['hold_s'] > 0))
    reasons, alarm = _eligibility(arms, required, exposed_event)
    timely = bool(arms['case']['timely']) if exposed_event else None
    _check(row['eligible'] is (not reasons), 'Eligibility inconsistent with budget or effect')
    if water:
        gate = row['development']
        credit = None if reasons else int(timely)
        _check(row['reasons'] == gate['reasons'] == reasons and gate['status'] == 'COMPLETE'
               and gate['rate'] == alarm['false_starts_per_hour'] and gate['occupancy'] == alarm['clean_alarm_fraction']
               and gate['rank_score'] == credit and gate['rank_key'] == (None if reasons else f'{credit}/1'),
               'Eligibility or health summary drift')
        _check(arms['reference']['clean'] == required - row['health_excluded_s'] and
               row['reference_alarm_s'] >= arms['reference']['occupied'] and
               arms['case']['occupied'] <= consequence['alarm_active_s'], 'Unmatched healthy exposure')
    common.update(eligible=not reasons, reasons=reasons,
                  outcome=dict(consequence, timely=timely, case_hit=bool(arms['case']['hits']), **alarm))
    return common


def _contrast(base, row, field):
    pair = dict(key=row['key'], base='base', value=row['assumptions'][field],
                available=base['comparable'] and row['comparable'])
    if not pair['available']:
        return dict(pair, changes=None, deltas=None, unavailable_keys=[
            item['key'] for item in (base, row) if not item['comparable']])
    sources = [dict(a['outcome'], eligible=a['eligible'], reasons=a['reasons']) for a in (base, row)]
    left, right = sources
    conclusions = ('effect', 'baseline_impaired', 'recovery_state', 'eligible', 'reasons',
                   'warning', 'timely', 'sustained_until_recovery')
    changes, flags = {}, []
    for k in conclusions:
        if left[k] is None or right[k] is None:
            flags.append(k)
        elif left[k] != right[k]:
            changes[k] = dict(base=left[k], alternative=right[k])
    deltas = {}
    for k in ('reference', 'candidate', 'incremental', 'first_incremental_s', 'warning_lead_s',
              'recovery_start_s', 'active_fraction', 'qualifying_s', 'silent_s',
              'wholly_silent_excess_L', 'clean_alarm_fraction'):
        deltas[k] = None if left[k] is None or right[k] is None else right[k]-left[k]
    return dict(pair, changes=changes, not_assessed=flags, deltas=deltas)


def _changes(rows):
    if not rows or any(not r['available'] for r in rows):
        return None
    return {k: [r['key'] for r in rows if k in r['changes']]
            for k in sorted({k for r in rows for k in r['changes']})}


def _summarize(plan, result):
    candidates = _declared(plan)
    domain = plan['domain']
    raw = plan['intake']
    entries = result['cells']
    threshold = raw['request'].get('threshold', .5)
    _check(_number(threshold) and (threshold == 0 or 1e-4 <= abs(threshold) <= 2**53)
           and result['version'] == STUDY and result['domain'] == domain
           and result['plan_id'] == plan['plan_id'] and result['source'] in SOURCES[domain]
           and _number(result.get('threshold', threshold)) and result.get('threshold', threshold) == threshold
           and type(result['normal_control']) is bool and _pin(result['detector_sha256'])
           and _pin(result['receipt_sha256']) and result['admitted'] is False and result['formal_rank'] is None,
           'Wrong study, origin or scope')
    _check([r['key'] for r in entries] == [c['key'] for c in candidates] and
           _count(result['scheduled']) and len(entries) == result['scheduled'], 'Off-plan or missing cells')
    cells = [_cell(plan, c, result, entry, threshold)
             for c, entry in zip(candidates, entries, strict=True)]
    good = [c for c in cells if c['status'] == 'verified']
    comparable = [c for c in cells if c['comparable']]
    withheld = sum(c['status'] == 'withheld' for c in cells)
    incomplete = len(cells) - len(good) - withheld
    state = 'incomplete' if incomplete else 'withheld' if withheld else 'verified'
    complete = len(good) == len(cells)
    ready = len(comparable) == len(cells)
    _check(result['status'] == state and result['verified'] is complete and
           _count(result['completed']) and result['completed'] == len(good)
           and result['all_eligible'] is (complete and all(c['eligible'] for c in good))
           and result['comparison_available'] is ready, 'Study status, totals or eligibility drift')
    factors, contrasts = {}, []
    if domain == 'water':
        _check(len({_layout(p) for p in plan['profiles'].values()}) == 1, 'Multiple layouts or hidden changes')
        ids = [r['identities'] for r in entries if r['status'] == 'verified']
        _check(all(all(_pin(v) for v in row.values()) for row in ids) and
               all(len({row[k] for row in ids}) <= 1 for k in ('family', 'observation', 'defense')) and
               all(len({row[k] for row in ids}) == len(ids) for k in ('physical', 'pair', 'run')),
               'Duplicate physical condition or crossed family')
        for row in cells[1:]:
            field, = row['variation']
            diff = [k for k, v in row['assumptions'].items() if v != cells[0]['assumptions'][k]]
            _check(diff == [field], 'Expected exactly one changed factor')
            factor = factors.setdefault(field, dict(unit=UNITS[field], base_value=cells[0]['assumptions'][field],
                                                    contrasts=[]))
            record = _contrast(cells[0], row, field)
            factor['contrasts'].append(record)
            contrasts.append(record)
        for value in factors.values():
            items = value['contrasts']
            value.update(planned=len(items), available=sum(r['available'] for r in items), changes=_changes(items))
    counts = dict(planned=len(cells), verified=len(good), comparable=len(comparable),
                  withheld=withheld, incomplete=incomplete, eligible=sum(c['eligible'] for c in good),
                  eligible_denominator=len(good), planned_alternatives=len(contrasts),
                  available_alternatives=sum(r['available'] for r in contrasts))
    limits = ['A single declared layout. No weighting, pooled score or sampling distribution.',
              'Diagnostics only. The supplied verification result must already have been checked against its receipt.']
    if domain == 'water':
        limits.append('Single changes from base only. Interactions and other equipment choices remain unmeasured.')
    else:
        limits.append('One robot workload. A new late delivery may coincide with a different recovered delivery.')
        limits.append('Detector and origin are available at study level only. No service recovery timing is supplied.')
        if result['source'] == 'archived_isaac_ros2':
            limits.append('Recorded robot evidence supplies no fresh physical replication.')
    if not ready:
        limits.append('A missing result or inconsistent prefix precludes a complete sensitivity conclusion.')
    return dict(version=VERSION, domain=domain, source=result['source'], normal_control=result['normal_control'],
                recorded=result['source'] == 'archived_isaac_ros2',
                explicit_unknown_fields=sorted({item['field'] for item in raw.get('explicit_unknowns', [])}),
                receipt_sha256=result['receipt_sha256'], plan_id=plan['plan_id'],
                detector_sha256=result['detector_sha256'], threshold=threshold,
                status='unavailable' if not ready else 'sensitivity' if contrasts else 'single_completion',
                study_status=state, layout=raw.get('layout', raw['request'].get('layout')),
                unit='m3' if domain == 'water' else 'package', assumption_origins=deepcopy(raw['origins']),
                counts=counts, cells=cells, factors=factors, changes=_changes(contrasts),
                limitations=limits, formal_rank=None, admitted=False)


def summarize(plan: dict, result: dict) -> dict:
    """Compare verified completions of one approved plan without new acquisitions.

    Provide the full dictionaries from checked_study.plan() and verify(). A
    missing cell is an evidence error. Explicit withheld or failed cells stay
    in the planned denominator. Unknown, censored or otherwise inapplicable
    values are None. Deltas use alternative minus base, with no inference from
    a missing value and no interpolated volume within partly active blocks.
    """
    try:
        return _summarize(plan, result)
    except (KeyError, TypeError, IndexError, AttributeError, OverflowError, InvalidOperation) as exc:
        raise ValueError('Malformed checked study summary') from exc
