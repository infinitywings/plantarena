"""Retrospective service metrics on matched, complete Isaac/ROS2 handoff captures."""
import argparse
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path

from .pilot_profile import load, put, sha

HZ = 60
FROZEN_DWELL = '4d648fe033280e7cd3445186fd5de265e0d4ac0be127ee023508e9ee8cf41d97'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def tick(seconds):
    raw = seconds * HZ
    require(abs(raw - round(raw)) < 1e-6, 'Time outside the native 60 Hz lattice')
    return round(raw)


def ceil_grid(t, period, phase=0):
    return phase + ((t - phase + period - 1) // period) * period


def read_rows(path):
    with path.open(encoding='utf8') as stream:
        return [json.loads(line) for line in stream]


def checked_policy(path):
    policy = load(path)
    require(policy['version'] == 'handoff.schedule.v1' and policy['ticks_per_second'] == HZ,
            'Unsupported policy revision or clock')
    require(policy['detector_sha256'] == FROZEN_DWELL, 'This reader requires the frozen dwell detector')
    fields = ('first_due_tick', 'cadence_ticks', 'sensitivity_cadence_ticks', 'propagation_tolerance_ticks')
    require(all(type(policy[k]) is int and policy[k] > 0 for k in fields), 'Invalid schedule or tolerance')
    periods = policy['observer_period_ticks']
    require(len(set(periods)) == len(periods) and HZ in periods and
            all(type(p) is int and p >= 4 and p % 2 == 0 for p in periods), 'Invalid sampling periods')
    require(policy['phase_fractions'] == [0, 0.5], 'Use zero and half-period phases')
    return policy


def verify_archive(folder, policy):
    index_file = folder / 'archive_sha256.json'
    require(sha(index_file) == policy['source_index_sha256'][folder.name], 'Archive index changed')
    index = load(index_file)
    tags = sorted(Path(name).parent.name for name in index if name.endswith('/attempt.json'))
    require(tags and set(tags) == {f.parent.name for f in folder.glob('*/attempt.json')}, 'Attempt roster differs')
    for name, digest in index.items():
        path = (folder / name).resolve()
        require(path.is_relative_to(folder) and sha(path) == digest, f'Archive mismatch at {name}')
    require(sha(folder / 'inspection_dwell.py') == FROZEN_DWELL, 'Detector digest differs')
    for tag in tags:
        prefix = tag + '/pair/'
        manifest = load(folder / tag / 'pair/manifest.json')
        require(manifest['status']=='complete' and prefix+'manifest.json' in index and
                all(index.get(prefix+name)==digest for name,digest in manifest['outputs'].items()),
                f'Unverified source dossier {tag}')
    return tags


@dataclass
class Trace:
    times: list
    occupied: list
    supported: list
    births: list
    identities: list
    stable_ticks: int
    hold: list

    def observe(self, grid):
        indices = [bisect_right(self.times, t) - 1 for t in grid]
        return ([self.occupied[i] if i >= 0 else 0 for i in indices],
                [self.supported[i] if i >= 0 else 0 for i in indices])

    def release(self, times, identities):
        # A witnessed stable interval requires two or more samples of the same package.
        start = None
        previous = 0
        confirmed = {}
        for t, item in zip(times, identities, strict=True):
            if item != previous:
                start = t
                previous = item
            if item and t - start >= self.stable_ticks:
                confirmed.setdefault(item, t)
        require(set(confirmed) == set(range(1, len(self.births) + 1)), 'Unwitnessed or censored output')
        return [confirmed[i] for i in range(1, len(self.births) + 1)]


def read_arm(folder, attempt, end, case):
    native = folder / 'native'
    server = native / 'server'
    client = load(native / 'client/result.json')
    require(load(native / 'result.json')['passed'] and client['task_success'], 'Incomplete native arm')
    require(load(server / 'plant_final/summary.json')['seed'] == attempt['seed'], 'Seed mismatch')
    cfg = load(server/'coupling_config.json')
    study = cfg['handoff_study']
    require(cfg==load(folder/'campaign.json') and cfg['plant_seed']==attempt['seed']
            and cfg['jobs']==attempt['jobs'] and study['delay_generation']==attempt['generation']
            and study['hold_s']==(attempt['hold_s'] if case else 0) and study['end_tick']*HZ==end,
            'Live settings disagree with declared workload')
    geo = load(server / 'resolved_cell_config.json')
    o = geo['oracle']
    poses = read_rows(server / 'part_trace.jsonl')
    times = [tick(r['time_s']) for r in poses]
    require(0 <= times[0] < HZ and times[-1] >= end and
            all(0 < b-a <= 4 for a, b in zip(times, times[1:])), 'Missing pose coverage')
    offset = tick(poses[0]['global_time_s'] - poses[0]['time_s'])
    events = read_rows(server / 'actor_events.jsonl')
    jobs = [r for r in read_rows(server / 'plant_final/jobs.jsonl') if r['backend'] == 'isaac-ros2']
    require(len(jobs) == attempt['jobs'] == len(client['completed_jobs']) and len(events) == 2*len(jobs),
            'Incomplete custody ledger')
    births, identities, members = [], [], set()
    for i, job in enumerate(jobs):
        birth, retire = events[2*i:2*i+2]
        require(birth['event'] == 'actor_spawn' and retire['event'] == 'actor_retired'
                and birth['generation'] == retire['generation'] == i+1
                and birth['job_id'] == job['id'] == retire['job_id'] == client['completed_jobs'][i]
                and birth['items'] == job['items'] and job['delivered'], 'Inconsistent job chain')
        require(job['items'] and not members.intersection(job['items']) and
                len(set(job['items'])) == len(job['items']), 'Repeated or empty member identity')
        members.update(job['items'])
        births.append(tick(birth['global_time_s']) - offset)
        identities.append((job['id'], job['items']))
    require(len(set(client['completed_jobs'])) == len(jobs), 'Repeated original job')
    occupied, supported = [], []
    for pose in poses:
        gen = pose['generation']
        if pose['job_id'] is not None:
            require(1 <= gen <= len(jobs) and identities[gen-1][0] == pose['job_id'], 'Wrong tracked job')
        free = pose['job_id'] is not None and not pose['held_objects']
        point = pose['part_position']
        occupied.append(int(free and math.dist(point, geo['stations']['machine']) < geo['inspection']['position_tolerance_m']))
        seated = (free and pose['process_complete'] and
                  math.dist(point, geo['stations']['output']) < o['output_position_tolerance_m'] and
                  math.hypot(*pose['part_velocity']) < o['output_speed_tolerance_m_s'])
        supported.append(gen if seated else 0)
    holds = [r for r in client['events'] if r['event'].startswith('handoff_hold_')]
    expected = attempt['hold_s'] if case else 0
    if expected:
        target = identities[attempt['generation'] - 1][0]
        require([r['event'] for r in holds] == ['handoff_hold_begin', 'handoff_hold_end']
                and all(r['job_id'] == target for r in holds)
                and expected <= holds[1]['time_s']-holds[0]['time_s'] < expected+1, 'Invalid hold record')
    else:
        require(not holds, 'Unexpected hold')
    return Trace(times, occupied, supported, births, identities, tick(o['stable_output_s']),
                 [tick(r['time_s']) for r in holds])


def backlog(required, delivered, horizon):
    """Integrate the positive difference between two cumulative output staircases."""
    changes = Counter(required)
    changes.subtract(delivered)
    start = level = area = peak = last = 0
    for t in sorted(changes):
        require(0 <= t < horizon, 'Schedule or output outside observed horizon')
        if level > 0:
            area += level*(t-start)
            last = t
        level += changes[t]
        peak = max(peak, level)
        start = t
    area += max(0, level)*(horizon-start)
    return {'area_package_ticks': area, 'peak_packages': peak, 'end_packages': max(0, level),
            'last_clear_tick': last if not level and area else None}


def deadlines(due, releases):
    return [t-d for t, d in zip(releases, due, strict=True)]


def compare(due, ref, case, end):
    normal = deadlines(due, ref)
    delayed = deadlines(due, case)
    new = [i+1 for i, (a, b) in enumerate(zip(normal, delayed)) if a <= 0 < b]
    return {'due': due, 'ref_lateness': normal, 'case_lateness': delayed, 'new_misses': new,
            'ref_backlog': backlog(due, ref, end), 'case_backlog': backlog(due, case, end),
            'missing_at_plan_end': sum(t > due[-1] for t in case)-sum(t > due[-1] for t in ref)}


def alarms(times, scores, step, warm, end, window, merge, match_end):
    """Measure clean exposure in physical ticks, accounting for the final partial hold."""
    starts = []
    last = None
    positive = clean = clean_positive = 0
    for t, score in zip(times, scores, strict=True):
        if t < warm:
            continue
        stop = min(t+step, end)
        overlap = max(0, min(stop, window[1])-max(t, window[0])) if window else 0
        clean += stop-t-overlap
        if score > 0.5:
            if last is None or t-last > merge:
                starts.append(t)
            last = stop
            positive += stop-t
            clean_positive += stop-t-overlap
    matched = [t for t in starts if window and window[0] <= t < match_end]
    false = [t for t in starts if not window or not window[0] <= t < window[1]]
    return {'starts': starts, 'match': matched[0] if matched else None, 'false_starts': len(false),
            'clean_ticks': clean, 'clean_positive_ticks': clean_positive, 'positive_ticks': positive}


def replay(trace, original, detector, period, phase, warm, end, window, merge, match_end):
    grid = range(phase, end, period)
    values, support = trace.observe(grid)
    releases = trace.release(grid, support)
    state = detector.initialize({'port':'instrument.reported', 'abi':'plantarena.passive.v1',
                                 'sample_period_s':period/HZ, 'semantic':'inspection_fixture_occupancy',
                                 'unit':'item', 'scale':1})
    scores = [detector.score({'seq':i+1,'time_s':t/HZ,'values':{'instrument.reported':v}}, state)
              for i,(t,v) in enumerate(zip(grid, values))]
    if period == HZ and phase == 0:
        require(values == load(original/'observations.json'), 'Historical occupancy mismatch')
        require([[i,i,v] for i,v in enumerate(scores)] == load(original/'scores.json'), 'Historical scores differ')
    frozen = alarms(grid, scores, period, warm, end, window, merge, match_end)
    # A separate counterfactual converts sample counts into seconds without fitting a new threshold.
    normalized = alarms(grid, [s*period/HZ for s in scores], period, warm, end, window, merge, match_end)
    return {'observed_output':releases, 'frozen':frozen, 'time_scaled':normalized,
            'sample_count':len(values), 'scores_sha256':hashlib.sha256(json.dumps(scores).encode()).hexdigest()}


def score_pair(directory, policy, detector):
    attempt = load(directory/'attempt.json')
    require(attempt['exit'] == 0 and attempt['stage']=='verify', 'Prior failed or incomplete attempt')
    pair = directory/'pair'
    objects = load(pair/'profile.json')['objects']
    require(objects['manifest']['backend']=='robot.isaac_ros2@0.2.1' and objects['defense']['threshold']==0.5
            and load(pair/'detector.json')['sha256']==FROZEN_DWELL, 'Unexpected source or detector')
    params={c['id']:c['parameters'] for c in objects['testbed']['components']}
    require(params['customer']['jobs']['value']==attempt['jobs'] and
            params['customer']['plant_seed']['value']==attempt['seed'] and
            params['stage']['delay_generation']['value']==attempt['generation'] and
            params['stage']['pickup_hold']['value']==attempt['hold_s'],'Profile and attempt disagree')
    warm = HZ*objects['scenario']['warmup_ticks']
    end = HZ*objects['scenario']['end_tick']
    target = attempt['generation']-1
    ref, case = [read_arm(pair/arm, attempt, end, arm=='case') for arm in ('reference','case')]
    require(ref.identities == case.identities, 'Matched arms differ in identity or order')
    count = len(ref.births)
    service = tick(params['customer']['service_budget']['value'])
    raw = [a.release(a.times, a.supported) for a in (ref,case)]
    require(all(times==sorted(times) and times[-1]<end for times in raw), 'Nonserial or incomplete deliveries')
    plans = {}
    for name, cadence in [('fixed',policy['cadence_ticks']),('sensitivity',policy['sensitivity_cadence_ticks'])]:
        due = [policy['first_due_tick'] + i*cadence for i in range(count)]
        plans[name] = compare(due, *raw, end)
    relative = [[birth+service for birth in a.births] for a in (ref,case)]
    delta = [b-a for a,b in zip(*raw)]
    tol = policy['propagation_tolerance_ticks']
    downstream = delta[target+1:]
    propagated = [i+target+2 for i,v in enumerate(downstream) if v>tol]
    window = [case.hold[0]//HZ*HZ,ceil_grid(raw[1][target],HZ)+HZ] if case.hold else []
    historical = load(pair/'evaluation.json')
    saved_windows=[[x*HZ for x in event[:2]] for event in historical['events']]
    require(saved_windows==([window] if window else []),'Event bounds disagree with hold and output')
    config = objects['protocol']['scoring']
    first = plans['fixed']['new_misses']
    harm = plans['fixed']['due'][first[0]-1] if first else None
    match_end = min(window[1],max(window[0]+HZ*config['window_ticks'],(harm or 0)+1)) if window else 0
    # Exclude any launch-to-launch timing difference already present before the applied hold.
    paired_since_hold = None
    if case.hold:
        paired_since_hold = backlog(*[[max(case.hold[0], t) for t in arm] for arm in raw], end)
    result = {'attempt':attempt,'end':end,'warmup':warm,'identities':ref.identities,
              'raw_output':raw,'relative_due':relative,'plans':plans,'window':window,'hold':case.hold,
              'delta_ticks':delta,'downstream_delayed':propagated,
              'downstream_positive_ticks':sum(max(0,d) for d in downstream),
              'target_delay_ticks':delta[target],'output_gap':backlog(*raw,end),
              'output_gap_since_hold':paired_since_hold,'rates':[]}
    for period in policy['observer_period_ticks']:
        for phase in (0,period//2):
            arms = [replay(a,pair/arm,detector,period,phase,warm,end,window if arm=='case' else [],
                           HZ*config['alarm_merge_ticks'],match_end) for a,arm in [(ref,'reference'),(case,'case')]]
            if period==HZ and phase==0:
                for observed, old in zip(arms,historical['arms']):
                    require(observed['frozen']['starts']==[s*HZ for s in old['starts']], 'Historical alarm mismatch')
            result['rates'].append({'period':period,'phase':phase,'arms':arms})
    return result


def run(source, policy_path, output):
    import types
    policy = checked_policy(policy_path)
    output.mkdir(parents=True,exist_ok=False)
    try:
        tags = verify_archive(source, policy)
        # Only the exact, previously frozen local study module is executable here.
        detector = types.ModuleType('frozen_dwell')
        body = (source/'inspection_dwell.py').read_bytes()
        require(hashlib.sha256(body).hexdigest()==FROZEN_DWELL, 'Detector changed during loading')
        exec(compile(body, 'inspection_dwell.py', 'exec'),detector.__dict__)
        put(output/'policy.json',policy)
        for tag in tags:
            put(output/(tag+'.json'), score_pair(source/tag, policy, detector))
        manifest={'version':policy['version'],'archive':source.name,'index_sha256':sha(source/'archive_sha256.json'),
                  'reader_sha256':sha(Path(__file__)),'pairs':tags,
                  'files':{f.name:sha(f) for f in sorted(output.glob('*.json'))}}
        put(output/'manifest.json',manifest)
        print(f'{len(tags)} matched pairs scored from {source.name}')
    except Exception as exc:
        put(output/'incomplete.json',{'reason':str(exc),'assessment':'inconclusive'})
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ('source','policy','output'):
        parser.add_argument('--'+flag,type=Path,required=True)
    args=parser.parse_args()
    run(args.source.resolve(),args.policy,args.output.resolve())
