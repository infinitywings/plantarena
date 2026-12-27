"""Read an already acquired checked-guard water pair, without participant code.

Call review_pair after the native hydraulic checks and inventory verification.
Only the recorded public, timing, private boundary and scoring evidence is in
scope. A matched score prefix does not prove a participant is deterministic
or isolated. Scores use virtual availability, not an inferred real-time SLA.
"""
from __future__ import annotations

from copy import deepcopy
import csv
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path
import re

from . import service_coverage as coverage
from . import study_fairness as fair

BACKEND = 'water.epanet23_checked_guard@0.7.0'
SOURCE = 'Local modified EPANET 2.3 diagnostic, guarded split storage. No physical release.'
LINEAGE = 'water.split_storage@0.3.0'
START, END, GRID = 60, 3600, 10
WINDOW = (360, 1800)
MINIMUM = .0001
ARMS = ('reference', 'case')
FIELDS = ['tick', 'storage_m3', 'demand_m3_s', 'delivery_m3_s',
          'fill_m3_s', 'return_m3_s', 'pump', 'fill_open']
check = fair.check


def _number(token):
    """Require finite, round-trippable producer quantities, including tiny flows."""
    value = float(token)
    check(math.isfinite(value) and Decimal(str(value)) == Decimal(token),
          'Number differs from its binary64 round trip')
    return value


def _read(path):
    def reject(token):
        raise ValueError('Invalid JSON constant ' + token)
    check(path.is_file() and not path.is_symlink(), 'Missing or indirect ' + path.name)
    return json.loads(path.read_bytes(), object_pairs_hook=fair.unique_object,
                      parse_float=_number, parse_constant=reject)


def _contract(pair, digest):
    approved, attached, meta = (_read(pair / k) for k in ('approved-profile.json', 'profile.json', 'detector.json'))
    obj = approved['objects']
    manifest = obj['manifest']
    bed = obj['testbed']
    check(approved['schema_version'] == '0.2.1' and manifest['backend'] == BACKEND and
          manifest['qualification'] == 'illustrative' and bed['lineage_root'] == LINEAGE
          and bed['domain_pack'] == 'water.pack@0.2.1', 'Unsupported water backend or claim')
    check([s['adapter'] for s in manifest['subsystems'] if 'receiver' in s['components']] == [BACKEND],
          'Inconsistent hydraulic adapter')
    threshold = obj['defense']['threshold']
    check(fair.number(threshold) and (threshold == 0 or 1e-4 <= abs(threshold) <= 2**53),
          'Unsupported scoring threshold')
    check(set(meta) == {'abi', 'sha256', 'module_name', 'threshold', 'mode'}
          and meta['mode'] == 'trusted local module' and meta['abi'] == 'plantarena.passive.v1'
          and meta['sha256'] == digest and fair.number(meta['threshold']) and meta['threshold'] == threshold
          and isinstance(meta['module_name'], str) and meta['module_name'].endswith('.py')
          and '/' not in meta['module_name'] and '\\' not in meta['module_name'], 'Detector metadata')
    check(obj['defense']['artifact'] == 'water.user_submission@0.2.1', 'Expected unbound defense')
    expected = deepcopy(approved)
    defense = expected['objects']['defense']
    defense['artifact'] = 'user.d' + digest + '@0.2.1'
    signature = fair.identity({k: v for k, v in defense.items() if k != 'id'})
    expected['uses']['defense'] = defense['id'] = 'user.monitor.d' + signature + '@0.2.1'
    check(fair.identity(attached) == fair.identity(expected), 'Attached profile differs from approval')
    protocol = obj['protocol']
    scenario = obj['scenario']
    threat = obj['threat']
    check(approved['uses'] == {k: v['id'] for k, v in obj.items()}
          and scenario['testbed'] == bed['id'] == threat['testbed']
          and protocol['claim'] == 'unmet_volume' and protocol['unit'] == 'm3'
          and protocol['track'] == 'diagnostic', 'Wrong study scope')
    check([scenario['warmup_ticks'], scenario['end_tick']] == [START, END] and
          all(type(scenario[k]) is int for k in ('warmup_ticks', 'end_tick')) and
          scenario['cases'] == ['water.normal@0.2.1', 'water.scheduled_standby_test@0.2.1'] and
          scenario['reference_case'] == scenario['cases'][0], 'Intervention contract')
    check(threat['actor'] == 'external_observer' and threat['feedback'] == 'none'
          and threat['knowledge'] == ['water.public_inventory@0.2.1']
          and threat['allowed_cases'] == scenario['cases'][1:]
          and defense['mode'] == 'causal' and defense['output'] == 'score'
          and defense['reset'] == 'per_episode' and defense['response_ports'] == []
          and threat['observation_ports'] == defense['input_ports'] == ['instrument.reported'],
          'Incompatible observation or detector contract')
    check([i['port'] for i in protocol['inputs']] == ['observer.demand', 'observer.delivery'],
          'Invalid judge ports')
    ports = [p for p in bed['ports'] if p['id'] == 'instrument.reported']
    check(len(ports) == 1 and all(ports[0][k] == v for k, v in dict(
        category='measurement', component='instrument', classification='released', direction='out',
        clock='sample', type='quantity', unit='m3', semantic_key='water.reported').items()), 'Wrong public signal')
    fair.equal(bed['tick_ns'], 10**9, 'Clock unit')
    fair.equal([v for v in bed['clocks'] if v['id'] == 'sample'],
               [dict(id='sample', period_ticks=1, phase_ticks=0)], 'Sampling clock')
    fair.equal(protocol['observation'], dict(clock='sample', deadline_ticks=0, age_limit_ticks=1,
                                             snapshot='as_of_opportunity'), 'Observation timing')
    fair.equal(protocol['budget'], dict(episodes=2, sim_ticks=7200, wall_s=21600, model_calls=0,
                                        scope='per_submission_all_arms'), 'Budget')
    fair.equal(protocol['scoring'], fair.SCORING, 'Scoring')
    accounting = dict(grid_ticks=GRID, alignment='warmup', method='positive_part_after_bin_mean',
                      increment_threshold=MINIMUM)
    check(fair.identity(protocol['accounting']) == fair.identity(accounting), 'Service accounting')
    params = {v['id']: v['parameters'] for v in bed['components']}
    check(len(params) == len(bed['components']), 'Duplicate equipment')
    capacity, demand = params['receiver']['capacity'], params['customer']['demand']
    check(capacity['unit'] == 'm3' and fair.number(capacity['value']) and 8 <= capacity['value'] <= 16
          and demand['unit'] == 'm3/s' and fair.number(demand['value']) and .002 <= demand['value'] <= .006
          and (Decimal(str(demand['value'])) * 10**13) % 1 == 0, 'Out-of-scope storage or demand')
    check(params['float'] == dict(close_level={'value': 3.8, 'unit': 'm'},
                                  open_level={'value': 3.5, 'unit': 'm'}), 'Storage control')
    return attached['objects'], capacity['value'], demand['value'], coverage.Rules(START, END, GRID, MINIMUM, 20, threshold)


def _arm(folder, rates, column, standby, capacity, demand, rules):
    check(folder.is_dir() and not folder.is_symlink(), 'Expected local arm')
    observations = _read(folder / 'observations.json')
    scores = _read(folder / 'scores.json')
    timing = _read(folder / 'timing.json')
    check(type(observations) is list and len(observations) == END and type(scores) is list,
          'Public sample horizon')
    active = coverage.flags(scores, rules)
    check(set(timing) == {'samples', 'mode', 'watchdog_s', 'maximum_wall_ms', 'mean_wall_ms'} and
          type(timing['samples']) is int and timing['samples'] == END and
          timing['mode'] == 'virtual availability at release; wall watchdog' and
          all(fair.number(timing[k]) for k in ('watchdog_s', 'maximum_wall_ms', 'mean_wall_ms')) and
          timing['watchdog_s'] > 0 and 0 <= timing['mean_wall_ms'] <= timing['maximum_wall_ms']
          <= 1000*timing['watchdog_s'], 'Invalid detector timing evidence')
    values = []
    boundary = folder / 'boundary.csv'
    check(boundary.is_file() and not boundary.is_symlink(), 'Missing or indirect boundary')
    with boundary.open(encoding='ascii', newline='') as f:
        stream = csv.reader(f)
        check(next(stream, None) == FIELDS, 'Boundary channel list')
        for t, raw in zip(range(END), stream, strict=True):
            check(len(raw) == len(FIELDS) and raw[0] == str(t) and raw[7] in ('0', '1') and
                  raw[6] == str(int(not (standby and WINDOW[0] <= t < WINDOW[1]))), 'Clock or pump state')
            stock, requested, delivered, into, out = map(_number, raw[1:6])
            check(fair.number(observations[t]) and observations[t] == stock and
                  -1e-5 <= stock <= capacity + 1e-5 and delivered >= 0 and min(into, out) >= -1e-8,
                  'Invalid public observation or flow')
            row = rates[t]
            check(type(row) is list and len(row) == 5 and type(row[0]) is type(row[1]) is int and
                  row[:2] == [t, t+1] and all(fair.number(x) for x in row[2:]) and
                  requested == row[2] == demand and delivered == row[column], 'Boundary/judge mismatch')
            values.append((stock, delivered, into, out, raw[6], raw[7]))
    return values, scores, active, timing['watchdog_s']


def _persistence(result, active):
    onset = result['first_incremental_bin_s']
    recovery = result['recovery_start_s']
    warning = result['warning']['new_alarm_s']
    out = dict(at_shortage_onset=onset in active if onset is not None else None,
               warning_start_s=warning, first_clear_s=None, sustained_until_recovery=None,
               clear_lead_s=None, clear_to_confirmation_s=None, reactivations_before_recovery=None)
    if warning is None:
        return out
    stop = next(right for left, right in result['alarm_intervals_s'] if left == warning)
    if stop < END:
        out['first_clear_s'] = stop
    if recovery is not None:
        out['sustained_until_recovery'] = stop >= recovery
        out['reactivations_before_recovery'] = sum(warning < left < recovery for left, _ in result['alarm_intervals_s'])
        if stop < END:
            out['clear_lead_s'] = max(0, recovery - stop)
            out['clear_to_confirmation_s'] = max(0, result['recovery_confirmation_s'] - stop)
    return out


def _physical(reference, case, demand, rules, measured):
    # Recompute the JS judge's ordered binary64 arithmetic. Compare to the
    # service reader's accurate sums without rounding an event threshold.
    ref_total = case_total = 0.
    first = absolute = None
    excluded = []
    healthy, clear = 0, None
    def integrate(samples):
        total = 0.
        for rate in samples:
            total += rate
        return total
    request = integrate([demand] * GRID)
    for t, row in zip(range(START, END, GRID), measured['ledger'], strict=True):
        ref, alt = [max(0., request-integrate(x[t:t+GRID])) for x in (reference, case)]
        excess = alt - ref
        check(row['start_s'] == t and (alt >= MINIMUM) == row['case_impaired']
              and (ref >= MINIMUM) == row['reference_impaired'] and (excess >= MINIMUM) == row['qualifying'],
              'Unresolved block threshold due to aggregation order')
        if ref >= MINIMUM:
            excluded.append((t, t+GRID))
        if absolute is None and alt >= MINIMUM:
            absolute = t
        if first is None and excess >= MINIMUM:
            first = t
        if t >= WINDOW[1] and clear is None:
            healthy = healthy + GRID if excess < MINIMUM else 0
            if healthy >= rules.dwell:
                clear = t + GRID - healthy
        ref_total += ref
        case_total += alt
    check(first == measured['first_incremental_bin_s'] and absolute == measured['case_first_impaired_bin_s']
          and abs(measured['signed_excess_L'] - (case_total-ref_total)*1000) < 1e-8,
          'Service magnitude or onset mismatch')
    return dict(status='COMPLETE', reference=ref_total, candidate=case_total, excess=case_total-ref_total,
                first_absolute=absolute, first_incremental=first), excluded, clear

def review_pair(pair: Path, *, standby: bool, detector_sha256: str) -> dict:
    """Recompute local diagnostic eligibility and shortage coverage for one pair.

    standby selects the scheduled standby arm. A normal pair must have identical
    physical inputs. Its detector may disagree between resets, in which case
    comparison_available is false. This check uses all identical observations
    from the beginning of each episode, including the warmup.
    """
    pair = Path(pair)
    check(type(standby) is bool and type(detector_sha256) is str
          and re.fullmatch('[0-9a-f]{64}', detector_sha256), 'Invalid treatment or detector digest')
    try:
        return _review(pair, standby, detector_sha256)
    except (KeyError, AttributeError, IndexError, TypeError, OSError, OverflowError,
            InvalidOperation, csv.Error) as exc:
        raise ValueError('Invalid or missing service evidence') from exc


def _review(pair, standby, detector_sha256):
    obj, capacity, demand, rules = _contract(pair, detector_sha256)
    judge = _read(pair / 'judge-input.json')
    check(set(judge) == {'domain', 'maintenance', 'source', 'on', 'off', 'flows'}
          and judge['domain'] == 'water' and judge['maintenance'] is standby and judge['source'] == SOURCE
          and type(judge['on']) is type(judge['off']) is int and (judge['on'], judge['off']) == WINDOW
          and type(judge['flows']) is list and len(judge['flows']) == END, 'Unexpected judge context')
    event = WINDOW if standby else None
    inputs, scores, alarms, watchdog = {}, {}, {}, {}
    for i, arm in enumerate(ARMS):
        inputs[arm], scores[arm], alarms[arm], watchdog[arm] = _arm(
            pair / arm, judge['flows'], i+3, standby and arm == 'case', capacity, demand, rules)
    check(watchdog['reference'] == watchdog['case'], 'Different watchdog budgets')
    common = WINDOW[0] if standby else END
    check(inputs['reference'][:common] == inputs['case'][:common], 'Different pre-event or neutral physical rows')
    prefix = next((t for t in range(END) if inputs['reference'][t][0] != inputs['case'][t][0]), END)
    mismatch = [t for t in range(prefix) if scores['reference'][t][2] != scores['case'][t][2]]
    ref, case = ([row[1] for row in inputs[arm]] for arm in ARMS)
    active = alarms['case']
    service = coverage.service(ref, case, demand, active, rules, event)
    physical, excluded, clear = _physical(ref, case, demand, rules, service)
    check(not standby or service['event_clear_s'] == clear, 'Incompatible recovery window')
    events = [[WINDOW[0], clear, physical['first_incremental']]] if standby else []
    measured = []
    for arm in ARMS:
        result = fair.score(scores[arm], START, END, rules.threshold, events if arm == 'case' else [],
                            excluded, grid=GRID)
        measured.append(dict(result, arm=arm, family=LINEAGE))
    pooled = fair.pool(measured)
    commitments = fair.design_ids(obj, standby)
    derived = dict(domain='water', mode='local_development', physical_source=SOURCE,
                   qualification='illustrative', formal_rank=None, detector_digest=detector_sha256,
                   outcome=physical, events=events, arms=measured, development=pooled, identities=commitments)
    report = _read(pair / 'evaluation.json')
    fair.equal(report, derived, 'Adjudication')
    # Numeric comparison above admits a small tolerance for rate fractions.
    # The physical quantities must match the JS ordered accumulation exactly.
    check(all(report['outcome'][k] == x for k, x in physical.items()), 'Altered physical consequence')
    service['ledger_sha256'] = fair.identity(service.pop('ledger'))
    return dict(verified=True, version='plantarena.checked_service.v1', service_version=coverage.VERSION,
                backend=BACKEND, standby=standby, detector_sha256=detector_sha256, threshold=rules.threshold,
                capacity_m3=capacity, demand_m3_s=demand, watchdog_s=watchdog['case'],
                score_rows=2*END, decisions=sum(x['valid'] for x in measured), physical=physical,
                events=events, arms=measured, development=pooled, eligible=not pooled['reasons'],
                reasons=pooled['reasons'], reference_alarm_s=len(alarms['reference']),
                health_excluded_s=len(excluded) * GRID, service=service,
                persistence=_persistence(service, active), identities=commitments,
                identical_observation_prefix_s=prefix, prefix_score_mismatch_s=mismatch,
                comparison_available=not mismatch, participant_code_executed=False,
                scope='Recorded passive decisions and metered boundaries. Requires separate hydraulic verification.',
                formal_rank=None, admitted=False)
