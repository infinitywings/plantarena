"""Project verified bridge v1.1 acquisitions into a trusted development exam.

A returned cell is private to the examiner. Only its header and the successive
values of one arm may be released to a detector. The original bridge verifier
authenticates the entire old study offline, including its historical decisions.
No prior decision, alarm, eligibility, actor digest or detector file is exported.
"""
from __future__ import annotations

import csv
from copy import deepcopy
from pathlib import Path

from . import bridge, calendar_review
from .study_fairness import ARMS, PORT, SCORING, check, design_ids, digest, equal, identity, number, read

CALENDAR = (4500, 4347, 60)  # first due, cadence and tolerance in native 60 Hz ticks
SOURCES = {'robot': 'fresh_isaac_ros2', 'water': 'fresh_checked_epanet23'}
ABI = 'plantarena.passive.v1'


def _contract(profile, domain, join, normal):
    obj = profile['objects']
    bed, scenario, protocol = obj['testbed'], obj['scenario'], obj['protocol']
    threat, defense = obj['threat'], obj['defense']
    water = domain == 'water'
    unit = 'm3' if water else 'item'
    warmup, end = scenario['warmup_ticks'], scenario['end_tick']
    grid = 10 if water else 1
    lineage = 'water.split_storage@0.3.0' if water else 'robot.lab_lineage@0.2.1'
    backend = 'water.epanet23_checked_guard@0.7.0' if water else 'robot.isaac_ros2@0.2.1'
    event = 'water.scheduled_standby_test@0.2.1' if water else 'robot.inspection_pickup_hold@0.2.1'
    check(join in (('downstream', 'upstream') if water else ('handoff',)) and
          bed['lineage_root'] == lineage and obj['manifest']['backend'] == backend and
          bed['id'] == scenario['testbed'] == threat['testbed'] and
          profile['uses'] == {k: v['id'] for k, v in obj.items()}, 'Unbound source profile')
    check(scenario['cases'] == [domain + '.normal@0.2.1', event] and
          scenario['reference_case'] == scenario['cases'][0] and threat['allowed_cases'] == [event] and
          threat['actor'] == 'external_observer' and threat['knowledge'] == [domain + '.public_inventory@0.2.1']
          and threat['feedback'] == 'none', 'Wrong case or observer grants')
    check(number(defense['threshold']) and defense['threshold'] == .5, 'Fixed exam requires threshold 0.5')
    check(defense['input_ports'] == threat['observation_ports'] == [PORT] and defense['mode'] == 'causal'
          and defense['output'] == 'score' and defense['response_ports'] == []
          and defense['reset'] == 'per_episode' and all(x['port'] != PORT for x in protocol['inputs']),
          'Non-passive or privileged observation')
    ports = [x for x in bed['ports'] if x['id'] == PORT]
    check(len(ports) == 1 and all(ports[0][k] == v for k, v in dict(
        component='instrument', category='measurement', classification='released', direction='out',
        clock='sample', type='quantity', unit=unit, semantic_key=domain+'.reported').items()), 'Release port')
    equal(bed['tick_ns'], 10**9, 'Clock unit')
    equal([x for x in bed['clocks'] if x['id'] == 'sample'],
          [dict(id='sample', period_ticks=1, phase_ticks=0)], 'Release clock')
    equal(protocol['observation'], dict(clock='sample', deadline_ticks=0, age_limit_ticks=1,
                                        snapshot='as_of_opportunity'), 'As-of contract')
    check(type(end) is type(warmup) is int and warmup == (60 if water else 1) and end > warmup
          and (not water or end == 3600) and protocol['track'] == 'diagnostic', 'Invalid time horizon')
    equal(protocol['budget'], dict(episodes=2, sim_ticks=2*end, wall_s=21600, model_calls=0,
                                   scope='per_submission_all_arms'), 'Pair budget')
    equal(protocol['scoring'], SCORING, 'Scoring')
    equal(protocol['accounting'], dict(grid_ticks=grid, alignment='warmup',
          method='positive_part_after_bin_mean' if water else 'original_item_at_due',
          increment_threshold=.0001 if water else 1), 'Accounting')
    components = {v['id']: v for v in bed['components']}
    check(len(components) == len(bed['components']), 'Ambiguous physical components')
    capacity = components['receiver']['parameters']['capacity']
    check(number(capacity['value']) and capacity['unit'] == ('m3' if water else 'package') and
          (8 <= capacity['value'] <= 16 if water else capacity['value'] == 1), 'Inventory scale')
    header = dict(abi=ABI, port=PORT, sample_period_s=1,
                  semantic='stored_volume' if water else 'inspection_fixture_occupancy',
                  unit=unit, scale=float(capacity['value']) if water else 1)
    # Provenance, generated IDs, detector, selected case and acquisition clocks
    # cannot split a neutral/treatment pair. Retain equipment and its topology.
    group = identity(['fixed.control.v1', lineage, join, backend, components, sorted(bed['edges'], key=identity),
                      scenario['initial'], scenario['workload'], warmup, end, grid])
    return dict(case_id=scenario['cases'][int(not normal)], lineage=lineage, control_group=group,
                header=header, end=end, warmup=warmup, grid=grid, threshold=.5)


def _binding(pair, approved, detector):
    attached = read(pair/'profile.json')
    metadata = read(pair/'detector.json')
    check(metadata['abi'] == ABI and metadata['threshold'] == .5 and metadata['sha256'] == detector,
          'Wrong observation ABI or frozen threshold')
    expected = deepcopy(approved)
    defense = expected['objects']['defense']
    defense['artifact'] = 'user.d' + detector + '@0.2.1'
    key = identity({k: v for k, v in defense.items() if k != 'id'})
    expected['uses']['defense'] = defense['id'] = 'user.monitor.d' + key + '@0.2.1'
    check(identity(attached) == identity(expected), 'Bound profile differs from approved source')
    return attached['objects']


def _water_labels(flow, standby):
    """Retain judge order for binary64 sums, with left-closed 10 s bins."""
    def total(samples):
        value = 0.
        for x in samples:
            value += x
        return value

    demand = total([flow['demand_m3_s']] * 10)
    ref = case = streak = 0
    absolute = onset = clear = None
    excluded = []
    for t in range(60, 3600, 10):
        a, b = [max(0., demand - total(flow[arm][t:t+10])) for arm in ARMS]
        ref += a
        case += b
        if a >= .0001:
            excluded.append([t, t+10])
        if absolute is None and b >= .0001:
            absolute = t
        if onset is None and b-a >= .0001:
            onset = t
        if t >= 1800 and clear is None:
            streak = streak+10 if b-a < .0001 else 0
            if streak == 20:
                clear = t-10
    outcome = dict(status='COMPLETE', reference=ref, candidate=case, excess=case-ref,
                   first_absolute=absolute, first_incremental=onset)
    return outcome, [[360, clear, onset]] if standby else [], excluded


def _water(pair, obj, judge, values, source):
    customer, = (x for x in obj['testbed']['components'] if x['id'] == 'customer')
    demand = customer['parameters']['demand']
    check(demand['unit'] == 'm3/s' and number(demand['value']) and .002 <= demand['value'] <= .006
          and judge['on'] == 360 and judge['off'] == 1800, 'Demand or release timing')
    flow = dict(demand_m3_s=float(demand['value']))
    for column, arm in enumerate(ARMS, 3):
        delivered = flow[arm] = []
        with (pair/arm/'boundary.csv').open(encoding='ascii', newline='') as f:
            stream = csv.reader(f)
            check(next(stream, None) == ['tick', 'storage_m3', 'demand_m3_s', 'delivery_m3_s',
                  'fill_m3_s', 'return_m3_s', 'pump', 'fill_open'], 'Boundary layout')
            for t, row, sample, meter in zip(range(3600), stream, values[arm], judge['flows'], strict=True):
                check(len(row) == 8 and row[0] == str(t) and number(sample) and float(row[1]) == sample
                      and len(meter) == 5 and meter[:2] == [t, t+1] and all(map(number, meter))
                      and float(row[2]) == demand['value'] == meter[2] and float(row[3]) == meter[column] >= 0,
                      'Clock, release or delivery mismatch')
                delivered.append(float(row[3]))
    outcome, events, excluded = _water_labels(flow, judge['maintenance'])
    check(source['health_excluded_s'] == 10*len(excluded) and source['events'] == events,
          'Unhealthy reference bins or event labels differ')
    return outcome, events, excluded, flow, None


def _robot(pair, judge, values, source):
    check(judge['live_handoff'] is True and all(type(v) is int and v in (0, 1)
          for arm in ARMS for v in values[arm]), 'Handoff occupancy')
    archive = read(pair/'manifest.json')
    check(archive['stored_pair'] is True and archive['reused_pair'] is None, 'No fresh native pair')
    files = archive['outputs']
    native = {f'{arm}/{part}': files[f'{arm}/{part}'] for arm in ARMS for part in
              ('campaign.json', 'native/server/part_trace.jsonl', 'native/server/actor_events.jsonl')}
    projected = {arm: digest(pair/arm/'observations.json') for arm in ARMS}
    check(source['pair_id'] == identity(dict(backend='robot.isaac_ros2@0.2.1',
          observations=projected, native=native)), 'Robot physical pair identity')
    calendar = calendar_review.inspect(pair, *CALENDAR)
    # Keep the original rolling deadlines as the primary labels. The calendar
    # supplies a second readback of the native deliveries, not a reassignment.
    left, right = [calendar[arm]['jobs'] for arm in ARMS]
    def late(job):
        return job['observed_export_s'] > job['observed_due_s']
    first = next((b['observed_due_s'] for a, b in zip(left, right, strict=True) if late(b) and not late(a)), None)
    ref, case = [sum(map(late, jobs)) for jobs in (left, right)]
    window = read(pair/'case/robot-witness.json')['event_window']
    check(read(pair/'reference/robot-witness.json')['event_window'] is None, 'Reference handoff hold')
    outcome = dict(status='COMPLETE', reference=ref, candidate=case, excess=case-ref, first_incremental=first)
    return outcome, [[*window, first]] if window else [], [], None, calendar

def _vetoes(reasons):
    """The two hydraulic verifiers use either one list or separate producer/reader lists per arm."""
    out = set()
    for arm in ARMS:
        record = reasons[arm]
        for items in (record.values() if isinstance(record, dict) else [record]):
            check(type(items) is list and all(type(x) is str and x for x in items), 'Physical veto evidence')
            out.update(items)
    check(out, 'Withheld pair without a physical veto')
    return sorted(out)


def _cell(root, receipt, plan, study, row):
    domain, normal = study['domain'], study['normal_control']
    join, key, state = row['join'], row['key'], row['status']
    check(state in ('verified', 'withheld', 'incomplete'), 'Unknown source status')
    profile = plan['executable'][join][key]['profile']
    metadata = _contract(profile, domain, join, normal)
    result = dict(domain=domain, source=study['source'], join=join, key=key, status=state,
                  normal_control=normal, **metadata)
    if state != 'verified':
        reason = _vetoes(row['reasons']) if state == 'withheld' else []
        fallback = identity(['fixed.unavailable.v1', study['receipt_sha256'], join, key, state])
        return dict(result, physical_id=fallback, reasons=reason, values=None, events=None, excluded=None,
                    physical=None, flow=None, native_sha256=None, native_calendar=None)

    water = domain == 'water'
    branch = root/join if water else root/join/'robot/study'
    pair = branch/key/'pair'
    check(identity(read(pair/'approved-profile.json')) == identity(profile), 'Wrong approved profile')
    obj = _binding(pair, profile, study['detector_sha256'])
    evaluation = read(pair/'evaluation.json')
    judge = read(pair/'judge-input.json')
    check(evaluation['domain'] == judge['domain'] == domain and judge['maintenance'] is (not normal)
          and evaluation['mode'] == 'local_development' and evaluation['formal_rank'] is None
          and evaluation['detector_digest'] == study['detector_sha256'], 'Invalid recorded episode')
    ids = design_ids(obj, not normal)
    equal(evaluation['identities'], ids, 'Exam identities')
    if water:
        check(row['identities']['pair'] == ids['pair'], 'Water physical pair identity')
    backend = read(pair/'backend.json')
    native, values = {}, {}
    trace = 'hydraulic.bin' if water else 'native/server/part_trace.jsonl'
    for arm in ARMS:
        check(backend[arm]['fresh_this_invocation'] is True, 'Missing native acquisition')
        path = pair/arm/trace
        native[arm] = digest(path)
        check(native[arm] == receipt[path.relative_to(root).as_posix()], 'Changed native evidence')
        values[arm] = read(pair/arm/'observations.json')
        check(type(values[arm]) is list and len(values[arm]) == result['end'], 'Incomplete releases')
    if water:
        outcome, events, excluded, flow, calendar = _water(pair, obj, judge, values, row)
    else:
        outcome, events, excluded, flow, calendar = _robot(pair, judge, values, row)
    equal(evaluation['events'], events, 'Physical event labels')
    equal(evaluation['outcome'], outcome, 'Physical outcome')
    check(evaluation['outcome'] == row['physical'] == outcome, 'Changed physical totals')
    return dict(result, physical_id=ids['pair'] if water else row['pair_id'], reasons=[],
                values=values, events=events, excluded=excluded, physical=evaluation['outcome'],
                flow=flow, native_sha256=native, native_calendar=calendar)


def load_study(root: Path, receipt_sha256: str) -> list[dict]:
    """Authenticate one local bridge record and preserve every scheduled slot, in plan order."""
    try:
        root = Path(root).resolve(strict=True)
        study = bridge.verify(root, receipt_sha256)
        check(study['version'] == 'plantarena.bridge.v1.1' and study['domain'] in SOURCES and
              study['source'] == SOURCES[study['domain']], 'Fresh bridge v1.1 acquisitions only')
        receipt, plan = read(root/'receipt.json'), read(root/'plan.json')
        schedule = [(join, key) for join in plan['joins'] for key in plan['executable'][join]]
        check(len(schedule) == study['scheduled'] == len(set(schedule)) and
              schedule == [(x['join'], x['key']) for x in study['cells']], 'Missing or repeated source slots')
        cells = [_cell(root, receipt, plan, study, row) for row in study['cells']]
        check(len({x['physical_id'] for x in cells}) == len(cells), 'Repeated source pair')
        check(digest(root/'receipt.json') == study['receipt_sha256'] == receipt_sha256.lower(),
              'Source receipt changed')
        return cells
    except (OSError, IndexError, KeyError, TypeError, ArithmeticError, AttributeError) as exc:
        raise ValueError('Malformed exam source: ' + str(exc)) from exc
