"""Read a closed prefix or the complete registered seed-203 HOME timing pilot.

Standalone, no runner imports. All times are 60 Hz ticks unless labelled.
Preview binds closed arm audits only. Verification requires an independently
supplied SHA-256 of the final inventory. Never attach a detector or shift time.
"""
import argparse
from bisect import bisect_right
import hashlib
import json
import math
from pathlib import Path
import re

PROTOCOL = '4ef2bf0841336d0d8b9eae14b4ec5795afcaf56eb44c79fd393faeeba1d76649'
FIRST = ('7f97e7f1a611c6211995c4fbef7b1b52fae7ebae99a56f16f81df6b20f740aeb',
         '013e0db72f3962c8331670b8a1ff42cdba721a54ce0f9c25d03e52df60e9b2d3')
ORDER = ('a_sync_ref', 'a_sync_hold', 'a_ordinary_hold', 'a_ordinary_ref',
         'b_ordinary_ref', 'b_ordinary_hold', 'b_sync_hold', 'b_sync_ref')
CALENDARS = [[4500, 8847, 13194], [4500, 9000, 13500]]
HZ, HORIZON = 60, 301*60
RELEASE = 721
CYCLE = ('input_hover', 'input_pick', 'input_hover', 'machine_hover', 'machine_place', 'machine_hover',
         'machine_pick', 'machine_hover', 'output_hover', 'output_place', 'output_hover', 'home')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def tick(x):
    require(type(x) in (int, float) and math.isfinite(x) and x >= 0 and
            abs(HZ*x-round(HZ*x)) < 1e-6, 'Invalid native time')
    return round(HZ*x)


def sha(p):
    require(p.is_file() and not p.is_symlink(), 'Missing or indirect input')
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def unique(items):
    obj = dict(items)
    require(len(obj) == len(items), 'Duplicate field')
    return obj


def decode(raw):
    def number(token):
        x = float(token)
        require(math.isfinite(x), 'Nonfinite input')
        return x
    return json.loads(raw, object_pairs_hook=unique, parse_float=number, parse_constant=number)


def read(p, pin=None):
    require(p.is_file() and not p.is_symlink(), 'Missing or linked '+p.name)
    raw = p.read_bytes()
    require(pin is None or hashlib.sha256(raw).hexdigest() == pin, 'Changed '+p.name)
    return decode(raw)


def inventory(folder, skip=None):
    require(folder.is_dir() and not folder.is_symlink() and not folder.is_junction(), 'Invalid record root')
    files = {}
    for p in folder.rglob('*'):
        require(not p.is_symlink() and not p.is_junction() and p.resolve().is_relative_to(folder.resolve()),
                'Indirect evidence')
        if not p.is_dir() and p != skip:
            files[p.relative_to(folder).as_posix()] = sha(p)
    return files


def lines(server, name):
    with (server/(name+'.jsonl')).open('rb') as f:
        for line in f:
            yield decode(line)


def exposure(poses, times, station, radius):
    result = []
    for k in range(0, HORIZON, HZ):
        i = bisect_right(times, k)-1
        if i < 0:
            result.append(0)
            continue
        p = poses[i][1]
        result.append(int(bool(p['job_id']) and not p['held_objects'] and
                          math.dist(p['part_position'], station) < radius))
    return result


def stable(poses, destination, oracle):
    """The first qualifying sample confirms the elapsed stable dwell, never interpolate."""
    since = None
    for t, p in poses:
        if (p['held_objects'] or not p['process_complete'] or
                math.dist(p['part_position'], destination) >= oracle['output_position_tolerance_m'] or
                math.hypot(*p['part_velocity']) >= oracle['output_speed_tolerance_m_s']):
            since = None
        elif since is None:
            since = t
        elif t-since >= tick(oracle['stable_output_s']):
            return since, t
    raise ValueError('No stable physical export')


def commands(client, goals):
    events = client['events']
    stream = [x for x in events if x['event'] in ('motion_started', 'motion_done')]
    jobs = client['completed_jobs']
    require(len(stream) == 74 and len(jobs) == len(set(jobs)) == 3, 'Changed motion or job count')
    moves = []
    for i, name in enumerate(('home',)+3*CYCLE):
        u, v = stream[2*i:2*i+2]
        g = (max(0, i-1)//12)+1
        start, end = tick(u['time_s']), tick(v['time_s'])
        require(u['event'] == 'motion_started' and v['event'] == 'motion_done' and
                u['name'] == v['name'] == name and u['job_id'] == jobs[g-1] and
                u['target'] == goals[name]['positions'] and len(u['target']) == 6 and
                u['carrying'] is (i > 0 and (i-1)%12 in (2,3,4,7,8,9)) and
                0 < start < end < HORIZON and (not moves or start >= moves[-1]['end']), 'Wrong command sequence')
        moves.append(dict(generation=g, name=name, start=start, end=end, duration=end-start,
                          requested_s=u['duration_s'], initial=u['measured_initial'], reference=u['reference_initial']))
    return moves


def traces(s, gated, obs, home, first):
    """Compare receipt-order commands and applied targets separately, on the native clock."""
    gate = s/'start_sync.json'
    signal = s.parent/'client/start_sync.json'
    if gated:
        g, sent = read(gate), read(signal)
        require(g['accepted'] is sent['sent'] is True and g['tick'] == sent['tick'] ==
                tick(g['before_s']) == tick(g['after_s']) == home == RELEASE and
                g['job_id'] == sent['job_id'] == first and obs['barrier']['verified'] is True and
                0 <= g['wall_wait_s'] <= 120 and g['version'] == sent['version'] == 'plantarena.home_barrier.v1',
                'HOME barrier')
    else:
        require(not gate.exists() and not signal.exists() and obs['barrier'] is None, 'Unexpected barrier')
    out = {}
    for k, file in (('command', 'joint_commands'), ('controller', 'controller_states'),
                    ('applied', 'applied_joint_targets')):
        series = {}
        latest = None
        previous = -1
        for i, x in enumerate(lines(s, file), 1):
            t = tick(x['time_s'] if k == 'applied' else x['received_sim_s'])
            require(t >= previous, 'Control time moved backward')
            previous = t
            if k != 'applied' and (i <= g[k+'_count'] if gated else t <= RELEASE):
                stamp = tick(x['stamp_s']) if k == 'controller' else t
                require(stamp <= t <= RELEASE, 'Future control')
                latest = dict(tick=stamp, received_tick=t, age_ticks=RELEASE-stamp, count=i)
            if k == 'controller':
                if t > RELEASE:
                    break
            elif t <= HORIZON:
                require(len(x['positions']) == 6, 'Missing command axes')
                series[t] = tuple(x['positions'])
        if k != 'applied':
            require(latest and latest == obs[k], 'Incorrect control prefix')
            if gated:
                require(latest['tick'] == g[k+'_tick'] and latest['age_ticks'] <= 3 and
                        latest['count'] == g[k+'_count'] and latest == obs['barrier'][k], 'Stale gate')
        if series:
            require(min(series) <= home and max(series) >= home, 'Missing control coverage')
            out[k] = series
    require(set(out) == {'command', 'applied'}, 'Missing control trace')
    return out


def check_job(i, job, poses, actors, records, messages, offset, cell, motion):
    g = i+1
    spawn, retired = actors[2*i:2*i+2]
    start, end = (tick(x['global_time_s'])-offset for x in (spawn, retired))
    require(spawn['event'] == 'actor_spawn' and retired['event'] == 'actor_retired' and
            spawn['job_id'] == retired['job_id'] == job and spawn['generation'] == retired['generation'] == g
            and 0 <= start < end < HORIZON, 'Actor lifetime')
    record = records[i]
    ticket, ack = messages[2*i+1:2*i+3]
    a = ticket['response']
    require(ticket['replay'] is False and ack['replay'] is a['accepted'] is True and
            a == ack['response'] and ticket['request'] == ack['request'] and
            a['physical_jobs_completed'] == record['generation'] == g and
            ticket['request']['job_id'] == job == a['committed_job'] == record['job']['id'] ==
            record['completion']['id'] and record['completion']['delivered'] is record['oracle']['passed'] is True
            and record['job']['items'] == spawn['items'] == record['completion']['items']
            and record['job']['payload_kg'] == spawn['requested_mass_kg']
            and abs(spawn['requested_mass_kg']-spawn['measured_mass_kg']) < 1e-6 and
            tick(record['job']['started_at'])-offset == start and
            tick(record['completion']['completed_at'])-offset == tick(record['oracle']['time_s']) == end,
            'Native commitment and actor differ')
    samples = [(t,p) for t,p in poses if p['job_id'] == job]
    require(samples and all(start <= t <= end and p['generation'] == g for t,p in samples), 'Trace identity')
    changes = []
    held = False
    for t, p in samples:
        require(p['held_objects'] in ([], ['/World/Workpiece']), 'Wrong held object')
        if bool(p['held_objects']) != held:
            changes.append(t)
            held = not held
    require(len(changes) == 4 and all(0 <= t-motion[idx]['end'] <= 4
            for t,idx in zip(changes,(1,4,6,9))), 'Two grasp and release cycles required')
    exits = [t for t,p in samples if t >= changes[2] and p['held_objects'] and p['process_complete'] and
             math.dist(p['part_position'], cell['stations']['machine']) >= cell['inspection']['position_tolerance_m']]
    since, shipped = stable(samples, cell['stations']['output'], cell['oracle'])
    require(exits and changes[2] <= exits[0] < changes[-1] <= since < shipped <= end,
            'Wrong fixture departure or stable interval')
    return dict(job=job, born=start, picked=changes[0], fixture=changes[1], grasped=changes[2], departed=exits[0],
                output_release=changes[3], stable_since=since, exported=shipped, retired=end)


def arm(root, tag, protocol, external=None):
    native = root/tag
    s = native/'server'
    anchor = root/(tag+'-audit.json')
    pin = sha(anchor)
    index = ORDER.index(tag)
    if index < len(FIRST):
        require(pin == FIRST[index], 'First closed audit changed')
    audit = read(anchor, pin)
    files = inventory(native)
    require(audit['tag'] == tag and files == audit['files'] and files['manifest.json'] == audit['manifest']
            and audit['admitted'] is False and audit['formal_rank'] is None, 'Arm inventory differs')
    if external is not None:
        require(external[anchor.name] == pin and all(external[tag+'/'+k] == v for k,v in files.items()),
                'Arm absent from final inventory')
    obs = audit['observed']
    manifest = read(native/'manifest.json')
    require(manifest['source_hashes'] == protocol['source_hashes'] ==
            {k[7:]: v for k,v in files.items() if k.startswith('source/')} and
            read(s/'coupling_config.json') == read(root/(tag+'.json')) == protocol['runs'][tag],
            'Unregistered input')
    client = read(native/'client/result.json')
    result = read(native/'result.json')
    final = read(s/'integrated_result.json')
    cell = read(s/'resolved_cell_config.json')
    require(result['events'] == client['events'] and
            all(result[key] == 0 for key in ('client_exit','simulator_exit','control_supervisor_exit')) and
            result['passed'] is client['task_success'] is final['custody_valid'] is final['passed'] is True and
            len(final['physical_jobs']) == final['physical_deliveries'] == 3 and
            max(map(abs, final['plant_balance']['relative'])) < 1e-6 and
            abs(final['dry_packaging']['residual_kg']) < 1e-9, 'Failed native record')
    moves = commands(client, read(s/'planned_goals.json'))
    jobs = client['completed_jobs']
    poses = [(tick(x['time_s']),x) for x in lines(s, 'part_trace')]
    times = [x[0] for x in poses]
    offsets = {tick(p['global_time_s'])-t for t,p in poses}
    require(len(offsets) == 1 and 0 < times[0] < HZ and times[-1] >= HORIZON and
            all(0 < b-a <= 4 for a,b in zip(times,times[1:])) and
            all(p['job_id'] in jobs or p['job_id'] is None for _,p in poses), 'Pose coverage')
    offset = offsets.pop()
    frame = dict(poses)[RELEASE]
    clock, = (p for p in lines(s, 'clock_contract') if tick(p['physics_s']) == RELEASE)
    require(frame['input_ready'] and not frame['held_objects'] and frame['job_id'] == jobs[0] and
            not frame['process_complete'] and tick(clock['global_s']) == RELEASE+offset and
            tick(clock['plant_s']) == tick(frame['plant_integrated_time_s']) and
            math.dist(frame['part_position'], cell['stations']['input']) < cell['inspection']['position_tolerance_m'],
            'Missing ready actor at screen')
    public = exposure(poses, times, cell['stations']['machine'], cell['inspection']['position_tolerance_m'])
    actors = list(lines(s,'actor_events'))
    messages = list(lines(s,'job_protocol'))
    require(len(actors) == 6 and len(messages) == 7 and messages[0]['response']['accepted'] is False, 'Job roster')
    events = list(lines(s,'cell_events'))
    rejected = [tick(x['time_s']) for x in events if x['event']=='process_request' and not x['accepted']]
    accepts = [tick(x['time_s']) for x in events if x['event']=='process_request' and x['accepted']]
    inspections = [tick(x['time_s']) for x in events if x['event']=='process_complete']
    arrivals = [tick(x['time_s']) for x in events if x['event']=='infeed_arrived']
    grips = [tick(x['time_s']) for x in events if x['event']=='grip_command']
    home = moves[0]['start']
    require(len(accepts) == len(inspections) == len(arrivals) == 3 and
            len(rejected) == 1 and rejected[0] < moves[0]['end'] and len(grips) == 12, 'Wrong station sequence')
    histories = traces(s, '_sync_' in tag, obs, home, jobs[0])
    ledger = []
    for i, job in enumerate(jobs):
        phase = moves[1+12*i:13+12*i]
        row = check_job(i, job, poses, actors, final['physical_jobs'], messages, offset, cell, phase)
        require(grips[4*i:4*i+4] == [phase[n]['end'] for n in (1,4,6,9)]
                and row['fixture'] <= accepts[i] <= inspections[i] <= phase[6]['start'] < row['grasped']
                and inspections[i]-accepts[i] == tick(cell['inspection']['dwell_s'])
                and row['born'] <= arrivals[i] <= phase[0]['start']
                and (not ledger or ledger[-1]['retired'] == row['born']), 'Physical timing or queue')
        row.update(infeed=arrivals[i], request=accepts[i], inspected=inspections[i], pickup_dispatch=phase[6]['start'],
                   actual_hold=phase[6]['start']-inspections[i], cycle=row['exported']-row['born'],
                   retirement_lag=row['retired']-row['exported'])
        ledger.append(row)
    holds = [(x['event'], x['job_id'], tick(x['time_s'])) for x in client['events']
             if x['event'].startswith('handoff_hold_')]
    target = ledger[1]
    duration = target['actual_hold']
    require(not ledger[0]['actual_hold'] and not ledger[2]['actual_hold'], 'Unexpected off-target hold')
    if tag.endswith('_hold'):
        require(360 <= duration < 420 and holds == [('handoff_hold_begin', jobs[1], target['inspected']),
                ('handoff_hold_end', jobs[1], target['pickup_dispatch'])], 'Wrong target hold')
    else:
        require(not duration and not holds, 'Hold on reference')
    evidence = dict(home=home, home_done=moves[0]['end'], first_birth=ledger[0]['born'], infeed=arrivals[0],
                    first_pick=ledger[0]['picked'], exports=[u['exported'] for u in ledger],
                    inspection_tick=target['inspected'], measured_hold_ticks=duration, public=public,
                    ids=[[a['job_id'], a['items'], a['requested_mass_kg']] for a in actors[::2]],
                    runtime=files['runtime_inventory.json'], geometry=files['server/resolved_cell_config.json'],
                    balance=final['plant_balance']['relative'],
                    ready=dict(tick=RELEASE, job_id=jobs[0], input_ready=True, held_objects=[],
                               distance_m=math.dist(frame['part_position'], cell['stations']['input']),
                               speed_m_s=math.hypot(*frame['part_velocity']),clock_lag_s=clock['lag_s']),
                    within_age_screen=all(0 <= obs[k]['age_ticks'] <= 3 for k in ('controller','command')))
    require(evidence['first_birth'] == 7 and all(obs[k] == v for k,v in evidence.items()), 'Observed evidence differs')
    require(all(max(series) >= inspections[1] for series in histories.values()), 'Missing pre-hold commands')
    require(sha(anchor) == pin and (external is not None or inventory(native) == files),
            'Arm changed during read')
    return (dict(evidence, tag=tag, audit_sha256=pin, files=len(files), jobs=ledger,
                 gate='_sync_' in tag, goals_sha256=files['server/planned_goals.json'],
                 empty_fixture_rejected=rejected[0]), moves, histories)


def backlog(due, exports):
    """A FIFO queue with a common calendar. Integrate positive unfulfilled orders per physical tick."""
    require(len(due) == len(exports) == 3 and all(0 < a < b < c < HORIZON for a,b,c in (due,exports)),
            'Invalid schedule')
    intervals = [(d,e) for d,e in zip(due,exports) if d < e]
    area = sum(e-d for d,e in intervals)
    peak = max((sum(x <= d < y for x,y in intervals) for d,_ in intervals), default=0)
    return dict(area_package_ticks=area, peak_packages=peak, end_packages=0,
                last_clear_tick=max((e for _,e in intervals),default=None))


def calendar(due, a, b):
    left, right = (x['exports'] for x in (a,b))
    lateness = lambda values: [t-d for t,d in zip(values,due)]
    ar, br = lateness(left), lateness(right)
    raw = dict(due=due, ref_lateness=ar, case_lateness=br,
               new_misses=[i+1 for i,(x,y) in enumerate(zip(ar,br)) if x <= 0 < y],
               ref_backlog=backlog(due,left), case_backlog=backlog(due,right),
               missing_at_plan_end=sum(x > due[-1] for x in right)-sum(x > due[-1] for x in left))
    allocations = []
    for i, (x,y) in enumerate(zip(a['jobs'],b['jobs'])):
        birth = y['born']-x['born']
        work = y['cycle']-x['cycle']
        require(birth+work == br[i]-ar[i], 'Queue decomposition failed')
        allocations.append(dict(generation=i+1, baseline_slack=-ar[i], inherited_birth_shift=birth,
                                own_cycle_shift=work, delta_lateness=br[i]-ar[i],
                                delta_area_package_ticks=max(0,br[i])-max(0,ar[i])))
    require(sum(x['delta_area_package_ticks'] for x in allocations) ==
            raw['case_backlog']['area_package_ticks']-raw['ref_backlog']['area_package_ticks'], 'Backlog mismatch')
    return raw, allocations


def vector_delta(a,b):
    return max(abs(x-y) for x,y in zip(a,b,strict=True))


def divergence(x, y, begin, end):
    """Compare last received readings on the original common ticks. Never interpolate."""
    a,b = sorted(x),sorted(y)
    for t in range(begin,end):
        i,j = bisect_right(a,t)-1,bisect_right(b,t)-1
        require(i >= 0 and j >= 0, 'No common control support')
        magnitude = vector_delta(x[a[i]],y[b[j]])
        if magnitude:
            return dict(tick=t, ref_sample=a[i], case_sample=b[j], max_abs_rad=magnitude)
    return None


def decompose(one,two):
    a, ma, ca = one
    b, mb, cb = two
    require(a['gate'] == b['gate'] and a['tag'].endswith('_ref'), 'Mixed gate modes')
    delta = lambda k: b[k]-a[k]
    shifts = [y-x for x,y in zip(a['exports'],b['exports'])]
    cut = min(a['inspection_tick'],b['inspection_tick'])
    early = [t for t,(x,y) in enumerate(zip(a['public'],b['public'])) if x != y and t*HZ < cut]
    calendars = [calendar(due,a,b) for due in CALENDARS]
    shift, duration = delta('inspection_tick'), b['measured_hold_ticks']
    remaining = shifts[1]-shift-duration
    comparable = dict(home=delta('home'), first_pick=delta('first_pick'), inspection=shift, cut_tick=cut,
                      prehold_occupancy_differences=early, export_shift=shifts, hold=duration,
                      remaining=remaining, fixed_calendars=[c[0] for c in calendars])
    commands = []
    for i,(x,y) in enumerate(zip(ma,mb,strict=True)):
        commands.append(dict(index=i+1, generation=x['generation'], name=x['name'], start=y['start']-x['start'],
                             end=y['end']-x['end'], runtime=y['duration']-x['duration'],
                             requested_delta_s=y['requested_s']-x['requested_s'],
                             initial_rad=vector_delta(x['initial'],y['initial']),
                             reference_rad=vector_delta(x['reference'],y['reference'])))
    first = {field:next((r for r in commands if r[field]),None)
             for field in ('initial_rad','reference_rad','requested_delta_s','start','end','runtime')}
    start = max(a['home'],b['home'])
    traces = {k:divergence(ca[k],cb[k],start,cut) for k in ('command','applied')}
    slices = {}
    for item in (a,b):
        x,y,z = item['jobs']
        slices[item['tag']] = [item['home'], item['home_done'], x['picked'], x['inspected'], x['exported'],
                               y['born'],y['picked'],y['fixture'],y['request'],y['inspected'],y['pickup_dispatch'],
                               y['grasped'],y['departed'],y['output_release'],y['exported'],z['born'],z['inspected'],z['exported']]
    marks = ('home','home_done','pick_1','inspection_1','export_1','birth_2','pick_2','fixture_2','request_2',
             'inspection_2','dispatch_2','grasp_2','fixture_exit_2','output_release_2','export_2',
             'birth_3','inspection_3','export_3')
    segments = []
    prev = 0
    for label,x,y in zip(marks,*slices.values(), strict=True):
        segments.append(dict(to=label, reference=x, case=y, shift=y-x, duration_delta=y-x-prev))
        prev = y-x
    require(sum(m['duration_delta'] for m in segments[11:15]) == remaining and
            segments[10]['duration_delta'] == duration, 'Target segment mismatch')
    return dict(reference=a['tag'],case=b['tag'],registered=comparable,segments=segments,
                compare_from_tick=start, first_exact_control_difference=traces,
                first_changed_motion=first, commands=commands, calendar_decomposition=[c[1] for c in calendars])


def review(folder, *, count=None, receipt=None):
    folder = Path(folder)
    require(folder.is_dir() and not folder.is_symlink() and not folder.is_junction(), 'Invalid series root')
    complete = receipt is not None
    external = None
    if complete:
        require(count is None and isinstance(receipt,str) and re.fullmatch('[a-fA-F0-9]{64}',receipt),
                'Supply the final external digest and no prefix length')
        receipt = receipt.lower()
        external = read(folder/'receipt.json', receipt)
        require(inventory(folder, folder/'receipt.json') == external, 'Changed final series')
        count = 8
    else:
        require(type(count) is int and 2 <= count < 8, 'Choose two through seven closed arms for preview')
    protocol = read(folder/'protocol.json', PROTOCOL)
    require(tuple(protocol['order']) == ORDER and protocol['calendars'] == CALENDARS and
            read(folder/'begun.json') == dict(protocol=PROTOCOL, planned=8), 'Registration mismatch')
    require(all((folder/(n+'-audit.json')).is_file() and (folder/(n+'-cost.json')).is_file()
                for n in ORDER[:count]), 'Only closed arms may be read')
    closed = {n:arm(folder,n,protocol,external) for n in ORDER[:count]}
    for field in ('runtime','geometry','goals_sha256','ids'):
        require(all(x[0][field] == closed[ORDER[0]][0][field] for x in closed.values()), 'Changed '+field)
    pairs = {}
    for mode in ('sync','ordinary'):
        for block in ('a','b'):
            name = block+'_'+mode
            if name+'_ref' in closed and name+'_hold' in closed:
                pairs[name] = decompose(closed[name+'_ref'],closed[name+'_hold'])
        if 'b_'+mode+'_ref' in closed:
            pairs['zero_hold_'+mode] = decompose(closed['a_'+mode+'_ref'],closed['b_'+mode+'_ref'])
    conditions = None
    if complete:
        contrasts = {k:x['registered'] for k,x in pairs.items()}
        conditions = {}
        for block in ('a','b'):
            gated, normal = (contrasts[block+'_'+key] for key in ('sync','ordinary'))
            conditions[block+'_inspection'] = abs(gated['inspection']) < abs(normal['inspection'])
            conditions[block+'_public'] = len(gated['prehold_occupancy_differences']) <= len(normal['prehold_occupancy_differences'])
        conditions['zero_hold_repeat'] = abs(contrasts['zero_hold_sync']['export_shift'][0]) <= abs(
            contrasts['zero_hold_ordinary']['export_shift'][0])
        expected = dict(conditions=conditions, comparisons=contrasts, preliminary_improvement=all(conditions.values()),
                        causal_effect_established=False, admitted=False, formal_rank=None)
        require(read(folder/'results.json') == expected, 'Registered contrast differs')
        require(sha(folder/'receipt.json') == receipt and inventory(folder,folder/'receipt.json') == external,
                'Final evidence changed during review')
    return dict(version='plantarena.epoch_duration_review.v1', status='verified' if complete else 'preview',
                verified=complete, planned=8, reviewed=count, protocol_sha256=PROTOCOL, receipt_sha256=receipt,
                reader_sha256=sha(Path(__file__)), arms={k:x[0] for k,x in closed.items()}, pairs=pairs,
                conditions=conditions, preliminary_improvement=all(conditions.values()) if complete else None,
                interpretation='Case minus reference on the native 60 Hz clock. Target pickup dispatch marks the end '
                    'of the measured hold. Grasp and stable export use sampled physical observations. Command values '
                    'use the last received vector at each tick. Exact differences include rounding. Requested durations '
                    'are seconds. No inference about controller cause or other seeds.',
                causal_effect_established=False, admitted=False, formal_rank=None)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest='command', required=True)
    for command in ('preview','verify'):
        parser = modes.add_parser(command)
        parser.add_argument('root', type=Path)
        parser.add_argument('--output', type=Path, required=True)
        if command == 'preview':
            parser.add_argument('--count', type=int, default=2)
        else:
            parser.add_argument('--receipt', required=True)
    args = cli.parse_args()
    try:
        require(not args.output.resolve().is_relative_to(args.root.resolve()), 'Keep evidence unchanged')
        result = review(args.root, count=getattr(args,'count',None), receipt=getattr(args,'receipt',None))
        body = (json.dumps(result, allow_nan=False, indent=2)+'\n').encode()
        with args.output.open('xb') as target:
            target.write(body)
        print(json.dumps(dict(status=result['status'], reviewed=result['reviewed'], pairs=list(result['pairs']),
                              sha256=hashlib.sha256(body).hexdigest())))
    except (OSError, TypeError, ValueError, KeyError, IndexError) as error:
        cli.error(str(error))


if __name__ == '__main__':
    main()
