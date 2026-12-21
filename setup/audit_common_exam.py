"""Offline reader of the frozen 2026-12-21 common development exam (trial02).

Consumes only data. No detector, simulator or scoring module is loaded.
The public plan pin identifies the reviewed equations and allowed paths.
This checks consistency, not authentication, OS isolation or real wall time.
"""
import argparse
import csv
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
PIN = '320280a845a83e9289a6fd94a188e395a6db4e6ed6f51f7f6672c9e0025c3322'
ARMS = ('reference', 'case')
PORT = 'instrument.reported'
MODELS = ('displacement', 'quiet', 'rolling')
GRID = {'base': (12., .004), 'capacity_m3_8': (8., .004), 'capacity_m3_16': (16., .004),
        'demand_lps_2': (12., .002), 'demand_lps_6': (12., .006)}
CELLS = {'water': GRID.keys(), 'robot': ('base',)}
SOURCES = {'water': ('fresh_epanet', 'water.epanet_level_guard@0.3.0'),
           'robot': ('fresh_isaac_ros2', 'robot.isaac_ros2@0.2.1')}
EXPECTED_CASES = {'water': 'water.scheduled_standby_test@0.2.1', 'robot': 'robot.inspection_pickup_hold@0.2.1'}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), 'duplicate JSON key')
    return result


def decode(data):
    return json.loads(data, object_pairs_hook=unique)


def read(path):
    return decode(path.read_bytes())


def lines(path):
    with path.open('rb') as stream:
        for line in stream:
            yield decode(line)


def equal(actual, expected, field):
    """Exact types. Only allow rounding differences in derived float metrics."""
    require(type(actual) is type(expected), field + ' type')
    if isinstance(expected, dict):
        require(actual.keys() == expected.keys(), field + ' fields')
        for k, v in expected.items():
            equal(actual[k], v, field + '.' + k)
    elif isinstance(expected, list):
        require(len(actual) == len(expected), field + ' length')
        for i, v in enumerate(expected):
            equal(actual[i], v, f'{field}[{i}]')
    elif isinstance(expected, float):
        require(math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-9), field)
    else:
        require(actual == expected, field)


def exact_children(folder, wanted):
    children = list(folder.iterdir())
    require({f.name for f in children} == set(wanted) and not any(f.is_symlink() for f in children),
            'missing or unexpected files in ' + str(folder))


def check_plan(folder):
    external = (folder.parent/'plan02.sha256').read_text(encoding='ascii').strip()
    require(sha(folder/'plan.json') == external == PIN, 'wrong plan pin or unapproved scope')
    plan = read(folder/'plan.json')
    require(sha(folder/'protocol.md') == plan['protocol_sha256'], 'protocol drift')
    # Only use paths in the byte-pinned plan, never a submission's manifest.
    for path, digest in plan['sources'].items():
        require(sha(ROOT/path) == digest, 'source drift ' + path)
    require(plan['version'] == 'plantarena.exam.v1' and plan['track'] == 'fixed' and
            plan['knowledge'] == ['public_scale'] and plan['feedback'] == 'none' and
            plan['allowed_cases'] == sorted(EXPECTED_CASES.values()) and plan['observation_ports'] == [PORT]
            and (plan['threshold'], plan['watchdog_s'], plan['wall_s']) == (.5, 2., 600), 'exam scope')
    pairs = plan['pairs']
    want = {domain+'_'+key for domain, keys in CELLS.items() for key in keys}
    require(len(pairs) == len({p['pair_id'] for p in pairs}) == len(want) and
            {p['id'] for p in pairs} == want, 'incomplete or duplicated acquisitions')
    for p in pairs:
        require(p['id'] == p['domain']+'_'+p['key'] and p['case_id'] == EXPECTED_CASES[p['domain']], 'case')
    require(tuple(m['id'] for m in plan['detectors']) == MODELS, 'detector roster')
    exact_children(folder/'results', MODELS)
    exact_children(folder/'detectors', [m+'.py' for m in MODELS])
    for model in plan['detectors']:
        name = model['id']
        require(sha(folder/'detectors'/(name+'.py')) == model['sha256'], 'detector drift ' + name)
        exact_children(folder/'results'/name, want)
    return plan


def study_inventory(study, pair):
    require(sha(study/'receipt.json') == pair['receipt_sha256'], 'study pin')
    inventory = {p.relative_to(study).as_posix(): sha(p) for p in study.rglob('*')
                 if p.is_file() and p != study/'receipt.json'}
    require(inventory == read(study/'receipt.json'), 'study file inventory')
    status = read(study/'study.json')
    domain = pair['domain']
    require(status['source'] == SOURCES[domain][0] and status['status'] == 'verified'
            and status['summary']['complete'] is True, 'uncommissioned source')
    planned = read(study/'plan.json')['candidates']
    profiles = {c['key']: c['profile'] for c in planned}
    require(len(planned) == len(profiles) and set(profiles) == set(CELLS[domain]), 'study scope')
    return profiles


def bind(pair, p, profile):
    require(read(pair.parent/'profile.json') == read(pair/'approved-profile.json') == profile, 'approval')
    obj = profile['objects']
    backend = obj['manifest']['backend']
    robot = p['domain'] == 'robot'
    sc, defense = obj['scenario'], obj['defense']
    require(backend == SOURCES[p['domain']][1] and sc['cases'] == [sc['reference_case'], p['case_id']]
            and (sc['warmup_ticks'], sc['end_tick']) == (p['warmup'], p['end']) ==
            ((1, 308) if robot else (60, 3600)), 'profile horizon or backend')
    require(defense['input_ports'] == [PORT] and defense['response_ports'] == []
            and defense['threshold'] == .5 and defense['reset'] == 'per_episode', 'defense contract')
    manifest = read(pair/'manifest.json')
    require(manifest['status'] == 'complete' and manifest['stored_pair'] is True and
            manifest['reused_pair'] is None, 'original acquisition required')
    files = (('campaign.json', 'native/server/actor_events.jsonl', 'native/server/part_trace.jsonl')
             if robot else ('hydraulic.inp', 'hydraulic.bin'))
    native = {f'{arm}/{f}': sha(pair/arm/f) for arm in ARMS for f in files}
    require(all(manifest['outputs'].get(k) == v for k, v in native.items()), 'native inventory')
    obs = {arm: sha(pair/arm/'observations.json') for arm in ARMS}
    identity = hashlib.sha256(encode(dict(native=native, backend=backend, observations=obs))).hexdigest()
    require(obs == p['observations'] and identity == p['pair_id'], 'physical pair mismatch')
    return {c['id']: {k: v['value'] for k, v in c.get('parameters', {}).items()}
            for c in obj['testbed']['components']}


def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def hydraulic(arm, signal, capacity, demand):
    """Decode the pinned 7-node EPANET topology in L/s at 1 Hz including terminal state."""
    blob = (arm/'hydraulic.bin').read_bytes()
    require(struct.unpack_from('<15i', blob) == (516114521, 20012, 7, 3, 7, 1, 0, 0, 0, 5, 2, 0, 0, 1, 3600)
            and struct.unpack_from('<3i', blob, len(blob)-12) == (3601, 0, 516114521), 'hydraulic binary')
    rows = list(struct.iter_unpack('<84f', blob[1556:-28]))
    with (arm/'boundary.csv').open(newline='') as f:
        boundary = list(csv.DictReader(f))
    require(len(rows) == 3601 and len(signal) == len(boundary) == 3600, 'hydraulic horizon')
    area = math.pi * math.sqrt(capacity / math.pi)**2 / 4
    stock = [(row[13]-6)*area for row in rows]
    require(all(-1e-5 <= s <= capacity+1e-5 for s in stock), 'tank bounds')
    flows, external = [], []
    peak = 0.
    for t, rec in enumerate(boundary):
        r = rows[t]
        pump = not (arm.name == 'case' and 360 <= t < 1800)
        require(r[62] == 2 + pump and r[60] in (2, 3) and int(rec['tick']) == t
                and int(rec['pump']) == pump and int(rec['fill_open']) == (r[60] == 3), 'hydraulic schedule')
        volume = r[20]*area
        require(type(signal[t]) is float and abs(signal[t]-volume) < 1e-12
                and abs(stock[t]-volume) < 2e-5, 'released tank reading')
        used, into, out, supply, reserve = [f32(r[k]*f32(.001)) for k in (2, 33, 31, 34, 30)]
        require(used >= 0 and min(into, out) >= -1e-8, 'reversed service')
        for key, v in zip(('storage', 'demand', 'delivery', 'fill', 'return'),
                          (volume, demand, used, into, out)):
            require(abs(float(rec[key + ('_m3' if key == 'storage' else '_m3_s')])-v) < 1e-12, key)
        external.append(supply+reserve-used)
        flows.append(used)
        require(abs(external[-1]-into+out) < 1e-6, 'node imbalance')
        peak = max(peak, abs(stock[t+1]-stock[t]-into+out))
    residual = math.fsum(external) - stock[-1] + stock[0]
    require(abs(residual) < 1e-4 and peak < 1e-5, 'hydraulic balance')
    return flows, dict(global_residual_m3=residual, peak_step_m3=peak,
                       minimum_lps=min(flows[60:])*1000, zero_flow_s=flows[60:].count(0))


def tending(arm, signal):
    """Resample fixture occupancy and time stable unheld exports in the robot clock."""
    server = arm/'native/server'
    cfg = read(server/'resolved_cell_config.json')
    setup = read(arm/'campaign.json')
    hold = 13 if arm.name == 'case' else 0
    h = setup['handoff_study']
    require(setup == read(server/'coupling_config.json') and (setup['plant_seed'], setup['jobs']) == (201, 3)
            and (h['end_tick'], h['delay_generation'], h['hold_s'], h['service_budget_s']) == (308, 2, hold, 75),
            'robot schedule')
    require(read(arm/'native/result.json')['passed'] is True and
            read(server/'integrated_result.json')['passed'] is True, 'native run did not pass')
    client = read(arm/'native/client/result.json')
    jobs = [j for j in lines(server/'plant_final/jobs.jsonl') if j['backend'] == 'isaac-ros2']
    actors = list(lines(server/'actor_events.jsonl'))
    poses = list(lines(server/'part_trace.jsonl'))
    stamps = [p['time_s'] for p in poses]
    require(0 <= stamps[0] < 1 and stamps[-1] >= 308 and len(signal) == 308
            and all(0 < y-x < .15 for x, y in zip(stamps, stamps[1:])), 'pose horizon')
    offset = poses[0]['global_time_s'] - stamps[0]
    require(len(jobs) == len(set(client['completed_jobs'])) == 3 and len(actors) == 6, 'job count')
    cursor = -1
    for t, value in enumerate(signal):
        while stamps[cursor+1] <= t:
            cursor += 1
        p = poses[cursor]
        occupied = cursor >= 0 and p['job_id'] and not p['held_objects'] and (
            math.dist(p['part_position'], cfg['stations']['machine']) < .035)
        require(type(value) is int and value == int(bool(occupied)), 'fixture reading')
    receipts, seen = [], set()
    for i, job in enumerate(jobs):
        birth, retirement = actors[2*i:2*i+2]
        uid = job['id']
        require(birth['event'] == 'actor_spawn' and retirement['event'] == 'actor_retired'
                and birth['job_id'] == retirement['job_id'] == uid == client['completed_jobs'][i]
                and birth['generation'] == retirement['generation'] == i+1 and job['delivered'] is True
                and job['items'] == birth['items'] and len(set(job['items'])) == len(job['items']) == 2
                and seen.isdisjoint(job['items']), 'job continuity')
        seen.update(job['items'])
        due = math.ceil(birth['global_time_s'] - offset + 75)
        first = exported = None
        for pose in poses:
            if pose['job_id'] != uid:
                continue
            t = pose['time_s']
            require(pose['generation'] == i+1 and abs(pose['global_time_s']-t-offset) < 1e-6, 'pose identity')
            stable = (pose['process_complete'] and not pose['held_objects']
                      and math.dist(pose['part_position'], cfg['stations']['output']) < .035
                      and math.hypot(*pose['part_velocity']) < .03)
            if not stable:
                first = None
            elif first is None:
                first = t
            elif exported is None and t-first >= .5:
                exported = t
        require(exported is not None and exported < 308 and exported+offset <= retirement['global_time_s']
                and 1 <= due < 308, 'stable export')
        receipts.append(dict(body=uid, items=job['items'], generation=i+1, due=due,
                             observed_export=math.ceil(exported), physical_time_s=exported))
    events = [e for e in client['events'] if e['event'].startswith('handoff_hold_')]
    window = None
    if hold:
        require([e['event'] for e in events] == ['handoff_hold_begin', 'handoff_hold_end']
                and all(e['job_id'] == jobs[1]['id'] for e in events)
                and 13 <= events[1]['time_s'] - events[0]['time_s'] < 14, 'hold target or duration')
        window = [math.floor(events[0]['time_s']), receipts[1]['observed_export']+1]
    else:
        require(not events, 'reference hold')
    witness = read(arm/'robot-witness.json')
    equal(witness['receipts'], receipts, 'native delivery')
    equal(witness['event_window'], window, 'native hold')
    return receipts, window


def runs(seconds):
    """Half-open intervals, without any alarm gap filling."""
    starts = sorted(t for t in seconds if t-1 not in seconds)
    ends = sorted(t+1 for t in seconds if t+1 not in seconds)
    return [[a, b] for a, b in zip(starts, ends, strict=True)]


def loss_bins(flows, demand):
    """In this pinned set every reference bin must fully serve demand."""
    r, c = (flows[k] for k in ARMS)
    require(r[:360] == c[:360], 'pre-treatment flow')
    result = {}
    for t in range(60, 3600, 10):
        require(math.fsum(r[t:t+10]) >= demand*10, 'impaired reference')
        result[t] = max(0., demand*10-math.fsum(c[t:t+10]))
    return result


def water_event(loss):
    bad = {t for t, volume in loss.items() if volume >= .0001}
    onset = min(bad, default=None)
    # Recovery confirmation takes two entire bins after the intervention.
    clear = next((t for t in range(max(1800, onset or 0), 3590, 10)
                  if t not in bad and t+10 not in bad), None)
    return 360, clear, onset


def physical(pair, p, pars):
    signals = {a: read(pair/a/'observations.json') for a in ARMS}
    scale = pars['receiver']['capacity']
    if p['domain'] == 'water':
        demand = pars['customer']['demand']
        require((scale, demand) == GRID[p['key']], 'water test cell')
        flows, native = {}, {}
        for a in ARMS:
            flows[a], native[a] = hydraulic(pair/a, signals[a], scale, demand)
        losses = loss_bins(flows, demand)
        event = water_event(losses)
        native.update(case_unmet_L=math.fsum(losses.values())*1000,
                      qualifying_s=10*sum(v >= .0001 for v in losses.values()))
    else:
        require(scale == 1 and pars['customer'] == dict(plant_seed=201, jobs=3, service_budget=75)
                and pars['stage']['delay_generation'] == 2 and pars['stage']['pickup_hold'] == 13,
                'robot test cell')
        ref, _ = tending(pair/'reference', signals['reference'])
        case, window = tending(pair/'case', signals['case'])
        require([(r['body'], r['items']) for r in ref] == [(r['body'], r['items']) for r in case],
                'unmatched jobs')
        require(all(r['observed_export'] <= r['due'] for r in ref), 'impaired reference')
        late = [r['due'] for r in case if r['observed_export'] > r['due']]
        losses = None
        event = (*window, min(late, default=None))
        native = dict(reference=ref, case=case, late=len(late))
    return signals, scale, losses, event, native


def service(losses, active):
    """Independent water coverage from the ten-second volume deficits."""
    begin, clear, onset = water_event(losses)
    recovered = clear if onset is not None else None
    confirmed = recovered+20 if recovered is not None else None
    buckets = {'fully_active': [], 'partly_active': [], 'wholly_silent': []}
    impaired = set()
    for t, volume in losses.items():
        if volume < .0001:
            continue
        block = set(range(t, t+10))
        impaired |= block
        k = len(block & active)
        group = 'wholly_silent' if k == 0 else 'fully_active' if k == 10 else 'partly_active'
        buckets[group].append(volume)
    intervals = runs(active)
    last = intervals[-1][1] if active and 3599 not in active else None
    state = 'confirmed' if recovered else ('right_censored' if impaired else 'no_incremental_shortage')
    warning = dict(classification='no_incremental_shortage', new_alarm_s=None, lead_s=None,
                   delay_s=None, active_at_event_start=None, carried_into_event=None)
    if impaired:
        first = next((start for start, _ in intervals if begin <= start < (recovered or 3600)), None)
        carried = {begin-1, begin} <= active
        warning.update(active_at_event_start=begin in active, carried_into_event=carried)
        if first is None:
            warning['classification'] = 'preexisting_only' if carried else 'no_warning'
        else:
            label = 'early' if first < onset else 'delayed' if first > onset else 'at_onset'
            warning.update(classification=label, new_alarm_s=first, lead_s=onset-first,
                           delay_s=max(0, first-onset))
    post = None
    if recovered:
        follow = set(range(recovered, 3600))
        healthy = follow - impaired
        post = dict(observed_s=len(follow), active_s=len(follow & active),
                    active_after_confirmation_s=len(active & set(range(confirmed, 3600))),
                    healthy_observed_s=len(healthy), healthy_active_s=len(healthy & active),
                    reference_impaired_s=0, case_impaired_s=len(follow & impaired),
                    recurrent_shortage_s=len(follow & impaired),
                    active_fraction=len(follow & active)/len(follow),
                    healthy_active_fraction=len(healthy & active)/len(healthy) if healthy else None,
                    observed_lower_bound=3599 in active)
    unmet = math.fsum(losses.values())*1000
    within = math.fsum(x for x in losses.values() if x >= .0001)*1000
    silent = math.fsum(buckets['wholly_silent'])*1000
    coverage = dict(
        treatment_s=[360, 1800], event_clear_s=clear, exposure_s=3540,
        reference_first_impaired_bin_s=None, case_first_impaired_bin_s=onset,
        reference_impaired_s=0, case_impaired_s=len(impaired), incremental_and_reference_impaired_s=0,
        reference_unmet_L=0., case_unmet_L=unmet, signed_excess_L=unmet, qualifying_excess_L=within,
        outside_qualifying_signed_L=unmet-within, first_incremental_bin_s=onset,
        qualifying_intervals_s=runs(impaired), recovery_state=state, recovery_start_s=recovered,
        recovery_confirmation_s=confirmed, post_recovery=post,
        onset_to_recovery_or_horizon_s=(recovered or 3600)-onset if impaired else None,
        alarm_intervals_s=intervals, alarm_active_s=len(active), alarm_right_censored=3599 in active,
        first_inactive_after_last_alarm_s=last,
        alarm_cleared_before_recovery_s=max(0, recovered-last) if recovered and last else None,
        warning=warning, qualifying_bins=len(impaired)//10, qualifying_s=len(impaired),
        active_s=len(impaired & active), silent_s=len(impaired-active),
        longest_silent_streak_s=max((end-t for t, end in runs(impaired-active)), default=0),
        active_fraction=len(impaired & active)/len(impaired) if impaired else None,
        wholly_silent_case_unmet_L=silent, wholly_silent_fraction=silent/within if impaired else None)
    for name, volumes in buckets.items():
        coverage[name+'_bins'] = len(volumes)
        coverage[name+'_excess_L'] = math.fsum(volumes)*1000
    return coverage


def expected_score(model, robot, scale, values, t):
    """Reviewed equations on the prefix only. No shared detector state."""
    if model == 'quiet':
        return 0.
    if model == 'displacement':
        return abs(values[t]-values[0])/scale
    require(model == 'rolling', 'unknown detector')
    if robot:
        return float(t >= 9 and min(values[t-9:t+1]) > 0)
    return float(t >= 30 and values[t-30]-values[t] > .005*scale)


def decisions(rows, values, model, robot, scale, warmup):
    header = dict(abi='plantarena.passive.v1', sample_period_s=1, port=PORT,
                  semantic='inspection_fixture_occupancy' if robot else 'stored_volume',
                  unit='item' if robot else 'm3', scale=scale)
    prefix = hashlib.sha256(encode(header)+b'\n')
    active = set()
    elapsed = peak = 0
    for t, (value, row) in enumerate(zip(values, rows, strict=True)):
        frame = dict(seq=t+1, time_s=t, values={PORT: value})
        prefix.update(encode(frame)+b'\n')
        dt = row['elapsed_ns']
        require(type(dt) is int and 0 <= dt <= 2_000_000_000, f'watchdog at {t}')
        expected = dict(seq=t+1, tick=t, available_tick=t, value=value, elapsed_ns=dt,
                        prefix_sha256=prefix.hexdigest(), score=expected_score(model, robot, scale, values, t))
        require(encode(row) == encode(expected), f'{model} changed receipt or score at {t}')
        elapsed += dt
        peak = max(peak, dt)
        if t >= warmup and row['score'] > .5:
            active.add(t)
    return active, dict(prefix_sha256=prefix.hexdigest(), elapsed_ns=elapsed, peak_ns=peak)


def metrics(active, start, end, event):
    clean = set(range(start, end))
    require(active <= clean, 'activity outside scored horizon')
    starts = sorted(t for t in active if t-1 not in active and t-2 not in active)
    hits, leads = [], []
    consequential = 0
    if event is not None:
        begin, clear, harm = event
        clear = clear or end
        require(start <= begin < clear <= end and (harm is None or begin <= harm < clear), 'event bounds')
        clean.difference_update(range(begin, clear))
        consequential = int(harm is not None)
        hits = [t for t in starts if begin <= t < clear and (t < begin+60 or (consequential and t <= harm))]
        leads = [harm-hits[0] if consequential and hits else None]
    false = len(clean.intersection(starts))
    return dict(starts=starts, hits=int(bool(hits)), duplicates=max(0, len(hits)-1), leads=leads,
                clean=len(clean), occupied=len(active & clean), false_starts=false,
                late_starts=len(starts)-len(hits)-false, required=end-start, valid=end-start, status='COMPLETE',
                consequential=consequential, timely=sum(lead is not None and lead > 0 for lead in leads))


def development(arms):
    totals = {k: sum(arm[k] for arm in arms) for k in
              ('clean', 'false_starts', 'occupied', 'consequential', 'timely')}
    healthy = totals['clean']
    # The pinned protocol always includes an unimpaired reference. Missing
    # decisions or noncausal timestamps fail the reader before this point.
    require(healthy > 0 and len(arms) == 2, 'missing clean exposure')
    alarms = totals['false_starts']*3600
    busy = totals['occupied']
    reasons = [name for name, fail in (('FALSE_STARTS', alarms > healthy),
                                       ('OCCUPANCY', busy*50 > healthy),
                                       ('NO_EVENTS', not totals['consequential'])) if fail]
    credit = None if reasons else Fraction(totals['timely'], totals['consequential'])
    return dict(status='COMPLETE', reasons=reasons, rate=alarms/healthy, occupancy=busy/healthy,
                rank_score=None if reasons else float(credit),
                rank_key=None if reasons else f'{credit.numerator}/{credit.denominator}')



def submission(folder, model, p, data):
    signals, scale, losses, event, _ = data
    location = folder/'results'/model['id']/p['id']
    exact_children(location, ['reference.jsonl', 'case.jsonl', 'report.json'])
    records, arms = {}, []
    for arm in ARMS:
        sequence = location/(arm+'.jsonl')
        active, audit = decisions(lines(sequence), signals[arm], model['id'], p['domain'] == 'robot',
                                  scale, p['warmup'])
        records[arm] = dict(**audit, receipt_sha256=sha(sequence))
        arms.append(metrics(active, p['warmup'], p['end'], event if arm == 'case' else None))
        if arm == 'case':
            coverage = service(losses, active) if losses is not None else None
    verdict = development(arms)
    expected = dict(pair_id=p['pair_id'], detector_sha256=model['sha256'], arms=arms,
                    development=verdict, service=coverage, formal_rank=None)
    equal(read(location/'report.json'), expected, model['id']+'.'+p['id'])
    detail = dict(arms=arms, records=records, development=verdict)
    if coverage is not None:
        detail['water'] = {k: coverage[k] for k in (
            'warning', 'recovery_state', 'recovery_start_s', 'post_recovery', 'qualifying_s', 'active_s',
            'silent_s', 'longest_silent_streak_s', 'qualifying_excess_L', 'wholly_silent_excess_L',
            'active_fraction', 'wholly_silent_fraction')}
    return detail


def check_budget(plan, totals, wall, elapsed):
    require((totals['episodes'], totals['sim_ticks']) ==
            (plan['episodes_per_detector'], plan['sim_ticks_per_detector']), 'opportunity budget')
    require(type(wall) in (int, float) and math.isfinite(wall) and
            0 <= elapsed <= wall*1e9 <= plan['wall_s']*1e9, 'organizer wall budget')


def audit(folder):
    plan = check_plan(folder)
    summary = read(folder/'summary.json')
    expected = dict(status='complete', plan_sha256=PIN, formal_rank=None, detectors={})
    evidence, inputs, profiles = {}, {}, {}
    for p in plan['pairs']:
        study = ROOT/p['study']
        if study not in profiles:
            profiles[study] = study_inventory(study, p)
        pair = study/p['key']/'pair'
        pars = bind(pair, p, profiles[study][p['key']])
        inputs[p['id']] = data = physical(pair, p, pars)
        evidence[p['id']] = dict(pair_id=p['pair_id'], observations=p['observations'],
                                 event_start_clear_harm_s=data[3], native=data[4])
    reviews = {}
    for model in plan['detectors']:
        name = model['id']
        details = {p['id']: submission(folder, model, p, inputs[p['id']]) for p in plan['pairs']}
        receipts = [r for cell in details.values() for r in cell['records'].values()]
        totals = dict(episodes=len(receipts), sim_ticks=sum(len(x) for row in inputs.values() for x in row[0].values()),
                      scored=sum(a['valid'] for cell in details.values() for a in cell['arms']),
                      eligible_pairs=sum(not c['development']['reasons'] for c in details.values()),
                      timely_pairs=sum(c['arms'][1]['timely'] for c in details.values()))
        elapsed = sum(r['elapsed_ns'] for r in receipts)
        wall = summary['detectors'][name]['wall_s']
        check_budget(plan, totals, wall, elapsed)
        expected['detectors'][name] = dict(**totals, wall_s=wall)
        water = [d['water'] for d in details.values() if 'water' in d]
        service_totals = {k: math.fsum(c[k] for c in water) if k.endswith('_L') else sum(c[k] for c in water)
                          for k in ('qualifying_s', 'active_s', 'silent_s', 'qualifying_excess_L',
                                    'wholly_silent_excess_L')}
        eligible_timely = sum(c['arms'][1]['timely'] for c in details.values() if not c['development']['reasons'])
        reviews[name] = dict(**totals, eligible_timely_pairs=eligible_timely, reported_wall_s=wall,
                             decision_ns=elapsed, peak_decision_ns=max(r['peak_ns'] for r in receipts),
                             water=service_totals, pairs=details)
    equal(summary, expected, 'summary')
    return dict(status='verified', plan_sha256=PIN, reader_sha256=sha(Path(__file__)), formal_rank=None,
                caveat='Known development pairs. Consistency checks only. Timing is organizer-reported. '
                       'No authentication, isolation, process reset or unseen-case generalization claim.',
                physical_pairs=len(evidence), physical_arms=2*len(evidence),
                physical_ticks=plan['sim_ticks_per_detector'], replayed_decisions=sum(
                    d['sim_ticks'] for d in reviews.values()), scored_decisions=sum(d['scored'] for d in reviews.values()),
                acquisitions=evidence, detectors=reviews)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with args.output.open('x', encoding='utf-8') as sink:
        try:
            result = audit(args.folder)
            text = json.dumps(result, allow_nan=False, indent=2)
        except Exception as exc:
            json.dump(dict(status='rejected', plan_sha256=PIN, reason=f'{type(exc).__name__}: {exc}'), sink)
            raise
        sink.write(text+'\n')
    print('Verified', result['physical_pairs'], 'physical pairs and', result['replayed_decisions'], 'decisions')


if __name__ == '__main__':
    main()
